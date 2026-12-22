from datetime import timedelta
from io import BytesIO
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError, connection, connections, transaction
from django.db.models.deletion import ProtectedError
from django.test import SimpleTestCase, override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from accounts.models import AuthSession, User, UserRole
from common.choices import ItemCategory, ItemColor
from custody.models import CustodySite
from items.choices import FoundItemStatus
from items.models import FoundItem

from .choices import LostReportStatus
from .matching import calculate_match, color_score, rank_matches, text_match, time_match
from .models import LostReport
from .serializers import LostReportWriteSerializer
from .services import InvalidReportStatusTransition, cancel_report, resolve_report


def image_bytes(image_format="PNG"):
    buffer = BytesIO()
    Image.new("RGB", (12, 12), "blue").save(buffer, format=image_format)
    return buffer.getvalue()


class MatchingScoreTest(SimpleTestCase):
    def report_and_item(self):
        lost_at = timezone.now()
        report = SimpleNamespace(
            color=ItemColor.UNKNOWN, custom_color="", shape="", description="",
            lost_location="", lost_at=None, image="private/photo.png",
        )
        item = SimpleNamespace(
            color=ItemColor.UNKNOWN, custom_color="", shape="", public_features="",
            found_location="", found_at=lost_at, image="public/photo.png",
            private_features="비공개 번호",
        )
        return report, item

    def test_mch01_full_score_uses_only_defined_components(self):
        report, item = self.report_and_item()
        report.color = item.color = ItemColor.BLACK
        report.shape = "3단 접이식"
        item.shape = "3단접이식"
        report.description = "Blue HANDLE"
        item.public_features = "blue handle"
        report.lost_location = "학생 회관 1층"
        item.found_location = "학생회관1층"
        report.lost_at = item.found_at - timedelta(hours=24)
        score, reasons = calculate_match(report, item)
        self.assertEqual(score, 100)
        self.assertEqual(reasons, [
            "색상 일치", "형태 일치", "특징 일치", "습득 장소 일치", "분실 후 24시간 이내 습득",
        ])

    def test_mch01_color_requires_valid_matching_enum_and_normalized_other_color(self):
        report, item = self.report_and_item()
        for left, right, left_custom, right_custom, expected in (
            (ItemColor.BLUE, ItemColor.BLUE, "", "", 30),
            (ItemColor.BLUE, ItemColor.BLACK, "", "", 0),
            (ItemColor.UNKNOWN, ItemColor.UNKNOWN, "", "", 0),
            ("", "", "", "", 0),
            ("INVALID", "INVALID", "", "", 0),
            (ItemColor.OTHER, ItemColor.OTHER, "  Sky Blue ", "skyblue", 30),
            (ItemColor.OTHER, ItemColor.OTHER, "민트", "분홍", 0),
            (ItemColor.OTHER, ItemColor.OTHER, " ", "", 0),
            (ItemColor.OTHER, ItemColor.BLUE, "blue", "", 0),
        ):
            with self.subTest(left=left, right=right, custom=left_custom):
                report.color, item.color = left, right
                report.custom_color, item.custom_color = left_custom, right_custom
                self.assertEqual(color_score(report, item), expected)

    def test_mch01_text_similarity_normalizes_and_uses_field_weights(self):
        for weight, label in ((15, "형태"), (25, "특징"), (20, "습득 장소")):
            with self.subTest(label=label):
                points, reason = text_match(" A B c ", "aBd", weight, label)
                self.assertAlmostEqual(points, weight * 2 / 3)
                self.assertEqual(reason, f"{label} 유사")
                self.assertEqual(text_match("a b c", "ABC", weight, label), (weight, f"{label} 일치"))
                self.assertEqual(text_match("", "abc", weight, label), (0, ""))
                self.assertEqual(text_match(" ", "\t", weight, label), (0, ""))

        report, item = self.report_and_item()
        report.description = "ABC"
        item.public_features = "ABD"
        self.assertEqual(calculate_match(report, item), (16.67, ["특징 유사"]))

    def test_mch01_time_scores_at_inclusive_boundaries(self):
        lost_at = timezone.now()
        for delta, expected in (
            (timedelta(microseconds=-1), 0),
            (timedelta(0), 10),
            (timedelta(hours=24), 10),
            (timedelta(hours=24, microseconds=1), 7),
            (timedelta(days=3), 7),
            (timedelta(days=3, microseconds=1), 4),
            (timedelta(days=7), 4),
            (timedelta(days=7, microseconds=1), 0),
        ):
            with self.subTest(delta=delta):
                score, reason = time_match(lost_at, lost_at + delta)
                self.assertEqual(score, expected)
                self.assertEqual(bool(reason), expected > 0)
        self.assertEqual(time_match(None, lost_at), (0, ""))
        self.assertEqual(time_match(lost_at, None), (0, ""))

    def test_mch01_missing_information_photos_and_private_features_do_not_score(self):
        report, item = self.report_and_item()
        self.assertEqual(calculate_match(report, item), (0, []))
        report.description = item.private_features
        self.assertEqual(calculate_match(report, item), (0, []))


class LostReportAPITest(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_user(username="reporter", role=UserRole.USER)
        cls.other_user = User.objects.create_user(username="other", role=UserRole.USER)
        cls.site = CustodySite.objects.create(name="보관처", address="학생회관")
        cls.operator = User.objects.create_user(
            username="operator", role=UserRole.OPERATOR, custody_site=cls.site,
        )
        cls.admin = User.objects.create_superuser(username="admin", password="test-password")

    def setUp(self):
        self.url = reverse("lost_reports:report-list")
        self.payload = {"category": ItemCategory.UMBRELLA, "description": "둥근 손잡이"}
        self.private_root = Path(self.enterContext(TemporaryDirectory()))
        self.public_root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(override_settings(
            PRIVATE_MEDIA_ROOT=self.private_root, MEDIA_ROOT=self.public_root,
            MEDIA_URL="/media/", DEBUG=True,
        ))
        self.session, self.access, self.refresh = self.issue_tokens(self.user)
        self.authenticate(self.access)

    def issue_tokens(self, user):
        refresh = RefreshToken.for_user(user)
        session = AuthSession.objects.create(
            user=user,
            refresh_jti=refresh["jti"],
            expires_at=timezone.now() + timedelta(days=7),
        )
        refresh["sid"] = str(session.sid)
        return session, refresh.access_token, refresh

    def authenticate(self, token=None):
        if token is None:
            self.client.credentials()
        else:
            self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {token}")

    def image_url(self, report_id):
        return reverse("lost_reports:report-image", args=[report_id])

    def detail_url(self, report_id):
        return reverse("lost_reports:report-detail", args=[report_id])

    def resolve_url(self, report_id):
        return reverse("lost_reports:report-resolve", args=[report_id])

    def cancel_url(self, report_id):
        return reverse("lost_reports:report-cancel", args=[report_id])

    def matches_url(self, report_id):
        return reverse("lost_reports:report-matches", args=[report_id])

    def create_report(self, **overrides):
        values = {"user": self.user, **self.payload}
        values.update(overrides)
        return LostReport.objects.create(**values)

    def create_found_item(self, **overrides):
        values = {
            "registered_by": self.operator, "custody_site": self.site,
            "category": ItemCategory.UMBRELLA, "private_features": "비공개 확인 번호",
            "found_location": "학생회관", "found_at": timezone.now(),
            "storage_location": "A-03",
        }
        values.update(overrides)
        return FoundItem.objects.create(**values)

    def photo(self, image_format="PNG", filename="private-name.png"):
        return SimpleUploadedFile(filename, image_bytes(image_format), content_type="image/png")

    def create_with_photo(self, image_format="PNG"):
        response = self.client.post(self.url, {
            "category": ItemCategory.UMBRELLA, "image": self.photo(image_format),
        }, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        return LostReport.objects.get(pk=response.data["id"]), response

    def assert_error(self, response, expected_status, code):
        self.assertEqual(response.status_code, expected_status, response.data)
        self.assertEqual(set(response.data), {"code", "message", "errors"})
        self.assertEqual(response.data["code"], code)

    def result_ids(self, response):
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(set(response.data), {"count", "next", "previous", "results"})
        return [report["id"] for report in response.data["results"]]

    def test_lrt01_returns_empty_page_when_user_has_no_reports(self):
        self.create_report(user=self.other_user)
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"count": 0, "next": None, "previous": None, "results": []})

    def test_lrt01_returns_only_owned_reports_in_all_statuses(self):
        reports = [self.create_report(status=value) for value in LostReportStatus.values]
        self.create_report(user=self.other_user)

        # 사용자 식별자를 요청에 넣어도 조회 범위는 인증된 본인으로 유지된다.
        response = self.client.get(self.url, {"user": self.other_user.pk})
        self.assertCountEqual(self.result_ids(response), [report.pk for report in reports])
        self.assertEqual(response.data["count"], 3)
        self.assertCountEqual([row["status"] for row in response.data["results"]], LostReportStatus.values)
        for row in response.data["results"]:
            self.assertNotIn("user", row)
            self.assertFalse(row["has_active_claim"])

    def test_lrt01_filters_by_status_and_category(self):
        umbrella = self.create_report()
        tumbler = self.create_report(category=ItemCategory.TUMBLER)
        resolved = self.create_report(status=LostReportStatus.RESOLVED)
        canceled = self.create_report(category=ItemCategory.POUCH, status=LostReportStatus.CANCELED)
        self.create_report(user=self.other_user, category=ItemCategory.UMBRELLA)

        for params, expected in (
            ({"status": LostReportStatus.OPEN}, [umbrella.pk, tumbler.pk]),
            ({"status": LostReportStatus.RESOLVED}, [resolved.pk]),
            ({"status": LostReportStatus.CANCELED}, [canceled.pk]),
            ({"category": ItemCategory.UMBRELLA}, [umbrella.pk, resolved.pk]),
            ({"category": ItemCategory.TUMBLER, "status": LostReportStatus.OPEN}, [tumbler.pk]),
            ({"category": ItemCategory.POUCH, "status": LostReportStatus.OPEN}, []),
        ):
            with self.subTest(params=params):
                response = self.client.get(self.url, params)
                self.assertCountEqual(self.result_ids(response), expected)
                self.assertEqual(response.data["count"], len(expected))

    def test_lrt01_orders_by_created_at_and_id_and_paginates(self):
        older = self.create_report()
        tied = [self.create_report() for _ in range(11)]
        newer = self.create_report()
        foreign = self.create_report(user=self.other_user)
        tied_at = timezone.now()
        LostReport.objects.filter(pk__in=[report.pk for report in tied]).update(created_at=tied_at)
        LostReport.objects.filter(pk=older.pk).update(created_at=tied_at - timedelta(days=1))
        LostReport.objects.filter(pk__in=[newer.pk, foreign.pk]).update(created_at=tied_at + timedelta(days=1))
        expected = [newer.pk, *sorted((report.pk for report in tied), reverse=True), older.pk]

        first = self.client.get(self.url)
        second = self.client.get(self.url, {"page": 2})
        self.assertEqual(self.result_ids(first), expected[:10])
        self.assertEqual(self.result_ids(second), expected[10:])
        self.assertEqual(first.data["count"], 13)
        self.assertEqual(second.data["count"], 13)
        self.assertIsNotNone(first.data["next"])
        self.assertIsNone(first.data["previous"])
        self.assertIsNone(second.data["next"])
        self.assertIsNotNone(second.data["previous"])

    def test_lrt01_rejects_invalid_filters_and_pages(self):
        self.create_report()
        for query, field in (
            ({"page": 0}, "page"),
            ({"page": -1}, "page"),
            ({"page": "invalid"}, "page"),
            ({"page": 2}, "page"),
            ({"status": "INVALID"}, "status"),
            ({"category": "INVALID"}, "category"),
        ):
            with self.subTest(query=query):
                response = self.client.get(self.url, query)
                self.assert_error(response, 400, "VALIDATION_ERROR")
                self.assertIn(field, response.data["errors"])
                self.assertIsInstance(response.data["errors"][field], list)

    def test_lrt03_returns_owned_reports_in_all_statuses(self):
        for value in LostReportStatus.values:
            with self.subTest(status=value):
                report = self.create_report(status=value, lost_at=timezone.now())
                response = self.client.get(self.detail_url(report.pk))
                self.assertEqual(response.status_code, 200, response.data)
                self.assertEqual(response.data["id"], report.pk)
                self.assertEqual(response.data["status"], value)
                self.assertEqual(response.data["description"], report.description)
                self.assertIsNone(response.data["image"])
                self.assertFalse(response.data["has_active_claim"])
                for field in ("lost_at", "created_at", "updated_at"):
                    self.assertTrue(response.data[field].endswith("Z"))

    def test_lrt03_rejects_foreign_and_missing_reports(self):
        own = self.create_report()
        foreign = self.create_report(user=self.other_user)
        self.assertEqual(self.client.get(self.detail_url(own.pk)).status_code, 200)
        for report_id in (foreign.pk, foreign.pk + 999):
            with self.subTest(report_id=report_id):
                self.assert_error(self.client.get(self.detail_url(report_id)), 404, "RESOURCE_NOT_FOUND")

    def test_lrt01_and_lrt03_share_registration_response_and_protected_image_url(self):
        report, created = self.create_with_photo()
        listed = self.client.get(self.url)
        detail = self.client.get(self.detail_url(report.pk))
        self.assertEqual(self.result_ids(listed), [report.pk])
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(listed.data["results"][0], created.data)
        self.assertEqual(detail.data, created.data)
        self.assertEqual(urlsplit(detail.data["image"]).path, self.image_url(report.pk))
        self.assertNotIn(report.image.name, detail.data["image"])

    def test_lrt01_and_lrt03_reject_invalid_authentication_and_roles(self):
        report = self.create_report()
        urls = (self.url, self.detail_url(report.pk))

        self.authenticate()
        for url in urls:
            self.assert_error(self.client.get(url), 401, "AUTHENTICATION_REQUIRED")
        for user in (self.operator, self.admin):
            _, access, _ = self.issue_tokens(user)
            self.authenticate(access)
            for url in urls:
                with self.subTest(user=user.username, url=url):
                    self.assert_error(self.client.get(url), 403, "PERMISSION_DENIED")
        for token in (AccessToken.for_user(self.user), self.refresh, "invalid-token"):
            self.authenticate(token)
            for url in urls:
                self.assert_error(self.client.get(url), 401, "INVALID_TOKEN")

        self.authenticate(self.access)
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        for url in urls:
            self.assert_error(self.client.get(url), 401, "INVALID_TOKEN")
        self.user.is_active = True
        self.user.save(update_fields=["is_active"])
        self.session.revoked_at = timezone.now()
        self.session.save(update_fields=["revoked_at"])
        for url in urls:
            self.assert_error(self.client.get(url), 401, "INVALID_TOKEN")

    def test_lrt02_server_assigns_user_and_status_and_returns_contract(self):
        response = self.client.post(self.url, {
            **self.payload,
            "user": self.other_user.pk,
            "status": LostReportStatus.RESOLVED,
            "has_active_claim": True,
        }, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        report = LostReport.objects.get(pk=response.data["id"])
        self.assertEqual(report.user_id, self.user.pk)
        self.assertEqual(self.user.lost_reports.get(), report)
        self.assertEqual(report.status, LostReportStatus.OPEN)
        self.assertEqual(report.color, ItemColor.UNKNOWN)
        self.assertEqual(response.data["status"], LostReportStatus.OPEN)
        self.assertEqual(response.data["color"], ItemColor.UNKNOWN)
        self.assertEqual(response.data["custom_color"], "")
        self.assertEqual(response.data["shape"], "")
        self.assertEqual(response.data["lost_location"], "")
        self.assertIsNone(response.data["lost_at"])
        self.assertIsNone(response.data["image"])
        self.assertFalse(response.data["has_active_claim"])
        self.assertTrue(response.data["created_at"].endswith("Z"))
        self.assertTrue(response.data["updated_at"].endswith("Z"))
        self.assertEqual(set(response.data), {
            "id", "category", "image", "color", "custom_color", "shape", "description",
            "lost_location", "lost_at", "status", "has_active_claim", "created_at", "updated_at",
        })

    def test_lrt02_accepts_each_identification_field(self):
        for values in (
            {"color": ItemColor.BLACK}, {"shape": "접이식"}, {"description": "손잡이"},
            {"lost_location": "로비"}, {"lost_at": "2026-12-11T09:00:00+09:00"},
            {"color": ItemColor.OTHER, "custom_color": "민트색"},
        ):
            with self.subTest(values=values):
                response = self.client.post(self.url, {
                    "category": ItemCategory.UMBRELLA, **values,
                }, format="json")
                self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
                if "lost_at" in values:
                    self.assertEqual(response.data["lost_at"], "2026-12-11T00:00:00Z")
        self.assertEqual(LostReport.objects.count(), 6)

    def test_lrt02_rejects_insufficient_identification(self):
        for values in (
            {}, {"color": ItemColor.UNKNOWN}, {"color": ""}, {"custom_color": "민트색"},
            {"color": ItemColor.UNKNOWN, "custom_color": "민트색"},
            {"shape": "  ", "description": "\t", "lost_location": "\n"},
            {"lost_at": None, "image": None},
        ):
            with self.subTest(values=values):
                response = self.client.post(self.url, {
                    "category": ItemCategory.UMBRELLA, **values,
                }, format="json")
                self.assert_error(response, status.HTTP_400_BAD_REQUEST, "VALIDATION_ERROR")
                self.assertIn("non_field_errors", response.data["errors"])
        self.assertFalse(LostReport.objects.exists())

    def test_lrt02_rejects_invalid_fields(self):
        for values, field in (
            ({"description": "손잡이"}, "category"),
            ({**self.payload, "category": "INVALID"}, "category"),
            ({**self.payload, "color": "INVALID"}, "color"),
            ({**self.payload, "color": ItemColor.OTHER}, "custom_color"),
            ({**self.payload, "color": ItemColor.OTHER, "custom_color": "  "}, "custom_color"),
            ({**self.payload, "shape": "x" * 101}, "shape"),
            ({**self.payload, "lost_location": "x" * 256}, "lost_location"),
            ({**self.payload, "lost_at": "INVALID"}, "lost_at"),
        ):
            with self.subTest(field=field, values=values):
                response = self.client.post(self.url, values, format="json")
                self.assert_error(response, status.HTTP_400_BAD_REQUEST, "VALIDATION_ERROR")
                self.assertIn(field, response.data["errors"])
        self.assertFalse(LostReport.objects.exists())

    def test_lrt02_normalizes_other_color_and_blank_color(self):
        for values, expected in (
            ({"color": ItemColor.OTHER, "custom_color": "  민트색  "}, (ItemColor.OTHER, "민트색")),
            ({"color": ItemColor.BLACK, "custom_color": "민트색"}, (ItemColor.BLACK, "")),
            ({"color": "", "custom_color": "민트색"}, (ItemColor.UNKNOWN, "")),
        ):
            with self.subTest(values=values):
                response = self.client.post(self.url, {**self.payload, **values}, format="json")
                self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
                report = LostReport.objects.get(pk=response.data["id"])
                self.assertEqual((report.color, report.custom_color), expected)

    def test_lrt02_accepts_only_regular_authenticated_users(self):
        self.authenticate()
        self.assert_error(self.client.post(self.url, self.payload, format="json"), 401, "AUTHENTICATION_REQUIRED")
        for user in (self.operator, self.admin):
            with self.subTest(user=user.username):
                _, access, _ = self.issue_tokens(user)
                self.authenticate(access)
                self.assert_error(self.client.post(self.url, self.payload, format="json"), 403, "PERMISSION_DENIED")
        self.user.is_active = False
        self.user.save(update_fields=["is_active"])
        self.authenticate(self.access)
        self.assert_error(self.client.post(self.url, self.payload, format="json"), 401, "INVALID_TOKEN")
        self.assertFalse(LostReport.objects.exists())

    def test_lrt02_rejects_missing_malformed_foreign_and_expired_sid_or_wrong_token_type(self):
        _, foreign_access, _ = self.issue_tokens(self.other_user)
        missing_sid = AccessToken.for_user(self.user)
        malformed_sid = AccessToken.for_user(self.user)
        malformed_sid["sid"] = "not-a-uuid"
        unknown_sid = AccessToken.for_user(self.user)
        unknown_sid["sid"] = str(uuid4())
        malformed_user_id = AccessToken.for_user(self.user)
        malformed_user_id["user_id"] = "not-an-id"
        malformed_user_id["sid"] = str(self.session.sid)
        wrong_user = AccessToken.for_user(self.user)
        wrong_user["sid"] = foreign_access["sid"]
        expired_session, expired_access, _ = self.issue_tokens(self.user)
        expired_session.expires_at = timezone.now() - timedelta(seconds=1)
        expired_session.save(update_fields=["expires_at"])
        expired_token = AccessToken.for_user(self.user)
        expired_token["sid"] = str(self.session.sid)
        expired_token["exp"] = 1
        for token in (missing_sid, malformed_sid, unknown_sid, malformed_user_id, wrong_user, expired_access,
                      expired_token, self.refresh, "not-a-token"):
            with self.subTest(token_type=type(token).__name__):
                self.authenticate(token)
                self.assert_error(self.client.post(self.url, self.payload, format="json"), 401, "INVALID_TOKEN")
        self.assertFalse(LostReport.objects.exists())

    def test_lrt02_revoked_session_blocks_registration_and_photo_access(self):
        report, _ = self.create_with_photo()
        self.session.revoked_at = timezone.now()
        self.session.save(update_fields=["revoked_at"])
        self.assert_error(self.client.post(self.url, self.payload, format="json"), 401, "INVALID_TOKEN")
        self.assert_error(self.client.get(self.image_url(report.pk)), 401, "INVALID_TOKEN")
        self.assertEqual(LostReport.objects.count(), 1)
        _, other_access, _ = self.issue_tokens(self.user)
        self.authenticate(other_access)
        response = self.client.get(self.image_url(report.pk))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(b"".join(response.streaming_content), image_bytes())

    def test_lrt02_photo_alone_is_valid_and_stored_privately(self):
        report, response = self.create_with_photo()
        stored = Path(report.image.path)
        self.assertTrue(stored.is_relative_to(self.private_root))
        self.assertTrue(stored.is_file())
        self.assertEqual(stored.read_bytes(), image_bytes())
        self.assertNotIn("private-name", report.image.name)
        self.assertFalse(any(self.public_root.rglob("*")))
        with self.assertRaises(ValueError):
            _ = report.image.url
        self.assertEqual(urlsplit(response.data["image"]).path, self.image_url(report.pk))
        self.assertEqual(self.client.get(f"/media/{report.image.name}").status_code, 404)
        self.assertEqual(self.client.get(f"/media/found_items/{report.image.name}").status_code, 404)

    def test_lrt02_valid_image_formats_and_actual_content_type(self):
        for image_format, mime in (("JPEG", "image/jpeg"), ("PNG", "image/png"), ("WEBP", "image/webp")):
            with self.subTest(image_format=image_format):
                report, _ = self.create_with_photo(image_format)
                response = self.client.get(self.image_url(report.pk))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response["Content-Type"], mime)
                self.assertEqual(response["Cache-Control"], "private, no-store")
                self.assertEqual(response["X-Content-Type-Options"], "nosniff")
                self.assertEqual(b"".join(response.streaming_content), image_bytes(image_format))

    def test_lrt02_rejects_invalid_photo_size_format_and_content(self):
        for data, expected_status, code in (
            (b"x" * (5 * 1024 * 1024 + 1), 413, "FILE_TOO_LARGE"),
            (image_bytes("GIF"), 415, "UNSUPPORTED_MEDIA_TYPE"),
            (image_bytes()[:-24], 400, "VALIDATION_ERROR"),
        ):
            with self.subTest(code=code):
                response = self.client.post(self.url, {
                    "category": ItemCategory.UMBRELLA,
                    "image": SimpleUploadedFile("photo.png", data, content_type="image/png"),
                }, format="multipart")
                self.assert_error(response, expected_status, code)
        self.assertFalse(LostReport.objects.exists())
        self.assertFalse(any(self.private_root.rglob("*")))

    def test_lrt02_rejects_extra_or_multiple_photos(self):
        for data in ({"image": [self.photo(), self.photo()]}, {"other": self.photo()}):
            with self.subTest(data=list(data)):
                response = self.client.post(self.url, {**self.payload, **data}, format="multipart")
                self.assert_error(response, 400, "VALIDATION_ERROR")
                self.assertIn("image", response.data["errors"])
        self.assertFalse(LostReport.objects.exists())

    def test_photo_access_requires_owner_and_existing_image(self):
        report, _ = self.create_with_photo()
        url = self.image_url(report.pk)
        self.authenticate()
        self.assert_error(self.client.get(url), 401, "AUTHENTICATION_REQUIRED")
        _, access, _ = self.issue_tokens(self.other_user)
        self.authenticate(access)
        self.assert_error(self.client.get(url), 404, "RESOURCE_NOT_FOUND")
        for user in (self.operator, self.admin):
            _, access, _ = self.issue_tokens(user)
            self.authenticate(access)
            self.assert_error(self.client.get(url), 403, "PERMISSION_DENIED")
        self.authenticate(self.access)
        self.assert_error(self.client.get(self.image_url(report.pk + 999)), 404, "RESOURCE_NOT_FOUND")
        no_image = LostReport.objects.create(user=self.user, **self.payload)
        self.assert_error(self.client.get(self.image_url(no_image.pk)), 404, "RESOURCE_NOT_FOUND")
        report.image.storage.delete(report.image.name)
        self.assert_error(self.client.get(url), 404, "RESOURCE_NOT_FOUND")

    def test_photo_is_readable_for_owner_after_report_is_closed(self):
        report, _ = self.create_with_photo()
        for closed_status in (LostReportStatus.RESOLVED, LostReportStatus.CANCELED):
            with self.subTest(closed_status=closed_status):
                report.status = closed_status
                report.save(update_fields=["status"])
                response = self.client.get(self.image_url(report.pk))
                self.assertEqual(response.status_code, 200)
                self.assertEqual(b"".join(response.streaming_content), image_bytes())

    def test_lrt04_partially_updates_only_client_writable_fields(self):
        report = self.create_report(color=ItemColor.BLACK, shape="접이식", lost_at=timezone.now())
        created_at = report.created_at
        original_time = report.lost_at
        original_updated_at = report.updated_at - timedelta(days=1)
        LostReport.objects.filter(pk=report.pk).update(updated_at=original_updated_at)
        response = self.client.patch(self.detail_url(report.pk), {
            "description": "검정 손잡이", "lost_location": "2층 복도",
            "user": self.other_user.pk, "status": LostReportStatus.CANCELED,
        }, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        report.refresh_from_db()
        self.assertEqual(report.description, "검정 손잡이")
        self.assertEqual(report.lost_location, "2층 복도")
        self.assertEqual(report.category, ItemCategory.UMBRELLA)
        self.assertEqual(report.color, ItemColor.BLACK)
        self.assertEqual(report.shape, "접이식")
        self.assertEqual(report.lost_at, original_time)
        self.assertEqual(report.user_id, self.user.pk)
        self.assertEqual(report.status, LostReportStatus.OPEN)
        self.assertEqual(report.created_at, created_at)
        self.assertGreater(report.updated_at, original_updated_at)
        self.assertEqual(response.data, self.client.get(self.detail_url(report.pk)).data)

    def test_lrt04_validates_merged_identification_fields_and_preserves_existing_data_on_error(self):
        report = self.create_report()
        url = self.detail_url(report.pk)
        response = self.client.patch(url, {"category": ItemCategory.TUMBLER}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["description"], self.payload["description"])
        for values in ({"description": "  "}, {"description": "", "color": "UNKNOWN"}):
            with self.subTest(values=values):
                response = self.client.patch(url, values, format="json")
                self.assert_error(response, 400, "VALIDATION_ERROR")
                self.assertIn("non_field_errors", response.data["errors"])
                report.refresh_from_db()
                self.assertEqual(report.description, self.payload["description"])
        response = self.client.patch(url, {"description": "", "lost_location": "도서관"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["description"], "")
        self.assertEqual(response.data["lost_location"], "도서관")

    def test_lrt04_normalizes_color_using_existing_values(self):
        report = self.create_report(color=ItemColor.OTHER, custom_color="민트색")
        url = self.detail_url(report.pk)
        response = self.client.patch(url, {"shape": "접이식"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["custom_color"], "민트색")
        response = self.client.patch(url, {"custom_color": "  하늘색  "}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["color"], ItemColor.OTHER)
        self.assertEqual(response.data["custom_color"], "하늘색")
        response = self.client.patch(url, {"custom_color": "  "}, format="json")
        self.assert_error(response, 400, "VALIDATION_ERROR")
        self.assertIn("custom_color", response.data["errors"])
        response = self.client.patch(url, {"color": ItemColor.BLACK}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["custom_color"], "")
        response = self.client.patch(url, {"color": ItemColor.OTHER}, format="json")
        self.assert_error(response, 400, "VALIDATION_ERROR")
        response = self.client.patch(url, {"color": ""}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["color"], ItemColor.UNKNOWN)

    def test_lrt04_allows_null_lost_at_only_with_other_identification(self):
        report = self.create_report(description="", lost_at=timezone.now())
        url = self.detail_url(report.pk)
        self.assert_error(self.client.patch(url, {"lost_at": None}, format="json"), 400, "VALIDATION_ERROR")
        response = self.client.patch(url, {"lost_at": None, "shape": "접이식"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIsNone(response.data["lost_at"])
        self.assertEqual(response.data["shape"], "접이식")

    def test_lrt04_requires_owner_and_valid_authentication(self):
        report = self.create_report()
        url = self.detail_url(report.pk)
        values = {"description": "수정 시도"}
        self.authenticate()
        self.assert_error(self.client.patch(url, values, format="json"), 401, "AUTHENTICATION_REQUIRED")
        for user in (self.operator, self.admin, self.other_user):
            with self.subTest(user=user.username):
                _, access, _ = self.issue_tokens(user)
                self.authenticate(access)
                code = 404 if user == self.other_user else 403
                error = "RESOURCE_NOT_FOUND" if code == 404 else "PERMISSION_DENIED"
                self.assert_error(self.client.patch(url, values, format="json"), code, error)
        self.authenticate(self.access)
        self.assert_error(self.client.patch(self.detail_url(report.pk + 999), values, format="json"),
                          404, "RESOURCE_NOT_FOUND")
        self.session.revoked_at = timezone.now()
        self.session.save(update_fields=["revoked_at"])
        self.assert_error(self.client.patch(url, values, format="json"), 401, "INVALID_TOKEN")
        report.refresh_from_db()
        self.assertEqual(report.description, self.payload["description"])

    def test_lrt04_rejects_closed_reports(self):
        for closed_status in (LostReportStatus.RESOLVED, LostReportStatus.CANCELED):
            with self.subTest(status=closed_status):
                report = self.create_report(status=closed_status)
                response = self.client.patch(self.detail_url(report.pk), {
                    "description": "수정 시도",
                }, format="json")
                self.assert_error(response, 409, "INVALID_STATUS_TRANSITION")
                report.refresh_from_db()
                self.assertEqual(report.description, self.payload["description"])
                self.assertEqual(report.status, closed_status)

    def test_lrt04_rejects_active_claim_using_claims_reverse_relation(self):
        report = self.create_report()
        # Claim 모델이 통합되기 전에도 명세의 역참조 및 상태 조건을 검증한다.
        with patch.object(LostReport, "claims", create=True) as claims:
            claims.filter.return_value.exists.return_value = True
            response = self.client.patch(self.detail_url(report.pk), {
                "description": "수정 시도",
            }, format="json")
            self.assert_error(response, 409, "ACTIVE_CLAIM_EXISTS")
            claims.filter.assert_called_once_with(status__in=["PENDING", "APPROVED"])
        report.refresh_from_db()
        self.assertEqual(report.description, self.payload["description"])

    def test_lrt04_preserves_omitted_photo_and_replaces_it_after_database_commit(self):
        report, _ = self.create_with_photo()
        url = self.detail_url(report.pk)
        old_name = report.image.name
        old_path = Path(report.image.path)
        response = self.client.patch(url, {"lost_location": "도서관"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        report.refresh_from_db()
        self.assertEqual(report.image.name, old_name)
        self.assertTrue(old_path.is_file())

        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.patch(url, {"image": self.photo("JPEG")}, format="multipart")
            self.assertEqual(response.status_code, 200, response.data)
            self.assertTrue(old_path.is_file())
            report.refresh_from_db()
            self.assertNotEqual(report.image.name, old_name)
            self.assertEqual(Path(report.image.path).read_bytes(), image_bytes("JPEG"))
        self.assertFalse(old_path.exists())
        self.assertEqual(urlsplit(response.data["image"]).path, self.image_url(report.pk))
        image_response = self.client.get(self.image_url(report.pk))
        self.assertEqual(image_response.status_code, 200)
        self.assertEqual(image_response["Content-Type"], "image/jpeg")
        self.assertEqual(b"".join(image_response.streaming_content), image_bytes("JPEG"))

    def test_lrt04_rejects_invalid_image_replacements_without_changing_old_photo(self):
        report, _ = self.create_with_photo()
        url = self.detail_url(report.pk)
        old_name = report.image.name
        old_path = Path(report.image.path)
        cases = (
            ({"image": None}, "json", 400, "VALIDATION_ERROR"),
            ({"image": [self.photo(), self.photo()]}, "multipart", 400, "VALIDATION_ERROR"),
            ({"other": self.photo()}, "multipart", 400, "VALIDATION_ERROR"),
            ({"image": SimpleUploadedFile("large.png", b"x" * (5 * 1024 * 1024 + 1))},
             "multipart", 413, "FILE_TOO_LARGE"),
            ({"image": self.photo("GIF")}, "multipart", 415, "UNSUPPORTED_MEDIA_TYPE"),
            ({"image": SimpleUploadedFile("broken.png", image_bytes()[:-24])},
             "multipart", 400, "VALIDATION_ERROR"),
        )
        for values, request_format, code, error in cases:
            with self.subTest(code=code, error=error):
                self.assert_error(self.client.patch(url, values, format=request_format), code, error)
                report.refresh_from_db()
                self.assertEqual(report.image.name, old_name)
                self.assertEqual(old_path.read_bytes(), image_bytes())
        self.assertEqual([path for path in self.private_root.rglob("*") if path.is_file()], [old_path])

    def test_lrt04_rolls_back_image_replacement_on_database_failure(self):
        report, _ = self.create_with_photo()
        old_name = report.image.name
        old_path = Path(report.image.path)
        with patch.object(LostReport, "save", side_effect=IntegrityError("test failure")):
            with self.assertRaises(IntegrityError):
                self.client.patch(self.detail_url(report.pk), {"image": self.photo("JPEG")}, format="multipart")
        report.refresh_from_db()
        self.assertEqual(report.image.name, old_name)
        self.assertEqual(old_path.read_bytes(), image_bytes())
        self.assertEqual([path for path in self.private_root.rglob("*") if path.is_file()], [old_path])

    def test_lrt04_integrates_with_merged_login_and_logout_apis(self):
        report = self.create_report()
        self.user.set_password("reporter-test-password")
        self.user.save(update_fields=["password"])
        self.authenticate()
        login = self.client.post(reverse("accounts:login"), {
            "username": self.user.username, "password": "reporter-test-password",
        }, format="json")
        self.assertEqual(login.status_code, 200, login.data)
        self.authenticate(login.data["access"])
        response = self.client.patch(self.detail_url(report.pk), {"shape": "접이식"}, format="json")
        self.assertEqual(response.status_code, 200, response.data)
        logout = self.client.post(reverse("accounts:logout"), {"refresh": login.data["refresh"]}, format="json")
        self.assertEqual(logout.status_code, 204, logout.data)
        self.assert_error(self.client.patch(self.detail_url(report.pk), {"shape": "변경"}, format="json"),
                          401, "INVALID_TOKEN")

    def test_lrt05_resolves_owned_report_and_preserves_report_and_photo(self):
        report, _ = self.create_with_photo()
        report.description = "기존 분실 신고"
        report.lost_location = "학생회관"
        report.save(update_fields=["description", "lost_location", "updated_at"])
        original_updated_at = timezone.now() - timedelta(days=1)
        LostReport.objects.filter(pk=report.pk).update(updated_at=original_updated_at)
        old_image_name = report.image.name
        old_created_at = report.created_at

        response = self.client.post(self.resolve_url(report.pk))
        self.assertEqual(response.status_code, 200, response.data)
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.RESOLVED)
        self.assertEqual(response.data["status"], LostReportStatus.RESOLVED)
        self.assertEqual(report.user_id, self.user.pk)
        self.assertEqual(report.description, "기존 분실 신고")
        self.assertEqual(report.lost_location, "학생회관")
        self.assertEqual(report.image.name, old_image_name)
        self.assertEqual(report.created_at, old_created_at)
        self.assertGreater(report.updated_at, original_updated_at)
        self.assertEqual(response.data, self.client.get(self.detail_url(report.pk)).data)

        listed = self.client.get(self.url, {"status": LostReportStatus.RESOLVED})
        self.assertEqual(self.result_ids(listed), [report.pk])
        photo = self.client.get(self.image_url(report.pk))
        self.assertEqual(photo.status_code, 200)
        self.assertEqual(b"".join(photo.streaming_content), image_bytes())

    def test_lrt05_repeated_request_preserves_updated_at_and_response(self):
        report = self.create_report()
        url = self.resolve_url(report.pk)
        first = self.client.post(url)
        self.assertEqual(first.status_code, 200, first.data)
        report.refresh_from_db()
        resolved_at = report.updated_at

        second = self.client.post(url)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data, first.data)
        report.refresh_from_db()
        self.assertEqual(report.updated_at, resolved_at)
        self.assertEqual(report.status, LostReportStatus.RESOLVED)
        self.assertEqual(LostReport.objects.count(), 1)

    def test_lrt05_rejects_canceled_report_without_modification(self):
        report = self.create_report(status=LostReportStatus.CANCELED)
        previous_updated_at = report.updated_at
        response = self.client.post(self.resolve_url(report.pk))
        self.assert_error(response, 409, "INVALID_STATUS_TRANSITION")
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.CANCELED)
        self.assertEqual(report.updated_at, previous_updated_at)

    def test_lrt05_rejects_active_claim_and_preserves_report(self):
        report = self.create_report()
        previous_updated_at = report.updated_at
        with patch.object(LostReport, "claims", create=True) as claims:
            claims.filter.return_value.exists.return_value = True
            response = self.client.post(self.resolve_url(report.pk))
            self.assert_error(response, 409, "ACTIVE_CLAIM_EXISTS")
            claims.filter.assert_called_once_with(status__in=["PENDING", "APPROVED"])
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.OPEN)
        self.assertEqual(report.updated_at, previous_updated_at)

    def test_lrt05_requires_owner_and_valid_authentication(self):
        report = self.create_report()
        url = self.resolve_url(report.pk)
        self.authenticate()
        self.assert_error(self.client.post(url), 401, "AUTHENTICATION_REQUIRED")
        for user in (self.operator, self.admin, self.other_user):
            with self.subTest(user=user.username):
                _, access, _ = self.issue_tokens(user)
                self.authenticate(access)
                code = 404 if user == self.other_user else 403
                error = "RESOURCE_NOT_FOUND" if code == 404 else "PERMISSION_DENIED"
                self.assert_error(self.client.post(url), code, error)
        self.authenticate(self.access)
        self.assert_error(self.client.post(self.resolve_url(report.pk + 999)), 404, "RESOURCE_NOT_FOUND")
        self.session.revoked_at = timezone.now()
        self.session.save(update_fields=["revoked_at"])
        self.assert_error(self.client.post(url), 401, "INVALID_TOKEN")
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.OPEN)

    def test_lrt05_supports_only_post_action(self):
        report = self.create_report()
        url = self.resolve_url(report.pk)
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                self.assert_error(getattr(self.client, method)(url), 405, "METHOD_NOT_ALLOWED")
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.OPEN)

    def test_resolve_report_service_allows_claim_completion_without_direct_action_validation(self):
        report = self.create_report()
        # Claim 완료 서비스는 이미 승인된 신청을 자체 검증한 뒤 종료 서비스를 호출한다.
        with transaction.atomic(), patch.object(LostReport, "claims", create=True) as claims:
            claims.filter.return_value.exists.return_value = True
            locked_report = LostReport.objects.select_for_update().get(pk=report.pk)
            result = resolve_report(locked_report)
            self.assertEqual(result.status, LostReportStatus.RESOLVED)
            claims.filter.assert_not_called()
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.RESOLVED)

    def test_resolve_report_service_rejects_invalid_status_transitions(self):
        for closed_status in (LostReportStatus.CANCELED, LostReportStatus.RESOLVED):
            with self.subTest(status=closed_status):
                report = self.create_report(status=closed_status)
                original_updated_at = report.updated_at
                with transaction.atomic():
                    locked_report = LostReport.objects.select_for_update().get(pk=report.pk)
                    with self.assertRaises(InvalidReportStatusTransition):
                        resolve_report(locked_report)
                report.refresh_from_db()
                self.assertEqual(report.status, closed_status)
                self.assertEqual(report.updated_at, original_updated_at)

    def test_lrt06_cancels_owned_report_and_preserves_report_and_photo(self):
        report, _ = self.create_with_photo()
        report.description = "기존 분실 신고"
        report.lost_location = "도서관"
        report.save(update_fields=["description", "lost_location", "updated_at"])
        original_updated_at = timezone.now() - timedelta(days=1)
        LostReport.objects.filter(pk=report.pk).update(updated_at=original_updated_at)
        old_image_name = report.image.name
        old_created_at = report.created_at

        response = self.client.post(self.cancel_url(report.pk))
        self.assertEqual(response.status_code, 200, response.data)
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.CANCELED)
        self.assertEqual(response.data["status"], LostReportStatus.CANCELED)
        self.assertEqual(report.user_id, self.user.pk)
        self.assertEqual(report.description, "기존 분실 신고")
        self.assertEqual(report.lost_location, "도서관")
        self.assertEqual(report.image.name, old_image_name)
        self.assertEqual(report.created_at, old_created_at)
        self.assertGreater(report.updated_at, original_updated_at)
        self.assertEqual(response.data, self.client.get(self.detail_url(report.pk)).data)

        listed = self.client.get(self.url, {"status": LostReportStatus.CANCELED})
        self.assertEqual(self.result_ids(listed), [report.pk])
        photo = self.client.get(self.image_url(report.pk))
        self.assertEqual(photo.status_code, 200)
        self.assertEqual(b"".join(photo.streaming_content), image_bytes())

    def test_lrt06_repeated_request_preserves_updated_at_and_response(self):
        report = self.create_report()
        url = self.cancel_url(report.pk)
        first = self.client.post(url)
        self.assertEqual(first.status_code, 200, first.data)
        report.refresh_from_db()
        canceled_at = report.updated_at

        second = self.client.post(url)
        self.assertEqual(second.status_code, 200, second.data)
        self.assertEqual(second.data, first.data)
        report.refresh_from_db()
        self.assertEqual(report.updated_at, canceled_at)
        self.assertEqual(report.status, LostReportStatus.CANCELED)
        self.assertEqual(LostReport.objects.count(), 1)

    def test_lrt06_rejects_resolved_report_without_modification(self):
        report = self.create_report(status=LostReportStatus.RESOLVED)
        previous_updated_at = report.updated_at
        response = self.client.post(self.cancel_url(report.pk))
        self.assert_error(response, 409, "INVALID_STATUS_TRANSITION")
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.RESOLVED)
        self.assertEqual(report.updated_at, previous_updated_at)

    def test_lrt06_rejects_active_claim_and_preserves_report(self):
        report = self.create_report()
        previous_updated_at = report.updated_at
        with patch.object(LostReport, "claims", create=True) as claims:
            claims.filter.return_value.exists.return_value = True
            response = self.client.post(self.cancel_url(report.pk))
            self.assert_error(response, 409, "ACTIVE_CLAIM_EXISTS")
            claims.filter.assert_called_once_with(status__in=["PENDING", "APPROVED"])
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.OPEN)
        self.assertEqual(report.updated_at, previous_updated_at)

    def test_lrt06_requires_owner_and_valid_authentication(self):
        report = self.create_report()
        url = self.cancel_url(report.pk)
        self.authenticate()
        self.assert_error(self.client.post(url), 401, "AUTHENTICATION_REQUIRED")
        for user in (self.operator, self.admin, self.other_user):
            with self.subTest(user=user.username):
                _, access, _ = self.issue_tokens(user)
                self.authenticate(access)
                code = 404 if user == self.other_user else 403
                error = "RESOURCE_NOT_FOUND" if code == 404 else "PERMISSION_DENIED"
                self.assert_error(self.client.post(url), code, error)
        self.authenticate(self.access)
        self.assert_error(self.client.post(self.cancel_url(report.pk + 999)), 404, "RESOURCE_NOT_FOUND")
        self.session.revoked_at = timezone.now()
        self.session.save(update_fields=["revoked_at"])
        self.assert_error(self.client.post(url), 401, "INVALID_TOKEN")
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.OPEN)

    def test_lrt06_supports_only_post_action(self):
        report = self.create_report()
        url = self.cancel_url(report.pk)
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                self.assert_error(getattr(self.client, method)(url), 405, "METHOD_NOT_ALLOWED")
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.OPEN)

    def test_cancel_report_service_rejects_invalid_status_transitions(self):
        for closed_status in (LostReportStatus.RESOLVED, LostReportStatus.CANCELED):
            with self.subTest(status=closed_status):
                report = self.create_report(status=closed_status)
                original_updated_at = report.updated_at
                with transaction.atomic():
                    locked_report = LostReport.objects.select_for_update().get(pk=report.pk)
                    with self.assertRaises(InvalidReportStatusTransition):
                        cancel_report(locked_report)
                report.refresh_from_db()
                self.assertEqual(report.status, closed_status)
                self.assertEqual(report.updated_at, original_updated_at)

    def test_report_and_image_allow_only_supported_methods(self):
        report, _ = self.create_with_photo()
        detail_url = self.detail_url(report.pk)
        image_url = self.image_url(report.pk)
        for method, url in (
            ("put", self.url), ("patch", self.url), ("delete", self.url),
            ("post", detail_url), ("put", detail_url), ("delete", detail_url),
            ("post", image_url), ("patch", image_url),
        ):
            with self.subTest(method=method, url=url):
                self.assert_error(getattr(self.client, method)(url), 405, "METHOD_NOT_ALLOWED")
        for url in (self.url, detail_url):
            self.assertEqual(self.client.head(url).status_code, 200)
        response = self.client.head(image_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertEqual(b"".join(response.streaming_content), b"")

    def test_mch01_includes_stored_same_category_inactive_custody_and_zero_scores(self):
        report, _ = self.create_with_photo()
        inactive_site = CustodySite.objects.create(name="비활성 보관처", address="도서관", is_active=False)
        inactive_operator = User.objects.create_user(
            username="inactive_site_operator", role=UserRole.OPERATOR, custody_site=inactive_site,
        )
        active = self.create_found_item()
        inactive = self.create_found_item(custody_site=inactive_site, registered_by=inactive_operator)
        self.create_found_item(category=ItemCategory.TUMBLER)
        self.create_found_item(status=FoundItemStatus.WAITING_PICKUP)
        self.create_found_item(status=FoundItemStatus.RETURNED)

        response = self.client.get(self.matches_url(report.pk))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(set(response.data), {"count", "next", "previous", "results"})
        self.assertEqual(response.data["count"], 2)
        self.assertIsNone(response.data["next"])
        self.assertIsNone(response.data["previous"])
        rows = {row["found_item_id"]: row for row in response.data["results"]}
        self.assertEqual(set(rows), {active.pk, inactive.pk})
        self.assertTrue(rows[active.pk]["custody_site"]["is_active"])
        self.assertFalse(rows[inactive.pk]["custody_site"]["is_active"])
        for row in rows.values():
            self.assertEqual(row["lost_report_id"], report.pk)
            self.assertEqual(row["status"], FoundItemStatus.STORED)
            self.assertEqual(row["match_score"], 0)
            self.assertEqual(row["match_reasons"], [])

    def test_mch01_sorts_by_score_time_id_and_paginates_three_items(self):
        lost_at = timezone.now() - timedelta(days=15)
        report = self.create_report(
            color=ItemColor.BLACK, shape="abc", description="abc",
            lost_location="abc", lost_at=lost_at,
        )
        full = self.create_found_item(
            color=ItemColor.BLACK, shape="ABC", public_features="ABC", found_location="ABC",
            found_at=lost_at + timedelta(hours=1),
        )
        older = self.create_found_item(color=ItemColor.BLACK, found_location="ZZZ", found_at=lost_at + timedelta(days=8))
        tied_older_id = self.create_found_item(color=ItemColor.BLACK, found_location="ZZZ", found_at=lost_at + timedelta(days=9))
        tied_newer_id = self.create_found_item(color=ItemColor.BLACK, found_location="ZZZ", found_at=lost_at + timedelta(days=9))
        zero_older = self.create_found_item(found_location="ZZZ", found_at=lost_at + timedelta(days=10))
        zero_newer = self.create_found_item(found_location="ZZZ", found_at=lost_at + timedelta(days=11))
        zero_latest = self.create_found_item(found_location="ZZZ", found_at=lost_at + timedelta(days=12))
        expected = [full.pk, tied_newer_id.pk, tied_older_id.pk, older.pk, zero_latest.pk, zero_newer.pk, zero_older.pk]

        url = self.matches_url(report.pk)
        pages = [self.client.get(url, {"page": page}) for page in (1, 2, 3)]
        rows = []
        for index, response in enumerate(pages):
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["count"], 7)
            self.assertEqual([row["found_item_id"] for row in response.data["results"]],
                             expected[index * 3:(index + 1) * 3])
            self.assertEqual(response.data["next"] is None, index == 2)
            self.assertEqual(response.data["previous"] is None, index == 0)
            rows.extend(response.data["results"])
        self.assertEqual([row["match_score"] for row in rows], [100, 30, 30, 30, 0, 0, 0])
        self.assertEqual(rows[0]["match_reasons"], [
            "색상 일치", "형태 일치", "특징 일치", "습득 장소 일치", "분실 후 24시간 이내 습득",
        ])
        self.assert_error(self.client.get(url, {"page": 4}), 400, "VALIDATION_ERROR")

    def test_mch01_empty_candidates_and_invalid_page_parameters(self):
        report = self.create_report()
        self.create_found_item(category=ItemCategory.POUCH)
        url = self.matches_url(report.pk)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data, {"count": 0, "next": None, "previous": None, "results": []})

        for page in (0, -1, "invalid", 2):
            with self.subTest(page=page):
                response = self.client.get(url, {"page": page})
                self.assert_error(response, 400, "VALIDATION_ERROR")
                self.assertIsInstance(response.data["errors"]["page"], list)

    def test_mch01_returns_only_public_item_fields_and_does_not_persist_recommendations(self):
        report = self.create_report(description="소유자 확인용 비공개 번호")
        item = self.create_found_item(
            image=self.photo(), private_features=report.description,
            public_features="ZZZ", found_location="다른 장소",
        )
        item_updated_at = item.updated_at
        report_updated_at = report.updated_at
        response = self.client.get(self.matches_url(report.pk))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 1)
        row = response.data["results"][0]
        self.assertEqual(set(row), {
            "category", "image", "color", "custom_color", "shape", "public_features",
            "found_location", "found_at", "status", "custody_site", "found_item_id",
            "lost_report_id", "match_score", "match_reasons",
        })
        self.assertEqual(row["found_item_id"], item.pk)
        self.assertEqual(row["lost_report_id"], report.pk)
        self.assertEqual(set(row["custody_site"]), {"id", "name", "is_active"})
        self.assertEqual(urlsplit(row["image"]).path, item.image.url)
        self.assertTrue(row["found_at"].endswith("Z"))
        self.assertEqual(row["match_score"], 0)
        self.assertEqual(row["match_reasons"], [])
        self.assertNotIn(report.description, str(row))

        item.refresh_from_db()
        report.refresh_from_db()
        self.assertEqual(item.updated_at, item_updated_at)
        self.assertEqual(report.updated_at, report_updated_at)
        self.assertEqual(item.status, FoundItemStatus.STORED)
        self.assertEqual(report.status, LostReportStatus.OPEN)

    def test_mch01_ranking_fetches_only_public_fields_and_custody_site_in_one_query(self):
        report = self.create_report()
        for _ in range(4):
            self.create_found_item()
        self.create_found_item(category=ItemCategory.TUMBLER)
        with self.assertNumQueries(1):
            candidates = rank_matches(report)
            self.assertEqual(len(candidates), 4)
            for item in candidates:
                self.assertIn("private_features", item.get_deferred_fields())
                self.assertIn("storage_location", item.get_deferred_fields())
                self.assertEqual(item.custody_site.name, self.site.name)
                self.assertTrue(item.custody_site.is_active)

    def test_mch01_requires_report_owner_and_authentication(self):
        report = self.create_report()
        url = self.matches_url(report.pk)
        self.authenticate()
        self.assert_error(self.client.get(url), 401, "AUTHENTICATION_REQUIRED")
        for user in (self.operator, self.admin, self.other_user):
            with self.subTest(user=user.username):
                _, access, _ = self.issue_tokens(user)
                self.authenticate(access)
                code = 404 if user == self.other_user else 403
                error = "RESOURCE_NOT_FOUND" if code == 404 else "PERMISSION_DENIED"
                self.assert_error(self.client.get(url), code, error)
        self.authenticate(self.access)
        self.assert_error(self.client.get(self.matches_url(report.pk + 999)), 404, "RESOURCE_NOT_FOUND")
        self.session.revoked_at = timezone.now()
        self.session.save(update_fields=["revoked_at"])
        self.assert_error(self.client.get(url), 401, "INVALID_TOKEN")

    def test_mch01_rejects_closed_reports_but_allows_open_report_with_active_claim(self):
        self.create_found_item()
        for closed_status in (LostReportStatus.RESOLVED, LostReportStatus.CANCELED):
            with self.subTest(status=closed_status):
                report = self.create_report(status=closed_status)
                response = self.client.get(self.matches_url(report.pk))
                self.assert_error(response, 409, "INVALID_STATUS_TRANSITION")
        open_report = self.create_report()
        # 진행 중 Claim이 있어도 OPEN 신고의 추천 조회는 허용된다.
        with patch.object(LostReport, "claims", create=True) as claims:
            claims.filter.return_value.exists.return_value = True
            response = self.client.get(self.matches_url(open_report.pk))
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.data["count"], 1)
            claims.filter.assert_not_called()

    def test_mch01_supports_read_methods_only(self):
        report = self.create_report()
        url = self.matches_url(report.pk)
        self.assertEqual(self.client.head(url).status_code, 200)
        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                self.assert_error(getattr(self.client, method)(url), 405, "METHOD_NOT_ALLOWED")

    def test_mch01_html_renders_same_ranked_page_as_json_once(self):
        report = self.create_report(color=ItemColor.BLACK)
        self.create_found_item(color=ItemColor.BLACK)
        for _ in range(3):
            self.create_found_item(color=ItemColor.BLUE)
        url = self.matches_url(report.pk)

        for page in (1, 2):
            with self.subTest(page=page):
                json_response = self.client.get(url, {"page": page}, HTTP_ACCEPT="application/json")
                with patch("lost_reports.views.rank_matches", wraps=rank_matches) as rank:
                    html_response = self.client.get(url, {"page": page}, HTTP_ACCEPT="text/html")
                    rank.assert_called_once()
                self.assertEqual(html_response.status_code, 200)
                self.assertTrue(html_response["Content-Type"].startswith("text/html"))
                self.assertContains(html_response, "match_score")
                self.assertEqual(html_response.data, json_response.data)

    def test_mch01_html_handles_empty_candidates_and_protected_reports(self):
        report = self.create_report()
        url = self.matches_url(report.pk)
        response = self.client.get(url, HTTP_ACCEPT="text/html")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data, {"count": 0, "next": None, "previous": None, "results": []})
        self.assertTrue(response["Content-Type"].startswith("text/html"))

        closed_report = self.create_report(status=LostReportStatus.RESOLVED)
        with patch("lost_reports.views.rank_matches", wraps=rank_matches) as rank:
            response = self.client.get(self.matches_url(closed_report.pk), HTTP_ACCEPT="text/html")
            self.assert_error(response, 409, "INVALID_STATUS_TRANSITION")
            _, access, _ = self.issue_tokens(self.other_user)
            self.authenticate(access)
            self.assert_error(self.client.get(url, HTTP_ACCEPT="text/html"), 404, "RESOURCE_NOT_FOUND")
            self.authenticate()
            self.assert_error(self.client.get(url, HTTP_ACCEPT="text/html"), 401, "AUTHENTICATION_REQUIRED")
            rank.assert_not_called()

    def test_lrt02_database_failure_removes_uploaded_photo(self):
        serializer = LostReportWriteSerializer(data={**self.payload, "image": self.photo()})
        self.assertTrue(serializer.is_valid(), serializer.errors)
        with patch.object(LostReport, "save", side_effect=IntegrityError("test failure")):
            with self.assertRaises(IntegrityError):
                serializer.save(user=self.user, status=LostReportStatus.OPEN)
        self.assertFalse(LostReport.objects.exists())
        self.assertFalse(any(path.is_file() for path in self.private_root.rglob("*")))

    def test_model_protects_report_author(self):
        LostReport.objects.create(user=self.other_user, **self.payload)
        with self.assertRaises(ProtectedError):
            self.other_user.delete()


class LostReportConcurrencyTest(APITransactionTestCase):
    @skipUnlessDBFeature("has_select_for_update")
    def test_lrt04_rechecks_status_after_concurrent_report_closure(self):
        user = User.objects.create_user(username="concurrent_reporter")
        report = LostReport.objects.create(user=user, category=ItemCategory.UMBRELLA, description="기존 설명")
        lock_query_started = Event()
        finished = Event()
        results = Queue()

        def observe_lock(execute, sql, params, many, context):
            if "FOR UPDATE" in str(sql).upper():
                lock_query_started.set()
            return execute(sql, params, many, context)

        def send_request():
            try:
                client = APIClient()
                client.force_authenticate(user)
                with connection.execute_wrapper(observe_lock):
                    response = client.patch(reverse("lost_reports:report-detail", args=[report.pk]),
                                            {"description": "수정 시도"}, format="json")
                results.put(response)
            except Exception as exc:
                results.put(exc)
            finally:
                connections.close_all()
                finished.set()

        worker = Thread(target=send_request, daemon=True)
        with transaction.atomic():
            locked_report = LostReport.objects.select_for_update().get(pk=report.pk)
            locked_report.status = LostReportStatus.RESOLVED
            locked_report.save(update_fields=["status"])
            worker.start()
            query_observed = lock_query_started.wait(timeout=10)
            finished_before_commit = finished.wait(timeout=0.2) if query_observed else finished.is_set()

        worker.join(timeout=10)
        self.assertFalse(worker.is_alive())
        self.assertTrue(query_observed)
        self.assertFalse(finished_before_commit)
        response = results.get_nowait()
        if isinstance(response, Exception):
            raise response
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response.data["code"], "INVALID_STATUS_TRANSITION")
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.RESOLVED)
        self.assertEqual(report.description, "기존 설명")

    @skipUnlessDBFeature("has_select_for_update")
    def test_lrt05_rechecks_status_after_concurrent_resolution_and_is_idempotent(self):
        user = User.objects.create_user(username="concurrent_resolver")
        report = LostReport.objects.create(user=user, category=ItemCategory.UMBRELLA, description="기존 설명")
        lock_query_started = Event()
        finished = Event()
        results = Queue()

        def observe_lock(execute, sql, params, many, context):
            if "FOR UPDATE" in str(sql).upper():
                lock_query_started.set()
            return execute(sql, params, many, context)

        def send_request():
            try:
                client = APIClient()
                client.force_authenticate(user)
                with connection.execute_wrapper(observe_lock):
                    response = client.post(reverse("lost_reports:report-resolve", args=[report.pk]))
                results.put(response)
            except Exception as exc:
                results.put(exc)
            finally:
                connections.close_all()
                finished.set()

        worker = Thread(target=send_request, daemon=True)
        with transaction.atomic():
            locked_report = LostReport.objects.select_for_update().get(pk=report.pk)
            resolve_report(locked_report)
            first_updated_at = locked_report.updated_at
            worker.start()
            query_observed = lock_query_started.wait(timeout=10)
            finished_before_commit = finished.wait(timeout=0.2) if query_observed else finished.is_set()

        worker.join(timeout=10)
        self.assertFalse(worker.is_alive())
        self.assertTrue(query_observed)
        self.assertFalse(finished_before_commit)
        response = results.get_nowait()
        if isinstance(response, Exception):
            raise response
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["status"], LostReportStatus.RESOLVED)
        report.refresh_from_db()
        self.assertEqual(report.status, LostReportStatus.RESOLVED)
        self.assertEqual(report.updated_at, first_updated_at)

    @skipUnlessDBFeature("has_select_for_update")
    def test_lrt06_rechecks_state_when_resolution_and_cancellation_compete(self):
        user = User.objects.create_user(username="concurrent_closer")
        for first_action, first_status, conflicting_url in (
            (resolve_report, LostReportStatus.RESOLVED, "lost_reports:report-cancel"),
            (cancel_report, LostReportStatus.CANCELED, "lost_reports:report-resolve"),
        ):
            with self.subTest(first_status=first_status):
                report = LostReport.objects.create(
                    user=user, category=ItemCategory.UMBRELLA, description="기존 설명",
                )
                lock_query_started = Event()
                finished = Event()
                results = Queue()

                def observe_lock(execute, sql, params, many, context):
                    if "FOR UPDATE" in str(sql).upper():
                        lock_query_started.set()
                    return execute(sql, params, many, context)

                def send_request():
                    try:
                        client = APIClient()
                        client.force_authenticate(user)
                        with connection.execute_wrapper(observe_lock):
                            response = client.post(reverse(conflicting_url, args=[report.pk]))
                        results.put(response)
                    except Exception as exc:
                        results.put(exc)
                    finally:
                        connections.close_all()
                        finished.set()

                worker = Thread(target=send_request, daemon=True)
                with transaction.atomic():
                    locked_report = LostReport.objects.select_for_update().get(pk=report.pk)
                    first_action(locked_report)
                    first_updated_at = locked_report.updated_at
                    worker.start()
                    query_observed = lock_query_started.wait(timeout=10)
                    finished_before_commit = finished.wait(timeout=0.2) if query_observed else finished.is_set()

                worker.join(timeout=10)
                self.assertFalse(worker.is_alive())
                self.assertTrue(query_observed)
                self.assertFalse(finished_before_commit)
                response = results.get_nowait()
                if isinstance(response, Exception):
                    raise response
                self.assertEqual(response.status_code, 409, response.data)
                self.assertEqual(response.data["code"], "INVALID_STATUS_TRANSITION")
                report.refresh_from_db()
                self.assertEqual(report.status, first_status)
                self.assertEqual(report.updated_at, first_updated_at)
