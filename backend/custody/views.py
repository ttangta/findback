from django.db import transaction
from django.db.models import Q, Exists, OuterRef

from rest_framework import mixins
from rest_framework.decorators import action
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.viewsets import GenericViewSet

from items.models import FoundItem

from .models import CustodySite
from .permissions import IsSystemAdmin
from .serializers import (
    CustodySiteSerializer,
    CustodySiteAdminSerializer,
)

from django.shortcuts import render

# Create your views here.

class CustodySitePagination(PageNumberPagination):
    page_size = 10

class CustodySiteViewSet(
    mixins.ListModelMixin,
    mixins.CreateModelMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    GenericViewSet,
):
    pagination_class = CustodySitePagination

    http_method_names = [
        'get', 'post', 'patch', 'head', 'options',
    ]

    def is_system_admin(self):
        user = self.request.user
        return user.is_authenticated and user.is_superuser

    def get_permissions(self):
        if self.request.method in ('GET', 'HEAD', 'OPTIONS'):
            return [AllowAny()]

        return [IsSystemAdmin()]


    def get_serializer_class(self):
        if self.action == 'list':
            return CustodySiteSerializer

        if self.is_system_admin():
            return CustodySiteAdminSerializer

        return CustodySiteSerializer

    def get_queryset(self):
        queryset = CustodySite.objects.all()

        # 비관리자는 활성 보관처 또는 미반환 물품이 있는 비활성 보관처만 조회 가능
        if not self.is_system_admin():
            unreturned_items = FoundItem.objects.filter(
                custody_site_id=OuterRef('pk'),
                status__in=['STORED', 'WAITING_PICKUP'],
            )

            queryset = queryset.annotate(
                has_unreturned_items=Exists(unreturned_items),
            ).filter(
                Q(is_active=True)
                | Q(has_unreturned_items=True)
            )

        # 목록 검색 및 필터링
        if self.action == 'list':
            search = self.request.query_params.get('search', '').strip()
            is_active = self.request.query_params.get('is_active')

            if search:
                queryset = queryset.filter(
                    Q(name__icontains=search)
                    | Q(address__icontains=search)
                )

            if is_active is not None:
                if not self.is_system_admin():
                    raise ValidationError({
                        'is_active': '관리자 전용 필터입니다.',
                    })

                if is_active.lower() not in ('true', 'false'):
                    raise ValidationError({
                        'is_active': 'true 또는 false를 입력해주세요.',
                    })

                queryset = queryset.filter(
                    is_active=is_active.lower() == 'true',
                )

        # 관리자 정보 수정 및 상태 변경 시 행 잠금
        if self.action in (
            'partial_update', 'activate', 'deactivate',
        ):
            queryset = queryset.select_for_update()

        return queryset.order_by('-created_at', '-id')

    # 등록 시 활성 상태를 서버에서 지정
    def perform_create(self, serializer):
        serializer.save(is_active=True)

    @transaction.atomic
    def partial_update(self, request, *args, **kwargs):
        return super().partial_update(request, *args, **kwargs)

    # 공통 상태 변경 메서드
    @transaction.atomic
    def set_active(self, is_active):
        custody_site = self.get_object()

        # 동일 상태 요청 시 변경 및 수정 시각 갱신 방지
        if custody_site.is_active != is_active:
            custody_site.is_active = is_active

            custody_site.save(
                update_fields=['is_active', 'updated_at'],
            )

        serializer = self.get_serializer(custody_site)

        return Response(serializer.data)

    @action(detail=True, methods=['post'])
    def activate(self, request, pk=None):
        return self.set_active(True)

    @action(detail=True, methods=['post'])
    def deactivate(self, request, pk=None):
        return self.set_active(False)
