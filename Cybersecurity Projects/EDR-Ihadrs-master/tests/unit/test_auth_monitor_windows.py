"""Windows login events: Security log XML in, correct AuthenticationEvents out."""
from __future__ import annotations

import subprocess
import threading
import types
from pathlib import Path
from unittest.mock import patch

import pytest

from ihadrs.constants import EventType
from ihadrs.core.config import IHADRSConfig
from ihadrs.core.event_bus import BusEvent
from ihadrs.detection.engine import DetectionEngine
from ihadrs.monitors.auth_monitor import AuthMonitor

RULES_FILE = Path(__file__).parents[2] / "config" / "rules.yaml"
CONFIG = IHADRSConfig.model_validate({
    "app": {"require_admin": False},
    "detection": {
        "rules_file": str(RULES_FILE),
        "brute_force_failure_threshold": 20,
        "brute_force_time_window_seconds": 120.0,
    },
    "api": {"enabled": False, "token": "test"},
})


def _xml(event_id: int, record: int, **data: str) -> str:
    fields = "".join(f"<Data Name='{k}'>{v}</Data>" for k, v in data.items())
    return (
        "<Event xmlns='http://schemas.microsoft.com/win/2004/08/events/event'><System>"
        f"<EventID>{event_id}</EventID><TimeCreated SystemTime='2026-12-31T10:00:00.1234567Z'/>"
        f"<EventRecordID>{record}</EventRecordID></System><EventData>{fields}</EventData></Event>"
    )


# Field order follows Windows: each event ID has its own layout.
def _failure(record: int = 1, user: str = "ali", ip: str = "10.0.0.5") -> str:
    return _xml(
        4625, record, SubjectUserSid="S-1-5-18", SubjectUserName="PC$", SubjectDomainName="WG",
        SubjectLogonId="0x3e7", TargetUserSid="S-1-0-0", TargetUserName=user,
        TargetDomainName="PC", Status="0xc000006d", FailureReason="%%2313",
        SubStatus="0xc000006a", LogonType="2", LogonProcessName="User32 ",
        AuthenticationPackageName="Negotiate", WorkstationName="PC", TransmittedServices="-",
        LmPackageName="-", KeyLength="0", ProcessId="0x1", ProcessName="C:\\x.exe",
        IpAddress=ip, IpPort="4242",
    )


def _success(record: int = 1) -> str:
    return _xml(
        4624, record, SubjectUserName="PC$", TargetUserName="ali", TargetDomainName="PC",
        LogonType="3", AuthenticationPackageName="NTLM", WorkstationName="-", IpAddress="10.0.0.5",
    )


def _logoff(record: int = 1) -> str:
    return _xml(4634, record, TargetUserSid="S-1-5-21", TargetUserName="ali",
                TargetDomainName="PC", TargetLogonId="0x1", LogonType="3")


def _explicit(record: int = 1) -> str:
    return _xml(4648, record, SubjectUserName="ali", TargetUserName="admin",
                TargetDomainName="PC", IpAddress="-")


async def _poll(monitor: AuthMonitor, *lines: str, returncode: int = 0, stderr: str = ""):
    result = subprocess.CompletedProcess([], returncode, "\n".join(lines), stderr)
    with patch("ihadrs.monitors.auth_monitor.subprocess.run", return_value=result):
        return await monitor._poll_windows_events()


@pytest.fixture
def monitor() -> AuthMonitor:
    return AuthMonitor(CONFIG, types.SimpleNamespace())


@pytest.mark.asyncio
async def test_failed_login_fields(monitor):
    [event] = await _poll(monitor, _failure())
    assert event.event_type == EventType.AUTH_LOGON_FAILURE
    assert event.success is False
    assert (event.target_username, event.target_domain) == ("ali", "PC")
    assert (event.logon_type, event.logon_type_name) == (2, "Interactive")
    assert (event.source_ip, event.source_port) == ("10.0.0.5", 4242)
    assert event.workstation_name == "PC"
    assert event.auth_package == "Negotiate"
    assert event.subject_username == "PC$"
    assert event.failure_reason == "Wrong password"
    assert event.timestamp.isoformat().startswith("2026-12-31T10:00:00")


@pytest.mark.asyncio
async def test_each_event_id_gets_its_own_type(monitor):
    events = await _poll(monitor, _success(1), _logoff(2), _explicit(3))
    assert [e.event_type for e in events] == [
        EventType.AUTH_LOGON_SUCCESS, EventType.AUTH_LOGOFF, EventType.AUTH_EXPLICIT_CREDENTIALS,
    ]
    assert all(e.success for e in events)  # none of these is a failed login
    assert [e.target_username for e in events] == ["ali", "ali", "admin"]
    assert events[0].workstation_name == "" and events[2].source_ip == ""  # Windows writes "-"


@pytest.mark.asyncio
async def test_bad_event_does_not_lose_the_batch(monitor):
    events = await _poll(monitor, _failure(1), "<Event><broken", _failure(3))
    assert len(events) == 2
    assert monitor._status.errors == 1


@pytest.mark.asyncio
async def test_overlapping_polls_report_each_login_once(monitor):
    assert len(await _poll(monitor, _failure(1))) == 1
    assert len(await _poll(monitor, _failure(1), _failure(2))) == 1
    assert await _poll(monitor, returncode=1, stderr="busy") == []
    assert await _poll(monitor, _failure(1), _failure(2)) == []


@pytest.mark.asyncio
async def test_query_error_is_recorded(monitor):
    assert await _poll(monitor, returncode=1, stderr="Access denied") == []
    assert "Access denied" in monitor._status.last_error


@pytest.mark.asyncio
@pytest.mark.parametrize("failures, alerts", [(4, 0), (20, 1)])
async def test_brute_force_counts_real_failures(monitor, failures, alerts):
    emitted: list = []
    engine = DetectionEngine(
        CONFIG, types.SimpleNamespace(publish=lambda e: emitted.append(e.payload)),
    )
    await engine.initialize()
    lines = [_failure(i) for i in range(failures)]
    for _ in range(5):  # the same events stay visible across several polls
        for event in await _poll(monitor, *lines):
            engine.process_event(BusEvent(
                event_type=event.event_type, source="test", payload=event,
            ))
    assert [r for t in emitted for r in t.evidence.triggered_rule_ids] == ["BRUTE_FORCE_AUTH"] * alerts


@pytest.mark.asyncio
async def test_startup_check_does_not_block_the_event_loop(monitor):
    used: list[int] = []

    def run(*_args, **_kwargs):
        used.append(threading.get_ident())
        return subprocess.CompletedProcess([], 0, "4624", "")

    with patch("ihadrs.monitors.auth_monitor.subprocess.run", side_effect=run):
        await monitor._init_windows()
    assert used and used[0] != threading.get_ident()
