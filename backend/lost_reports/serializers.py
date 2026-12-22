from datetime import timezone

from django.db import transaction
from rest_framework import serializers
from rest_framework.reverse import reverse

from common.choices import ItemCategory, ItemColor
from common.image_fields import ItemImageField

from .choices import LostReportStatus
from .models import LostReport


class LostReportListQuerySerializer(serializers.Serializer):
    """분실 신고 목록의 페이지 및 검색 조건을 검증한다."""

    page = serializers.IntegerField(min_value=1, required=False)
    status = serializers.ChoiceField(choices=LostReportStatus.choices, required=False)
    category = serializers.ChoiceField(choices=ItemCategory.choices, required=False)


class LostReportSerializer(serializers.ModelSerializer):
    """등록, 목록 및 상세 응답에 동일한 본인 신고 정보를 반환한다."""

    image = serializers.SerializerMethodField()
    has_active_claim = serializers.SerializerMethodField()
    lost_at = serializers.DateTimeField(default_timezone=timezone.utc, read_only=True)
    created_at = serializers.DateTimeField(default_timezone=timezone.utc, read_only=True)
    updated_at = serializers.DateTimeField(default_timezone=timezone.utc, read_only=True)

    class Meta:
        model = LostReport
        fields = (
            "id", "category", "image", "color", "custom_color", "shape",
            "description", "lost_location", "lost_at", "status",
            "has_active_claim", "created_at", "updated_at",
        )
        read_only_fields = fields

    def get_image(self, report):
        if not report.image:
            return None
        return reverse(
            "lost_reports:report-image",
            args=[report.pk],
            request=self.context.get("request"),
        )

    def get_has_active_claim(self, report):
        # Claim이 통합되면 진행 중인 반환 신청의 존재 여부를 계산한다.
        claims = getattr(report, "claims", None)
        return claims is not None and claims.filter(status__in=["PENDING", "APPROVED"]).exists()


class LostReportWriteSerializer(serializers.ModelSerializer):
    image = ItemImageField(required=False, allow_null=True)
    color = serializers.ChoiceField(
        choices=ItemColor.choices, allow_blank=True, default=ItemColor.UNKNOWN,
    )
    lost_at = serializers.DateTimeField(
        required=False, allow_null=True, default_timezone=timezone.utc,
    )

    class Meta:
        model = LostReport
        fields = (
            "category", "image", "color", "custom_color", "shape",
            "description", "lost_location", "lost_at",
        )

    def validate(self, attrs):
        color = attrs.get("color") or ItemColor.UNKNOWN
        custom_color = attrs.get("custom_color", "").strip()
        if color == ItemColor.OTHER and not custom_color:
            raise serializers.ValidationError({
                "custom_color": "기타를 선택하면 색상명을 입력해야 합니다.",
            })

        # 유효한 값만 저장하고 최소 식별 정보 검사에 사용한다.
        attrs["color"] = color
        attrs["custom_color"] = custom_color if color == ItemColor.OTHER else ""
        if not any((
            attrs.get("image"),
            color != ItemColor.UNKNOWN,
            attrs.get("shape", "").strip(),
            attrs.get("description", "").strip(),
            attrs.get("lost_location", "").strip(),
            attrs.get("lost_at"),
        )):
            raise serializers.ValidationError(
                "카테고리 외 사진, 색상, 형태, 설명, 장소, 시간 중 하나 이상을 입력해주세요."
            )

        return attrs

    def create(self, validated_data):
        photo = validated_data.pop("image", None)
        report = LostReport(**validated_data)
        if photo is not None:
            report.image.save(photo.name, photo, save=False)

        # 사진이 먼저 저장되므로 DB 등록 실패 시 해당 파일을 정리한다.
        try:
            with transaction.atomic():
                report.save(force_insert=True)
        except Exception:
            if report.image:
                report.image.delete(save=False)
            raise

        return report
