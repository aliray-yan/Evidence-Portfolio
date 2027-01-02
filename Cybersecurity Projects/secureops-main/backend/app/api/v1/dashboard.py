from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.alert import Alert, AlertHistory, AlertSeverity, AlertStatus
from app.models.case import Case, CaseStatus
from app.models.user import User
from app.services.alert_service import alert_stats
from app.services.case_service import case_stats
from app.utils.helpers import now_utc


router = APIRouter()

FINISHED_ALERT = [AlertStatus.RESOLVED.value, AlertStatus.FALSE_POSITIVE.value, AlertStatus.CLOSED.value]


# These return None, not 0, when there is nothing to measure.
def _rate(part: int, total: int) -> float | None:
    return round((part / total) * 100, 2) if total else None


def _mean_seconds(spans: list[tuple[datetime, datetime]]) -> float | None:
    return sum((end - start).total_seconds() for start, end in spans) / len(spans) if spans else None


def _mttr_minutes(db: Session) -> float | None:
    """Mean time from an alert arriving to an analyst first finishing it."""
    mean = _mean_seconds(db.execute(
        select(Alert.created_at, func.min(AlertHistory.timestamp))
        .join(AlertHistory, AlertHistory.alert_id == Alert.id)
        .where(AlertHistory.field_changed == "status", AlertHistory.new_value.in_(FINISHED_ALERT))
        .group_by(Alert.id, Alert.created_at)
    ).all())
    return None if mean is None else round(mean / 60, 1)


def _mttc_hours(db: Session) -> float | None:
    """Mean time from opening a case to closing it."""
    mean = _mean_seconds(db.execute(
        select(Case.created_at, Case.closed_at).where(Case.status == CaseStatus.CLOSED, Case.closed_at.is_not(None))
    ).all())
    return None if mean is None else round(mean / 3600, 1)


def _sla_compliance_rate(db: Session, breached: int) -> float | None:
    """Share of cases closed in time. Open cases that still have time left are not counted."""
    met = db.execute(
        select(func.count(Case.id)).where(Case.status == CaseStatus.CLOSED, Case.closed_at <= Case.sla_deadline)
    ).scalar_one()
    return _rate(met, met + breached)


@router.get("/stats")
def stats(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> dict:
    alerts = alert_stats(db)
    cases = case_stats(db)
    total_alerts = db.execute(select(func.count(Alert.id))).scalar_one()
    total_cases = db.execute(select(func.count(Case.id))).scalar_one()
    alerts_in_cases = db.execute(select(func.count(Alert.id)).where(Alert.case_id.is_not(None))).scalar_one()
    closed_cases = db.execute(select(func.count(Case.id)).where(Case.status == CaseStatus.CLOSED)).scalar_one()
    return {
        "alerts": alerts,
        "cases": cases,
        "total_alerts": total_alerts,
        "total_cases": total_cases,
        "alert_to_case_conversion_rate": _rate(alerts_in_cases, total_alerts),
        "case_closure_rate": _rate(closed_cases, total_cases),
        "mttr_minutes": _mttr_minutes(db),
        "mttc_hours": _mttc_hours(db),
        "sla_compliance_rate": _sla_compliance_rate(db, cases["sla_breached"]),
    }


@router.get("/alerts-trend")
def alerts_trend(db: Session = Depends(get_db), _: User = Depends(get_current_user), days: int = 14) -> list[dict]:
    rows = db.execute(
        select(func.date(Alert.created_at), func.count(Alert.id))
        .where(Alert.created_at >= now_utc() - timedelta(days=days))
        .group_by(func.date(Alert.created_at))
        .order_by(func.date(Alert.created_at))
    ).all()
    return [{"date": str(day), "count": count} for day, count in rows]


@router.get("/recent-alerts")
def recent_alerts(db: Session = Depends(get_db), _: User = Depends(get_current_user), limit: int = 10) -> list[dict]:
    alerts = db.execute(select(Alert).order_by(Alert.created_at.desc()).limit(limit)).scalars().all()
    return [
        {
            "id": alert.id,
            "title": alert.title,
            "severity": alert.severity,
            "status": alert.status,
            "source": alert.source,
            "priority_score": alert.priority_score,
            "created_at": alert.created_at,
        }
        for alert in alerts
    ]


@router.get("/analyst-stats")
def analyst_stats(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[dict]:
    rows = db.execute(
        select(User.full_name, func.count(Alert.id), func.avg(Alert.priority_score))
        .join(Alert, Alert.assigned_to_id == User.id, isouter=True)
        .group_by(User.id)
        .order_by(func.count(Alert.id).desc())
    ).all()
    return [{"analyst": name, "assigned_alerts": count, "avg_priority": round(avg or 0, 1)} for name, count, avg in rows]


@router.get("/top-threats")
def top_threats(db: Session = Depends(get_db), _: User = Depends(get_current_user)) -> list[dict]:
    rows = db.execute(select(Alert.category, func.count(Alert.id)).group_by(Alert.category).order_by(func.count(Alert.id).desc()).limit(10)).all()
    return [{"category": category, "count": count} for category, count in rows]


@router.get("/deep-analytics")
def deep_analytics(db: Session = Depends(get_db), _: User = Depends(get_current_user), days: int = 30) -> dict:
    since = now_utc() - timedelta(days=days)
    severity_by_day = db.execute(
        select(func.date(Alert.created_at), Alert.severity, func.count(Alert.id))
        .where(Alert.created_at >= since)
        .group_by(func.date(Alert.created_at), Alert.severity)
        .order_by(func.date(Alert.created_at))
    ).all()
    source_distribution = db.execute(
        select(Alert.source, func.count(Alert.id), func.avg(Alert.priority_score))
        .where(Alert.created_at >= since)
        .group_by(Alert.source)
        .order_by(func.count(Alert.id).desc())
    ).all()
    workload = db.execute(
        select(User.full_name, func.count(Alert.id), func.avg(Alert.priority_score))
        .join(Alert, Alert.assigned_to_id == User.id, isouter=True)
        .group_by(User.id)
        .order_by(func.count(Alert.id).desc())
    ).all()
    total_alerts = db.execute(select(func.count(Alert.id)).where(Alert.created_at >= since)).scalar_one()
    false_positive = db.execute(
        select(func.count(Alert.id)).where(Alert.created_at >= since, Alert.status == AlertStatus.FALSE_POSITIVE)
    ).scalar_one()
    edr_alerts = db.execute(select(func.count(Alert.id)).where(Alert.created_at >= since, Alert.source == "EDR")).scalar_one()
    critical_unassigned = db.execute(
        select(func.count(Alert.id)).where(Alert.created_at >= since, Alert.severity == AlertSeverity.CRITICAL, Alert.assigned_to_id.is_(None))
    ).scalar_one()

    heatmap: dict[str, dict[str, int]] = {}
    for day, severity, count in severity_by_day:
        heatmap.setdefault(str(day), {})[severity.value if hasattr(severity, "value") else str(severity)] = count

    return {
        "window_days": days,
        "severity_heatmap": [{"date": day, **counts} for day, counts in heatmap.items()],
        "source_distribution": [
            {"source": source, "count": count, "avg_priority": round(avg or 0, 1)}
            for source, count, avg in source_distribution
        ],
        "analyst_workload": [
            {"analyst": analyst, "assigned_alerts": count, "avg_priority": round(avg or 0, 1)}
            for analyst, count, avg in workload
        ],
        "risk_indicators": {
            "false_positive_rate": _rate(false_positive, total_alerts),
            "edr_alert_share": _rate(edr_alerts, total_alerts),
            "critical_unassigned": critical_unassigned,
        },
    }
