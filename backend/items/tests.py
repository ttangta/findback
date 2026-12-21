import base64
import json
from datetime import timedelta
from io import BytesIO
from pathlib import Path
from queue import Queue
from tempfile import TemporaryDirectory
from threading import Event, Thread
from types import SimpleNamespace
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection, connections, transaction
from django.test import override_settings, skipUnlessDBFeature
from django.urls import reverse
from django.utils import timezone
from openai import APITimeoutError, OpenAIError, RateLimitError
from PIL import Image
from rest_framework import status
from rest_framework.test import APIClient, APITestCase, APITransactionTestCase

from accounts.models import User, UserRole
from common.choices import ItemCategory, ItemColor
from custody.models import CustodySite

from .choices import FoundItemStatus
from .models import FoundItem


def image_bytes(image_format):
    buffer = BytesIO()
    Image.new("RGB", (12, 12), "blue").save(buffer, format=image_format)
    return buffer.getvalue()


class FoundItemAPITest(APITestCase):
    """FIT-01~06의 응답, 권한, 입력값 및 상태 제한을 검증한다."""

    @classmethod
    def setUpTestData(cls):
        # 보관처별 조회 범위와 비활성 상태를 검증할 공통 테스트 데이터다.
        cls.site = CustodySite.objects.create(
            name="중앙 보관처", address="학생회관 1층", phone="051-000-0000",
        )
        cls.other_site = CustodySite.objects.create(name="다른 보관처", address="도서관")
        cls.inactive_site = CustodySite.objects.create(
            name="비활성 보관처", address="공학관", is_active=False,
        )
        cls.operator = User.objects.create_user(
            username="operator", role=UserRole.OPERATOR, custody_site=cls.site,
        )
        cls.other_operator = User.objects.create_user(
            username="other_operator", role=UserRole.OPERATOR, custody_site=cls.other_site,
        )
        cls.inactive_site_operator = User.objects.create_user(
            username="inactive_site_operator", role=UserRole.OPERATOR, custody_site=cls.inactive_site,
        )
        cls.inactive_operator = User.objects.create_user(
            username="inactive_operator", role=UserRole.OPERATOR, custody_site=cls.site, is_active=False,
        )
        cls.user = User.objects.create_user(username="user", role=UserRole.USER)
        cls.admin = User.objects.create_superuser(username="admin", password="test-password")

        cls.stored = cls.create_item()
        cls.waiting = cls.create_item(
            category=ItemCategory.TUMBLER, color=ItemColor.BLUE, status=FoundItemStatus.WAITING_PICKUP,
        )
        cls.returned = cls.create_item(
            category=ItemCategory.POUCH, color=ItemColor.PINK, status=FoundItemStatus.RETURNED,
        )
        cls.foreign = cls.create_item(custody_site=cls.other_site, registered_by=cls.other_operator)
        cls.foreign_returned = cls.create_item(
            custody_site=cls.other_site, registered_by=cls.other_operator, status=FoundItemStatus.RETURNED,
        )
        cls.inactive_item = cls.create_item(
            custody_site=cls.inactive_site, registered_by=cls.inactive_site_operator,
            category=ItemCategory.OTHER, color=ItemColor.GRAY,
        )

    @classmethod
    def create_item(cls, **overrides):
        values = {
            "registered_by": cls.operator,
            "custody_site": cls.site,
            "category": ItemCategory.UMBRELLA,
            "color": ItemColor.BLACK,
            "shape": "접이식",
            "public_features": "검은색 우산",
            "private_features": "손잡이 안쪽 이름",
            "found_location": "학생회관 로비",
            "found_at": timezone.now() - timedelta(hours=1),
            "storage_location": "A-03",
        }
        values.update(overrides)
        return FoundItem.objects.create(**values)

    def setUp(self):
        self.list_url = reverse("items:item-list")
        self.operator_list_url = reverse("items:operator-item-list")
        self.payload = {
            "category": ItemCategory.UMBRELLA,
            "private_features": "손잡이 안쪽 이름",
            "found_location": "학생회관 로비",
            "found_at": (timezone.now() - timedelta(hours=1)).isoformat(),
            "storage_location": "A-03",
        }
        # 업로드 테스트가 개발 환경의 실제 사진 파일에 영향을 주지 않게 한다.
        media_root = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=media_root, MEDIA_URL="/media/"))

    def detail_url(self, item):
        return reverse("items:item-detail", args=[item.pk])

    def operator_detail_url(self, item):
        return reverse("items:operator-item-detail", args=[item.pk])

    def result_ids(self, response):
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        return [row["id"] for row in response.data["results"]]

    def assert_public_fields(self, data):
        for field in ("registered_by", "private_features", "storage_location", "created_at", "updated_at"):
            self.assertNotIn(field, data)

    def assert_operator_fields(self, data, item):
        self.assertEqual(data["registered_by"], item.registered_by_id)
        self.assertEqual(data["private_features"], item.private_features)
        self.assertEqual(data["storage_location"], item.storage_location)
        self.assertIn("created_at", data)
        self.assertIn("updated_at", data)

    # FIT-01 공개 습득물 목록
    def test_fit01_public_list_excludes_returned_and_private_fields(self):
        response = self.client.get(self.list_url)
        self.assertCountEqual(
            self.result_ids(response), [self.stored.pk, self.waiting.pk, self.foreign.pk, self.inactive_item.pk],
        )
        self.assertEqual(response.data["count"], 4)
        for row in response.data["results"]:
            self.assert_public_fields(row)
        inactive_row = next(row for row in response.data["results"] if row["id"] == self.inactive_item.pk)
        self.assertFalse(inactive_row["custody_site"]["is_active"])

    def test_fit01_public_filters(self):
        cases = [
            ({"category": ItemCategory.UMBRELLA}, [self.stored.pk, self.foreign.pk]),
            ({"color": ItemColor.BLACK}, [self.stored.pk, self.foreign.pk]),
            ({"custody_site": self.site.pk}, [self.stored.pk, self.waiting.pk]),
            ({"status": FoundItemStatus.WAITING_PICKUP}, [self.waiting.pk]),
            ({"status": FoundItemStatus.RETURNED}, []),
            ({"category": ItemCategory.UMBRELLA, "color": ItemColor.BLACK,
              "custody_site": self.site.pk, "status": FoundItemStatus.STORED}, [self.stored.pk]),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertCountEqual(self.result_ids(self.client.get(self.list_url, query)), expected)

    def test_fit01_searches_only_public_features_shape_and_found_location(self):
        public = self.create_item(public_features="SearchNeedle-공개")
        shape = self.create_item(shape="SearchNeedle-형태")
        location = self.create_item(found_location="SearchNeedle-습득 장소")
        self.create_item(private_features="SearchNeedle-비공개", storage_location="SearchNeedle-내부 보관 위치")
        self.create_item(public_features="SearchNeedle-반환 완료", status=FoundItemStatus.RETURNED)
        response = self.client.get(self.list_url, {"search": "sEaRcHnEeDlE"})
        self.assertCountEqual(self.result_ids(response), [public.pk, shape.pk, location.pk])

    def test_fit01_and_fit05_order_by_created_at_then_id_and_paginate(self):
        # 등록 시간이 같은 물품은 ID 내림차순으로 정렬되어야 한다.
        extra = [self.create_item() for _ in range(11)]
        tied = [self.stored, self.waiting, self.returned, self.foreign, self.inactive_item, *extra]
        tied_at = timezone.now()
        FoundItem.objects.filter(pk__in=[item.pk for item in tied]).update(created_at=tied_at)
        older = self.create_item()
        newer = self.create_item()
        FoundItem.objects.filter(pk=older.pk).update(created_at=tied_at - timedelta(days=1))
        FoundItem.objects.filter(pk=newer.pk).update(created_at=tied_at + timedelta(days=1))

        public_ties = [self.stored, self.waiting, self.foreign, self.inactive_item, *extra]
        expected_public = [newer.pk, *sorted((item.pk for item in public_ties), reverse=True), older.pk]
        self.assert_pages(self.list_url, expected_public)
        self.client.force_authenticate(self.operator)
        operator_ties = [self.stored, self.waiting, self.returned, *extra]
        expected_operator = [newer.pk, *sorted((item.pk for item in operator_ties), reverse=True), older.pk]
        self.assert_pages(self.operator_list_url, expected_operator)

    def assert_pages(self, url, expected_ids):
        first = self.client.get(url, {"page": 1})
        second = self.client.get(url, {"page": 2})
        self.assertEqual(self.result_ids(first), expected_ids[:10])
        self.assertEqual(self.result_ids(second), expected_ids[10:])
        self.assertEqual(first.data["count"], len(expected_ids))
        self.assertEqual(second.data["count"], len(expected_ids))
        self.assertIsNotNone(first.data["next"])
        self.assertIsNone(first.data["previous"])
        self.assertIsNone(second.data["next"])
        self.assertIsNotNone(second.data["previous"])

    def test_fit01_and_fit05_invalid_query_parameters(self):
        invalid_queries = [
            {"page": 0}, {"page": "invalid"}, {"page": 999},
            {"category": "INVALID"}, {"color": "INVALID"}, {"status": "INVALID"},
        ]
        for query in [*invalid_queries, {"custody_site": 0}, {"custody_site": "invalid"}]:
            with self.subTest(api="FIT-01", query=query):
                self.assertEqual(self.client.get(self.list_url, query).status_code, status.HTTP_400_BAD_REQUEST)
        self.client.force_authenticate(self.operator)
        for query in invalid_queries:
            with self.subTest(api="FIT-05", query=query):
                self.assertEqual(self.client.get(self.operator_list_url, query).status_code, status.HTTP_400_BAD_REQUEST)

    # FIT-02 공개 습득물 상세
    def test_fit02_public_detail_exposes_custody_contact_but_not_private_fields(self):
        for item in (self.stored, self.waiting, self.inactive_item):
            with self.subTest(item=item.pk):
                response = self.client.get(self.detail_url(item))
                self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
                self.assertEqual(response.data["id"], item.pk)
                self.assertEqual(response.data["custody_site"]["address"], item.custody_site.address)
                self.assertEqual(response.data["custody_site"]["phone"], item.custody_site.phone)
                self.assert_public_fields(response.data)

    def test_fit02_returned_or_missing_item_is_not_public(self):
        self.assertEqual(self.client.get(self.detail_url(self.returned)).status_code, status.HTTP_404_NOT_FOUND)
        missing_url = reverse("items:item-detail", args=[999999])
        self.assertEqual(self.client.get(missing_url).status_code, status.HTTP_404_NOT_FOUND)

    # FIT-03, FIT-04, FIT-05, FIT-06의 공통 운영자 권한
    def test_operator_apis_reject_unauthenticated_and_unauthorized_users(self):
        initial_count = FoundItem.objects.count()
        original_storage = self.stored.storage_location
        requests = [
            ("post", self.list_url, self.payload),
            ("patch", self.detail_url(self.stored), {"storage_location": "Z-01"}),
            ("get", self.operator_list_url, {}),
            ("get", self.operator_detail_url(self.stored), {}),
        ]
        for method, url, data in requests:
            with self.subTest(user="anonymous", method=method, url=url):
                response = getattr(self.client, method)(url, data, format="json")
                # 공통 JWT 인증 통합 전에는 DRF 인증 설정에 따라 401 또는 403이 반환된다.
                self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
        unassigned_operator = User(role=UserRole.OPERATOR)
        for user in (self.user, self.inactive_operator, self.admin, unassigned_operator):
            self.client.force_authenticate(user)
            for method, url, data in requests:
                with self.subTest(user=user.username, method=method, url=url):
                    response = getattr(self.client, method)(url, data, format="json")
                    self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN, response.data)
        self.stored.refresh_from_db()
        self.assertEqual(FoundItem.objects.count(), initial_count)
        self.assertEqual(self.stored.storage_location, original_storage)

    # FIT-03 등록
    def test_fit03_register_item_uses_operator_custody_and_server_status(self):
        self.client.force_authenticate(self.operator)
        data = {
            **self.payload,
            "registered_by": self.other_operator.pk,
            "custody_site": self.other_site.pk,
            "status": FoundItemStatus.RETURNED,
        }
        response = self.client.post(self.list_url, data, format="json")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        item = FoundItem.objects.get(pk=response.data["id"])
        self.assertEqual(item.registered_by_id, self.operator.pk)
        self.assertEqual(item.custody_site_id, self.site.pk)
        self.assertEqual(item.status, FoundItemStatus.STORED)
        self.assertEqual(item.color, ItemColor.UNKNOWN)
        self.assertEqual(item.custom_color, "")
        self.assertIsNone(response.data["image"])
        self.assertEqual(response.data["status"], FoundItemStatus.STORED)
        self.assertEqual(response.data["custody_site"]["id"], self.site.pk)
        self.assert_operator_fields(response.data, item)

    def test_fit03_inactive_custody_site_cannot_register(self):
        self.client.force_authenticate(self.inactive_site_operator)
        initial_count = FoundItem.objects.count()
        response = self.client.post(self.list_url, self.payload, format="json")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT, response.data)
        self.assertEqual(response.data["code"], "CUSTODY_SITE_INACTIVE")
        self.assertEqual(FoundItem.objects.count(), initial_count)

    def test_fit03_required_and_invalid_fields(self):
        self.client.force_authenticate(self.operator)
        initial_count = FoundItem.objects.count()
        for field in self.payload:
            with self.subTest(missing=field):
                data = self.payload.copy()
                data.pop(field)
                response = self.client.post(self.list_url, data, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        invalid_cases = (
            {"category": "INVALID"}, {"color": "INVALID"}, {"private_features": " "},
            {"found_location": " "}, {"storage_location": " "}, {"found_at": "invalid"},
            {"color": ItemColor.OTHER, "custom_color": " "},
        )
        for invalid in invalid_cases:
            with self.subTest(invalid=invalid):
                response = self.client.post(self.list_url, {**self.payload, **invalid}, format="json")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
        self.assertEqual(FoundItem.objects.count(), initial_count)

    def test_fit03_color_normalization(self):
        self.client.force_authenticate(self.operator)
        cases = [
            ({"color": "", "custom_color": "ignored"}, ItemColor.UNKNOWN, ""),
            ({"color": ItemColor.BLACK, "custom_color": "ignored"}, ItemColor.BLACK, ""),
            ({"color": ItemColor.OTHER, "custom_color": "  민트색  "}, ItemColor.OTHER, "민트색"),
        ]
        for data, expected_color, expected_custom_color in cases:
            with self.subTest(data=data):
                response = self.client.post(self.list_url, {**self.payload, **data}, format="json")
                self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
                item = FoundItem.objects.get(pk=response.data["id"])
                self.assertEqual(item.color, expected_color)
                self.assertEqual(item.custom_color, expected_custom_color)

    # FIT-04 부분 수정
    def test_fit04_patch_preserves_omitted_and_server_managed_fields(self):
        self.client.force_authenticate(self.operator)
        data = {
            "storage_location": "B-05", "private_features": "수정한 확인 특징",
            "registered_by": self.other_operator.pk, "custody_site": self.other_site.pk,
            "status": FoundItemStatus.RETURNED,
        }
        response = self.client.patch(self.detail_url(self.stored), data, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.stored.refresh_from_db()
        self.assertEqual(self.stored.storage_location, "B-05")
        self.assertEqual(self.stored.private_features, "수정한 확인 특징")
        self.assertEqual(self.stored.category, ItemCategory.UMBRELLA)
        self.assertEqual(self.stored.color, ItemColor.BLACK)
        self.assertEqual(self.stored.registered_by_id, self.operator.pk)
        self.assertEqual(self.stored.custody_site_id, self.site.pk)
        self.assertEqual(self.stored.status, FoundItemStatus.STORED)
        self.assert_operator_fields(response.data, self.stored)

    def test_fit04_other_custody_and_missing_item_are_not_found(self):
        self.client.force_authenticate(self.operator)
        for item in (self.foreign, self.foreign_returned):
            with self.subTest(item=item.pk):
                response = self.client.patch(self.detail_url(item), {"storage_location": "Z-01"}, format="json")
                self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)
        missing_url = reverse("items:item-detail", args=[999999])
        response = self.client.patch(missing_url, {"storage_location": "Z-01"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_fit04_waiting_pickup_allows_only_storage_location(self):
        self.client.force_authenticate(self.operator)
        old_updated_at = self.waiting.updated_at
        response = self.client.patch(
            self.detail_url(self.waiting),
            {"storage_location": "B-05", "public_features": "수정할 특징"}, format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT, response.data)
        self.assertEqual(response.data["code"], "ACTIVE_CLAIM_EXISTS")
        self.waiting.refresh_from_db()
        self.assertEqual(self.waiting.storage_location, "A-03")
        self.assertEqual(self.waiting.public_features, "검은색 우산")
        self.assertEqual(self.waiting.updated_at, old_updated_at)
        response = self.client.patch(self.detail_url(self.waiting), {"storage_location": "B-05"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.waiting.refresh_from_db()
        self.assertEqual(self.waiting.storage_location, "B-05")
        self.assertEqual(self.waiting.status, FoundItemStatus.WAITING_PICKUP)

    def test_fit04_returned_item_cannot_be_modified(self):
        self.client.force_authenticate(self.operator)
        old_updated_at = self.returned.updated_at
        response = self.client.patch(self.detail_url(self.returned), {"storage_location": "B-05"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT, response.data)
        self.assertEqual(response.data["code"], "INVALID_STATUS_TRANSITION")
        self.returned.refresh_from_db()
        self.assertEqual(self.returned.storage_location, "A-03")
        self.assertEqual(self.returned.updated_at, old_updated_at)

    def test_fit04_inactive_custody_site_can_modify_existing_item(self):
        self.client.force_authenticate(self.inactive_site_operator)
        response = self.client.patch(self.detail_url(self.inactive_item), {"shape": "변경된 형태"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(response.data["custody_site"]["is_active"])
        self.inactive_item.refresh_from_db()
        self.assertEqual(self.inactive_item.shape, "변경된 형태")

    def test_fit04_invalid_inputs_and_color_updates(self):
        self.client.force_authenticate(self.operator)
        url = self.detail_url(self.stored)
        invalid_cases = (
            {"category": "INVALID"}, {"private_features": " "}, {"storage_location": " "},
            {"found_at": "invalid"}, {"color": ItemColor.OTHER},
        )
        for invalid in invalid_cases:
            with self.subTest(invalid=invalid):
                self.assertEqual(self.client.patch(url, invalid, format="json").status_code, status.HTTP_400_BAD_REQUEST)
        response = self.client.patch(url, {"color": ItemColor.OTHER, "custom_color": " 민트색 "}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["custom_color"], "민트색")
        response = self.client.patch(url, {"storage_location": "B-05"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["color"], ItemColor.OTHER)
        self.assertEqual(response.data["custom_color"], "민트색")
        response = self.client.patch(url, {"color": ItemColor.BLUE}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["custom_color"], "")

    def test_fit04_unsupported_detail_methods(self):
        self.client.force_authenticate(self.operator)
        for method in ("put", "delete", "post"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(self.detail_url(self.stored), {}, format="json")
                self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    # FIT-03/04 사진 검증
    @override_settings(DEBUG=True)
    def test_fit03_registers_supported_image_formats(self):
        self.client.force_authenticate(self.operator)
        formats = (("JPEG", "jpg", "image/jpeg"), ("PNG", "png", "image/png"), ("WEBP", "webp", "image/webp"))
        for image_format, extension, content_type in formats:
            with self.subTest(image_format=image_format):
                content = image_bytes(image_format)
                upload = SimpleUploadedFile(f"item.{extension}", content, content_type=content_type)
                response = self.client.post(self.list_url, {**self.payload, "image": upload}, format="multipart")
                self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
                item = FoundItem.objects.get(pk=response.data["id"])
                self.assertIsNotNone(response.data["image"])
                with item.image.open("rb") as stored:
                    self.assertEqual(stored.read(), content)

                # API가 반환한 URL은 로그인하지 않은 브라우저에서도 사진을 내려준다.
                photo_url = urlsplit(response.data["image"]).path
                self.assertEqual(photo_url, f"/media/{item.image.name}")
                photo_response = APIClient().get(photo_url)
                self.assertEqual(photo_response.status_code, status.HTTP_200_OK)
                self.assertEqual(photo_response["Content-Type"], content_type)
                self.assertEqual(b"".join(photo_response.streaming_content), content)

    def test_fit03_and_fit04_reject_invalid_photos(self):
        self.client.force_authenticate(self.operator)
        initial_count = FoundItem.objects.count()
        invalid_files = [
            ("large.png", b"x" * (5 * 1024 * 1024 + 1), status.HTTP_413_REQUEST_ENTITY_TOO_LARGE),
            ("unsupported.png", image_bytes("GIF"), status.HTTP_415_UNSUPPORTED_MEDIA_TYPE),
            ("not-image.png", b"not an image", status.HTTP_400_BAD_REQUEST),
            ("damaged.png", image_bytes("PNG")[:-24], status.HTTP_400_BAD_REQUEST),
        ]
        for filename, content, expected_status in invalid_files:
            with self.subTest(filename=filename, api="FIT-03"):
                upload = SimpleUploadedFile(filename, content, content_type="image/png")
                response = self.client.post(self.list_url, {**self.payload, "image": upload}, format="multipart")
                self.assertEqual(response.status_code, expected_status, response.data)
            with self.subTest(filename=filename, api="FIT-04"):
                upload = SimpleUploadedFile(filename, content, content_type="image/png")
                response = self.client.patch(self.detail_url(self.stored), {"image": upload}, format="multipart")
                self.assertEqual(response.status_code, expected_status, response.data)
        self.stored.refresh_from_db()
        self.assertFalse(self.stored.image)
        self.assertEqual(FoundItem.objects.count(), initial_count)

    @override_settings(DEBUG=True)
    def test_fit04_can_replace_photo_and_preserves_it_when_omitted(self):
        self.client.force_authenticate(self.operator)
        url = self.detail_url(self.stored)
        first_photo = SimpleUploadedFile("old.jpg", image_bytes("JPEG"), content_type="image/jpeg")
        response = self.client.patch(url, {"image": first_photo}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        old_url = response.data["image"]

        new_content = image_bytes("PNG")
        new_photo = SimpleUploadedFile("new.png", new_content, content_type="image/png")
        response = self.client.patch(url, {"image": new_photo}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        new_url = response.data["image"]
        self.assertNotEqual(new_url, old_url)
        response = self.client.patch(url, {"storage_location": "B-05"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["image"], new_url)
        self.stored.refresh_from_db()
        with self.stored.image.open("rb") as stored:
            self.assertEqual(stored.read(), new_content)
        photo_response = APIClient().get(urlsplit(new_url).path)
        self.assertEqual(photo_response.status_code, status.HTTP_200_OK)
        self.assertEqual(photo_response["Content-Type"], "image/png")
        self.assertEqual(b"".join(photo_response.streaming_content), new_content)

    # 개발 환경의 공개 습득물 사진 조회
    @override_settings(DEBUG=True)
    def test_media_missing_photo_returns_404(self):
        url = reverse("found-item-photo", kwargs={"photo_path": "2026/12/missing.png"})
        self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(DEBUG=False)
    def test_media_is_not_served_when_debug_is_disabled(self):
        self.client.force_authenticate(self.operator)
        upload = SimpleUploadedFile("item.png", image_bytes("PNG"), content_type="image/png")
        response = self.client.post(self.list_url, {**self.payload, "image": upload}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        item = FoundItem.objects.get(pk=response.data["id"])
        self.assertTrue(item.image.storage.exists(item.image.name))
        self.assertEqual(APIClient().get(urlsplit(response.data["image"]).path).status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(DEBUG=True)
    def test_media_does_not_expose_other_folders_or_non_image_files(self):
        default_storage.save("lost_reports/private.png", ContentFile(image_bytes("PNG")))
        default_storage.save("found_items/not-photo.txt", ContentFile(b"not an image"))
        blocked_urls = (
            "/media/lost_reports/private.png",
            "/media/found_items/../lost_reports/private.png",
            "/media/found_items/%2e%2e/lost_reports/private.png",
            "/media/found_items/not-photo.txt",
        )
        for url in blocked_urls:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, status.HTTP_404_NOT_FOUND)

    @override_settings(DEBUG=True)
    def test_media_content_type_uses_actual_image_format(self):
        self.client.force_authenticate(self.operator)
        content = image_bytes("JPEG")
        upload = SimpleUploadedFile("item.html", content, content_type="text/html")
        response = self.client.post(self.list_url, {**self.payload, "image": upload}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_201_CREATED, response.data)
        photo_url = urlsplit(response.data["image"]).path
        self.assertTrue(photo_url.endswith(".html"))
        photo_response = APIClient().get(photo_url)
        self.assertEqual(photo_response.status_code, status.HTTP_200_OK)
        self.assertEqual(photo_response["Content-Type"], "image/jpeg")
        self.assertEqual(b"".join(photo_response.streaming_content), content)

    @override_settings(DEBUG=True)
    def test_media_allows_head_but_not_unsafe_methods(self):
        default_storage.save("found_items/photo.png", ContentFile(image_bytes("PNG")))
        url = reverse("found-item-photo", kwargs={"photo_path": "photo.png"})
        response = self.client.head(url)
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "image/png")
        # 테스트 클라이언트의 스트리밍 응답을 끝까지 읽어 파일 핸들을 정리한다.
        self.assertEqual(b"".join(response.streaming_content), b"")
        for method in ("post", "put", "patch", "delete"):
            with self.subTest(method=method):
                self.assertEqual(getattr(self.client, method)(url).status_code, status.HTTP_405_METHOD_NOT_ALLOWED)

    # FIT-05 운영자 습득물 목록
    def test_fit05_lists_only_assigned_custody_with_returned_items(self):
        self.client.force_authenticate(self.operator)
        response = self.client.get(
            self.operator_list_url, {"custody_site": self.other_site.pk, "custody_site_id": self.other_site.pk},
        )
        self.assertCountEqual(self.result_ids(response), [self.stored.pk, self.waiting.pk, self.returned.pk])
        items = {item.pk: item for item in (self.stored, self.waiting, self.returned)}
        for row in response.data["results"]:
            self.assert_operator_fields(row, items[row["id"]])
        self.client.force_authenticate(self.inactive_site_operator)
        response = self.client.get(self.operator_list_url)
        self.assertEqual(self.result_ids(response), [self.inactive_item.pk])

    def test_fit05_filters_by_category_color_and_status(self):
        self.client.force_authenticate(self.operator)
        cases = [
            ({"category": ItemCategory.UMBRELLA}, [self.stored.pk]),
            ({"color": ItemColor.BLUE}, [self.waiting.pk]),
            ({"status": FoundItemStatus.RETURNED}, [self.returned.pk]),
            ({"category": ItemCategory.POUCH, "color": ItemColor.PINK,
              "status": FoundItemStatus.RETURNED}, [self.returned.pk]),
        ]
        for query, expected in cases:
            with self.subTest(query=query):
                self.assertCountEqual(self.result_ids(self.client.get(self.operator_list_url, query)), expected)

    def test_fit05_searches_public_features_found_location_and_storage_location(self):
        public = self.create_item(public_features="SearchNeedle-특징")
        location = self.create_item(found_location="SearchNeedle-습득 장소")
        storage = self.create_item(storage_location="SearchNeedle-보관 위치", status=FoundItemStatus.RETURNED)
        self.create_item(shape="SearchNeedle-형태", private_features="SearchNeedle-비공개")
        self.create_item(
            custody_site=self.other_site, registered_by=self.other_operator, public_features="SearchNeedle-다른 보관처",
        )
        self.client.force_authenticate(self.operator)
        response = self.client.get(self.operator_list_url, {"search": "sEaRcHnEeDlE"})
        self.assertCountEqual(self.result_ids(response), [public.pk, location.pk, storage.pk])

    # FIT-06 운영자 습득물 상세
    def test_fit06_operator_detail_includes_private_fields_and_all_statuses(self):
        self.client.force_authenticate(self.operator)
        for item in (self.stored, self.waiting, self.returned):
            with self.subTest(item=item.pk):
                response = self.client.get(self.operator_detail_url(item))
                self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
                self.assertEqual(response.data["status"], item.status)
                self.assert_operator_fields(response.data, item)
        self.client.force_authenticate(self.inactive_site_operator)
        response = self.client.get(self.operator_detail_url(self.inactive_item))
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertFalse(response.data["custody_site"]["is_active"])

    def test_fit06_other_custody_item_is_not_found(self):
        self.client.force_authenticate(self.operator)
        for item in (self.foreign, self.foreign_returned):
            with self.subTest(item=item.pk):
                self.assertEqual(self.client.get(self.operator_detail_url(item)).status_code, status.HTTP_404_NOT_FOUND)
        missing_url = reverse("items:operator-item-detail", args=[999999])
        self.assertEqual(self.client.get(missing_url).status_code, status.HTTP_404_NOT_FOUND)


class FoundItemConcurrencyTest(APITransactionTestCase):
    """실제 트랜잭션을 사용하여 상태 변경과 API 요청 사이의 행 잠금을 검증한다."""

    def setUp(self):
        self.site = CustodySite.objects.create(name="테스트 보관처", address="학생회관")
        self.operator = User.objects.create_user(
            username="concurrent_operator", role=UserRole.OPERATOR, custody_site=self.site,
        )
        self.payload = {
            "category": ItemCategory.UMBRELLA,
            "private_features": "테스트 특징",
            "found_location": "학생회관 로비",
            "found_at": timezone.now().isoformat(),
            "storage_location": "A-03",
        }

    def request_during_state_change(self, change_state, method, url, data):
        lock_query_started = Event()
        finished = Event()
        results = Queue()

        def observe_lock_query(execute, sql, params, many, context):
            if "FOR UPDATE" in str(sql).upper():
                lock_query_started.set()
            return execute(sql, params, many, context)

        def send_request():
            # 각 스레드는 Django의 별도 DB 연결을 사용한다.
            try:
                client = APIClient()
                client.force_authenticate(self.operator)
                with connection.execute_wrapper(observe_lock_query):
                    response = getattr(client, method)(url, data, format="json")
                results.put(response)
            except Exception as exc:
                results.put(exc)
            finally:
                connections.close_all()
                finished.set()

        worker = Thread(target=send_request, daemon=True)
        # 상태 변경을 커밋하기 전에 다른 요청이 잠금 SQL에 도달하는지 확인한다.
        with transaction.atomic():
            change_state()
            worker.start()
            query_observed = lock_query_started.wait(timeout=10)
            finished_before_commit = finished.wait(timeout=0.2) if query_observed else finished.is_set()
        # 상태 변경의 행 잠금이 해제된 뒤 요청이 최신 상태를 확인한다.
        worker.join(timeout=10)
        self.assertFalse(worker.is_alive(), "동시 API 요청이 종료되지 않았습니다.")
        self.assertTrue(query_observed, "API 요청이 행 잠금 SQL을 실행하지 않았습니다.")
        self.assertFalse(finished_before_commit, "상태 변경이 커밋되기 전에 API 요청이 완료되었습니다.")
        result = results.get_nowait()
        if isinstance(result, Exception):
            raise result
        return result

    @skipUnlessDBFeature("has_select_for_update")
    def test_fit03_rechecks_site_after_concurrent_deactivation(self):
        def deactivate_site():
            site = CustodySite.objects.select_for_update().get(pk=self.site.pk)
            site.is_active = False
            site.save(update_fields=["is_active"])

        response = self.request_during_state_change(deactivate_site, "post", reverse("items:item-list"), self.payload)
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT, response.data)
        self.assertEqual(response.data["code"], "CUSTODY_SITE_INACTIVE")
        self.assertFalse(FoundItem.objects.exists())

    @skipUnlessDBFeature("has_select_for_update", "has_select_for_update_of")
    def test_fit04_rechecks_item_after_concurrent_return(self):
        item = FoundItem.objects.create(
            registered_by=self.operator, custody_site=self.site, category=ItemCategory.UMBRELLA,
            private_features="확인 특징", found_location="학생회관", found_at=timezone.now(), storage_location="A-03",
        )

        def mark_returned():
            locked_item = FoundItem.objects.select_for_update().get(pk=item.pk)
            locked_item.status = FoundItemStatus.RETURNED
            locked_item.save(update_fields=["status"])

        response = self.request_during_state_change(
            mark_returned, "patch", reverse("items:item-detail", args=[item.pk]), {"storage_location": "Z-01"},
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT, response.data)
        self.assertEqual(response.data["code"], "INVALID_STATUS_TRANSITION")
        item.refresh_from_db()
        self.assertEqual(item.status, FoundItemStatus.RETURNED)
        self.assertEqual(item.storage_location, "A-03")


@override_settings(
    GMS_API_KEY="test-only-key",
    GMS_BASE_URL="https://gms.ssafy.io/gmsapi/api.openai.com/v1",
    GMS_IMAGE_MODEL="gpt-5.4-mini",
    GMS_IMAGE_TIMEOUT_SECONDS=30,
    GMS_IMAGE_RATE="5/min",
    CACHES={"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "mch02-tests"}},
)
class FoundItemImageAnalysisTest(APITestCase):
    """외부 GMS 호출은 대체 응답으로 검증하고 실제 API 비용과 데이터를 보호한다."""

    @classmethod
    def setUpTestData(cls):
        site = CustodySite.objects.create(name="AI 테스트 보관처", address="학생회관")
        cls.operator = User.objects.create_user(username="ai_operator", role=UserRole.OPERATOR, custody_site=site)
        cls.other_operator = User.objects.create_user(username="ai_other_operator", role=UserRole.OPERATOR, custody_site=site)
        cls.disabled_operator = User.objects.create_user(
            username="ai_disabled_operator", role=UserRole.OPERATOR, custody_site=site, is_active=False,
        )
        cls.user = User.objects.create_user(username="ai_user", role=UserRole.USER)
        cls.admin = User.objects.create_superuser(username="ai_admin", password="test-password")

    def setUp(self):
        self.url = reverse("items:item-analyze-image")
        self.client.force_authenticate(self.operator)
        cache.clear()
        self.media_root = self.enterContext(TemporaryDirectory())
        self.enterContext(override_settings(MEDIA_ROOT=self.media_root))
        self.gms_client = self.enterContext(patch("items.image_analysis.OpenAI"))
        self.completions = self.gms_client.return_value.__enter__.return_value.chat.completions.create
        self.expected = {
            "category": ItemCategory.TUMBLER,
            "color": ItemColor.BLUE,
            "custom_color": "",
            "shape": "손잡이가 달린 병",
            "public_features": "파란색 물병",
        }
        self.set_ai_result(self.expected)

    def set_ai_result(self, data):
        if isinstance(data, dict):
            data = {"target_status": "SINGLE_ITEM", **data}
        self.set_ai_content(json.dumps(data, ensure_ascii=False))

    def set_ai_content(self, content):
        # SDK의 실제 Chat Completions 응답 구조를 모사한다.
        self.completions.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=content))],
        )

    def photo(self, image_format="PNG"):
        return SimpleUploadedFile("test-photo.png", image_bytes(image_format), content_type="image/png")

    def analyze(self):
        return self.client.post(self.url, {"image": self.photo()}, format="multipart")

    def test_mch02_returns_only_public_fields_without_saving(self):
        content = BytesIO()
        exif = Image.Exif()
        exif[270] = "Test private metadata"
        Image.new("RGB", (1400, 900), "blue").save(content, format="JPEG", exif=exif)
        upload = SimpleUploadedFile("bottle.jpg", content.getvalue(), content_type="image/jpeg")
        self.set_ai_result({**self.expected, "private_features": "비공개", "found_location": "추측한 장소"})

        response = self.client.post(self.url, {"image": upload}, format="multipart")
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data, self.expected)
        self.assertFalse(FoundItem.objects.exists())
        self.assertEqual(list(Path(self.media_root).iterdir()), [])

        self.gms_client.assert_called_once_with(
            api_key="test-only-key", base_url="https://gms.ssafy.io/gmsapi/api.openai.com/v1",
            timeout=30, max_retries=0,
        )
        self.completions.assert_called_once()
        arguments = self.completions.call_args.kwargs
        self.assertEqual(arguments["model"], "gpt-5.4-mini")
        response_format = arguments["response_format"]
        self.assertEqual(response_format["type"], "json_schema")
        self.assertTrue(response_format["json_schema"]["strict"])
        schema = response_format["json_schema"]["schema"]
        self.assertIn("target_status", schema["required"])
        self.assertFalse(schema["additionalProperties"])
        image_input = arguments["messages"][1]["content"][1]["image_url"]
        self.assertEqual(image_input["detail"], "high")
        data_url = image_input["url"]
        self.assertTrue(data_url.startswith("data:image/jpeg;base64,"))
        image_data = base64.b64decode(data_url.split(",", 1)[1])
        with Image.open(BytesIO(image_data)) as image:
            self.assertLessEqual(max(image.size), 1024)
            self.assertFalse(image.getexif())

    def test_mch02_requires_active_operator(self):
        self.client.force_authenticate(user=None)
        response = self.analyze()
        self.assertIn(response.status_code, (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN))
        for user in (self.user, self.admin, self.disabled_operator, User(role=UserRole.OPERATOR)):
            with self.subTest(user=user.username):
                self.client.force_authenticate(user)
                response = self.analyze()
                self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)
        self.gms_client.assert_not_called()

    def test_mch02_requires_exactly_one_photo(self):
        cases = [
            {},
            {"image": [self.photo(), self.photo()]},
            {"image": self.photo(), "extra": self.photo()},
        ]
        for data in cases:
            with self.subTest(fields=list(data.keys())):
                response = self.client.post(self.url, data, format="multipart")
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
                self.assertEqual(response.data["code"], "VALIDATION_ERROR")
                self.assertIn("image", response.data["errors"])
        self.gms_client.assert_not_called()

    def test_mch02_accepts_only_multipart(self):
        response = self.client.post(self.url, {"image": "not-a-file"}, format="json")
        self.assertEqual(response.status_code, status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, response.data)
        self.assertEqual(response.data["code"], "UNSUPPORTED_MEDIA_TYPE")
        self.gms_client.assert_not_called()

    def test_mch02_accepts_jpeg_png_and_webp(self):
        for image_format in ("JPEG", "PNG", "WEBP"):
            with self.subTest(image_format=image_format):
                response = self.client.post(self.url, {"image": self.photo(image_format)}, format="multipart")
                self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(self.completions.call_count, 3)

    def test_mch02_rejects_large_unsupported_and_corrupted_photos(self):
        cases = [
            (b"x" * (5 * 1024 * 1024 + 1), status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "FILE_TOO_LARGE"),
            (image_bytes("GIF"), status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, "UNSUPPORTED_MEDIA_TYPE"),
            (image_bytes("PNG")[:-24], status.HTTP_400_BAD_REQUEST, "VALIDATION_ERROR"),
        ]
        for raw, expected_status, code in cases:
            with self.subTest(code=code):
                upload = SimpleUploadedFile("test.png", raw, content_type="image/png")
                response = self.client.post(self.url, {"image": upload}, format="multipart")
                self.assertEqual(response.status_code, expected_status, response.data)
                self.assertEqual(response.data["code"], code)
        self.gms_client.assert_not_called()

    def test_mch02_normalizes_custom_color(self):
        self.set_ai_result({**self.expected, "custom_color": "잘못된 직접 입력 색상"})
        response = self.analyze()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["custom_color"], "")
        self.set_ai_result({**self.expected, "color": ItemColor.OTHER, "custom_color": "  민트색  "})
        response = self.analyze()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["custom_color"], "민트색")

    @override_settings(GMS_IMAGE_RATE="20/min")
    def test_mch02_invalid_ai_results_return_unavailable(self):
        missing_field = self.expected.copy()
        missing_field.pop("shape")
        invalid_results = (
            {**self.expected, "category": "INVALID"},
            {**self.expected, "color": "INVALID"},
            {**self.expected, "color": ItemColor.OTHER, "custom_color": " "},
            missing_field,
            [self.expected],
        )
        for result in invalid_results:
            with self.subTest(result=result):
                self.set_ai_result(result)
                response = self.analyze()
                self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE, response.data)
                self.assertEqual(response.data["code"], "AI_SERVICE_UNAVAILABLE")
                self.assertEqual(response.data["errors"], {})
        self.set_ai_content("not a JSON response")
        response = self.analyze()
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE, response.data)
        self.assertEqual(response.data["code"], "AI_SERVICE_UNAVAILABLE")
        self.assertFalse(FoundItem.objects.exists())

    def test_mch02_ambiguous_or_absent_target_requires_retake(self):
        for target_status, expected_message in (
            ("MULTIPLE_ITEMS", "여러 물품"),
            ("NO_ITEM", "실제 습득물"),
            ("INSUFFICIENT_IMAGE", "선명하게"),
        ):
            with self.subTest(target_status=target_status):
                # AI가 불확실한 대상에 다른 필드를 채워도 폼에 잘못된 제안값을 전달하지 않는다.
                self.set_ai_result({**self.expected, "target_status": target_status})
                response = self.analyze()
                self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST, response.data)
                self.assertEqual(response.data["code"], "VALIDATION_ERROR")
                self.assertIn(expected_message, response.data["errors"]["image"][0])
                self.assertNotIn("category", response.data)
        self.assertFalse(FoundItem.objects.exists())
        self.assertEqual(list(Path(self.media_root).iterdir()), [])

    def test_mch02_unknown_category_or_color_of_single_item_is_allowed(self):
        self.set_ai_result({
            **self.expected, "category": ItemCategory.OTHER, "color": ItemColor.UNKNOWN,
            "shape": "", "public_features": "",
        })
        response = self.analyze()
        self.assertEqual(response.status_code, status.HTTP_200_OK, response.data)
        self.assertEqual(response.data["category"], ItemCategory.OTHER)
        self.assertEqual(response.data["color"], ItemColor.UNKNOWN)
        self.assertEqual(response.data["shape"], "")
        self.assertNotIn("target_status", response.data)

    def test_mch02_missing_or_invalid_target_decision_returns_unavailable(self):
        for result in (self.expected, {**self.expected, "target_status": "INVALID"}, {**self.expected, "target_status": None}):
            with self.subTest(result=result):
                self.set_ai_content(json.dumps(result, ensure_ascii=False))
                response = self.analyze()
                self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE, response.data)
                self.assertEqual(response.data["code"], "AI_SERVICE_UNAVAILABLE")

    def test_mch02_external_service_failure_is_sanitized(self):
        self.completions.side_effect = OpenAIError("provider error with private internal details")
        response = self.analyze()
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE, response.data)
        self.assertEqual(response.data["code"], "AI_SERVICE_UNAVAILABLE")
        self.assertNotIn("provider error", str(response.data))

    def test_mch02_provider_timeout_returns_unavailable(self):
        self.completions.side_effect = APITimeoutError(request=Mock(headers={}))
        response = self.analyze()
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE, response.data)
        self.assertEqual(response.data["code"], "AI_SERVICE_UNAVAILABLE")
        self.assertNotIn("Request timed out", str(response.data))

    def test_mch02_provider_rate_limit_returns_429(self):
        provider_response = Mock(
            status_code=429, headers={}, request=Mock(headers={}), history=[], next_request=None,
        )
        self.completions.side_effect = RateLimitError(
            "private provider message", response=provider_response, body=None,
        )
        response = self.analyze()
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS, response.data)
        self.assertEqual(response.data["code"], "RATE_LIMIT_EXCEEDED")
        self.assertNotIn("private provider message", str(response.data))

    @override_settings(GMS_API_KEY="")
    def test_mch02_missing_gms_key_returns_unavailable(self):
        response = self.analyze()
        self.assertEqual(response.status_code, status.HTTP_503_SERVICE_UNAVAILABLE, response.data)
        self.assertEqual(response.data["code"], "AI_SERVICE_UNAVAILABLE")
        self.gms_client.assert_not_called()

    @override_settings(GMS_IMAGE_RATE="2/min")
    def test_mch02_rate_limit_is_per_operator(self):
        self.assertEqual(self.analyze().status_code, status.HTTP_200_OK)
        self.assertEqual(self.analyze().status_code, status.HTTP_200_OK)
        response = self.analyze()
        self.assertEqual(response.status_code, status.HTTP_429_TOO_MANY_REQUESTS, response.data)
        self.assertEqual(response.data["code"], "RATE_LIMIT_EXCEEDED")
        self.assertIn("Retry-After", response.headers)
        self.client.force_authenticate(self.other_operator)
        self.assertEqual(self.analyze().status_code, status.HTTP_200_OK)
        self.assertEqual(self.completions.call_count, 3)

    def test_mch02_only_supports_post(self):
        for method in ("get", "put", "patch", "delete"):
            with self.subTest(method=method):
                response = getattr(self.client, method)(self.url)
                self.assertEqual(response.status_code, status.HTTP_405_METHOD_NOT_ALLOWED)
        self.gms_client.assert_not_called()
