from functools import partial

from django.core.exceptions import SuspiciousFileOperation
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.utils.functional import cached_property
from PIL import Image
from rest_framework import serializers, status
from rest_framework.exceptions import NotAuthenticated, NotFound
from rest_framework.generics import GenericAPIView, ListCreateAPIView, RetrieveUpdateAPIView
from rest_framework.pagination import PageNumberPagination
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from common.image_fields import ItemImageField

from .choices import LostReportStatus
from .matching import rank_matches
from .models import LostReport
from .permissions import IsRegularUser
from .serializers import (
    LostReportListQuerySerializer,
    LostReportMatchQuerySerializer,
    LostReportMatchSerializer,
    LostReportSerializer,
    LostReportWriteSerializer,
)
from .services import cancel_report, has_active_claim, resolve_report


def validate_single_photo(request):
    if set(request.FILES) - {"image"} or len(request.FILES.getlist("image")) > 1:
        raise serializers.ValidationError({"image": ["사진 한 장만 업로드할 수 있습니다."]})


class LostReportAPIView(GenericAPIView):
    permission_classes = [IsRegularUser]

    def handle_exception(self, exc):
        response = super().handle_exception(exc)
        # 공통 예외 처리기가 통합되면 이미 변환된 오류 응답을 유지한다.
        if isinstance(response.data, dict) and {"code", "message", "errors"} <= response.data.keys():
            return response

        auth_error = ("AUTHENTICATION_REQUIRED", "로그인이 필요합니다.")
        if not isinstance(exc, NotAuthenticated):
            auth_error = ("INVALID_TOKEN", "유효하지 않은 인증 토큰입니다.")
        contracts = {
            400: ("VALIDATION_ERROR", "입력값을 확인해주세요."),
            401: auth_error,
            403: ("PERMISSION_DENIED", "접근 권한이 없습니다."),
            404: ("RESOURCE_NOT_FOUND", "요청한 리소스를 찾을 수 없습니다."),
            405: ("METHOD_NOT_ALLOWED", "허용되지 않은 요청입니다."),
            413: ("FILE_TOO_LARGE", "사진은 최대 5MB까지 업로드할 수 있습니다."),
            415: ("UNSUPPORTED_MEDIA_TYPE", "지원하지 않는 요청 또는 사진 형식입니다."),
        }
        if response.status_code in contracts:
            code, message = contracts[response.status_code]
            errors = response.data if isinstance(exc, serializers.ValidationError) else {}
            response.data = {"code": code, "message": message, "errors": errors}

        return response


class LostReportPagination(PageNumberPagination):
    page_size = 10

    def paginate_queryset(self, queryset, request, view=None):
        # 존재하지 않는 페이지 번호는 목록의 입력값 오류로 처리한다.
        try:
            return super().paginate_queryset(queryset, request, view)
        except NotFound as exc:
            raise serializers.ValidationError({
                "page": ["존재하지 않는 페이지입니다."],
            }) from exc


class LostReportMatchPagination(LostReportPagination):
    page_size = 3


class LostReportMatchView(LostReportAPIView):
    """MCH-01 본인의 진행 중인 분실 신고에 대한 습득물 후보 추천."""

    serializer_class = LostReportMatchSerializer
    pagination_class = LostReportMatchPagination
    http_method_names = ["get", "head", "options"]

    @cached_property
    def report(self):
        report = get_object_or_404(LostReport, pk=self.kwargs["pk"], user=self.request.user)
        self.check_object_permissions(self.request, report)
        return report

    @cached_property
    def ranked_candidates(self):
        # 응답과 DRF HTML 렌더링에서 동일한 요청의 추천 목록을 재사용한다.
        return rank_matches(self.report)

    def get_queryset(self):
        return self.ranked_candidates

    def get(self, request, pk):
        report = self.report
        if report.status != LostReportStatus.OPEN:
            return Response({
                "code": "INVALID_STATUS_TRANSITION",
                "message": "진행 중인 분실 신고만 후보를 추천받을 수 있습니다.",
                "errors": {},
            }, status=status.HTTP_409_CONFLICT)

        query = LostReportMatchQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)

        candidates = self.get_queryset()
        page = self.paginate_queryset(candidates)
        serializer = self.get_serializer(page, many=True)
        return self.get_paginated_response(serializer.data)


class LostReportListCreateView(LostReportAPIView, ListCreateAPIView):
    """LRT-01 본인 분실 신고 목록 및 LRT-02 분실 신고 등록."""

    serializer_class = LostReportSerializer
    parser_classes = [JSONParser, MultiPartParser]
    pagination_class = LostReportPagination
    http_method_names = ["get", "post", "head", "options"]

    def get_serializer_class(self):
        if self.request.method == "POST":
            return LostReportWriteSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        query = LostReportListQuerySerializer(data=self.request.query_params)
        query.is_valid(raise_exception=True)
        filters = query.validated_data.copy()
        filters.pop("page", None)

        # 본인 신고에 한해 요청된 상태·카테고리를 적용하고 최신순으로 정렬한다.
        return LostReport.objects.filter(user=self.request.user, **filters).order_by(
            "-created_at", "-id",
        )

    def create(self, request, *args, **kwargs):
        validate_single_photo(request)

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report = serializer.save(user=request.user, status=LostReportStatus.OPEN)
        response_serializer = LostReportSerializer(report, context=self.get_serializer_context())
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


class LostReportDetailView(LostReportAPIView, RetrieveUpdateAPIView):
    """LRT-03 본인 분실 신고 상세 조회 및 LRT-04 부분 수정."""

    serializer_class = LostReportSerializer
    parser_classes = [JSONParser, MultiPartParser]
    http_method_names = ["get", "patch", "head", "options"]

    def get_serializer_class(self):
        if self.request.method == "PATCH":
            return LostReportWriteSerializer
        return super().get_serializer_class()

    def get_queryset(self):
        # 타인의 신고와 존재하지 않는 신고는 동일하게 404를 반환한다.
        return LostReport.objects.filter(user=self.request.user)

    def partial_update(self, request, *args, **kwargs):
        new_image_name = None
        storage = None

        try:
            with transaction.atomic():
                # 반환 신청·상태 변경과 동시에 수정되는 일을 방지한다.
                report = get_object_or_404(self.get_queryset().select_for_update(), pk=self.kwargs["pk"])
                self.check_object_permissions(request, report)

                if report.status != LostReportStatus.OPEN:
                    return Response({
                        "code": "INVALID_STATUS_TRANSITION",
                        "message": "진행 중인 분실 신고만 수정할 수 있습니다.",
                        "errors": {},
                    }, status=status.HTTP_409_CONFLICT)

                if has_active_claim(report):
                    return Response({
                        "code": "ACTIVE_CLAIM_EXISTS",
                        "message": "반환 절차가 진행 중인 분실 신고는 수정할 수 없습니다.",
                        "errors": {},
                    }, status=status.HTTP_409_CONFLICT)

                validate_single_photo(request)
                serializer = self.get_serializer(report, data=request.data, partial=True)
                serializer.is_valid(raise_exception=True)

                upload = serializer.validated_data.get("image")
                if upload is not None:
                    old_image_name = report.image.name
                    storage = report.image.storage
                    report.image.save(upload.name, upload, save=False)
                    new_image_name = report.image.name
                    # 이미 저장한 파일 이름을 사용해 새 사진을 중복 저장하지 않는다.
                    report = serializer.save(image=new_image_name)

                    if old_image_name and old_image_name != new_image_name:
                        # DB 반영에 성공한 뒤에만 기존 사진을 정리한다.
                        transaction.on_commit(partial(storage.delete, old_image_name), robust=True)
                elif serializer.validated_data:
                    report = serializer.save()
        except Exception:
            if new_image_name is not None:
                storage.delete(new_image_name)
            raise

        response_serializer = LostReportSerializer(report, context=self.get_serializer_context())
        return Response(response_serializer.data, status=status.HTTP_200_OK)


class LostReportCloseView(LostReportAPIView):
    """본인 신고의 직접 종료 및 취소에 공통으로 적용되는 처리."""

    serializer_class = LostReportSerializer
    http_method_names = ["post", "options"]

    def transition(self, report):
        raise NotImplementedError

    def post(self, request, pk):
        with transaction.atomic():
            # 본인 신고 행을 잠근 뒤 상태와 진행 중 반환 신청을 검증한다.
            report = get_object_or_404(LostReport.objects.select_for_update(), pk=pk, user=request.user)
            self.check_object_permissions(request, report)

            # 이미 요청한 상태라면 수정 시각이나 신고 내용을 변경하지 않는다.
            if report.status == self.target_status:
                return Response(self.get_serializer(report).data, status=status.HTTP_200_OK)

            if report.status != LostReportStatus.OPEN:
                return Response({
                    "code": "INVALID_STATUS_TRANSITION",
                    "message": f"진행 중인 분실 신고만 {self.action}할 수 있습니다.",
                    "errors": {},
                }, status=status.HTTP_409_CONFLICT)

            if has_active_claim(report):
                return Response({
                    "code": "ACTIVE_CLAIM_EXISTS",
                    "message": f"반환 절차가 진행 중인 분실 신고는 {self.action}할 수 없습니다.",
                    "errors": {},
                }, status=status.HTTP_409_CONFLICT)

            report = self.transition(report)

        return Response(self.get_serializer(report).data, status=status.HTTP_200_OK)


class LostReportResolveView(LostReportCloseView):
    """LRT-05 분실물 자체 발견에 따른 신고 종료."""

    target_status = LostReportStatus.RESOLVED
    action = "종료"

    def transition(self, report):
        return resolve_report(report)


class LostReportCancelView(LostReportCloseView):
    """LRT-06 분실 신고 취소."""

    target_status = LostReportStatus.CANCELED
    action = "취소"

    def transition(self, report):
        return cancel_report(report)


class LostReportImageView(LostReportAPIView):
    """신고 본인에게만 보호된 사진 파일을 전달한다."""

    http_method_names = ["get", "head", "options"]

    def get(self, request, pk):
        report = get_object_or_404(LostReport, pk=pk, user=request.user)
        if not report.image:
            raise Http404

        photo = None
        try:
            photo = report.image.storage.open(report.image.name, "rb")
            with Image.open(photo) as image:
                if image.format not in ItemImageField.ALLOWED_FORMATS:
                    raise Http404
                content_type = Image.MIME[image.format]
            photo.seek(0)
        except (
            Http404, SuspiciousFileOperation, OSError, SyntaxError, ValueError,
            Image.DecompressionBombError,
        ) as exc:
            if photo is not None:
                photo.close()
            raise Http404 from exc

        response = FileResponse(photo, content_type=content_type)
        response["Cache-Control"] = "private, no-store"
        response["X-Content-Type-Options"] = "nosniff"
        return response
