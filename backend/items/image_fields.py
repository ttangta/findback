from common.image_fields import (
    ItemImageField,
    ItemImageTooLarge,
    UnsupportedItemImageFormat,
)


# 습득물 등록 및 AI 분석에서도 공통 사진 검증을 동일하게 사용한다.
FoundItemImageField = ItemImageField
