from datetime import timedelta
from difflib import SequenceMatcher

from common.choices import ItemColor
from items.choices import FoundItemStatus
from items.models import FoundItem


def normalize_text(value):
    """공백과 대소문자 차이 때문에 일치하는 정보의 점수가 낮아지지 않게 한다."""

    return "".join((value or "").split()).casefold()


def color_score(report, item):
    color = report.color
    if color not in ItemColor.values or color == ItemColor.UNKNOWN or color != item.color:
        return 0

    if color == ItemColor.OTHER:
        custom_color = normalize_text(report.custom_color)
        if not custom_color or custom_color != normalize_text(item.custom_color):
            return 0

    return 30


def text_match(left, right, weight, label):
    left = normalize_text(left)
    right = normalize_text(right)
    if not left or not right:
        return 0, ""

    ratio = SequenceMatcher(None, left, right, autojunk=False).ratio()
    reason = f"{label} 일치" if ratio == 1 else f"{label} 유사"
    return ratio * weight, reason


def time_match(lost_at, found_at):
    if lost_at is None or found_at is None:
        return 0, ""

    elapsed = found_at - lost_at
    if elapsed < timedelta(0):
        return 0, ""
    if elapsed <= timedelta(hours=24):
        return 10, "분실 후 24시간 이내 습득"
    if elapsed <= timedelta(days=3):
        return 7, "분실 후 3일 이내 습득"
    if elapsed <= timedelta(days=7):
        return 4, "분실 후 7일 이내 습득"
    return 0, ""


def calculate_match(report, item):
    """분실 신고와 습득물의 공개 속성을 비교해 100점 기준 점수와 사유를 계산한다."""

    components = (
        (color_score(report, item), "색상 일치"),
        text_match(report.shape, item.shape, 15, "형태"),
        text_match(report.description, item.public_features, 25, "특징"),
        text_match(report.lost_location, item.found_location, 20, "습득 장소"),
        time_match(report.lost_at, item.found_at),
    )
    score = round(sum(points for points, _ in components), 2)
    reasons = [reason for points, reason in components if points > 0]
    return score, reasons


def rank_matches(report):
    """동일 카테고리의 보관 중 물품을 모두 계산한 후 추천 순서로 반환한다."""

    # 비활성 보관처의 기존 보관 물품도 포함하고, 비공개 필드는 조회하지 않는다.
    candidates = FoundItem.objects.filter(
        category=report.category, status=FoundItemStatus.STORED,
    ).select_related("custody_site").only(
        "id", "category", "image", "color", "custom_color", "shape",
        "public_features", "found_location", "found_at", "status", "custody_site",
        "custody_site__name", "custody_site__is_active",
    )

    ranked = []
    for item in candidates:
        # 추천 데이터는 응답을 구성하는 동안에만 모델 인스턴스에 보관한다.
        item.match_score, item.match_reasons = calculate_match(report, item)
        item.lost_report_id = report.pk
        ranked.append(item)

    # 응답에 제공하는 점수와 동일한 값을 정렬 기준으로 사용한다.
    return sorted(ranked, key=lambda item: (item.match_score, item.found_at, item.pk), reverse=True)
