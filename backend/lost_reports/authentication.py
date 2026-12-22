from uuid import UUID

from django.utils import timezone
from rest_framework_simplejwt.authentication import JWTAuthentication
from rest_framework_simplejwt.exceptions import InvalidToken

from accounts.models import AuthSession


class SessionJWTAuthentication(JWTAuthentication):
    """공통 인증 통합 전 분실 신고 API의 Access Token과 SID를 검증한다."""

    def get_user(self, validated_token):
        try:
            user = super().get_user(validated_token)
            sid = UUID(str(validated_token["sid"]))
        except (KeyError, ValueError, TypeError) as exc:
            raise InvalidToken("유효하지 않은 인증 토큰입니다.") from exc

        if not user.is_active or not AuthSession.objects.filter(
            sid=sid,
            user=user,
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        ).exists():
            raise InvalidToken("유효하지 않은 인증 토큰입니다.")

        return user
