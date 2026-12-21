import uuid

from django.conf import settings
from django.db import models
from django.contrib.auth.models import AbstractUser

# Create your models here.

# 사용자 역할 정의
# models.TextChoices를 상속받은 열거형(Enum)클래스 = User 모델의 role 필드에 사용할 선택지를 관리하기 위한 보조 클래스
class UserRole(models.TextChoices):
    USER = 'USER', '일반 사용자'
    OPERATOR = 'OPERATOR', '보관처 운영자'

# 사용자 계정 모델
# AbstractUser를 상속하므로 ['username', 'password', 'email', 'is_active', 'is_staff', 'is_superuser', 'date_joined', 'last_login] 등의 필드는 별도록 작성하지 않아도 도미
# 보관처와 사용자의 관계 = CustodySite(1) : User(N) *하나의 보관처에 여러 운영자가 소속될 수 있음
class User(AbstractUser):
    # 사용자 고유 식별자(PK)
    id=models.BigAutoField(primary_key=True)

    # 사용자 역할 (기본값: USER)
    role = models.CharField(
        max_length=20,
        choices=UserRole.choices,
        default=UserRole.USER,
    )

    # 운영자가 소속된 보관처 (FK)
    custody_site = models.ForeignKey(
        'custody.CustodySite',
        # on_delete : 외래 키가 참조하는 대상 객체가 삭제될 때 적용되는 처리 정책
        # CASCADE : 참조하는 User도 함께 삭제
        # PROTECT : 참조하는 User가 존재하면 CustodySite 삭제 차단
        # SET_NULL : User는 유지하고 custody_site를 NULL로 변경
        on_delete=models.PROTECT,
        related_name='users',
        null=True,
        blank=True,
    )

    # Meta Class
    # 모델의 필드가 아닌 모델 자체에 대한 부가적인 설정을 정의하기 위한 내부 클래스
    # 테이블 이름, 기본 정렬 순서, 인덱스, 제약조건 등을 설정할 수 있음
    class Meta:

        # 데이터베이스에 적용할 제약조건 목록
        constraints = [

            # CheckConstraint
            # 데이터가 지정된 조건을 만족하도록 DB 수준에서 강제하는 제약조건
            models.CheckConstraint(
                condition=(

                    # 데이터 저장 시 만족해야 하는 조건식
                    # Q 객체를 통해 조건식을 구성하며 하나의 Q 객체 내부 조건들은 AND로 연결됨
                    models.Q(
                        # 일반 사용자(USER)는 보관처에 소속되지 않아야 함
                        role=UserRole.USER,
                        custody_site__isnull=True,
                    )
                    # OR 연산: 두 조건 중 하나 이상을 만족해야 함
                    |

                    # 운영자(OPERATOR)는 반드시 보관처에 소속되어야 함
                    models.Q(
                        role=UserRole.OPERATOR,
                        custody_site__isnull=False,
                    )
                ),

                # 데이터베이스에 생성되는 제약조건의 이름
                name='user_role_custody_site_check',
            ),
        ]

# 로그인 인증 세션을 관리하는 모델
class AuthSession(models.Model):
    # 인증 세션 고유 식별자 (PK, UUID 자동 생성)
    sid = models.UUIDField(
        primary_key=True,
        default=uuid.uuid4,
        editable=False,
    )

    # 인증 세션을 소유한 사용자 (FK)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name='auth_sessions',
    )

    # 해당 세션의 Refresh Token 고유 식별자
    refresh_jti = models.CharField(
        max_length=255,
        unique=True,
    )

    # 인증 세션 생성 시각 : 로그인 성공 시 자동 기록
    created_at = models.DateTimeField(auto_now_add=True)

    # 인증 세션 만료 시각 : 로그인 성공 시 지정
    expires_at = models.DateTimeField()

    # 인증 세션 폐기 시작 (미폐기 상태: NULL)
    revoked_at = models.DateTimeField(
        null=True,
        blank=True
    )