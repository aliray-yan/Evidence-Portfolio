"""Several phones stream at once and share one set of models."""

import threading
import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend.config import Config
from backend.live import MAX_CAMERAS
from backend.main import create_app
from backend.pipeline import TurnLock
from backend.stream_analysis import StreamAnalysis


@pytest.fixture
def cameras(tmp_path, monkeypatch):
    app = create_app(Config(tmp_path, workers=False))
    with TestClient(app):
        monkeypatch.setattr(type(app.state.streaming), "available", property(lambda self: True))
        app.state.processor.prewarm_live = lambda: None
        client = TestClient(app)
        client.headers["X-CSRF-Token"] = client.post("/api/auth/demo", json={"user_id": "demo-citizen"}).json()["csrf"]
        yield app, client


def begin(client, title):
    return client.post("/api/live", json={"title": title, "consent": True})


def publishing(app, ident):
    app.state.streaming.leases["lease-" + ident] = {
        "session_id": ident,
        "direction": "publish",
        "actor": "demo-citizen",
        "token": "",
        "seen": time.monotonic(),
        "location": "",
    }


def test_one_account_can_run_several_cameras_up_to_the_limit(cameras):
    _, client = cameras
    started = [begin(client, f"Camera number {i}") for i in range(MAX_CAMERAS)]
    assert [r.status_code for r in started] == [201] * MAX_CAMERAS
    refused = begin(client, "One camera too many")
    assert refused.status_code == 429 and str(MAX_CAMERAS) in refused.json()["detail"]
    client.post(f"/api/live/{started[0].json()['id']}/stop", json={})
    assert begin(client, "Now there is room").status_code == 201
    assert client.get("/api/live").json()["limits"]["cameras"] == MAX_CAMERAS


def test_a_second_phone_cannot_take_over_a_session(cameras):
    app, client = cameras
    ident = begin(client, "Front door camera").json()["id"]
    publishing(app, ident)
    refused = client.post(f"/api/live/{ident}/transport/publish", content="v=0\r\n")
    assert refused.status_code == 409 and "Another phone" in refused.json()["detail"]


def test_streaming_stops_accepting_cameras_at_the_limit(cameras):
    app, client = cameras
    ident = begin(client, "Late camera").json()["id"]
    for i in range(MAX_CAMERAS):
        publishing(app, f"other-{i}")
    refused = client.post(f"/api/live/{ident}/transport/publish", content="v=0\r\n")
    assert refused.status_code == 409 and "already streaming" in refused.json()["detail"]


def test_uploads_wait_until_the_last_camera_stops(cameras):
    app, _ = cameras
    engine = app.state.streaming
    first, second = (StreamAnalysis(engine, name, {"id": "demo-citizen"}) for name in ("cam-a", "cam-b"))
    for reader in (first, second):
        reader.receive = reader.vision = reader.exchange = lambda: None
        reader.record_coverage = lambda: None
        reader.start()
    first.stop()
    assert engine.processor.live_active.is_set()
    second.stop()
    assert not engine.processor.live_active.is_set()


def test_models_are_handed_out_in_turn():
    lock, order, ready = TurnLock(), [], threading.Barrier(3)

    def camera(name):
        ready.wait(5)
        for _ in range(4):
            with lock:
                order.append(name)
                time.sleep(0.05)

    threads = [threading.Thread(target=camera, args=(n,)) for n in "ab"]
    for t in threads:
        t.start()
    ready.wait(5)
    for t in threads:
        t.join(5)
    # Neither camera is ever served twice in a row while the other is waiting.
    assert "".join(order) in ("abababab", "babababa")


def test_a_failure_while_holding_the_model_passes_it_on():
    lock = TurnLock()
    with pytest.raises(ValueError), lock:
        raise ValueError
    with lock:
        waiting = SimpleNamespace(done=False)

        def other():
            with lock:
                waiting.done = True

        thread = threading.Thread(target=other)
        thread.start()
        time.sleep(0.05)
        assert not waiting.done
    thread.join(5)
    assert waiting.done
