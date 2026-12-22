from django.db import models


class LostReportStatus(models.TextChoices):
    OPEN = "OPEN", "신고 진행 중"
    RESOLVED = "RESOLVED", "해결 완료"
    CANCELED = "CANCELED", "신고 취소"
