"""Bad or oversized alerts get a clear 4xx, never a 500, and never take good alerts down with them."""
import json
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.core.request_limits import MAX_REQUEST_BYTES
from app.database import Base, get_db
from app.main import app
from app.models.alert import Alert
from app.utils.validators import detect_ioc_type, extract_iocs

URL = "/api/v1/ingest/edr/alerts"
KEY = {"X-SecureOps-Ingest-Key": "unit-test-key", "Content-Type": "application/json"}
GOOD = {"alert_id": "good-1", "title": "Good alert", "device_id": "phone-a"}


@pytest.fixture()
def api(monkeypatch):
    monkeypatch.setattr(settings, "edr_ingest_api_key", "unit-test-key")
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    app.dependency_overrides[get_db] = lambda: db
    client = TestClient(app, raise_server_exceptions=False)
    client.stored = lambda: db.execute(select(func.count(Alert.id))).scalar_one()
    yield client
    app.dependency_overrides.clear()
    db.close()


def _post(api, body, path=""):
    return api.post(URL + path, content=body if isinstance(body, str) else json.dumps(body), headers=KEY)


REJECTED = {
    "rules is a number": {"raw_event": {"triggered_rules": 5}},
    "rules is text": {"raw_event": {"triggered_rules": "APP-001"}},
    "rules holds objects": {"raw_event": {"triggered_rules": [{"id": 1}]}},
    "techniques holds null": {"raw_event": {"mitre_techniques": [None]}},
    "techniques is an object": {"raw_event": {"mitre_techniques": {"T1": 1}}},
    "remediation is true": {"raw_event": {"remediation": True}},
    "category too short": {"category": "x"},
    "category too long": {"category": "x" * 121},
    "title only null characters": {"title": "\x00\x00\x00"},
    "broken unicode": {"title": "bad \ud800 title"},
    "confidence is NaN": {"confidence": float("nan")},
    "infinity in the raw event": {"raw_event": {"score": float("inf")}},
    "5 MB description": {"description": "x" * 5_000_000},
    "huge raw event": {"raw_event": {"blob": "x" * 300_000}},
    "alert ID too long": {"alert_id": "x" * 256},
    "device ID too long": {"device_id": "x" * 256},
    "too many IOCs": {"iocs": [{"type": "ip", "value": "1.1.1.1"}] * 201},
    "raw event is a list": {"raw_event": []},
}


@pytest.mark.parametrize("change", REJECTED.values(), ids=REJECTED.keys())
def test_bad_alert_gets_a_clear_422(api, change):
    response = _post(api, GOOD | change)
    assert response.status_code == 422
    assert response.json()["detail"][0]["msg"]
    assert len(response.content) < 2_000  # the bad input is not echoed back
    assert api.stored() == 0


ACCEPTED = {
    "broken link in the text": {"description": "Visit http://[broken now"},
    "broken link in the raw event": {"raw_event": {"url": "http://[broken"}},
    "odd raw category": {"raw_event": {"category": ["NETWORK"]}},
    "null character": {"description": "before\x00after", "command_line": "a\x00b"},
    "broken unicode in the raw event": {"raw_event": {"ihadrs_id": "\ud800", "other": "\udfff"}},
    "numeric rule IDs": {"raw_event": {"triggered_rules": [1, "APP-2"]}},
    "null lists": {"raw_event": {"triggered_rules": None, "mitre_techniques": None}},
    "longest Windows command line": {"command_line": "a" * 32_767, "raw_event": {"command_line": "a" * 32_767}},
}


@pytest.mark.parametrize("change", ACCEPTED.values(), ids=ACCEPTED.keys())
def test_odd_but_usable_alert_is_kept(api, change):
    assert _post(api, GOOD | change).status_code == 201
    assert api.stored() == 1


@pytest.mark.parametrize("depth", [100, 500, 100_000])
def test_deeply_nested_alert_is_rejected(api, depth):
    body = '{"title": "Nested", "raw_event": {"a": ' + "[" * depth + "]" * depth + "}}"
    assert _post(api, body).status_code in (400, 422)


@pytest.mark.parametrize("body", ["", "{", "[]", "null", "5", '{"alerts": 5}', '{"alerts": []}'])
@pytest.mark.parametrize("path", ["", "/batch"])
def test_bad_body_is_a_4xx(api, path, body):
    assert 400 <= _post(api, body, path).status_code < 500


def test_bad_alerts_do_not_reject_the_batch(api):
    bad = [GOOD | change for change in REJECTED.values() if "description" not in change]
    response = _post(api, {"alerts": [GOOD, *bad, "text", None, GOOD | {"alert_id": "good-2"}]}, "/batch")

    assert response.status_code == 201
    body = response.json()
    assert (body["created"], len(body["alert_ids"]), api.stored()) == (2, 2, 2)
    assert [item["index"] for item in body["rejected"]] == list(range(1, len(bad) + 3))
    assert all(item["error"] for item in body["rejected"])


def test_batch_with_only_bad_alerts_is_a_422(api):
    response = _post(api, {"alerts": [GOOD | {"category": "x"}]}, "/batch")
    assert response.status_code == 422
    assert response.json()["detail"][0]["index"] == 0


@pytest.mark.parametrize("chunked", [False, True])
def test_oversized_request_is_a_413(api, chunked):
    body = b"x" * (MAX_REQUEST_BYTES + 1)
    content = (body[i:i + 1_000_000] for i in range(0, len(body), 1_000_000)) if chunked else body
    assert api.post(URL + "/batch", content=content, headers=KEY).status_code == 413


@pytest.mark.parametrize("text", ["a." * 125_000, "a@" * 125_000, "a-" * 125_000, "1." * 125_000, "http://" * 35_000], ids=["dots", "ats", "dashes", "digits", "links"])
def test_finding_iocs_stays_fast_on_hostile_text(text):
    start = time.perf_counter()
    extract_iocs(text)
    assert time.perf_counter() - start < 3


def test_normal_iocs_are_still_found():
    found = {ioc["value"] for ioc in extract_iocs("see a.b.evil.example.com or bob@mail.example.com at http://x.example/p and 1.2.3.4")}
    assert {"a.b.evil.example.com", "bob@mail.example.com", "http://x.example/p", "1.2.3.4"} <= found
    assert detect_ioc_type("http://[broken") == "unknown"
