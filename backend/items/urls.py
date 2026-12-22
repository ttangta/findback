from django.urls import path

from .views import (
    FoundItemImageAnalysisView,
    OperatorFoundItemDetailView,
    OperatorFoundItemListView,
    PublicFoundItemDetailView,
    PublicFoundItemListView,
)

app_name = "items"

urlpatterns = [
    # 공개 습득물 목록
    path("items/", PublicFoundItemListView.as_view(), name="item-list"),

    # 운영자용 AI 이미지 분석
    path("items/analyze-image/", FoundItemImageAnalysisView.as_view(), name="item-analyze-image"),

    # 공개 습득물 상세
    path("items/<int:pk>/", PublicFoundItemDetailView.as_view(), name="item-detail"),

    # 담당 운영자용 습득물 목록
    path(
        "operator/items/",
        OperatorFoundItemListView.as_view(),
        name="operator-item-list",
    ),

    # 담당 운영자용 습득물 상세
    path(
        "operator/items/<int:pk>/",
        OperatorFoundItemDetailView.as_view(),
        name="operator-item-detail",
    ),
]
