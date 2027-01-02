"""
Response actions must really happen, be refused, or be reported as failed.

Only processes started by these tests are ever touched. Firewall commands are
always replaced by a fake.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import psutil
import pytest

from ihadrs.constants import AttackCategory, IS_WINDOWS, ResponseStatus, Severity
from ihadrs.core.config import IHADRSConfig
from ihadrs.core.event_bus import BusEvent, EventType
from ihadrs.models.threats import ProcessContext, ThreatEvent
from ihadrs.response.auto_responder import AutoResponder
from ihadrs.storage.event_store import EventStore

HEADERS = {"X-IHADRS-Token": "a-private-token"}
EXECUTE = "/api/v1/response/execute"


def _config(tmp_path: Path, mode: str = "manual", token: str = "a-private-token", **response):
    return IHADRSConfig.model_validate({
        "app": {"require_admin": False, "data_dir": str(tmp_path)},
        "logging": {"console_output": False, "level": "WARNING", "log_dir": str(tmp_path)},
        "storage": {"db_path": str(tmp_path / "test.db")},
        "api": {"enabled": True, "token": token},
        "detection": {"rules_file": "config/rules.yaml"},
        "response": {"mode": mode, **response},
        "monitors": {"file_watch_paths": [str(tmp_path)]},
    })


@pytest.fixture
def store(tmp_path):
    store = EventStore(db_path=tmp_path / "test.db")
    asyncio.run(store.initialize())
    yield store
    asyncio.run(store.close())


@pytest.fixture
def victim():
    """A harmless process that only sleeps."""
    proc = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    yield proc
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=10)


@pytest.fixture
def client(tmp_path, store):
    return _client(_config(tmp_path), store)


def _client(config, store, responder=None):
    from fastapi.testclient import TestClient
    from ihadrs.api.server import APIServer

    server = APIServer(config)
    server.responder = responder or AutoResponder(config, event_store=store)
    return TestClient(server._build_app(), base_url="http://127.0.0.1:8765")


def _audit(store):
    rows = store._connection.execute("SELECT * FROM audit_log ORDER BY timestamp").fetchall()
    return [dict(row) for row in rows]


def _threat(pid: int, name: str | None = None, category=AttackCategory.CREDENTIAL_THEFT):
    proc = psutil.Process(pid)
    return ThreatEvent(
        severity=Severity.CRITICAL,
        attack_category=category,
        summary="test threat",
        process_context=ProcessContext(
            pid=pid,
            name=name or proc.name(),
            create_time=datetime.fromtimestamp(proc.create_time(), tz=timezone.utc),
        ),
    )


def _bus_event(threat):
    return BusEvent(
        event_type=EventType.IHADRS_DETECTION_TRIGGERED, source="test", payload=threat
    )


# ── The API ───────────────────────────────────────────────────────────────

def test_kill_really_kills_and_is_audited(client, store, victim):
    reply = client.post(EXECUTE, headers=HEADERS, json={
        "action_type": "kill_process", "target": str(victim.pid), "threat_id": "t-1"})

    assert reply.status_code == 200, reply.text
    assert reply.json()["success"] is True
    assert reply.json()["audited"] is True
    victim.wait(timeout=10)

    (row,) = _audit(store)
    assert (row["action_type"], row["target"], row["result"], row["operator"], row["threat_id"]) \
        == ("kill_process", str(victim.pid), "success", "api", "t-1")


@pytest.mark.parametrize("action", ["make_coffee", "", "delete_file", "alert_user"])
def test_unknown_or_unimplemented_action_is_an_error(client, store, action):
    reply = client.post(EXECUTE, headers=HEADERS, json={"action_type": action, "target": "1"})
    assert reply.status_code == 400
    assert "kill_process" in reply.json()["detail"]
    assert [r["result"] for r in _audit(store)] == ["rejected"]


@pytest.mark.parametrize("action,target", [
    ("kill_process", "not-a-pid"),
    ("kill_process", "-5"),
    ("kill_process", "99999999"),
    ("block_process_network", ""),
    ("block_ip", "any"),
    ("block_ip", "0.0.0.0/0"),
    ("block_ip", "0.0.0.0"),
    ("block_ip", "127.0.0.1"),
    ("quarantine_file", "relative.txt"),
    ("quarantine_file", r"\\?\C:\Windows\win.ini"),
])
def test_bad_target_is_an_error(client, action, target):
    with patch("subprocess.run") as run:
        reply = client.post(EXECUTE, headers=HEADERS, json={"action_type": action, "target": target})
    assert reply.status_code == 400, reply.text
    run.assert_not_called()


def test_directory_and_missing_file_cannot_be_quarantined(client, tmp_path):
    for target in (tmp_path, tmp_path / "missing.exe"):
        reply = client.post(EXECUTE, headers=HEADERS, json={
            "action_type": "quarantine_file", "target": str(target)})
        assert reply.status_code == 400
    assert tmp_path.is_dir()


def test_failed_action_is_reported_and_audited_as_failure(client, store, victim):
    with patch("psutil.Process.kill", side_effect=psutil.AccessDenied(victim.pid)):
        reply = client.post(EXECUTE, headers=HEADERS, json={
            "action_type": "kill_process", "target": str(victim.pid)})
    assert reply.status_code == 500
    assert reply.json()["success"] is False
    assert "Access denied" in reply.json()["detail"]
    assert victim.poll() is None
    assert _audit(store)[0]["result"] == "failure"


def test_dry_run_does_not_touch_the_process(tmp_path, store, victim):
    client = _client(_config(tmp_path, dry_run=True), store)
    reply = client.post(EXECUTE, headers=HEADERS, json={
        "action_type": "kill_process", "target": str(victim.pid)})
    assert reply.status_code == 200
    assert reply.json()["message"].startswith("[DRY RUN]")
    assert victim.poll() is None


# ── Protection ────────────────────────────────────────────────────────────

def test_edr_and_its_parents_are_protected(client, store):
    for pid in (os.getpid(), os.getppid()):
        reply = client.post(EXECUTE, headers=HEADERS, json={
            "action_type": "kill_process", "target": str(pid)})
        assert reply.status_code == 403
    assert {r["result"] for r in _audit(store)} == {"rejected"}


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows processes")
@pytest.mark.parametrize("action", ["kill_process", "suspend_process", "block_process_network"])
def test_critical_windows_processes_are_protected(client, action):
    critical = {"csrss.exe", "lsass.exe", "services.exe", "wininit.exe", "svchost.exe"}
    pids = {p.info["name"].lower(): p.pid for p in psutil.process_iter(["name"])
            if (p.info["name"] or "").lower() in critical}
    assert pids
    with patch("psutil.Process.kill") as kill, patch("psutil.Process.suspend") as suspend, \
            patch("subprocess.run") as run:
        for pid in [4, *pids.values()]:
            reply = client.post(EXECUTE, headers=HEADERS, json={
                "action_type": action, "target": str(pid)})
            assert reply.status_code == 403, (pid, reply.text)
    for call in (kill, suspend, run):
        call.assert_not_called()


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows processes")
def test_malware_cannot_hide_behind_a_windows_name(client, victim):
    fake_path = r"C:\Users\Public\lsass.exe"
    with patch("psutil.Process.name", return_value="lsass.exe"), \
            patch("psutil.Process.exe", return_value=fake_path):
        reply = client.post(EXECUTE, headers=HEADERS, json={
            "action_type": "kill_process", "target": str(victim.pid)})
    assert reply.status_code == 200, reply.text


@pytest.mark.skipif(not IS_WINDOWS, reason="Windows files")
def test_windows_files_cannot_be_quarantined(client):
    with patch("shutil.move") as move:
        reply = client.post(EXECUTE, headers=HEADERS, json={
            "action_type": "quarantine_file",
            "target": os.path.join(os.environ["SystemRoot"], "win.ini")})
    assert reply.status_code == 403
    move.assert_not_called()


# ── Firewall ──────────────────────────────────────────────────────────────

@pytest.mark.skipif(not IS_WINDOWS, reason="netsh")
def test_block_ip_uses_a_direction_netsh_accepts(client):
    done = SimpleNamespace(returncode=0, stdout="Ok.", stderr="")
    with patch("subprocess.run", return_value=done) as run:
        reply = client.post(EXECUTE, headers=HEADERS, json={
            "action_type": "block_ip", "target": "203.0.113.7"})
    assert reply.status_code == 200, reply.text
    assert "dir=out" in run.call_args[0][0]


@pytest.mark.skipif(not IS_WINDOWS, reason="netsh")
def test_firewall_refusal_is_reported(client, victim):
    refused = SimpleNamespace(returncode=1, stdout="Requires elevation.", stderr="")
    with patch("subprocess.run", return_value=refused):
        for action, target in (("block_ip", "203.0.113.7"),
                               ("block_process_network", str(victim.pid))):
            reply = client.post(EXECUTE, headers=HEADERS, json={
                "action_type": action, "target": target})
            assert reply.status_code == 500
            assert "Requires elevation" in reply.json()["detail"]


# ── Modes and approval ────────────────────────────────────────────────────

def test_manual_is_the_default():
    from ihadrs.core.config import ConfigLoader, ResponseConfig

    assert ResponseConfig().mode == "manual"
    assert ConfigLoader.load(Path("config/settings.yaml")).response.mode == "manual"


def test_semi_auto_waits_for_approval(tmp_path, store, victim):
    config = _config(tmp_path, "semi_auto", confirmation_timeout_seconds=3)
    responder = AutoResponder(config, event_store=store)
    client = _client(config, store, responder)
    threat = _threat(victim.pid)

    responder.handle_event(_bus_event(threat))
    time.sleep(3.2)  # longer than the time limit
    assert victim.poll() is None, "must never approve itself"

    assert client.get("/api/v1/response/pending", headers=HEADERS).json()["pending"] == []
    url = f"/api/v1/response/{threat.threat_id}/approve"
    assert client.post(url, headers=HEADERS).status_code == 404
    assert victim.poll() is None
    assert threat.response_status == ResponseStatus.CANCELLED


def test_approval_runs_the_actions_once(tmp_path, store, victim):
    config = _config(tmp_path, "semi_auto")
    responder = AutoResponder(config, event_store=store)
    client = _client(config, store, responder)
    threat = _threat(victim.pid)
    responder.handle_event(_bus_event(threat))

    (pending,) = client.get("/api/v1/response/pending", headers=HEADERS).json()["pending"]
    assert pending["threat_id"] == threat.threat_id
    assert pending["actions"] == [{"action_type": "kill_process", "target": str(victim.pid)}]
    saved = asyncio.run(store.get_threat_by_id(threat.threat_id))
    assert saved["response_status"] == "pending_approval"

    url = f"/api/v1/response/{threat.threat_id}/approve"
    reply = client.post(url, headers=HEADERS)
    assert reply.status_code == 200, reply.text
    victim.wait(timeout=10)
    assert client.post(url, headers=HEADERS).status_code == 404

    saved = asyncio.run(store.get_threat_by_id(threat.threat_id))
    assert saved["response_status"] == "executed"
    assert saved["automated_actions"][0]["success"] is True


def test_rejection_cancels_the_actions(tmp_path, store, victim):
    config = _config(tmp_path, "semi_auto")
    responder = AutoResponder(config, event_store=store)
    client = _client(config, store, responder)
    threat = _threat(victim.pid)
    responder.handle_event(_bus_event(threat))

    reply = client.post(f"/api/v1/response/{threat.threat_id}/reject", headers=HEADERS)
    assert reply.status_code == 200
    assert client.post(f"/api/v1/response/{threat.threat_id}/approve",
                       headers=HEADERS).status_code == 404
    assert victim.poll() is None
    assert threat.response_status == ResponseStatus.CANCELLED


def test_reused_pid_is_not_killed(tmp_path, store, victim):
    """Windows reuses PIDs, so the PID may belong to another program by now."""
    responder = AutoResponder(_config(tmp_path, "full_auto"), event_store=store)
    threat = _threat(victim.pid, name="malware.exe")
    (result,) = asyncio.run(responder.respond(threat))
    assert result.success is False
    assert victim.poll() is None
    assert threat.response_status == ResponseStatus.FAILED


def test_late_save_does_not_undo_the_response_status(tmp_path, store, victim):
    """The event store and the responder receive a threat at the same moment."""
    responder = AutoResponder(_config(tmp_path, "full_auto"), event_store=store)
    threat = _threat(victim.pid)
    before = threat.to_dict()
    responder.handle_event(_bus_event(threat))
    store._save_threat_sync(before)
    saved = asyncio.run(store.get_threat_by_id(threat.threat_id))
    assert saved["response_status"] == "executed"


# ── The app ───────────────────────────────────────────────────────────────

def test_app_connects_the_responder_to_detections_and_the_api(tmp_path, victim):
    from ihadrs.app import Application
    from ihadrs.core.event_bus import EventBus

    app = Application(_config(tmp_path, "full_auto"))
    app._event_bus = EventBus()
    app._event_bus.start()

    async def start():
        await app._init_storage()
        app._init_response()
        with patch("ihadrs.api.server.APIServer.start"):
            await app._init_api_server()

    asyncio.run(start())
    try:
        assert app._api_server.responder is app._responder is not None
        app._event_bus.publish(_bus_event(_threat(victim.pid)))
        victim.wait(timeout=10)
    finally:
        app._event_bus.stop()
        rows = _audit(app._event_store)
        asyncio.run(app._event_store.close())
    assert [(r["action_type"], r["result"], r["operator"]) for r in rows] \
        == [("kill_process", "success", "auto")]
