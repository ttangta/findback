from django.conf import settings
from django.db import models

from common.choices import ItemCategory, ItemColor

from .choices import LostReportStatus
from .storage import LostReportImageStorage, lost_report_image_path


class LostReport(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="lost_reports",
    )

    category = models.CharField(max_length=20, choices=ItemCategory.choices)
    image = models.ImageField(
        upload_to=lost_report_image_path,
        storage=LostReportImageStorage(),
        blank=True,
    )
    color = models.CharField(
        max_length=50,
        choices=ItemColor.choices,
        default=ItemColor.UNKNOWN,
    )
    custom_color = models.CharField(max_length=50, blank=True)
    shape = models.CharField(max_length=100, blank=True)
    description = models.TextField(blank=True)
    lost_location = models.CharField(max_length=255, blank=True)
    lost_at = models.DateTimeField(null=True, blank=True)

    status = models.CharField(
        max_length=20,
        choices=LostReportStatus.choices,
        default=LostReportStatus.OPEN,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        indexes = [
            models.Index(fields=["user", "status"], name="lost_report_user_status_idx"),
        ]
