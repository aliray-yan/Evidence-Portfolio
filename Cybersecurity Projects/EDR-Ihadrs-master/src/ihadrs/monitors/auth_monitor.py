"""
Module: monitors.auth_monitor
Purpose: Authentication event monitoring.
         Windows: reads Security Event Log (Event IDs 4624, 4625, etc.)
         Linux: parses /var/log/auth.log for PAM/SSH events.
Owner: monitors
"""
from __future__ import annotations

import asyncio
import re
import socket
import subprocess
import time
from datetime import datetime
from typing import Optional
from xml.etree import ElementTree

from ihadrs.constants import IS_WINDOWS, WINDOWS_EVENT_IDS, MonitorType, EventType
from ihadrs.core.config import IHADRSConfig
from ihadrs.core.event_bus import EventBus
from ihadrs.core.resource_manager import ResourceManager
from ihadrs.exceptions import MonitorInitializationError
from ihadrs.models.events import AuthenticationEvent
from ihadrs.monitors.base import BaseMonitor

_WINDOWS_EVENT_TYPES = {
    WINDOWS_EVENT_IDS["LOGON_SUCCESS"]: EventType.AUTH_LOGON_SUCCESS,
    WINDOWS_EVENT_IDS["LOGON_FAILURE"]: EventType.AUTH_LOGON_FAILURE,
    WINDOWS_EVENT_IDS["LOGOFF"]: EventType.AUTH_LOGOFF,
    WINDOWS_EVENT_IDS["LOGON_EXPLICIT_CREDENTIALS"]: EventType.AUTH_EXPLICIT_CREDENTIALS,
}
_LOGON_TYPE_NAMES = {
    2: "Interactive", 3: "Network", 4: "Batch",
    5: "Service", 7: "Unlock", 8: "NetworkCleartext",
    10: "RemoteInteractive", 11: "CachedInteractive",
}
_FAILURE_REASONS = {
    "0xc0000064": "Unknown username",
    "0xc000006a": "Wrong password",
    "0xc0000072": "Account disabled",
    "0xc0000234": "Account locked out",
}
_EVENT_NS = {"e": "http://schemas.microsoft.com/win/2004/08/events/event"}
_MAX_LOOKBACK_SECONDS = 300  # Keeps the query fast after the PC wakes from sleep


def _query_command(lookback_seconds: int) -> str:
    """
    PowerShell that prints each recent login entry as one line of XML, oldest first.

    Not Get-WinEvent: it fails when an entry's message text cannot be rendered,
    and reports "no events" when access is denied.
    """
    ids = " or ".join(f"EventID={event_id}" for event_id in _WINDOWS_EVENT_TYPES)
    age = f"TimeCreated[timediff(@SystemTime) <= {lookback_seconds * 1000}]"
    return f"""
[Console]::OutputEncoding = New-Object Text.UTF8Encoding $false
$ns = 'System.Diagnostics.Eventing.Reader'
try {{
    $query = New-Object "$ns.EventLogQuery" 'Security', 'LogName', '*[System[({ids}) and {age}]]'
    $reader = New-Object "$ns.EventLogReader" $query
    while ($entry = $reader.ReadEvent()) {{ $entry.ToXml() -replace '[\\r\\n]+', ' ' }}
}} catch {{
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}}
"""


class AuthMonitor(BaseMonitor):
    """
    Authentication event monitor — cross-platform.

    Windows: Uses PowerShell Get-WinEvent to read Security Event Log.
    Linux:   Parses /var/log/auth.log using tail.
    """

    def __init__(
        self,
        config: IHADRSConfig,
        event_bus: EventBus,
        resource_manager: Optional[ResourceManager] = None,
    ) -> None:
        super().__init__(config, event_bus, resource_manager)
        self._monitor_type = MonitorType.AUTHENTICATION
        self._poll_interval = config.monitors.auth_poll_interval
        self._status.monitor_type = MonitorType.AUTHENTICATION
        self._status.name = "AuthMonitor"
        self._status.poll_interval_seconds = self._poll_interval
        self._hostname = socket.gethostname()
        self._last_poll_time: float = time.time()
        self._seen_entries: set[str] = set()

    async def initialize(self) -> None:
        if IS_WINDOWS:
            await self._init_windows()
        else:
            await self._init_linux()
        self._mark_initialized()

    async def _init_windows(self) -> None:
        """Verify access to Windows Security Event Log."""
        try:
            # Runs on the main event loop, so keep the slow PowerShell call off it
            result = await asyncio.to_thread(
                subprocess.run,
                ["powershell", "-Command",
                 "Get-EventLog -LogName Security -Newest 1 -ErrorAction Stop | "
                 "Select-Object -ExpandProperty EventID"],
                capture_output=True, text=True, timeout=10,
            )
            if result.returncode != 0:
                raise MonitorInitializationError(
                    "AuthMonitor",
                    f"Cannot read Security Event Log: {result.stderr}",
                )
            self._log.info("AuthMonitor: Windows Security Event Log accessible.")
        except subprocess.TimeoutExpired:
            raise MonitorInitializationError(
                "AuthMonitor",
                "Timeout reading Security Event Log — run as Administrator.",
            )
        except FileNotFoundError:
            raise MonitorInitializationError(
                "AuthMonitor",
                "PowerShell not found — required for Windows auth monitoring.",
            )

    async def _init_linux(self) -> None:
        """Verify access to auth.log on Linux."""
        import os
        auth_logs = ["/var/log/auth.log", "/var/log/secure"]
        for log_path in auth_logs:
            if os.path.exists(log_path):
                self._auth_log_path = log_path
                self._log.info("AuthMonitor: Using {p}", p=log_path)
                return
        raise MonitorInitializationError(
            "AuthMonitor",
            "No auth log found at /var/log/auth.log or /var/log/secure.",
        )

    async def stop(self) -> None:
        await self._base_stop()

    async def _run_monitor_loop(self) -> None:
        self._log.debug("AuthMonitor loop started.")
        while not self._stop_event.is_set():
            try:
                if IS_WINDOWS:
                    events = await self._poll_windows_events()
                else:
                    events = await self._poll_linux_events()
                if events:
                    self._publish_many(events)  # type: ignore[arg-type]
            except Exception as exc:
                self._record_error(exc, "auth poll")
            await self._sleep_poll_interval()
        self._log.debug("AuthMonitor loop exited.")

    async def _poll_windows_events(self) -> list[AuthenticationEvent]:
        """
        Read recent Security Event Log entries via PowerShell.

        Polls overlap so no login is missed; entries already seen are skipped.
        """
        started = time.time()
        lookback = min(int(started - self._last_poll_time) + 10, _MAX_LOOKBACK_SECONDS)
        try:
            result = subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                 _query_command(lookback)],
                capture_output=True, encoding="utf-8", errors="replace", timeout=15,
            )
            if result.returncode != 0:
                raise RuntimeError(result.stderr.strip())
        except Exception as exc:
            self._record_error(exc, "Windows auth event poll")
            return []

        lines = [line for line in result.stdout.splitlines() if line.strip()]
        new_lines = [line for line in lines if line not in self._seen_entries]
        self._seen_entries = set(lines)
        self._last_poll_time = started

        events: list[AuthenticationEvent] = []
        for line in new_lines:
            try:
                events.append(self._parse_windows_event(line))
            except Exception as exc:
                self._record_error(exc, "Windows auth event parse")
        return events

    def _parse_windows_event(self, xml: str) -> AuthenticationEvent:
        """Build an event from its XML, reading fields by name as each ID orders them differently."""
        root = ElementTree.fromstring(xml)
        event_id = int(root.findtext("e:System/e:EventID", namespaces=_EVENT_NS))
        created = root.find("e:System/e:TimeCreated", _EVENT_NS).attrib["SystemTime"]
        data = {
            item.get("Name"): (item.text or "").strip()
            for item in root.iterfind("e:EventData/e:Data", _EVENT_NS)
        }

        def text(name: str) -> str:
            value = data.get(name, "")
            return "" if value == "-" else value  # Windows writes "-" for "not set"

        success = event_id != WINDOWS_EVENT_IDS["LOGON_FAILURE"]
        logon_type = int(text("LogonType") or 0)
        reason = ""
        if not success:
            # SubStatus is the specific cause; it is 0x0 when only Status is set
            code = next((c for c in (text("SubStatus"), text("Status")) if c and int(c, 16)), "")
            reason = _FAILURE_REASONS.get(code.lower(), code)

        return AuthenticationEvent(
            event_type=_WINDOWS_EVENT_TYPES[event_id],
            source_monitor=MonitorType.AUTHENTICATION,
            timestamp=datetime.fromisoformat(created),
            hostname=self._hostname,
            windows_event_id=event_id,
            success=success,
            logon_type=logon_type,
            logon_type_name=_LOGON_TYPE_NAMES.get(logon_type, str(logon_type)),
            target_username=text("TargetUserName"),
            target_domain=text("TargetDomainName"),
            subject_username=text("SubjectUserName"),
            subject_domain=text("SubjectDomainName"),
            source_ip=text("IpAddress"),
            source_port=int(text("IpPort") or 0),
            workstation_name=text("WorkstationName"),
            auth_package=text("AuthenticationPackageName"),
            failure_reason=reason,
        )

    async def _poll_linux_events(self) -> list[AuthenticationEvent]:
        """
        Parse new auth.log entries via tail.
        Returns authentication events since last poll.
        """
        events: list[AuthenticationEvent] = []
        try:
            result = subprocess.run(
                ["tail", "-n", "50", self._auth_log_path],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode != 0:
                return []

            # Parse PAM / sshd patterns
            fail_patterns = [
                r"Failed password for (?:invalid user )?(?P<user>\S+) from (?P<ip>[\d.]+)",
                r"authentication failure.*user=(?P<user>\S+)",
                r"FAILED LOGIN.*FOR (?P<user>\S+)",
            ]
            success_patterns = [
                r"Accepted \S+ for (?P<user>\S+) from (?P<ip>[\d.]+)",
                r"session opened for user (?P<user>\S+)",
            ]

            for line in result.stdout.splitlines():
                for pattern in fail_patterns:
                    m = re.search(pattern, line, re.IGNORECASE)
                    if m:
                        ev = AuthenticationEvent(
                            event_type=EventType.AUTH_LOGON_FAILURE,
                            source_monitor=MonitorType.AUTHENTICATION,
                            hostname=self._hostname,
                            success=False,
                            target_username=m.group("user") if "user" in m.groupdict() else "",
                            source_ip=m.group("ip") if "ip" in m.groupdict() else "",
                        )
                        events.append(ev)
                        break

                for pattern in success_patterns:
                    m = re.search(pattern, line, re.IGNORECASE)
                    if m:
                        ev = AuthenticationEvent(
                            event_type=EventType.AUTH_LOGON_SUCCESS,
                            source_monitor=MonitorType.AUTHENTICATION,
                            hostname=self._hostname,
                            success=True,
                            target_username=m.group("user") if "user" in m.groupdict() else "",
                            source_ip=m.group("ip") if "ip" in m.groupdict() else "",
                        )
                        events.append(ev)
                        break

        except Exception as exc:
            self._record_error(exc, "Linux auth log parse")

        return events