from os.path import abspath
from uuid import uuid4

from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.utils import timezone
from django.utils.deconstruct import deconstructible


@deconstructible
class LostReportImageStorage(FileSystemStorage):
    """분실 사진은 공개 미디어와 분리하고 직접 URL을 제공하지 않는다."""

    def __init__(self):
        super().__init__(file_permissions_mode=0o600, directory_permissions_mode=0o700)

    @property
    def base_location(self):
        return str(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self):
        return abspath(self.base_location)

    def url(self, name):
        raise ValueError("분실 사진은 인증된 API를 통해서만 조회할 수 있습니다.")


def lost_report_image_path(instance, filename):
    # 원래 파일명에 개인정보가 포함될 수 있어 임의 이름으로 저장한다.
    return f"lost_reports/{timezone.now():%Y/%m}/{uuid4().hex}"
