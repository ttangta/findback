from datetime import timezone

from rest_framework import serializers

from .models import CustodySite

# 공개 조회용
class CustodySiteSerializer(serializers.ModelSerializer):

    class Meta:
        model = CustodySite
        fields = (
            'id',
            'name',
            'address',
            'phone',
            'is_active',
        )
        read_only_fields = fields

# 관리자 등록, 수정 및 상세 조회용
class CustodySiteAdminSerializer(serializers.ModelSerializer):

    created_at = serializers.DateTimeField(
        read_only=True,
        default_timezone=timezone.utc,
    )

    updated_at = serializers.DateTimeField(
        read_only=True,
        default_timezone=timezone.utc,
    )

    class Meta:
        model = CustodySite
        fields = (
            'id',
            'name',
            'address',
            'phone',
            'is_active',
            'created_at',
            'updated_at',
        )

        read_only_fields = (
            'id',
            'is_active',
            'created_at',
            'updated_at',
        )

    def validate(self, attrs):
        if self.instance is not None and 'is_active' in self.initial_data:
            raise serializers.ValidationError({
                'is_active': '활성화 또는 비활성화 API를 사용해주세요.',
            })

        return attrs