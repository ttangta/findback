from django.urls import path

from .views import LostReportCreateView, LostReportImageView


app_name = "lost_reports"

urlpatterns = [
    path("lost-reports/", LostReportCreateView.as_view(), name="report-list"),
    path("lost-reports/<int:pk>/image/", LostReportImageView.as_view(), name="report-image"),
]
