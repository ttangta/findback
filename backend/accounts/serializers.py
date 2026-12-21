from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError

from rest_framework import serializers

from .models import UserRole

User = get_user_model()

class SignupSerializer(serializers.ModelSerializer):

    password = serializers.CharField(
        write_only=True,
        required=True,
        trim_whitespace=False,
    )

    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        trim_whitespace=False,
    )

    class Meta:
        model = User

        fields = (
            'id',
            'username',
            'password',
            'password_confirm',
            'email',
            'role',
            'is_superuser',
            'custody_site',
        )

        read_only_fields = (
            'id',
            'role',
            'is_superuser',
            'custody_site',
        )

        extra_kwargs = {
            'email': {
                'required': False,
                'allow_blank': True,
            },
        }

    def validate(self, attrs):

        # 비밀번호와 비밀번호 확인 값 비교
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({
                'password_confirm': '비밀번호가 일치하지 않습니다.'
            })

        # 비밀번호 유효성 검증에 사용할 임시 User 인스턴스
        user = User(
            username=attrs['username'],
            email=attrs.get('email', ''),
        )

        # Django 비밀번호 유효성 검증 정책 적용
        try:
            validate_password(
                password=attrs['password'],
                user=user,
            )
        except DjangoValidationError as exc:
            raise serializers.ValidationError({
                'password': exc.messages,
            })

        return attrs

    def create(self, validated_data):

        # DB에 저장하지 않는 비밀번호 확인 필드 제거
        validated_data.pop('password_confirm')

        # 일반 사용자 계정 생성 및 비밀번호 해싱
        user = User.objects.create_user(
            **validated_data,
            role=UserRole.USER,
            custody_site=None,
            is_staff=False,
            is_superuser=False,
        )

        return user