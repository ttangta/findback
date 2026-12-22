from django.urls import path

from .views import (
    LostReportCancelView,
    LostReportDetailView,
    LostReportImageView,
    LostReportListCreateView,
    LostReportMatchView,
    LostReportResolveView,
)


app_name = "lost_reports"

urlpatterns = [
    path("lost-reports/", LostReportListCreateView.as_view(), name="report-list"),
    path("lost-reports/<int:pk>/", LostReportDetailView.as_view(), name="report-detail"),
    path("lost-reports/<int:pk>/matches/", LostReportMatchView.as_view(), name="report-matches"),
    path("lost-reports/<int:pk>/resolve/", LostReportResolveView.as_view(), name="report-resolve"),
    path("lost-reports/<int:pk>/cancel/", LostReportCancelView.as_view(), name="report-cancel"),
    path("lost-reports/<int:pk>/image/", LostReportImageView.as_view(), name="report-image"),
]
