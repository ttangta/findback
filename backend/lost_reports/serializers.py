from datetime import timezone

from django.db import transaction
from rest_framework import serializers
from rest_framework.reverse import reverse

from common.choices import ItemCategory, ItemColor
from common.image_fields import ItemImageField
from items.serializers import PublicFoundItemListSerializer

from .choices import LostReportStatus
from .models import LostReport
from .services import has_active_claim


class LostReportListQuerySerializer(serializers.Serializer):
    """분실 신고 목록의 페이지 및 검색 조건을 검증한다."""

    page = serializers.IntegerField(min_value=1, required=False)
    status = serializers.ChoiceField(choices=LostReportStatus.choices, required=False)
    category = serializers.ChoiceField(choices=ItemCategory.choices, required=False)


class LostReportMatchQuerySerializer(serializers.Serializer):
    """추천 목록의 페이지 번호를 검증한다."""

    page = serializers.IntegerField(min_value=1, required=False)


class LostReportMatchSerializer(PublicFoundItemListSerializer):
    """공개 습득물 정보에 추천 점수와 사유를 포함한다."""

    found_item_id = serializers.IntegerField(source="pk", read_only=True)
    lost_report_id = serializers.IntegerField(read_only=True)
    match_score = serializers.FloatField(read_only=True)
    match_reasons = serializers.ListField(child=serializers.CharField(), read_only=True)
    found_at = serializers.DateTimeField(default_timezone=timezone.utc, read_only=True)

    class Meta(PublicFoundItemListSerializer.Meta):
        fields = tuple(field for field in PublicFoundItemListSerializer.Meta.fields if field != "id") + (
            "found_item_id", "lost_report_id", "match_score", "match_reasons",
        )
        read_only_fields = fields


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
        return has_active_claim(report)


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
        instance = self.instance

        # 수정에서는 생략된 입력을 기존 신고의 값과 합쳐 검증한다.
        def merged_value(field, default=None):
            return attrs.get(field, getattr(instance, field, default))

        if instance is not None and "image" in attrs and attrs["image"] is None:
            raise serializers.ValidationError({
                "image": ["사진을 교체하려면 새 사진을 첨부해주세요."],
            })

        color = merged_value("color", ItemColor.UNKNOWN) or ItemColor.UNKNOWN
        custom_color = merged_value("custom_color", "").strip()
        if color == ItemColor.OTHER and not custom_color:
            raise serializers.ValidationError({
                "custom_color": ["기타를 선택하면 색상명을 입력해야 합니다."],
            })

        # 색상을 새로 지정하거나 수정하는 경우에만 색상 관련 값을 정리한다.
        if instance is None or "color" in attrs or "custom_color" in attrs:
            attrs["color"] = color
            attrs["custom_color"] = custom_color if color == ItemColor.OTHER else ""

        if not any((
            merged_value("image"),
            color != ItemColor.UNKNOWN,
            merged_value("shape", "").strip(),
            merged_value("description", "").strip(),
            merged_value("lost_location", "").strip(),
            merged_value("lost_at"),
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
