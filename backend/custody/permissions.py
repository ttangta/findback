from rest_framework.permissions import BasePermission

class IsSystemAdmin(BasePermission):

    message = '시스템 관리자만 접근할 수 있습니다.'

    def has_permission(self, request, view):
        return bool(
            request.user
            and request.user.is_authenticated
            and request.user.is_superuser
        )