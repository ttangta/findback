from rest_framework.permissions import BasePermission


class IsCustodyOperator(BasePermission):
    """담당 보관처가 배정된 활성 운영자에게 습득물 관리 기능을 허용한다."""

    message = "담당 보관처가 배정된 운영자만 사용할 수 있습니다."

    def has_permission(self, request, view):
        # request.user는 인증을 통해 확인한 요청 사용자다.
        user = request.user

        if not user.is_authenticated:
            return False

        # 시스템 관리자와 보관처 운영자의 업무 권한은 따로 관리한다.
        return (
            user.is_active
            and not user.is_superuser
            and getattr(user, "role", None) == "OPERATOR"
            and getattr(user, "custody_site_id", None) is not None
        )