from uuid import UUID

from django.utils import timezone

from django.db import transaction

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from rest_framework import serializers
from rest_framework_simplejwt.serializers import (
    TokenObtainPairSerializer,
    TokenRefreshSerializer,
    TokenBlacklistSerializer,
)
from rest_framework_simplejwt.token_blacklist.models import OutstandingToken
from rest_framework_simplejwt.utils import datetime_from_epoch
from rest_framework_simplejwt.exceptions import InvalidToken

from .models import UserRole, AuthSession
from custody.models import CustodySite

User = get_user_model()

class SignupSerializer(serializers.ModelSerializer):

    password = serializers.CharField(
        write_only=True,
        required=True,
        trim_whitespace=False,
    )

    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        trim_whitespace=False,
    )

    class Meta:
        model = User

        fields = (
            'id',
            'username',
            'password',
            'password_confirm',
            'email',
            'role',
            'is_superuser',
            'custody_site',
        )

        read_only_fields = (
            'id',
            'role',
            'is_superuser',
            'custody_site',
        )

        extra_kwargs = {
            'email': {
                'required': False,
                'allow_blank': True,
            },
        }

    def validate(self, attrs):

        # 비밀번호와 비밀번호 확인 값 비교
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({
                'password_confirm': '비밀번호가 일치하지 않습니다.'
            })

        # 비밀번호 유효성 검증에 사용할 임시 User 인스턴스
        user = User(
            username=attrs['username'],
            email=attrs.get('email', ''),
        )

        # Django 비밀번호 유효성 검증 정책 적용
        try:
            validate_password(
                password=attrs['password'],
                user=user,
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError({
                'password': exc.messages,
            })

        return attrs

    def create(self, validated_data):

        # DB에 저장하지 않는 비밀번호 확인 필드 제거
        validated_data.pop('password_confirm')

        # 일반 사용자 계정 생성 및 비밀번호 해싱
        user = User.objects.create_user(
            **validated_data,
            role=UserRole.USER,
            custody_site=None,
            is_staff=False,
            is_superuser=False,
        )

        return user


class LoginSerializer(TokenObtainPairSerializer):

    # 토큰 발급과 인증 세션 생성을 하나의 트랜잭션으로 처리
    @transaction.atomic
    def validate(self, attrs):
        return super().validate(attrs)

    @classmethod
    def get_token(cls, user):

        # Refresh Token 생성
        refresh = super().get_token(user)

        # 인증 세션 생성
        session = AuthSession.objects.create(
            user=user,
            refresh_jti=refresh['jti'],
            expires_at=datetime_from_epoch(refresh['exp']),
        )

        # Refresh Token PayLoad 인증 세션 식별자 추가
        refresh['sid'] = str(session.sid)

        # OutstandingToken에 최종 발급되는 Refresh Token 반영
        OutstandingToken.objects.filter(
            jti=refresh['jti'],
        ).update(
            token=str(refresh),
        )

        return refresh

# Access Token 재발급 Serializer
class SessionTokenRefreshSerializer(TokenRefreshSerializer):

    @transaction.atomic
    def validate(self, attrs):

        # Refresh Token 기본 유효성 검증
        refresh = self.token_class(attrs['refresh'])

        # Refresh Token에 포함된 Claim 추출
        try:
            sid = UUID(str(refresh['sid']))
            user_id = refresh['user_id']
            refresh_jti = refresh['jti']

        except (KeyError, ValueError, TypeError) as exc:
            raise InvalidToken(
                '유효하지 않은 인증 토큰입니다.'
            )from exc

        # 인증 세션 조회 및 행 잠금
        session = AuthSession.objects.select_for_update().filter(
            sid=sid
        ).first()

        # 인증 세션 유효성 검증
        if (
            session is None
            or str(session.user_id) != str(user_id)
            or session.refresh_jti != refresh_jti
            or session.revoked_at is not None
            or session.expires_at <= timezone.now()
            or not session.user.is_active
        ):
            raise InvalidToken(
                '유효하지 않은 인증 세션입니다.'
            )

        # 새로운 Access Token 발급
        return {
            'access': str(refresh.access_token),
        }

# 즉시 로그아웃 Serializer
class LogoutSerializer(TokenBlacklistSerializer):

    @transaction.atomic
    def validate(self, attrs):

        # Refresh Token 유효성 검증
        refresh = self.token_class(attrs['refresh'])

        # Refresh Token에 포함된 Claim 추출
        try:
            sid = UUID(str(refresh['sid']))
            user_id =  refresh['user_id']
            refresh_jti = refresh['jti']
        except (KeyError, ValueError, TypeError) as exc:
            raise InvalidToken(
                '유효하지 않은 인증 토큰입니다.'
            )from exc

        # 인증 세션 조회 및 행 잠금
        session = AuthSession.objects.select_for_update().filter(
            sid=sid,
        ).first()

        # 인증 세션 유효성 검증
        if(
            session is None
            or str(session.user_id) != str(user_id)
            or session.refresh_jti != refresh_jti
            or session.revoked_at is not None
            or session.expires_at <= timezone.now()
        ):
            raise InvalidToken(
                '유효하지 않은 인증 세션입니다.'
            )

        # 인증 세션 폐기
        session.revoked_at = timezone.now()
        session.save(update_fields=['revoked_at'])

        # Refresh Token Blacklist 등록
        refresh.blacklist()

        return {}

# 사용자 소속 보관처 정보 Serializer
class CustodySiteSummarySerializer(serializers.ModelSerializer):

    class Meta:
        model = CustodySite
        fields = ('id', 'name', 'is_active')
        read_only_fields = fields

# 내 정보 조회 Serializer
class MeSerializer(serializers.ModelSerializer):

    custody_site = CustodySiteSummarySerializer(read_only=True)

    class Meta:
        model = User

        fields = (
            'id',
            'username',
            'email',
            'role',
            'is_superuser',
            'custody_site',
        )

        read_only_fields = fields