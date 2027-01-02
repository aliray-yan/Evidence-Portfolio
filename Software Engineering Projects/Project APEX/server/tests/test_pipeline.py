import json
import sqlite3
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schema import Batch, Sample


@pytest.fixture
def harness(tmp_path):
    db = tmp_path / "test_fixture_pipeline.sqlite3"
    app = create_app(db, token="test_fixture_pairing", lan=True)
    with TestClient(app) as client:
        yield client, app, db


HEADERS = {"Authorization": "Bearer test_fixture_pairing"}


def register(client):
    session_id = str(uuid4())
    metadata = {"schema_version": "1.0", "session_id": session_id, "vehicle_id": "apex-greybox-01", "producer_version": "0.1.0", "physics_model_version": "bicycle-0.1", "track_id": "apex-loop-01"}
    assert client.post("/api/v1/sessions", json=metadata, headers=HEADERS).status_code == 201
    return session_id, metadata


def sample(sequence=0):
    return {"sequence": sequence, "simulation_time_us": sequence * 50_000, "speed_mps": 10.0, "rpm": 3000.0, "gear": 1, "throttle": 0.5, "brake": 0.0, "steering": -0.2, "position_x_m": sequence * 0.5, "position_z_m": 0.0, "heading_rad": 0.0, "client_queue_depth": 0, "client_dropped_samples": 0}


def batch(session_id, sequences=(0, 1)):
    return {"schema_version": "1.0", "type": "telemetry_batch", "session_id": session_id, "samples": [sample(seq) for seq in sequences]}


def send(client, session_id, payload):
    return client.post(f"/api/v1/sessions/{session_id}/batches", json=payload, headers=HEADERS)


def test_empty_without_fixture_seeding(harness):
    client, _, _ = harness
    assert client.get("/api/v1/sessions").json() == []
    config = client.get("/api/v1/config").json()
    assert config["pairing_required"] and not config["ai_enabled"]
    assert "test_fixture_pairing" not in json.dumps(config)


def test_pairing_and_origin_required(harness):
    client, _, _ = harness
    session_id, metadata = register(client)
    assert client.post("/api/v1/sessions", json=metadata).status_code == 401
    assert client.post("/api/v1/connection-test", json={}).status_code == 401
    assert client.post("/api/v1/connection-test", json={}, headers=HEADERS).status_code == 200
    assert send(client, session_id, batch(session_id)).status_code == 200
    assert client.post(f"/api/v1/sessions/{session_id}/complete", json={}, headers={**HEADERS, "Origin": "https://foreign.example"}).status_code == 403
    with pytest.raises(Exception):
        with client.websocket_connect("/api/v1/stream"):
            pass


def test_commit_survives_restart_and_closes(harness):
    client, _, db = harness
    session_id, _ = register(client)
    ack = send(client, session_id, batch(session_id)).json()
    assert ack["persistence"] == "committed" and ack["accepted"] == 2
    with TestClient(create_app(db, token="test_fixture_pairing", lan=True)) as restarted:
        assert restarted.get(f"/api/v1/sessions/{session_id}").json()["count"] == 2
        assert restarted.post(f"/api/v1/sessions/{session_id}/complete", json={}, headers=HEADERS).status_code == 200
        assert send(restarted, session_id, batch(session_id, (2,))).json()["detail"] == "session_closed"
        assert restarted.get(f"/api/v1/sessions/{session_id}/telemetry").json()[0]["received_at_utc"]


def test_idempotency_gaps_and_recovery(harness):
    client, _, _ = harness
    session_id, _ = register(client)
    assert send(client, session_id, batch(session_id, (0, 2))).status_code == 200
    assert client.get(f"/api/v1/sessions/{session_id}").json()["missing_samples"] == 1
    assert send(client, session_id, batch(session_id, (0, 2))).json()["duplicates"] == 2
    assert send(client, session_id, batch(session_id, (1,))).status_code == 200
    summary = client.get(f"/api/v1/sessions/{session_id}").json()
    assert summary["count"] == 3 and summary["missing_samples"] == 0


def test_conflicting_duplicate_rolls_back_batch(harness):
    client, _, _ = harness
    session_id, _ = register(client)
    send(client, session_id, batch(session_id, (1,)))
    conflict = batch(session_id)
    conflict["samples"][1]["speed_mps"] = 20.0
    assert send(client, session_id, conflict).json()["detail"] == "sequence_identity_conflict"
    assert client.get(f"/api/v1/sessions/{session_id}").json()["count"] == 1


@pytest.mark.parametrize("field,value", [("schema_version", "9.0"), ("speed_mps", -1.0), ("throttle", 2.0), ("gear", "1"), ("simulation_time_us", 1.5), ("unexpected", 0)])
def test_reject_malformed_channels(harness, field, value):
    client, _, _ = harness
    session_id, _ = register(client)
    payload = batch(session_id)
    if field == "schema_version":
        payload[field] = value
    else:
        payload["samples"][0][field] = value
    response = send(client, session_id, payload)
    assert response.status_code == 422
    assert client.get(f"/api/v1/sessions/{session_id}").json()["count"] == 0
    assert client.get(f"/api/v1/sessions/{session_id}").json()["rejected_batches"] == 1


def test_missing_and_nonfinite_never_become_zero():
    missing = sample()
    del missing["speed_mps"]
    with pytest.raises(ValueError):
        Sample.model_validate(missing)
    for invalid in [float("nan"), float("inf")]:
        with pytest.raises(ValueError):
            Sample.model_validate({**sample(), "rpm": invalid})


def test_limits_and_session_mismatch(harness):
    client, _, _ = harness
    session_id, _ = register(client)
    assert send(client, session_id, batch(session_id, range(65))).status_code == 422
    assert client.post(f"/api/v1/sessions/{session_id}/batches", content="x" * 65_537, headers=HEADERS).status_code == 413
    assert send(client, session_id, batch(str(uuid4()))).status_code == 409
    assert client.get(f"/api/v1/sessions/{session_id}/telemetry?limit=601").status_code == 422
    assert client.get(f"/api/v1/sessions/{session_id}/telemetry?start_us=10&end_us=1").status_code == 422


def test_time_order_checked_against_stored_neighbors(harness):
    client, _, _ = harness
    session_id, _ = register(client)
    send(client, session_id, batch(session_id, (2,)))
    payload = batch(session_id, (1,))
    payload["samples"][0]["simulation_time_us"] = 150_000
    assert send(client, session_id, payload).json()["detail"] == "simulation_time_conflict"


def test_websocket_disconnect_and_retry(harness):
    client, _, _ = harness
    session_id, _ = register(client)
    for attempt in range(2):
        with client.websocket_connect("/api/v1/stream", headers=HEADERS) as ws:
            ws.send_json(batch(session_id))
            ack = ws.receive_json()
            assert ack["type"] == "ack"
            assert ack["accepted"] == (2 if attempt == 0 else 0)
            ws.send_text("malformed")
            assert ws.receive_json()["code"] == "invalid_batch"
    assert client.get(f"/api/v1/sessions/{session_id}").json()["count"] == 2
    assert client.get("/health").json()["rejected_batches"] == 2


def test_storage_failure_cannot_ack(harness, monkeypatch):
    client, app, _ = harness
    session_id, _ = register(client)
    def fail(_batch):
        raise sqlite3.OperationalError("test_fixture_disk_full")
    monkeypatch.setattr(app.state.store, "ingest", fail)
    assert send(client, session_id, batch(session_id)).status_code == 503
    with client.websocket_connect("/api/v1/stream", headers=HEADERS) as ws:
        ws.send_json(batch(session_id))
        assert ws.receive_json()["code"] == "storage_unavailable_no_ack"
    assert client.get("/health").json()["storage_failures"] == 2
    assert client.get(f"/api/v1/sessions/{session_id}").json()["count"] == 0


def test_lan_requires_token(tmp_path):
    with pytest.raises(ValueError):
        create_app(tmp_path / "test_fixture.sqlite3", token="", lan=True)
