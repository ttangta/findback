from django.db import models


class FoundItemStatus(models.TextChoices):
    STORED = "STORED", "보관 중"
    WAITING_PICKUP = "WAITING_PICKUP", "수령 대기"
    RETURNED = "RETURNED", "반환 완료"