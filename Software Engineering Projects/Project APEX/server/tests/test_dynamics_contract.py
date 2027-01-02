"""Schema upgrade tests use an actual isolated Godot output, never the product store."""
import copy
import json
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from app.main import create_app
from app.schema import Batch, DriveSample, PhysicsSample, PRODUCERS

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "physics_sample.json").read_text(encoding="utf-8"))
DRIVE = json.loads((Path(__file__).parent / "fixtures" / "drive_sample.json").read_text(encoding="utf-8"))
AUTH = {"Authorization": "Bearer test_fixture_pairing"}


def metadata(version="1.1"):
    return {"session_id": str(uuid4()), "schema_version": version, "producer_version": PRODUCERS[version][0], "physics_model_version": PRODUCERS[version][1], "vehicle_id": "apex-greybox-01", "track_id": "apex-loop-01"}


def payload(meta):
    return {"schema_version": "1.1", "type": "telemetry_batch", "session_id": meta["session_id"], "samples": [copy.deepcopy(FIXTURE)]}


def test_new_and_legacy_coexist_across_restart(tmp_path):
    database = tmp_path / "isolated.sqlite3"
    new, old = metadata(), metadata("1.0")
    new_batch, old_batch = payload(new), payload(old)
    old_batch["schema_version"] = "1.0"
    del old_batch["samples"][0]["dynamics"]
    with TestClient(create_app(database, token="test_fixture_pairing")) as client:
        for meta, batch in [(new, new_batch), (old, old_batch)]:
            assert client.post("/api/v1/sessions", json=meta, headers=AUTH).status_code == 201
            path = f'/api/v1/sessions/{meta["session_id"]}/batches'
            assert client.post(path, json=batch, headers=AUTH).json()["accepted"] == 1
            assert client.post(path, json=batch, headers=AUTH).json()["duplicates"] == 1
        wrong = payload(old)
        assert client.post(f'/api/v1/sessions/{old["session_id"]}/batches', json=wrong, headers=AUTH).json()["detail"] == "session_schema_mismatch"
    with TestClient(create_app(database, token="test_fixture_pairing")) as client:
        for meta, batch in [(new, new_batch), (old, old_batch)]:
            recorded = client.get(f'/api/v1/sessions/{meta["session_id"]}/telemetry').json()
            assert len(recorded) == 1
            recorded[0].pop("received_at_utc")
            assert recorded[0] == batch["samples"][0]
        with client.websocket_connect("/api/v1/stream", headers=AUTH) as ws:
            ws.send_json(new_batch)
            assert ws.receive_json()["duplicates"] == 1


@pytest.mark.parametrize("mutation", ["missing_dynamics", "missing_wheel", "missing_channel", "negative_load", "excess_wear", "wrong_bool", "contact_mismatch", "air_load", "unknown_channel", "nonfinite"])
def test_reject_invalid_physics_payload(mutation):
    value = copy.deepcopy(FIXTURE)
    dynamics = value["dynamics"]
    wheel = dynamics["wheels"]["fl"]
    if mutation == "missing_dynamics": value.pop("dynamics")
    elif mutation == "missing_wheel": dynamics["wheels"].pop("fl")
    elif mutation == "missing_channel": wheel.pop("slip_ratio")
    elif mutation == "negative_load": wheel["normal_load_n"] = -1
    elif mutation == "excess_wear": wheel["wear"] = 1.1
    elif mutation == "wrong_bool": wheel["contact"] = 1
    elif mutation == "contact_mismatch": dynamics["contact_count"] = 0
    elif mutation == "air_load": wheel.update(contact=False, surface="air"); dynamics["contact_count"] = 3
    elif mutation == "unknown_channel": wheel["fake_pressure"] = 32
    elif mutation == "nonfinite": wheel["slip_ratio"] = float("nan")
    with pytest.raises(ValidationError): PhysicsSample.model_validate(value)


def test_version_cannot_silently_omit_or_add_channels(tmp_path):
    meta = metadata()
    batch = payload(meta)
    batch["schema_version"] = "1.0"
    with pytest.raises(ValidationError): Batch.model_validate(batch)
    batch["schema_version"] = "1.1"
    del batch["samples"][0]["dynamics"]
    with pytest.raises(ValidationError): Batch.model_validate(batch)
    with TestClient(create_app(tmp_path / "isolated.sqlite3", token="test_fixture_pairing")) as client:
        meta["physics_model_version"] = "bicycle-0.1"
        assert client.post("/api/v1/sessions", json=meta, headers=AUTH).status_code == 422


def test_real_godot_wheel_forces_obey_combined_grip():
    sample = PhysicsSample.model_validate(FIXTURE)
    for wheel in sample.dynamics.wheels:
        state = wheel[1]
        magnitude = (state.longitudinal_force_n**2 + state.lateral_force_n**2)**0.5
        assert magnitude <= state.grip_coefficient * state.normal_load_n + 0.02


def test_drive_schema_round_trip_with_reverse(tmp_path):
    meta = metadata("1.2")
    value = copy.deepcopy(DRIVE)
    value["gear"] = -1
    value["dynamics"]["wheels"]["rl"]["drive_torque_nm"] = -900.0
    value["dynamics"]["track_progress_m"] = 2900.0
    batch = {"schema_version": "1.2", "type": "telemetry_batch", "session_id": meta["session_id"], "samples": [value]}
    with TestClient(create_app(tmp_path / "isolated.sqlite3", token="test_fixture_pairing")) as client:
        assert client.post("/api/v1/sessions", json=meta, headers=AUTH).status_code == 201
        assert client.post(f'/api/v1/sessions/{meta["session_id"]}/batches', json=batch, headers=AUTH).json()["accepted"] == 1
        recorded = client.get(f'/api/v1/sessions/{meta["session_id"]}/telemetry').json()[0]
        recorded.pop("received_at_utc")
        assert recorded == value


@pytest.mark.parametrize("version,sample", [("1.1", DRIVE), ("1.2", FIXTURE), ("1.0", DRIVE)])
def test_samples_must_match_their_schema_version(version, sample):
    with pytest.raises(ValidationError):
        Batch.model_validate({"schema_version": version, "type": "telemetry_batch", "session_id": str(uuid4()), "samples": [copy.deepcopy(sample)]})


@pytest.mark.parametrize("field,value", [("gear", 0), ("gear", 7), ("gear", "1"), ("collision_events", -1), ("abs_active", 1), ("recoveries", None)])
def test_reject_invalid_drive_values(field, value):
    sample = copy.deepcopy(DRIVE)
    (sample if field == "gear" else sample["dynamics"])[field] = value
    with pytest.raises(ValidationError): DriveSample.model_validate(sample)


def test_old_schema_still_has_no_reverse():
    sample = copy.deepcopy(FIXTURE)
    sample["gear"] = -1
    with pytest.raises(ValidationError): PhysicsSample.model_validate(sample)
