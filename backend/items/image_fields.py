from PIL import Image
from rest_framework import serializers
from rest_framework.exceptions import APIException


class ItemImageTooLarge(APIException):
    # 등록 사진이 제한 용량을 넘었을 때 HTTP 413을 반환한다.

    status_code = 413
    default_detail = "사진은 최대 5MB까지 업로드할 수 있습니다."
    default_code = "FILE_TOO_LARGE"


class UnsupportedItemImageFormat(APIException):
    # 읽을 수 있는 이미지가 허용 목록 밖의 형식이면 HTTP 415를 반환한다.

    status_code = 415
    default_detail = "JPEG, PNG, WebP 형식만 업로드할 수 있습니다."
    default_code = "UNSUPPORTED_MEDIA_TYPE"


class FoundItemImageField(serializers.FileField):
    # 업로드된 습득물 사진의 용량, 실제 형식, 손상 여부를 검사한다.

    MAX_SIZE = 5 * 1024 * 1024
    ALLOWED_FORMATS = {"JPEG", "PNG", "WEBP"}

    def to_internal_value(self, data):
        # DRF의 기본 파일 검사로 업로드된 파일 객체를 받는다.
        uploaded_file = super().to_internal_value(data)

        # 이미지 내용을 읽기 전에 용량을 검사한다.
        if uploaded_file.size > self.MAX_SIZE:
            raise ItemImageTooLarge()

        try:
            # 파일 이름 대신 Pillow가 파일 내용에서 판별한 형식을 사용한다.
            with Image.open(uploaded_file) as image:
                if image.format not in self.ALLOWED_FORMATS:
                    raise UnsupportedItemImageFormat()
                image.verify()

            # verify() 이후 다시 열어 실제 픽셀 데이터가 읽히는지 확인한다.
            uploaded_file.seek(0)
            with Image.open(uploaded_file) as image:
                image.load()

        except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as exc:
            raise serializers.ValidationError(
                "사진을 읽을 수 없습니다. 정상적인 이미지 파일을 올려주세요."
            ) from exc

        finally:
            # 검증에서 읽은 파일을 저장 단계가 처음부터 읽을 수 있게 되돌린다.
            uploaded_file.seek(0)

        return uploaded_file