
"""
Serializer는 FoundItem을 공개 목록 API에 보낼 데이터 형태로 바꿔줌.
습득물 조회 응답과 등록 요청의 데이터 형식을 정의한다.

공개 조회에서는 분실자가 물건을 찾는 데 필요한 정보만 응답한다.
운영자 조회에서는 반환 확인과 보관에 필요한 정보를 함께 제공한다.
등록에서는 운영자가 입력한 값을 검증하고 저장에 사용할 형태로 정리한다.

"""

from rest_framework import serializers
from .models import FoundItem
from common.choices import ItemCategory, ItemColor
from .image_fields import FoundItemImageField

# 공개 목록에 넣을 보관처의 기본 정보 작성
# 예시: {"id": 1, "name": "중앙 분실물 센터", "is_active": true}
# 이 형식은 공개 목록과 운영자 목록·상세에서 공유한다
class PublicCustodySiteSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    name = serializers.CharField()
    is_active = serializers.BooleanField()

# FoundItem 한 건을 공개 목록의 물품 카드에 필요한 데이터로 변환
# 목록 API의 results 안에 들어가는 물품 한 건의 형식이다.
# 조회할 물품의 범위와 페이지 처리는 뷰에서 담당한다.
class PublicFoundItemListSerializer(serializers.ModelSerializer):
    custody_site = PublicCustodySiteSerializer(read_only=True) # FoundItem에 연결된 보관처를 읽고, ID·이름·활성 여부를 하위 객체로 보여준다.

    class Meta:
    # FoundItem 모델을 기준으로 Serializer 필드 구성
        model = FoundItem
         
        # 익명 사용자도 보는 응답이므로 공개할 필드를 명시한다.
        # 등록자, 비공개 확인 특징, 내부 보관 위치는 운영자 응답에서만 제공한다.
        fields = (
            "id",
            "category",
            "image",
            "color",
            "custom_color",
            "shape",
            "public_features",
            "found_location",
            "found_at",
            "status",
            "custody_site",
        )

# [공개 습득물 상세 Serializer]
# (PublicCustodySiteDetailSerializer, PublicFoundItemDetailSerializer)

# 공개 습득물 상세에서 수령 장소를 안내할 보관처 정보를 구성한다
# 기본 보관처 정보인 id·name·is_active에 주소와 연락처를 더한다.
class PublicCustodySiteDetailSerializer(PublicCustodySiteSerializer):
    address = serializers.CharField(read_only=True)
    phone = serializers.CharField(read_only=True)

# 공개 상세에서 습득물 한 건의 전체 응답을 구성한다.
# 물품의 공개 필드는 부모 클래스에서 가져오고,
# custody_site는 주소와 연락처를 포함하는 상세 형식으로 덮어쓴다.
class PublicFoundItemDetailSerializer(PublicFoundItemListSerializer):
    custody_site = PublicCustodySiteDetailSerializer(read_only=True)


# 운영자 목록·상세에 사용할 습득물 응답을 구성한다.
# 등록·수정 성공 응답에도 같은 형식을 사용한다.
# 뷰에서 요청자가 해당 물품의 담당 보관처 운영자인지 확인한 뒤 사용한다.
class OperatorFoundItemSerializer(PublicFoundItemListSerializer):
    class Meta(PublicFoundItemListSerializer.Meta):
        
        # 기본 물품 정보에 반환 확인과 보관 업무에 필요한 필드를 추가한다.
        # private_features는 소유자 확인용, storage_location은 내부 보관함 확인용이다.
        fields = PublicFoundItemListSerializer.Meta.fields + (
            "registered_by",
            "private_features",
            "storage_location",
            "created_at",
            "updated_at",
        )
        read_only_fields = fields


# 운영자의 습득물 등록 및 부분 수정 요청을 검증한다.
# 허용된 색상 값만 받고, 색상을 생략하면 UNKNOWN을 사용한다.
# 폼에서 빈 문자열이 넘어온 경우에는 validate()에서 UNKNOWN으로 정리한다.
class FoundItemWriteSerializer(serializers.ModelSerializer):
    image = FoundItemImageField(required=False)
    color = serializers.ChoiceField(
        choices=ItemColor.choices,
        allow_blank=True,
        default=ItemColor.UNKNOWN,
    )

    class Meta:
        model = FoundItem
        # 운영자가 등록 폼에서 입력하는 필드를 정의한다.
        # 등록자와 보관처는 뷰에서 로그인한 운영자 정보로 지정한다.
        # 새 물품의 상태는 FoundItem 모델 기본값인 STORED를 사용한다.
        fields = (
            "category",
            "image",
            "color",
            "custom_color",
            "shape",
            "public_features",
            "private_features",
            "found_location",
            "found_at",
            "storage_location",
        )

    def validate(self, attrs):
    # 부분 수정에서는 요청값과 기존값을 합쳐 색상 조건을 검사한다.
        item = self.instance

        # 보관 위치처럼 색상과 관계없는 필드만 수정하면 색상값은 그대로 둔다.
        if item is not None and "color" not in attrs and "custom_color" not in attrs:
            return attrs

        # 등록은 기본값부터 시작하고, 수정은 생략된 필드에 기존 물품의 값을 사용한다.
        previous_color = item.color if item is not None else ItemColor.UNKNOWN
        previous_custom_color = item.custom_color if item is not None else ""

        color = attrs.get("color", previous_color) or ItemColor.UNKNOWN
        custom_color = attrs.get("custom_color", previous_custom_color).strip()

        if color == ItemColor.OTHER and not custom_color:
            raise serializers.ValidationError({
                "custom_color": "기타를 선택하면 색상명을 입력해야 합니다.",
            })

        # 기타 색상에서 기본 색상으로 바뀌면 이전에 등록된 기타 색상명을 지운다.
        attrs["color"] = color
        attrs["custom_color"] = custom_color if color == ItemColor.OTHER else ""
        return attrs


class FoundItemImageAnalysisRequestSerializer(serializers.Serializer):
    # 분석 요청에서는 사진 한 장이 필수이며 등록과 동일한 사진 검증을 사용한다.
    image = FoundItemImageField(required=True)


class FoundItemImageAnalysisResultSerializer(serializers.Serializer):
    # AI 결과 중 등록 폼에 제안할 다섯 개의 공개 필드만 검증하고 반환한다.
    category = serializers.ChoiceField(choices=ItemCategory.choices)
    color = serializers.ChoiceField(choices=ItemColor.choices)
    custom_color = serializers.CharField(max_length=50, allow_blank=True)
    shape = serializers.CharField(max_length=100, allow_blank=True)
    public_features = serializers.CharField(allow_blank=True)

    def validate(self, attrs):
        if attrs["color"] == ItemColor.OTHER:
            if not attrs["custom_color"]:
                raise serializers.ValidationError({
                    "custom_color": "기타 색상은 직접 입력할 색상명이 필요합니다.",
                })
        else:
            attrs["custom_color"] = ""
        return attrs
