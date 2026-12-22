from rest_framework.permissions import BasePermission

from accounts.models import UserRole


class IsRegularUser(BasePermission):
    """활성 일반 사용자만 분실 신고 기능을 사용할 수 있다."""

    message = "일반 사용자만 사용할 수 있습니다."

    def has_permission(self, request, view):
        user = request.user
        return (
            user.is_authenticated
            and user.is_active
            and not user.is_superuser
            and user.role == UserRole.USER
        )
