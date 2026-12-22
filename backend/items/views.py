from pathlib import Path

from django.conf import settings
from django.core.exceptions import SuspiciousFileOperation
from django.db import transaction
from django.db.models import Q
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils._os import safe_join
from django.views.decorators.http import require_safe
from PIL import Image
from rest_framework import serializers, status
from rest_framework.exceptions import NotFound
from rest_framework.generics import (
    GenericAPIView,
    ListAPIView,
    ListCreateAPIView,
    RetrieveAPIView,
    RetrieveUpdateAPIView,
)
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from common.choices import ItemCategory, ItemColor
from custody.models import CustodySite

from .choices import FoundItemStatus
from .image_analysis import ImageAnalysisUnavailable, analyze_found_item_image
from .image_fields import FoundItemImageField
from .models import FoundItem
from .serializers import (
    FoundItemImageAnalysisRequestSerializer,
    FoundItemImageAnalysisResultSerializer,
    FoundItemWriteSerializer,
    OperatorFoundItemSerializer,
    PublicFoundItemDetailSerializer,
    PublicFoundItemListSerializer,
)

from .permissions import IsCustodyOperator


@require_safe
def serve_found_item_photo(request, photo_path):
    # 개발 서버에서만 공개 습득물 사진을 직접 제공한다.
    if not settings.DEBUG:
        raise Http404

    try:
        # 다른 업무 사진이나 상위 폴더의 파일에 접근할 수 없도록 경로를 제한한다.
        root = (Path(settings.MEDIA_ROOT) / "found_items").resolve()
        photo = Path(safe_join(root, photo_path)).resolve()
        if not photo.is_relative_to(root) or not photo.is_file():
            raise Http404

        # 업로드 때 검증한 실제 이미지 형식으로 응답 Content-Type을 지정한다.
        # 확장자가 실제 사진 형식과 달라도 이미지 응답으로 안전하게 제공한다.
        with Image.open(photo) as image:
            if image.format not in FoundItemImageField.ALLOWED_FORMATS:
                raise Http404
            content_type = Image.MIME[image.format]

        return FileResponse(photo.open("rb"), content_type=content_type)
    except (
        SuspiciousFileOperation, OSError, SyntaxError, ValueError, RuntimeError, Image.DecompressionBombError,
    ) as exc:
        raise Http404 from exc


class FoundItemImageAnalysisThrottle(UserRateThrottle):
    # 다른 API와 별도로 로그인한 운영자마다 AI 분석 호출 횟수를 제한한다.
    scope = "found_item_image_analysis"

    def get_rate(self):
        return settings.GMS_IMAGE_RATE


class FoundItemImageAnalysisView(GenericAPIView):
    """MCH-02 운영자가 사진을 분석해 습득물 등록 폼의 입력값을 제안받는다."""

    permission_classes = [IsCustodyOperator]
    parser_classes = [MultiPartParser]
    throttle_classes = [FoundItemImageAnalysisThrottle]
    serializer_class = FoundItemImageAnalysisRequestSerializer
    http_method_names = ["post", "options"]

    def post(self, request, *args, **kwargs):
        # multipart 요청에서 동일한 필드로 여러 파일을 보내는 경우도 거절한다.
        if set(request.FILES) - {"image"} or len(request.FILES.getlist("image")) > 1:
            raise serializers.ValidationError({"image": ["사진 한 장만 업로드할 수 있습니다."]})
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # AI 결과는 등록 폼 제안용으로만 검증하며 물품이나 사진을 저장하지 않는다.
        result = analyze_found_item_image(serializer.validated_data["image"])
        result_serializer = FoundItemImageAnalysisResultSerializer(data=result)
        if not result_serializer.is_valid():
            raise ImageAnalysisUnavailable()
        return Response(result_serializer.data, status=status.HTTP_200_OK)

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        # 공통 예외 처리기 연동 전에도 MCH-02 개별 오류를 명세의 응답 형식으로 반환한다.
        if isinstance(response.data, dict) and {"code", "message", "errors"} <= response.data.keys():
            return response
        contracts = {
            status.HTTP_400_BAD_REQUEST: ("VALIDATION_ERROR", "입력값을 확인해주세요."),
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE: (
                "FILE_TOO_LARGE", "사진은 최대 5MB까지 업로드할 수 있습니다.",
            ),
            status.HTTP_415_UNSUPPORTED_MEDIA_TYPE: (
                "UNSUPPORTED_MEDIA_TYPE", "JPEG, PNG, WebP 사진을 multipart/form-data 형식으로 업로드해 주세요.",
            ),
            status.HTTP_429_TOO_MANY_REQUESTS: (
                "RATE_LIMIT_EXCEEDED", "AI 이미지 분석 호출 제한을 초과했습니다. 잠시 후 다시 시도해 주세요.",
            ),
            status.HTTP_503_SERVICE_UNAVAILABLE: (
                "AI_SERVICE_UNAVAILABLE", "AI 이미지 분석 서비스를 사용할 수 없습니다. 직접 입력해 주세요.",
            ),
        }
        if response.status_code in contracts:
            code, message = contracts[response.status_code]
            errors = {}
            if isinstance(exc, serializers.ValidationError) and isinstance(response.data, dict):
                errors = response.data
            response.data = {"code": code, "message": message, "errors": errors}
        return response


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


class PublicFoundItemListView(ListCreateAPIView):
    # FIT-01 공개 목록 조회와 FIT-03 운영자 등록이 같은 URL을 사용한다.

    permission_classes = [AllowAny]
    serializer_class = PublicFoundItemListSerializer
    pagination_class = FoundItemListPagination

    def get_permissions(self):
        # GET은 공개하고 POST는 담당 보관처가 배정된 활성 운영자에게 허용한다.
        if self.request.method == "POST":
            return [IsCustodyOperator()]
        return super().get_permissions()

    def get_serializer_class(self):
        # 등록 요청은 쓰기 Serializer로 검증하고 목록은 공개 Serializer로 응답한다.
        if self.request.method == "POST":
            return FoundItemWriteSerializer
        return super().get_serializer_class()

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        # 등록과 보관처 비활성화가 동시에 진행되지 않도록 보관처 행을 잠근다.
        with transaction.atomic():
            custody_site = CustodySite.objects.select_for_update().get(
                pk=request.user.custody_site_id,
            )
            if not custody_site.is_active:
                return Response(
                    {
                        "code": "CUSTODY_SITE_INACTIVE",
                        "message": "비활성 보관처에는 새 습득물을 등록할 수 없습니다.",
                        "errors": {},
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            # 등록자와 보관처는 로그인한 운영자를 기준으로 지정한다.
            # 새 물품의 상태는 서버에서 STORED로 설정한다.
            item = serializer.save(
                registered_by=request.user,
                custody_site=custody_site,
                status=FoundItemStatus.STORED,
            )

        # 등록 성공 응답에는 운영자 업무에 필요한 비공개 정보도 함께 포함한다.
        response_serializer = OperatorFoundItemSerializer(
            item,
            context=self.get_serializer_context(),
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)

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


class PublicFoundItemDetailView(RetrieveUpdateAPIView):
    # FIT-02 공개 상세 조회와 FIT-04 운영자 부분 수정이 같은 URL을 사용한다.

    permission_classes = [AllowAny]
    serializer_class = PublicFoundItemDetailSerializer
    http_method_names = ["get", "patch", "head", "options"]

    def get_permissions(self):
        # 상세 조회는 공개하고 부분 수정은 담당 보관처가 있는 활성 운영자에게 허용한다.
        if self.request.method == "PATCH":
            return [IsCustodyOperator()]
        return super().get_permissions()

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return FoundItemWriteSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        items = FoundItem.objects.select_related("custody_site")
        if self.request.method == "PATCH":
            # 타 보관처의 물품은 404로 처리하고 담당 물품은 모든 상태에서 찾아 검사한다.
            # 비활성 보관처의 기존 물품도 수정 대상에 포함한다.
            return items.filter(custody_site_id=self.request.user.custody_site_id)

        # 공개 상세에서는 보관 중이거나 수령 대기인 물품만 조회한다.
        return items.filter(
            status__in=[
                FoundItemStatus.STORED,
                FoundItemStatus.WAITING_PICKUP,
            ],
        )

    def partial_update(self, request, *args, **kwargs):
        # 상태 확인부터 저장까지 물품 행을 잠가 동시 상태 변경과의 충돌을 방지한다.
        with transaction.atomic():
            item = get_object_or_404(
                self.get_queryset().select_for_update(of=("self",)),
                pk=self.kwargs["pk"],
            )
            self.check_object_permissions(request, item)

            if item.status == FoundItemStatus.RETURNED:
                return Response(
                    {
                        "code": "INVALID_STATUS_TRANSITION",
                        "message": "반환 완료된 습득물은 수정할 수 없습니다.",
                        "errors": {},
                    },
                    status=status.HTTP_409_CONFLICT,
                )

            # 요청에 포함된 등록 입력 필드만 검증하고 기존 값은 유지한다.
            serializer = self.get_serializer(item, data=request.data, partial=True)
            serializer.is_valid(raise_exception=True)

            # 수령 대기 중이거나 진행 중인 반환 신청이 있으면 보관 위치만 수정한다.
            if set(serializer.validated_data) - {"storage_location"}:
                # Claim 모델이 통합되면 DB 명세의 claims 역참조로 진행 중 신청을 조회한다.
                claims = getattr(item, "claims", None)
                has_active_claim = claims is not None and claims.filter(
                    status__in=["PENDING", "APPROVED"],
                ).exists()
                if item.status == FoundItemStatus.WAITING_PICKUP or has_active_claim:
                    return Response(
                        {
                            "code": "ACTIVE_CLAIM_EXISTS",
                            "message": "반환 절차가 진행 중인 습득물은 보관 위치만 수정할 수 있습니다.",
                            "errors": {},
                        },
                        status=status.HTTP_409_CONFLICT,
                    )

            item = serializer.save()

        # 수정 성공 응답은 운영자 상세와 동일한 형식으로 반환한다.
        response_serializer = OperatorFoundItemSerializer(
            item,
            context=self.get_serializer_context(),
        )
        return Response(response_serializer.data, status=status.HTTP_200_OK)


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