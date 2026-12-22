from django.urls import path

from .views import SignupView, LoginView

app_name = 'accounts'

urlpatterns = [
    # CBV를 URL에서 호출할 수 있는 View callable로 변환
    path('auth/signup/', SignupView.as_view(), name='signup'),
    path('auth/login/', LoginView.as_view(), name='login'),
]