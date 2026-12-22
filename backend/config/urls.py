"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path

from items.views import serve_found_item_photo

urlpatterns = [
    path('admin/', admin.site.urls),

    # Accounts API
    path('findback/v1/', include('accounts.urls')),

    # Item API
    path('findback/v1/', include('items.urls')),
    path('findback/v1/', include('lost_reports.urls')),
    # 개발 환경에서 공개 습득물 사진 경로만 연결한다.
    path('media/found_items/<path:photo_path>', serve_found_item_photo, name='found-item-photo'),
    # Custody API
    path('findback/v1/', include('custody.urls')),
]
