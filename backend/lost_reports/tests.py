from datetime import timedelta
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit
from uuid import uuid4

from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import IntegrityError
from django.db.models.deletion import ProtectedError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from accounts.models import AuthSession, User, UserRole
from common.choices import ItemCategory, ItemColor
from custody.models import CustodySite

from .choices import LostReportStatus
from .models import LostReport
from .serializers import LostReportWriteSerializer


def image_bytes(image_format="PNG"):
    buffer = BytesIO()
    Image.new("RGB", (12, 12), "blue").save(buffer, format=image_format)
    return buffer.getvalue()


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

    def create_report(self, **overrides):
        values = {"user": self.user, **self.payload}
        values.update(overrides)
        return LostReport.objects.create(**values)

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

    def test_report_and_image_allow_only_supported_methods(self):
        report, _ = self.create_with_photo()
        detail_url = self.detail_url(report.pk)
        image_url = self.image_url(report.pk)
        for method, url in (
            ("put", self.url), ("patch", self.url), ("delete", self.url),
            ("post", detail_url), ("put", detail_url), ("patch", detail_url), ("delete", detail_url),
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
