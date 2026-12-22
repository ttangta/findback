from rest_framework import status
from rest_framework.response import Response
from rest_framework.generics import (
    CreateAPIView,
    RetrieveAPIView,
)
from rest_framework.permissions import (
    AllowAny,
    IsAuthenticated,
)
from rest_framework_simplejwt.views import (
    TokenObtainPairView,
    TokenRefreshView,
    TokenBlacklistView,
)
from django.shortcuts import render

from .serializers import (
    SignupSerializer,
    LoginSerializer,
    SessionTokenRefreshSerializer,
    LogoutSerializer,
    MeSerializer,
)
# Create your views here.


# Django에서 View 구현하는 방법
## 1. FBV (Function-Based View): 함수 기반 뷰

## 2. CBV(Class-Based View) : 클래스 기반 뷰

## 두 방식 모두 클라이언트의 HTTP 요청을 처리하고 응답을 반환한다는 목적은 동일. 차이는 "요청을 처리하는 로직을 구성하고 재사용하는 방식"

# CreateAPIView
## DRF에서 리소스 생성 기능을 제공하는 Generic View 클래스
## 별도의 `post()` 메서드를 정의하지 않아도 POST 요청에 대한 데이터 검증, 객체 생성, 응답 반환 과정이 구현되어 있음
class SignupView(CreateAPIView):

    # 회원가입 요청 데이터 검증 및 사용자 생성에 사용할 Serializer 지정
    serializer_class = SignupSerializer

    # 인증되지 않은 사용자도 접근 허용
    permission_classes = [AllowAny]

    # 회원가입 API에서 인증 절차를 수행하지 않음
    authentication_classes = []


class LoginView(TokenObtainPairView):

    serializer_class = LoginSerializer

# Access Token 재발급 view
class SessionTokenRefreshView(TokenRefreshView):

    serializer_class = SessionTokenRefreshSerializer

# 즉시 로그아웃 View
class LogoutView(TokenBlacklistView):

    serializer_class = LogoutSerializer

    def post(self, request, *args, **kwargs):

        # 부모 클래스의 토큰 검증 및 Serializer 실행
        super().post(request, *args, **kwargs)

        # 로그아웃 성공 시 204 응답
        return Response(
            status=status.HTTP_204_NO_CONTENT,
        )

# 내 정보 조회 View
class MeView(RetrieveAPIView):

    serializer_class = MeSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        user = self.request.user

        self.check_object_permissions(self.request, user)

        return user