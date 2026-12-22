import uuid
from datetime import timedelta

from django.test import TestCase
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from custody.models import CustodySite
from .models import User, UserRole, AuthSession

from django.urls import reverse

from rest_framework import status
from rest_framework.test import APITestCase

# Create your tests here.

class UserConstraintTest(TestCase):
    # 각 테스트 실행 전에 필요한 보관처 데이터 생성
    def setUp(self):
        self.custody_site = CustodySite.objects.create(
            name='테스트 보관처',
            address='테스트 주소',
        )

    # 일반 사용자 + 보관처 없음 -> 저장 성공
    def test_user_without_custody_site(self):
        user = User.objects.create_user(
            username='user01',
            role=UserRole.USER,
        )

        self.assertIsNone(user.custody_site)

    # 운영자 + 보관처 있음 -> 저장 성공
    def test_operator_with_custody_site(self):
        user = User.objects.create_user(
            username='operator01',
            role=UserRole.OPERATOR,
            custody_site=self.custody_site,
        )

        self.assertEqual(user.custody_site, self.custody_site)

    # 일반 사용자 + 보관처 있음 -> 저장 실패
    def test_user_with_custody_site(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    username='user02',
                    role=UserRole.USER,
                    custody_site=self.custody_site,
                )

    # 운영자 + 보관처 없음 -> 저장 실패
    def test_operator_without_custody_site(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                User.objects.create_user(
                    username='operator02',
                    role=UserRole.OPERATOR,
                )

# 인증 세션 모델 테스트
class AuthSessionTest(TestCase):

    # 각 테스트에 필요한 사용자 및 세션 만료 시각 준비
    def setUp(self):
        self.user = User.objects.create_user(
            username='session_user',
            role=UserRole.USER,
        )

        self.expires_at = timezone.now() + timedelta(days=7)

    # 인증 세션 정상 생성 테스트
    def test_auth_session_creation(self):
        session = AuthSession.objects.create(
            user=self.user,
            refresh_jti='refresh-jti-01',
            expires_at=self.expires_at
        )

        self.assertIsInstance(session.sid, uuid.UUID)
        self.assertEqual(session.user, self.user)
        self.assertEqual(session.expires_at, self.expires_at)
        self.assertIsNone(session.revoked_at)

    # 동일 사용자의 복수 인증 세션 생성 테스트
    def test_multiple_session(self):
        session1 = AuthSession.objects.create(
            user=self.user,
            refresh_jti='refresh-jti-01',
            expires_at=self.expires_at,
        )

        session2 = AuthSession.objects.create(
            user=self.user,
            refresh_jti='refresh-jti-02',
            expires_at=self.expires_at,
        )

        self.assertNotEqual(session1.sid, session2.sid)
        self.assertEqual(
            self.user.auth_sessions.count(),
            2,
        )

    # Refresh JTI의 중복 저장 방지 테스트
    def test_duplicate_refresh_jti(self):
        AuthSession.objects.create(
            user=self.user,
            refresh_jti='duplicate-jti',
            expires_at=self.expires_at,
        )

        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                AuthSession.objects.create(
                    user=self.user,
                    refresh_jti='duplicate-jti',
                    expires_at=self.expires_at,
                )

    # 인증 세션이 존재하는 사용자의 삭제 방지 테스트
    def test_user_delete_protection(self):
        AuthSession.objects.create(
            user=self.user,
            refresh_jti='refresh-jti-01',
            expires_at=self.expires_at,
        )

        with self.assertRaises(ProtectedError):
            self.user.delete()

    # 인증 세션 폐기 시각 저장 테스트
    def test_session_revocation(self):
        session = AuthSession.objects.create(
            user=self.user,
            refresh_jti='refresh-jti-01',
            expires_at=self.expires_at,
        )

        revoked_at = timezone.now()
        session.revoked_at = revoked_at
        session.save()

        # DB에서 최신 데이터르 다시 조회
        session.refresh_from_db()

        self.assertEqual(
            session.revoked_at,
            revoked_at
        )

# 회원가입 API 테스트
class SignupAPITest(APITestCase):

    # 각 테스트 실행 전 공통으로 사용할 데이터 준비
    def setUp(self):
        self.url = reverse('accounts:signup')

        self.payload = {
            'username': 'signup_test',
            'password': 'FindBackTest!2026',
            'password_confirm': 'FindBackTest!2026',
            'email': 'signup@example.com',
        }

    # 1. 정상 회원가입 및 비밀번호 해싱 테스트
    def test_signup_success(self):
        response = self.client.post(
            self.url,
            self.payload,
            format='json',
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        # 생성된 사용자 조회
        user = User.objects.get(username='signup_test')

        # 응답 데이터 및 DB 저장 결과 검증
        self.assertEqual(response.data['id'], user.pk)
        self.assertEqual(user.email, self.payload['email'])
        self.assertEqual(user.role, UserRole.USER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertIsNone(user.custody_site)

        # 비밀번호 해싱 및 검증
        self.assertNotEqual(
            user.password,
            self.payload['password'],
        )
        self.assertTrue(
            user.check_password(self.payload['password'])
        )

        # 응답에 비밀번호가 포함되지 않는지 검증
        self.assertNotIn('password', response.data)
        self.assertNotIn('password_confirm', response.data)

    # 2. 이메일 생략 회원가입 테스트
    def test_signup_without_email(self):
        self.payload.pop('email')

        response = self.client.post(
            self.url,
            self.payload,
            format='json',
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED,
        )

        user = User.objects.get(username='signup_test')

        self.assertEqual(user.email, '')

    # 3. 중복 사용자 이름 회원가입 방지 테스트
    def test_duplicate_username(self):
        User.objects.create_user(
            username=self.payload['username'],
            password=self.payload['password'],
        )

        response = self.client.post(
            self.url,
            self.payload,
            format='json',
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn('username', response.data)

        # 중복 사용자가 추가로 생성되지 않았는지 검증
        self.assertEqual(
            User.objects.filter(
                username=self.payload['username'],
            ).count(),
            1,
        )

    # 4. 비밀번호 불일치 테스트
    def test_password_mismatch(self):
        self.payload['password_confirm'] = 'DifferentPassword!2026'

        response = self.client.post(
            self.url,
            self.payload,
            format='json',
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn('password_confirm', response.data)

        self.assertFalse(
            User.objects.filter(username='signup_test').exists()
        )

    # 5. 비밀번호 강도 검증 테스트
    def test_weak_password(self):
        self.payload['password'] = '1234'
        self.payload['password_confirm'] = '1234'

        response = self.client.post(
            self.url,
            self.payload,
            format='json',
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn('password', response.data)

        self.assertFalse(
            User.objects.filter(username='signup_test').exists()
        )

    # 6. 필수 입력 필드 누락 테스트
    def test_missing_required_fields(self):
        required_fields = (
            'username',
            'password',
            'password_confirm',
        )

        for field in required_fields:
            with self.subTest(field=field):

                payload = self.payload.copy()
                payload.pop(field)

                response = self.client.post(
                    self.url,
                    payload,
                    format='json',
                )

                self.assertEqual(
                    response.status_code,
                    status.HTTP_400_BAD_REQUEST,
                )

                self.assertIn(field, response.data)

                self.assertFalse(
                    User.objects.filter(username='signup_test').exists()
                )


    # 7. 이메일 형식 오류 테스트
    def test_invalid_email(self):
        self.payload['email'] = 'invalid-email'

        response = self.client.post(
            self.url,
            self.payload,
            format='json'
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_400_BAD_REQUEST,
        )

        self.assertIn('email', response.data)

        self.assertFalse(
            User.objects.filter(username='signup_test').exists()
        )

    # 8. 권한 조작 방지 테스트
    def test_prevent_privilege_escalation(self):
        custody_site = CustodySite.objects.create(
            name='테스트 보관처',
            address='테스트 주소',
        )

        self.payload.update({
            'role': UserRole.OPERATOR,
            'is_staff': True,
            'is_superuser': True,
            'custody_site': custody_site.pk,
        })

        response = self.client.post(
            self.url,
            self.payload,
            format='json',
        )

        self.assertEqual(
            response.status_code,
            status.HTTP_201_CREATED
        )

        user = User.objects.get(username='signup_test')

        # 요청에 포함된 권한 정보가 무시되는지 검증
        self.assertEqual(user.role, UserRole.USER)
        self.assertFalse(user.is_staff)
        self.assertFalse(user.is_superuser)
        self.assertIsNone(user.custody_site)