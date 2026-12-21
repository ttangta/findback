from django.conf import settings
from django.db import models

from common.choices import ItemCategory, ItemColor

from .choices import FoundItemStatus


class FoundItem(models.Model):
    id = models.BigAutoField(primary_key=True)

    # registerd_by -> 등록한 운영자
    registered_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="registered_items",
    )
    # custody_site -> 물건이 실제로 보관된 장소
    custody_site = models.ForeignKey(
        "custody.CustodySite",
        on_delete=models.PROTECT,
        related_name="found_items",
    )

    category = models.CharField(max_length=20, choices=ItemCategory.choices)
    image = models.ImageField(upload_to="found_items/%Y/%m/", blank=True)
    color = models.CharField(
        max_length=50,
        choices=ItemColor.choices,
        default=ItemColor.UNKNOWN,
    )
    custom_color = models.CharField(max_length=50, blank=True)
    shape = models.CharField(max_length=100, blank=True)
    public_features = models.TextField(blank=True)
    private_features = models.TextField()

    found_location = models.CharField(max_length=255)
    found_at = models.DateTimeField()
    storage_location = models.CharField(max_length=100)
    status = models.CharField(
        max_length=20,
        choices=FoundItemStatus.choices,
        default=FoundItemStatus.STORED,
    )

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)