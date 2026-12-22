from django.contrib.auth import get_user_model
from django.utils import timezone

from rest_framework.test import APITestCase

from items.models import FoundItem
from items.choices import FoundItemStatus

from .models import CustodySite


User = get_user_model()


class CustodySiteAPITests(APITestCase):

    BASE_URL = '/findback/v1/custody-sites/'

    @classmethod
    def setUpTestData(cls):
        cls.active_site = CustodySite.objects.create(
            name='중앙 보관처',
            address='부산광역시 중앙로',
        )

        cls.inactive_site = CustodySite.objects.create(
            name='비활성 보관처',
            address='부산광역시',
            is_active=False,
        )

        cls.remaining_site = CustodySite.objects.create(
            name='미반환 물품 보관처',
            address='부산광역시',
            is_active=False,
        )

        cls.admin = User.objects.create_superuser(
            username='test_admin',
            password='TestPassword123!',
        )

        cls.user = User.objects.create_user(
            username='test_user',
        )

        cls.operator = User.objects.create_user(
            username='test_operator',
            role='OPERATOR',
            custody_site=cls.remaining_site,
        )

        cls.item = FoundItem.objects.create(
            registered_by=cls.operator,
            custody_site=cls.remaining_site,
            category='UMBRELLA',
            private_features='손잡이 각인',
            found_location='1층 로비',
            found_at=timezone.now(),
            storage_location='A-01',
            status=FoundItemStatus.STORED,
        )

    def detail_url(self, site):
        return f'{self.BASE_URL}{site.pk}/'

    def action_url(self, site, action):
        return f'{self.BASE_URL}{site.pk}/{action}/'

    def authenticate_admin(self):
        self.client.force_authenticate(user=self.admin)

    # CST-01: 공개 목록
    def test_public_list(self):
        response = self.client.get(self.BASE_URL)

        self.assertEqual(response.status_code, 200)

        ids = {
            site['id'] for site in response.data['results']
        }

        self.assertIn(self.active_site.pk, ids)
        self.assertIn(self.remaining_site.pk, ids)
        self.assertNotIn(self.inactive_site.pk, ids)

    # 관리자 전체 목록
    def test_admin_list(self):
        self.authenticate_admin()

        response = self.client.get(self.BASE_URL)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 3)

    # 검색
    def test_search(self):
        response = self.client.get(
            self.BASE_URL,
            {'search': '중앙'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 1)

    # 관리자 활성 상태 필터
    def test_admin_active_filter(self):
        self.authenticate_admin()

        response = self.client.get(
            self.BASE_URL,
            {'is_active': 'false'},
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['count'], 2)

    # 비관리자 활성 상태 필터 차단
    def test_public_active_filter_denied(self):
        response = self.client.get(
            self.BASE_URL,
            {'is_active': 'false'},
        )

        self.assertEqual(response.status_code, 400)

    # 잘못된 필터 값 검증
    def test_invalid_active_filter(self):
        self.authenticate_admin()

        response = self.client.get(
            self.BASE_URL,
            {'is_active': 'invalid'},
        )

        self.assertEqual(response.status_code, 400)

    # CST-02: 관리자 등록
    def test_admin_create(self):
        self.authenticate_admin()

        response = self.client.post(
            self.BASE_URL,
            {
                'name': '신규 보관처',
                'address': '부산광역시',
                'phone': '051-123-4567',
                'is_active': False,
            },
            format='json',
        )

        self.assertEqual(response.status_code, 201)
        self.assertTrue(response.data['is_active'])

    # 필수 입력값 검증
    def test_required_fields(self):
        self.authenticate_admin()

        response = self.client.post(
            self.BASE_URL,
            {'name': '신규 보관처'},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    # 비인증 사용자 등록 차단
    def test_unauthenticated_create_denied(self):
        response = self.client.post(
            self.BASE_URL,
            {},
            format='json',
        )

        self.assertEqual(response.status_code, 401)

    # 일반 사용자 및 운영자 쓰기 권한 차단
    def test_non_admin_write_denied(self):
        for user in (self.user, self.operator):
            self.client.force_authenticate(user=user)

            response = self.client.post(
                self.BASE_URL,
                {},
                format='json',
            )
            self.assertEqual(response.status_code, 403)

            response = self.client.patch(
                self.detail_url(self.active_site),
                {'name': '변경 시도'},
                format='json',
            )
            self.assertEqual(response.status_code, 403)

            for action in ('activate', 'deactivate'):
                response = self.client.post(
                    self.action_url(self.active_site, action),
                )
                self.assertEqual(response.status_code, 403)

    # CST-03: 활성 보관처 공개 상세
    def test_active_detail(self):
        response = self.client.get(
            self.detail_url(self.active_site),
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotIn('created_at', response.data)

    # 잔여 물품 없는 비활성 보관처 조회 차단
    def test_inactive_detail_hidden(self):
        response = self.client.get(
            self.detail_url(self.inactive_site),
        )

        self.assertEqual(response.status_code, 404)

    # 미반환 물품이 있으면 비활성 상태라도 공개
    def test_inactive_site_with_remaining_item(self):
        for status in (
            FoundItemStatus.STORED,
            FoundItemStatus.WAITING_PICKUP,
        ):
            self.item.status = status
            self.item.save(update_fields=['status'])

            response = self.client.get(
                self.detail_url(self.remaining_site),
            )

            self.assertEqual(response.status_code, 200)

    # 모든 물품이 반환되면 공개 조회 제외
    def test_returned_item_site_hidden(self):
        self.item.status = FoundItemStatus.RETURNED
        self.item.save(update_fields=['status'])

        response = self.client.get(
            self.detail_url(self.remaining_site),
        )

        self.assertEqual(response.status_code, 404)

    # 관리자 비활성 보관처 상세 조회
    def test_admin_inactive_detail(self):
        self.authenticate_admin()

        response = self.client.get(
            self.detail_url(self.inactive_site),
        )

        self.assertEqual(response.status_code, 200)
        self.assertIn('created_at', response.data)
        self.assertIn('updated_at', response.data)

    # CST-04: 보관처 정보 수정
    def test_admin_update(self):
        self.authenticate_admin()

        response = self.client.patch(
            self.detail_url(self.active_site),
            {'name': '수정된 보관처'},
            format='json',
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data['name'], '수정된 보관처')

    # PATCH로 활성 상태 직접 변경 방지
    def test_direct_active_update_denied(self):
        self.authenticate_admin()

        response = self.client.patch(
            self.detail_url(self.active_site),
            {'is_active': False},
            format='json',
        )

        self.assertEqual(response.status_code, 400)

    # CST-05: 활성화
    def test_activate(self):
        self.authenticate_admin()

        response = self.client.post(
            self.action_url(self.inactive_site, 'activate'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.data['is_active'])

        self.inactive_site.refresh_from_db()
        self.assertTrue(self.inactive_site.is_active)

    # CST-06: 비활성화
    def test_deactivate(self):
        self.authenticate_admin()

        response = self.client.post(
            self.action_url(self.active_site, 'deactivate'),
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.data['is_active'])

        self.active_site.refresh_from_db()
        self.assertFalse(self.active_site.is_active)

    # 동일 상태 반복 요청 시 수정 시각 유지
    def test_repeated_action(self):
        self.authenticate_admin()

        previous_updated_at = self.active_site.updated_at

        response = self.client.post(
            self.action_url(self.active_site, 'activate'),
        )

        self.assertEqual(response.status_code, 200)

        self.active_site.refresh_from_db()

        self.assertEqual(
            self.active_site.updated_at,
            previous_updated_at,
        )