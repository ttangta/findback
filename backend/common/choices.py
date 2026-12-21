from django.db import models


class ItemCategory(models.TextChoices):
    # "UMBRELLA"는 DB에 저장하고 API에서 주고 받을 값, "우산"은 화면에 표시할 이름
    UMBRELLA = "UMBRELLA", "우산"
    TUMBLER = "TUMBLER", "텀블러"
    POUCH = "POUCH", "파우치"
    OTHER = "OTHER", "기타"


class ItemColor(models.TextChoices):
    BLACK = "BLACK", "검정"
    WHITE = "WHITE", "흰색"
    GRAY = "GRAY", "회색"
    RED = "RED", "빨강"
    ORANGE = "ORANGE", "주황"
    YELLOW = "YELLOW", "노랑"
    GREEN = "GREEN", "초록"
    BLUE = "BLUE", "파랑"
    PURPLE = "PURPLE", "보라"
    PINK = "PINK", "분홍"
    BROWN = "BROWN", "갈색"
    BEIGE = "BEIGE", "베이지"
    MULTICOLOR = "MULTICOLOR", "여러 색"
    OTHER = "OTHER", "기타" # OTHER은 기본 목록에 없는 색을 직접 입력할 때 사용.
    UNKNOWN = "UNKNOWN", "모름" # UNKNOWN은 색을 모르거나 선택하지 않았을 때 사용. (FoundItem의 기본 색상)
    