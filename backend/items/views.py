from django.db.models import Q
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.generics import ListAPIView, RetrieveAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import AllowAny

from common.choices import ItemCategory, ItemColor

from .choices import FoundItemStatus
from .models import FoundItem
from .serializers import (
    OperatorFoundItemSerializer,
    PublicFoundItemDetailSerializer,
    PublicFoundItemListSerializer,
)

from .permissions import IsCustodyOperator

class FoundItemListQuerySerializer(serializers.Serializer):
    """공개 목록과 운영자 목록이 공통으로 받는 검색 조건을 검증한다."""

    page = serializers.IntegerField(min_value=1, required=False)
    category = serializers.ChoiceField(choices=ItemCategory.choices, required=False)
    color = serializers.ChoiceField(choices=ItemColor.choices, required=False)
    search = serializers.CharField(required=False, allow_blank=True)
    status = serializers.ChoiceField(
        choices=FoundItemStatus.choices,
        required=False,
    )


class PublicFoundItemListQuerySerializer(FoundItemListQuerySerializer):
    """공개 목록에서는 사용자가 검색할 보관처를 선택할 수 있다."""

    custody_site = serializers.IntegerField(min_value=1, required=False)

class FoundItemListPagination(PageNumberPagination):
    # 공개·운영자 습득물 목록을 한 페이지에 10건씩 반환한다.

    page_size = 10

    def paginate_queryset(self, queryset, request, view=None):
        # 존재하지 않는 페이지 번호는 FIT-01의 입력 오류로 처리한다.
        try:
            return super().paginate_queryset(queryset, request, view)
        except NotFound as exc:
            raise serializers.ValidationError({
                "page": "존재하지 않는 페이지입니다.",
            }) from exc


class PublicFoundItemListView(ListAPIView):
    # 공개 습득물 목록을 조회한다.

    permission_classes = [AllowAny]
    serializer_class = PublicFoundItemListSerializer
    pagination_class = FoundItemListPagination

    def get_queryset(self):
        # URL에서 전달받은 검색 조건을 검사하고 DB 조회에 쓸 값을 꺼낸다.
        query = PublicFoundItemListQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data.copy()

        # page는 페이지 나누기에 사용하고, search는 아래에서 따로 처리한다.
        filters.pop("page", None)
        search = filters.pop("search", "")

        if "custody_site" in filters:
            filters["custody_site_id"] = filters.pop("custody_site")

        # 공개 상태로 먼저 범위를 좁힌 뒤 사용자가 보낸 조건을 적용한다.
        # 보관처를 함께 조회해 목록의 물품마다 보관처를 다시 조회하지 않게 한다.
        items = FoundItem.objects.select_related("custody_site").filter(
            status__in=[
                FoundItemStatus.STORED,
                FoundItemStatus.WAITING_PICKUP,
            ],
        )
        items = items.filter(**filters)

        if search:
            # 공개 특징, 형태, 습득 장소 중 한 곳에라도 검색어가 있으면 포함한다.
            items = items.filter(
                Q(public_features__icontains=search)
                | Q(shape__icontains=search)
                | Q(found_location__icontains=search)
            )

        # 등록 시각이 같을 때도 순서가 일정하도록 ID까지 정렬한다.
        return items.order_by("-created_at", "-id")


class PublicFoundItemDetailView(RetrieveAPIView):
    # 공개 습득물 상세를 조회한다.

    permission_classes = [AllowAny]
    serializer_class = PublicFoundItemDetailSerializer

    # 공개 가능한 물품을 대상으로만 URL의 물품 ID를 찾는다.
    # 보관처 정보도 함께 조회해 상세 응답을 구성할 때 사용한다.
    queryset = FoundItem.objects.select_related("custody_site").filter(
        status__in=[
            FoundItemStatus.STORED,
            FoundItemStatus.WAITING_PICKUP,
        ],
    )


class OperatorFoundItemDetailView(RetrieveAPIView):
    """FIT-06 담당 보관처의 습득물 한 건을 운영자에게 보여준다."""

    permission_classes = [IsCustodyOperator]
    serializer_class = OperatorFoundItemSerializer

    def get_queryset(self):
        # 운영자의 담당 보관처를 기준으로 조회 가능한 물품을 제한한다.
        # RetrieveAPIView는 이 범위 안에서 URL의 pk에 해당하는 물품을 찾는다.
        return FoundItem.objects.select_related("custody_site").filter(
            custody_site_id=self.request.user.custody_site_id,
        )


class OperatorFoundItemListView(ListAPIView):
    """FIT-05 담당 보관처의 습득물 목록을 운영자에게 보여준다."""

    # 내부 보관 위치와 비공개 특징은 담당 보관처가 있는 활성 운영자만 볼 수 있다.
    permission_classes = [IsCustodyOperator]
    serializer_class = OperatorFoundItemSerializer
    pagination_class = FoundItemListPagination

    def get_queryset(self):
        # URL의 검색 조건을 검사한다. 페이지 번호는 페이지 나누기에서 사용한다.
        query = FoundItemListQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)

        filters = query.validated_data.copy()
        filters.pop("page", None)
        search = filters.pop("search", "")

        # 요청의 보관처 값은 무시하고 운영자의 담당 보관처로만 제한한다.
        # 비활성 보관처의 기존 물품과 반환 완료 물품도 조회할 수 있다.
        items = FoundItem.objects.select_related("custody_site").filter(
            custody_site_id=self.request.user.custody_site_id,
            **filters,
        )

        if search:
            # 공개 특징, 습득 장소, 내부 보관 위치 중 하나라도 검색어를 포함하면 조회한다.
            items = items.filter(
                Q(public_features__icontains=search)
                | Q(found_location__icontains=search)
                | Q(storage_location__icontains=search)
            )

        return items.order_by("-created_at", "-id")