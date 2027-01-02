from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.models  # noqa: F401
from app.api.deps import get_current_user
from app.database import Base, get_db
from app.main import app
from app.models.alert import Alert, AlertHistory, AlertSeverity, AlertStatus
from app.models.case import Case, CaseSeverity, CaseStatus
from app.models.user import User
from app.schemas.case import CaseUpdate
from app.services.case_service import update_case
from app.utils.helpers import now_utc


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        yield session


@pytest.fixture()
def client(db):
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: User(full_name="Test")
    yield TestClient(app)
    app.dependency_overrides.clear()


def _stats(client):
    return client.get("/api/v1/dashboard/stats").json()


def _alert(db, finished_after=None, status=AlertStatus.RESOLVED, **fields):
    created = now_utc() - timedelta(days=2)
    alert = Alert(title="Alert", description="Test", severity=AlertSeverity.HIGH, source="EDR", category="Test",
                  status=status if finished_after else AlertStatus.NEW, created_at=created, **fields)
    db.add(alert)
    db.flush()
    if finished_after:
        db.add(AlertHistory(alert_id=alert.id, field_changed="status", old_value="new", new_value="investigating",
                            timestamp=created + timedelta(minutes=1)))
        db.add(AlertHistory(alert_id=alert.id, field_changed="status", old_value="investigating", new_value=status.value,
                            timestamp=created + finished_after))
    db.commit()
    return alert


def _case(db, number, due_in, closed_after=None):
    """A case opened 10 hours ago, due due_in hours after that."""
    opened = now_utc() - timedelta(hours=10)
    case = Case(case_number=f"INC-{number}", title="Case", description="Test", severity=CaseSeverity.HIGH, category="Test",
                created_at=opened, sla_deadline=opened + timedelta(hours=due_in),
                status=CaseStatus.CLOSED if closed_after else CaseStatus.INVESTIGATING,
                closed_at=opened + timedelta(hours=closed_after) if closed_after else None)
    db.add(case)
    db.commit()
    return case


def test_empty_siem_reports_no_invented_figures(client):
    stats = _stats(client)
    for name in ("mttr_minutes", "mttc_hours", "sla_compliance_rate", "alert_to_case_conversion_rate", "case_closure_rate"):
        assert stats[name] is None, name
    assert stats["cases"]["sla_breached"] == 0
    risk = client.get("/api/v1/dashboard/deep-analytics").json()["risk_indicators"]
    assert risk == {"false_positive_rate": None, "edr_alert_share": None, "critical_unassigned": 0}


def test_mttr_is_the_mean_time_to_finish_an_alert(db, client):
    _alert(db, timedelta(minutes=30))
    _alert(db, timedelta(minutes=90), AlertStatus.FALSE_POSITIVE)
    _alert(db)  # still open, so it has no finish time
    assert _stats(client)["mttr_minutes"] == 60


def test_mttc_and_sla_come_from_the_cases(db, client):
    _case(db, 1, due_in=4, closed_after=2)   # in time
    _case(db, 2, due_in=4, closed_after=6)   # closed late
    _case(db, 3, due_in=4)                   # open and overdue
    _case(db, 4, due_in=48)                  # open with time left: not decided yet
    stats = _stats(client)
    assert stats["mttc_hours"] == 4
    assert stats["cases"]["sla_breached"] == 2
    assert stats["sla_compliance_rate"] == pytest.approx(33.33)


def test_case_api_reports_a_missed_deadline(db, client):
    late, on_time = _case(db, 1, due_in=4), _case(db, 2, due_in=48)
    assert client.get(f"/api/v1/cases/{late.id}").json()["sla_breached"] is True
    assert client.get(f"/api/v1/cases/{on_time.id}").json()["sla_breached"] is False


def test_reopened_case_loses_its_old_closing_time(db):
    case = _case(db, 1, due_in=4, closed_after=2)
    update_case(db, case, CaseUpdate(status=CaseStatus.INVESTIGATING), None)
    assert case.closed_at is None


def test_conversion_counts_only_alerts_that_reached_a_case(db, client):
    case = _case(db, 1, due_in=48)
    _case(db, 2, due_in=48)  # opened by hand, without an alert
    _alert(db, case_id=case.id)
    _alert(db)
    assert _stats(client)["alert_to_case_conversion_rate"] == 50
