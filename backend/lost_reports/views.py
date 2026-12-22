from django.core.exceptions import SuspiciousFileOperation
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from PIL import Image
from rest_framework import serializers, status
from rest_framework.exceptions import NotAuthenticated
from rest_framework.generics import CreateAPIView, GenericAPIView
from rest_framework.parsers import JSONParser, MultiPartParser
from rest_framework.response import Response

from common.image_fields import ItemImageField

from .authentication import SessionJWTAuthentication
from .choices import LostReportStatus
from .models import LostReport
from .permissions import IsRegularUser
from .serializers import LostReportSerializer, LostReportWriteSerializer


class LostReportAPIView(GenericAPIView):
    authentication_classes = [SessionJWTAuthentication]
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


class LostReportCreateView(LostReportAPIView, CreateAPIView):
    """LRT-02 분실 신고 등록."""

    serializer_class = LostReportWriteSerializer
    parser_classes = [JSONParser, MultiPartParser]
    http_method_names = ["post", "options"]

    def create(self, request, *args, **kwargs):
        if set(request.FILES) - {"image"} or len(request.FILES.getlist("image")) > 1:
            raise serializers.ValidationError({"image": ["사진 한 장만 업로드할 수 있습니다."]})

        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        report = serializer.save(user=request.user, status=LostReportStatus.OPEN)
        response_serializer = LostReportSerializer(report, context=self.get_serializer_context())
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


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
