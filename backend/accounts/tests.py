import uuid
from datetime import timedelta

from django.test import TestCase
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.utils import timezone

from custody.models import CustodySite
from .models import User, UserRole, AuthSession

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