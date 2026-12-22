from .choices import LostReportStatus


class InvalidReportStatusTransition(ValueError):
    """분실 신고에 허용되지 않는 상태 전이."""

    code = "INVALID_STATUS_TRANSITION"


def has_active_claim(report):
    """신고의 진행 중인 반환 신청(PENDING/APPROVED) 존재 여부를 확인한다."""

    # Claim 모델이 통합되면 DB 명세의 claims 역참조로 조회한다.
    claims = getattr(report, "claims", None)
    return claims is not None and claims.filter(status__in=["PENDING", "APPROVED"]).exists()


def _close_report(report, target_status, action):
    if report.status != LostReportStatus.OPEN:
        raise InvalidReportStatusTransition(f"진행 중인 분실 신고만 {action}할 수 있습니다.")

    report.status = target_status
    report.save(update_fields=["status", "updated_at"])
    return report


def resolve_report(report):
    """호출자가 트랜잭션에서 잠근 신고를 OPEN에서 RESOLVED로 변경한다."""

    # 직접 종료와 반환 완료의 Claim 검증은 각각 호출자가 담당한다.
    return _close_report(report, LostReportStatus.RESOLVED, "종료")


def cancel_report(report):
    """호출자가 트랜잭션에서 잠근 신고를 OPEN에서 CANCELED로 변경한다."""

    return _close_report(report, LostReportStatus.CANCELED, "취소")
