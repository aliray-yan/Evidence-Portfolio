"""Alerts from different devices stay separate, and repeats never hide a problem."""
import pytest
from sqlalchemy import func, select

from app.models.alert import Alert, AlertHistory, AlertSeverity, AlertStatus
from app.schemas.ingest import EDRAlertIn
from app.services.alert_service import upsert_alert_by_source_ref
from app.services.edr_normalizer import normalize_edr_alert


def _send(db, severity="high", seen=1, alert_id="ihadrs-app-risk-com.example", **fields):
    fields = {"device_id": "phone-a", "title": "Risky app"} | fields
    return upsert_alert_by_source_ref(db, normalize_edr_alert(
        EDRAlertIn(alert_id=alert_id, severity=severity, raw_event={"timestamp": seen}, **fields)
    ))


def _count(db) -> int:
    return db.execute(select(func.count(Alert.id))).scalar_one()


@pytest.mark.parametrize("field", ["device_id", "endpoint_id", "hostname"])
def test_two_devices_with_the_same_id_make_two_alerts(db_session, field):
    names = {"device_id": None, "endpoint_id": None, "hostname": None}
    first, _ = _send(db_session, "critical", **(names | {field: "a"}))
    second, created = _send(db_session, "low", **(names | {field: "b"}))
    assert created and first.id != second.id
    assert first.severity == AlertSeverity.CRITICAL
    assert _count(db_session) == 2


def test_same_device_updates_its_own_alert(db_session):
    first, _ = _send(db_session, "medium", seen=1)
    again, created = _send(db_session, "critical", seen=2)
    assert not created and again.id == first.id
    assert again.severity == AlertSeverity.CRITICAL


def test_alerts_without_a_device_still_deduplicate(db_session):
    _send(db_session, device_id=None)
    _, created = _send(db_session, device_id=" ", seen=2)
    assert not created
    assert _count(db_session) == 1


def test_severity_is_never_lowered(db_session):
    alert, _ = _send(db_session, "critical", seen=1)
    alert, _ = _send(db_session, "informational", seen=2)
    assert alert.severity == AlertSeverity.CRITICAL


@pytest.mark.parametrize("status", [AlertStatus.CLOSED, AlertStatus.RESOLVED])
def test_finished_alert_reopens_when_it_happens_again(db_session, status):
    alert, _ = _send(db_session, seen=1)
    alert.status = status
    db_session.commit()

    alert, created = _send(db_session, seen=2)

    assert not created
    assert alert.status == AlertStatus.NEW
    row = db_session.execute(select(AlertHistory).where(AlertHistory.field_changed == "status")).scalar_one()
    assert (row.old_value, row.new_value) == (status.value, "new")


def test_resending_the_same_event_changes_nothing(db_session):
    alert, _ = _send(db_session, "critical", seen=1)
    alert.status = AlertStatus.CLOSED
    alert.severity = AlertSeverity.LOW  # the analyst's own decision
    db_session.commit()

    alert, created = _send(db_session, "critical", seen=1)

    assert not created
    assert (alert.status, alert.severity) == (AlertStatus.CLOSED, AlertSeverity.LOW)


def test_false_positive_stays_closed_unless_it_gets_worse(db_session):
    alert, _ = _send(db_session, "medium", seen=1)
    alert.status = AlertStatus.FALSE_POSITIVE
    db_session.commit()
    assert _send(db_session, "medium", seen=2)[0].status == AlertStatus.FALSE_POSITIVE
    assert _send(db_session, "critical", seen=3)[0].status == AlertStatus.NEW


@pytest.mark.parametrize("status", [AlertStatus.ESCALATED, AlertStatus.IN_PROGRESS])
def test_work_in_progress_keeps_its_status(db_session, status):
    alert, _ = _send(db_session, seen=1)
    alert.status = status
    db_session.commit()
    assert _send(db_session, "critical", seen=2)[0].status == status
