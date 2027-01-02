"""
Module: response.auto_responder
Purpose: Executes automated response actions from playbooks.
         Supports semi-auto (waits for approval) and full-auto modes.
         Every action is logged to the audit trail and supports rollback.
Owner: response
Dependencies: response.actions, loguru, asyncio
Performance: Actions execute asynchronously. Each action is isolated —
             one failure does not prevent others from executing.
"""

from __future__ import annotations

import asyncio
import ipaddress
import os
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import psutil
from loguru import logger

from ihadrs.constants import (
    IS_WINDOWS,
    ActionType,
    AttackCategory,
    ResponseMode,
    ResponseStatus,
)
from ihadrs.core.config import IHADRSConfig
from ihadrs.exceptions import (
    ActionNotFoundError,
    InvalidTargetError,
    ProtectedTargetError,
    ResponseError,
)
from ihadrs.models.threats import AutomatedActionRecord, ThreatEvent

# The only actions IHADRS can really perform. Anything else is refused.
SUPPORTED_ACTIONS: tuple[str, ...] = (
    ActionType.KILL_PROCESS.value,
    ActionType.SUSPEND_PROCESS.value,
    ActionType.BLOCK_IP.value,
    ActionType.BLOCK_PROCESS_NETWORK.value,
    ActionType.QUARANTINE_FILE.value,
    ActionType.COLLECT_FORENSICS.value,
)

_PROCESS_ACTIONS = {
    ActionType.KILL_PROCESS.value,
    ActionType.SUSPEND_PROCESS.value,
    ActionType.BLOCK_PROCESS_NETWORK.value,
}

# Stopping any of these crashes Windows, signs the user out or disables Defender.
_CRITICAL_WINDOWS_PROCESSES = {
    "system", "system idle process", "registry", "secure system",
    "memcompression", "memory compression",
    "smss.exe", "csrss.exe", "wininit.exe", "winlogon.exe", "services.exe",
    "lsass.exe", "lsaiso.exe", "svchost.exe", "fontdrvhost.exe", "dwm.exe",
    "msmpeng.exe",
}

_NETSH_DIRECTIONS = {"outbound": "out", "inbound": "in"}


# =============================================================================
# ACTION RESULT
# =============================================================================

@dataclass
class ActionResult:
    """Result of executing a single automated response action."""

    action_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    action_type: str = ""
    target: str = ""
    success: bool = False
    result_message: str = ""
    error_message: str = ""
    rollback_data: dict[str, Any] = field(default_factory=dict)
    executed_at: float = field(default_factory=time.time)
    duration_seconds: float = 0.0
    audited: bool = False  # True once the audit record is stored

    def to_record(self) -> AutomatedActionRecord:
        return AutomatedActionRecord(
            action_type=self.action_type,
            target=self.target,
            success=self.success,
            result_message=self.result_message,
            error_message=self.error_message,
            rollback_available=bool(self.rollback_data),
            rollback_data=self.rollback_data,
        )


@dataclass
class _PendingResponse:
    """Actions that wait for a person to approve them."""

    threat: ThreatEvent
    actions: list[dict[str, Any]]
    expires_at: float


# =============================================================================
# AUTO RESPONDER
# =============================================================================

class AutoResponder:
    """
    Executes automated response actions for detected threats.

    Action execution flow:
    1. Load playbook for threat.attack_category
    2. If semi_auto: wait for approval. Without it, nothing is executed
    3. Execute each action in playbook sequence
    4. Log all actions to audit trail
    5. Update ThreatEvent.response_status

    Rollback flow:
    1. Store rollback_data before each destructive action
    2. If user marks FP: iterate recorded actions in reverse, call rollback
    """

    def __init__(
        self, config: IHADRSConfig, event_store: Optional[Any] = None
    ) -> None:
        self._config = config
        self._event_store = event_store
        self._mode = ResponseMode(config.response.mode)
        self._auto_severities = set(config.response.auto_respond_severities)
        self._confirmation_timeout = config.response.confirmation_timeout_seconds
        self._dry_run = config.response.dry_run
        self._pending: dict[str, _PendingResponse] = {}
        self._pending_lock = threading.Lock()
        self._log = logger.bind(component="AutoResponder")
        self._audit_log = logger.bind(component="audit", audit=True)

    # =========================================================================
    # Main Entry Point
    # =========================================================================

    def handle_event(self, bus_event: Any) -> None:
        """Event bus callback, called from a bus worker thread."""
        if isinstance(bus_event.payload, ThreatEvent):
            asyncio.run(self.respond(bus_event.payload))

    async def respond(self, threat: ThreatEvent) -> list[ActionResult]:
        """
        Execute automated response for a detected threat.

        Args:
            threat: The ThreatEvent requiring response.

        Returns:
            List of ActionResult objects for all executed actions. Empty in
            semi-auto mode, where the actions wait for approve().
        """
        if self._mode == ResponseMode.MANUAL:
            self._log.debug(
                "Response mode is MANUAL — skipping automated response for {id}",
                id=threat.threat_id,
            )
            return []

        if not self._should_auto_respond(threat):
            self._log.debug(
                "Threat {id} severity {sev} not in auto-respond list",
                id=threat.threat_id,
                sev=threat.severity.value,
            )
            return []

        self._log.info(
            "Auto-responding to [{sev}] {cat}: {summary}",
            sev=threat.severity.value,
            cat=threat.attack_category.value,
            summary=threat.summary[:60],
        )

        # Resolve actions from playbook
        actions = self._get_playbook_actions(threat)
        if not actions:
            self._log.debug(
                "No automated actions configured for {cat}",
                cat=threat.attack_category.value,
            )
            return []

        # Semi-auto: nothing runs until somebody approves it
        if self._mode == ResponseMode.SEMI_AUTO:
            self.expire_pending()
            threat.response_status = ResponseStatus.PENDING_APPROVAL
            self._persist(threat)
            with self._pending_lock:
                self._pending[threat.threat_id] = _PendingResponse(
                    threat, actions, time.time() + self._confirmation_timeout
                )
            self._log.warning(
                "{n} action(s) wait for approval for threat {id}",
                n=len(actions),
                id=threat.threat_id,
            )
            return []

        return await self._run_playbook(threat, actions, operator="auto")

    async def _run_playbook(
        self, threat: ThreatEvent, actions: list[dict[str, Any]], operator: str
    ) -> list[ActionResult]:
        """Execute the playbook actions and record the outcome on the threat."""
        threat.response_status = ResponseStatus.EXECUTING
        threat.response_approved_by = operator
        results = await self._execute_actions(threat, actions, operator)

        success_count = sum(1 for r in results if r.success)
        threat.response_status = (
            ResponseStatus.EXECUTED if success_count == len(results)
            else ResponseStatus.FAILED
        )

        # Record actions on the threat
        for result in results:
            threat.automated_actions.append(result.to_record())
        self._persist(threat)

        self._audit_log.info(
            "Response completed for threat {id}: {ok}/{total} actions succeeded",
            id=threat.threat_id,
            ok=success_count,
            total=len(results),
            threat_id=threat.threat_id,
            attack_category=threat.attack_category.value,
        )

        return results

    # =========================================================================
    # Approval (semi-auto mode)
    # =========================================================================

    def list_pending(self) -> list[dict[str, Any]]:
        """Responses that wait for approval."""
        self.expire_pending()
        with self._pending_lock:
            waiting = list(self._pending.values())
        return [
            {
                "threat_id": p.threat.threat_id,
                "severity": p.threat.severity.value,
                "summary": p.threat.summary,
                "expires_at": p.expires_at,
                "actions": [
                    {"action_type": a["action"], "target": self._resolve_target(a, p.threat)}
                    for a in p.actions
                ],
            }
            for p in waiting
        ]

    async def approve(
        self, threat_id: str, operator: str = "api"
    ) -> Optional[list[ActionResult]]:
        """Execute a waiting response. Returns None if nothing is waiting."""
        self.expire_pending()
        with self._pending_lock:
            pending = self._pending.pop(threat_id, None)
        if pending is None:
            return None
        return await self._run_playbook(pending.threat, pending.actions, operator)

    def reject(self, threat_id: str) -> bool:
        """Cancel a waiting response. Returns False if nothing is waiting."""
        self.expire_pending()
        with self._pending_lock:
            pending = self._pending.pop(threat_id, None)
        if pending is None:
            return False
        self._cancel(pending.threat, "rejected")
        return True

    def expire_pending(self) -> None:
        """Cancel responses that nobody approved in time."""
        now = time.time()
        with self._pending_lock:
            expired = [i for i, p in self._pending.items() if p.expires_at <= now]
            threats = [self._pending.pop(i).threat for i in expired]
        for threat in threats:
            self._cancel(threat, "not approved in time")

    def _cancel(self, threat: ThreatEvent, reason: str) -> None:
        threat.response_status = ResponseStatus.CANCELLED
        self._persist(threat)
        self._audit_log.info(
            "Response cancelled for threat {id}: {reason}",
            id=threat.threat_id,
            reason=reason,
        )

    # =========================================================================
    # Action Execution
    # =========================================================================

    async def execute_action(
        self,
        action_type: str,
        target: str,
        params: Optional[dict[str, Any]] = None,
        threat_id: str = "",
        operator: str = "api",
    ) -> ActionResult:
        """
        Execute one action that a person asked for.

        Returns:
            The true result. ``success`` is False if the action did not work.

        Raises:
            ActionNotFoundError:  The action does not exist or is not implemented.
            InvalidTargetError:   The target is malformed or does not exist.
            ProtectedTargetError: The target must never be acted on.
        """
        threat = ThreatEvent(threat_id=threat_id)
        spec = {"action": action_type, "target": target, "params": params or {}}
        try:
            self._check_action(action_type, target, spec["params"])
            if action_type in _PROCESS_ACTIONS and not psutil.pid_exists(int(target)):
                raise InvalidTargetError(target, "no process has this PID")
            if action_type == ActionType.QUARANTINE_FILE.value and not Path(target).is_file():
                raise InvalidTargetError(target, "no such file")
        except ResponseError as exc:
            self._audit(
                ActionResult(action_type=action_type, target=target, error_message=str(exc)),
                threat_id, operator, outcome="rejected",
            )
            raise
        (result,) = await self._execute_actions(threat, [spec], operator)
        return result

    async def _execute_actions(
        self,
        threat: ThreatEvent,
        action_specs: list[dict[str, Any]],
        operator: str,
    ) -> list[ActionResult]:
        """Execute a sequence of actions, continuing even if one fails."""
        results: list[ActionResult] = []

        for spec in action_specs:
            action_type = spec.get("action", "")
            target = self._resolve_target(spec, threat)

            self._log.info(
                "Executing action: {action} on {target}",
                action=action_type,
                target=target,
            )

            start = time.monotonic()
            result = ActionResult(action_type=action_type, target=target)

            try:
                self._check_action(action_type, target, spec.get("params", {}))
                if action_type in _PROCESS_ACTIONS:
                    self._check_same_process(int(target), threat)
                if self._dry_run:
                    result.success = True
                    result.result_message = f"[DRY RUN] {action_type} on {target}"
                else:
                    result = await self._dispatch_action(action_type, target, spec, threat)

            except Exception as exc:
                result.success = False
                result.error_message = str(exc)
                self._log.error(
                    "Action {action} failed: {exc}",
                    action=action_type,
                    exc=exc,
                )

            result.duration_seconds = time.monotonic() - start
            self._audit(result, threat.threat_id, operator)
            results.append(result)

        return results

    async def _dispatch_action(
        self,
        action_type: str,
        target: str,
        spec: dict[str, Any],
        threat: ThreatEvent,
    ) -> ActionResult:
        """Dispatch to the appropriate action handler."""
        params = spec.get("params", {})
        result = ActionResult(action_type=action_type, target=target)

        if action_type == ActionType.SUSPEND_PROCESS.value:
            result = await self._suspend_process(target, params)
        elif action_type == ActionType.KILL_PROCESS.value:
            result = await self._kill_process(target, params)
        elif action_type == ActionType.BLOCK_IP.value:
            result = await self._block_ip(target, params)
        elif action_type == ActionType.BLOCK_PROCESS_NETWORK.value:
            result = await self._block_process_network(target, params)
        elif action_type == ActionType.QUARANTINE_FILE.value:
            result = await self._quarantine_file(target, params)
        elif action_type == ActionType.COLLECT_FORENSICS.value:
            result = await self._collect_forensics(target, params, threat)
        else:
            raise ActionNotFoundError(action_type, list(SUPPORTED_ACTIONS))

        result.action_type = action_type
        result.target = target
        return result

    # =========================================================================
    # Safety Checks
    # =========================================================================

    def _check_action(
        self, action_type: str, target: str, params: dict[str, Any]
    ) -> None:
        """Raise a ResponseError unless the action is real and its target allowed."""
        if action_type not in SUPPORTED_ACTIONS:
            raise ActionNotFoundError(action_type, list(SUPPORTED_ACTIONS))

        if action_type in _PROCESS_ACTIONS:
            pid = self._extract_pid(target)
            if pid is None or pid < 0:
                raise InvalidTargetError(target, "a process ID is needed")
            self._check_process_allowed(pid)
        elif action_type == ActionType.BLOCK_IP.value:
            try:
                address = ipaddress.ip_address(target)
            except ValueError:
                raise InvalidTargetError(target, "a single IP address is needed") from None
            if address.is_loopback or address.is_unspecified or address.is_multicast:
                raise InvalidTargetError(target, "this address cannot be blocked")
            if params.get("direction", "outbound") not in _NETSH_DIRECTIONS:
                raise InvalidTargetError(target, "direction must be outbound or inbound")
        elif action_type == ActionType.QUARANTINE_FILE.value:
            self._check_file_allowed(target)

    @staticmethod
    def _check_process_allowed(pid: int) -> None:
        """Refuse critical system processes and IHADRS itself."""
        if pid in ((0, 4) if IS_WINDOWS else (0, 1)):
            raise ProtectedTargetError(str(pid), "it is part of the operating system")
        me = psutil.Process()
        if pid == me.pid or pid in {p.pid for p in me.parents()}:
            raise ProtectedTargetError(str(pid), "IHADRS runs in it")
        if not IS_WINDOWS:
            return
        try:
            proc = psutil.Process(pid)
            name = proc.name()
        except psutil.NoSuchProcess:
            return
        except psutil.AccessDenied:
            raise ProtectedTargetError(str(pid), "Windows does not allow access") from None
        if name.lower() not in _CRITICAL_WINDOWS_PROCESSES:
            return
        # Malware likes to call itself "lsass.exe", so the location counts too.
        try:
            exe = proc.exe()
        except psutil.Error:
            exe = ""
        system_dirs = [Path(os.environ.get("SystemRoot", r"C:\Windows"))]
        for variable in ("ProgramFiles", "ProgramData"):
            if os.environ.get(variable):
                system_dirs.append(
                    Path(os.environ[variable], "Microsoft", "Windows Defender")
                )
        if os.environ.get("ProgramFiles"):
            system_dirs.append(Path(os.environ["ProgramFiles"], "Windows Defender"))
        if not Path(exe).is_absolute() or any(
            Path(exe).is_relative_to(d) for d in system_dirs
        ):
            raise ProtectedTargetError(str(pid), f"{name} is a critical Windows process")

    @staticmethod
    def _check_file_allowed(target: str) -> None:
        """Refuse folders, network paths, Windows' own files and IHADRS itself."""
        path = Path(target)
        if not path.is_absolute() or str(path).startswith("\\\\"):
            raise InvalidTargetError(target, "a full local file path is needed")
        if path.is_dir():
            raise InvalidTargetError(target, "only single files can be quarantined")
        protected = [Path(__file__).resolve().parents[1]]
        if IS_WINDOWS:
            protected.append(Path(os.environ.get("SystemRoot", r"C:\Windows")))
        resolved = path.resolve()
        if any(resolved.is_relative_to(d) for d in protected):
            raise ProtectedTargetError(target, "it belongs to Windows or IHADRS")

    @staticmethod
    def _check_same_process(pid: int, threat: ThreatEvent) -> None:
        """PIDs are reused, so make sure this is still the detected process."""
        detected = threat.process_context
        if detected is None:
            return
        try:
            proc = psutil.Process(pid)
            same = proc.name().lower() == detected.name.lower()
            if detected.create_time is not None:
                same = same and abs(
                    proc.create_time() - detected.create_time.timestamp()
                ) < 1.0
        except psutil.NoSuchProcess:
            return
        if not same:
            raise InvalidTargetError(
                str(pid), f"the PID no longer belongs to {detected.name}"
            )

    # =========================================================================
    # Action Implementations
    # =========================================================================

    async def _suspend_process(
        self, target: str, params: dict[str, Any]
    ) -> ActionResult:
        """Suspend all threads of a process."""
        result = ActionResult(action_type=ActionType.SUSPEND_PROCESS.value, target=target)
        pid = self._extract_pid(target)

        if pid is None:
            result.error_message = f"Could not extract PID from target: {target}"
            return result

        try:
            proc = psutil.Process(pid)
            proc.suspend()
            result.success = True
            result.result_message = f"Process PID {pid} suspended successfully"
            result.rollback_data = {"pid": pid, "rollback_action": "resume_process"}
            self._log.warning("Process suspended: PID {pid}", pid=pid)
        except psutil.NoSuchProcess:
            result.success = True  # Already gone — consider success
            result.result_message = f"Process PID {pid} no longer exists"
        except psutil.AccessDenied as exc:
            result.error_message = f"Access denied suspending PID {pid}: {exc}"
        except Exception as exc:
            result.error_message = str(exc)

        return result

    async def _kill_process(
        self, target: str, params: dict[str, Any]
    ) -> ActionResult:
        """Terminate a process (SIGKILL / TerminateProcess)."""
        result = ActionResult(action_type=ActionType.KILL_PROCESS.value, target=target)
        pid = self._extract_pid(target)

        if pid is None:
            result.error_message = f"Could not extract PID: {target}"
            return result

        try:
            proc = psutil.Process(pid)
            name = proc.name()
            force = params.get("force", True)
            if force:
                proc.kill()   # SIGKILL
            else:
                proc.terminate()  # SIGTERM
            result.success = True
            result.result_message = f"Process {name} (PID {pid}) terminated"
            self._log.warning("Process killed: {name} PID {pid}", name=name, pid=pid)
        except psutil.NoSuchProcess:
            result.success = True
            result.result_message = f"Process PID {pid} no longer exists"
        except psutil.AccessDenied as exc:
            result.error_message = f"Access denied killing PID {pid}: {exc}"
        except Exception as exc:
            result.error_message = str(exc)

        return result

    async def _block_ip(
        self, target: str, params: dict[str, Any]
    ) -> ActionResult:
        """Block an IP address via Windows Firewall / iptables."""
        result = ActionResult(action_type=ActionType.BLOCK_IP.value, target=target)

        try:
            direction = params.get("direction", "outbound")

            if IS_WINDOWS:
                import subprocess
                rule_name = f"IHADRS_Block_{target}_{direction}"
                cmd = [
                    "netsh", "advfirewall", "firewall", "add", "rule",
                    f"name={rule_name}",
                    "protocol=any",
                    f"dir={_NETSH_DIRECTIONS[direction]}",
                    f"remoteip={target}",
                    "action=block",
                ]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
                if proc.returncode == 0:
                    result.success = True
                    result.result_message = f"Blocked {direction} traffic to {target}"
                    result.rollback_data = {
                        "rule_name": rule_name,
                        "rollback_action": "delete_firewall_rule",
                    }
                else:
                    result.error_message = f"netsh failed: {self._output(proc)}"
            else:
                import subprocess
                cmd = ["iptables", "-A", "OUTPUT", "-d", target, "-j", "DROP"]
                proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
                if proc.returncode == 0:
                    result.success = True
                    result.result_message = f"iptables rule added for {target}"
                else:
                    result.error_message = f"iptables failed: {self._output(proc)}"

            if result.success:
                self._log.warning("IP blocked: {ip} ({dir})", ip=target, dir=direction)

        except Exception as exc:
            result.error_message = str(exc)

        return result

    async def _block_process_network(
        self, target: str, params: dict[str, Any]
    ) -> ActionResult:
        """Block all network access for a specific process (Windows Firewall)."""
        result = ActionResult(action_type=ActionType.BLOCK_PROCESS_NETWORK.value, target=target)
        pid = self._extract_pid(target)

        try:
            exe_path = psutil.Process(pid).exe()

            if IS_WINDOWS:
                import subprocess
                rule_name = f"IHADRS_BlockProc_{pid}"
                cmd = [
                    "netsh", "advfirewall", "firewall", "add", "rule",
                    f"name={rule_name}",
                    "protocol=any",
                    "dir=out",
                    f"program={exe_path}",
                    "action=block",
                ]
                proc_result = subprocess.run(cmd, capture_output=True, text=True, timeout=10)
                if proc_result.returncode == 0:
                    result.success = True
                    result.result_message = f"Network blocked for {exe_path}"
                    result.rollback_data = {
                        "rule_name": rule_name,
                        "rollback_action": "delete_firewall_rule",
                    }
                else:
                    result.error_message = f"netsh failed: {self._output(proc_result)}"
            else:
                result.error_message = "Only supported on Windows"

        except Exception as exc:
            result.error_message = str(exc)

        return result

    async def _quarantine_file(
        self, target: str, params: dict[str, Any]
    ) -> ActionResult:
        """Move a file to the IHADRS quarantine directory."""
        result = ActionResult(action_type=ActionType.QUARANTINE_FILE.value, target=target)

        try:
            import shutil

            source = Path(target)
            if not source.exists():
                result.success = True
                result.result_message = f"File {target} no longer exists"
                return result

            quarantine_dir = Path("./data/quarantine")
            quarantine_dir.mkdir(parents=True, exist_ok=True)
            dest = quarantine_dir / f"{source.name}.ihadrs_quarantine"
            shutil.move(str(source), str(dest))
            result.success = True
            result.result_message = f"File quarantined: {dest}"
            result.rollback_data = {
                "original_path": str(source),
                "quarantine_path": str(dest),
                "rollback_action": "restore_file",
            }
            self._log.warning("File quarantined: {src} → {dst}", src=source, dst=dest)

        except Exception as exc:
            result.error_message = str(exc)

        return result

    async def _collect_forensics(
        self,
        target: str,
        params: dict[str, Any],
        threat: ThreatEvent,
    ) -> ActionResult:
        """Collect basic forensic snapshot (process list, network state, etc.)."""
        result = ActionResult(action_type=ActionType.COLLECT_FORENSICS.value, target=target)

        try:
            import json

            forensics_dir = Path("./data/forensics")
            forensics_dir.mkdir(parents=True, exist_ok=True)
            timestamp = int(time.time())
            output_file = forensics_dir / f"forensics_{threat.threat_id[:8]}_{timestamp}.json"

            snapshot: dict[str, Any] = {
                "threat_id": threat.threat_id,
                "collected_at": timestamp,
                "running_processes": [],
                "network_connections": [],
            }

            # Process list
            for proc in psutil.process_iter(["pid", "name", "exe", "cmdline"]):
                try:
                    info = proc.as_dict(attrs=["pid", "name", "exe"])
                    snapshot["running_processes"].append(info)
                except Exception:
                    pass

            # Network connections
            try:
                for conn in psutil.net_connections():
                    snapshot["network_connections"].append({
                        "pid": conn.pid,
                        "local": f"{conn.laddr.ip}:{conn.laddr.port}" if conn.laddr else "",
                        "remote": f"{conn.raddr.ip}:{conn.raddr.port}" if conn.raddr else "",
                        "status": conn.status,
                    })
            except Exception:
                pass

            with output_file.open("w") as f:
                json.dump(snapshot, f, indent=2, default=str)

            result.success = True
            result.result_message = f"Forensics saved: {output_file}"

        except Exception as exc:
            result.error_message = str(exc)

        return result

    # =========================================================================
    # Rollback
    # =========================================================================

    async def rollback_action(self, action_record: AutomatedActionRecord) -> bool:
        """
        Undo a previously executed action using its rollback data.

        Args:
            action_record: The AutomatedActionRecord from the ThreatEvent.

        Returns:
            True if rollback succeeded.
        """
        if not action_record.rollback_data:
            self._log.warning(
                "No rollback data for action {action}",
                action=action_record.action_type,
            )
            return False

        rollback_action = action_record.rollback_data.get("rollback_action", "")
        target = action_record.target

        try:
            if rollback_action == "resume_process":
                pid = action_record.rollback_data.get("pid")
                psutil.Process(pid).resume()
                self._log.info("Rolled back: resumed PID {pid}", pid=pid)
                return True

            elif rollback_action == "delete_firewall_rule":
                rule_name = action_record.rollback_data.get("rule_name", "")
                if IS_WINDOWS:
                    import subprocess
                    subprocess.run(
                        ["netsh", "advfirewall", "firewall", "delete", "rule",
                         f"name={rule_name}"],
                        capture_output=True, timeout=10,
                    )
                self._log.info("Rolled back: removed firewall rule {r}", r=rule_name)
                return True

            elif rollback_action == "restore_file":
                import shutil
                src = Path(action_record.rollback_data["quarantine_path"])
                dst = Path(action_record.rollback_data["original_path"])
                shutil.move(str(src), str(dst))
                self._log.info("Rolled back: restored file to {dst}", dst=dst)
                return True

            else:
                self._log.warning(
                    "Unknown rollback action: {ra}", ra=rollback_action
                )
                return False

        except Exception as exc:
            self._log.error(
                "Rollback failed for {action}: {exc}",
                action=action_record.action_type,
                exc=exc,
            )
            return False

    # =========================================================================
    # Helpers
    # =========================================================================

    def _should_auto_respond(self, threat: ThreatEvent) -> bool:
        return threat.severity.value in self._auto_severities

    def _get_playbook_actions(
        self, threat: ThreatEvent
    ) -> list[dict[str, Any]]:
        """Return automated action specs from playbooks for the threat category."""
        # Playbooks are embedded in the recommender for simplicity
        # Minimal built-in actions per category
        category = threat.attack_category

        pid = ""
        if threat.process_context:
            pid = str(threat.process_context.pid)

        action_map: dict[AttackCategory, list[dict[str, Any]]] = {
            AttackCategory.RANSOMWARE: [
                {"action": ActionType.SUSPEND_PROCESS.value, "target_type": "pid",
                 "target": pid, "params": {"force": True}},
                {"action": ActionType.BLOCK_PROCESS_NETWORK.value, "target_type": "pid",
                 "target": pid},
                {"action": ActionType.COLLECT_FORENSICS.value, "target_type": "pid",
                 "target": pid, "params": {}},
            ],
            AttackCategory.MALWARE_EXECUTION: [
                {"action": ActionType.SUSPEND_PROCESS.value, "target_type": "pid",
                 "target": pid, "params": {}},
                {"action": ActionType.COLLECT_FORENSICS.value, "target_type": "pid",
                 "target": pid, "params": {}},
            ],
            AttackCategory.CREDENTIAL_THEFT: [
                {"action": ActionType.KILL_PROCESS.value, "target_type": "pid",
                 "target": pid, "params": {"force": True}},
            ],
            AttackCategory.C2_COMMUNICATION: [
                {"action": ActionType.BLOCK_PROCESS_NETWORK.value, "target_type": "pid",
                 "target": pid},
                {"action": ActionType.COLLECT_FORENSICS.value, "target_type": "pid",
                 "target": pid, "params": {}},
            ],
        }
        return action_map.get(category, [])

    def _resolve_target(
        self, spec: dict[str, Any], threat: ThreatEvent
    ) -> str:
        """Resolve the target string for an action spec."""
        target_type = spec.get("target_type", "")
        target = spec.get("target", "")

        if target_type == "pid" and threat.process_context:
            return str(threat.process_context.pid)

        return str(target)

    @staticmethod
    def _extract_pid(target: str) -> Optional[int]:
        """Extract PID integer from a target string."""
        try:
            return int(str(target).strip())
        except (ValueError, TypeError):
            return None

    @staticmethod
    def _output(proc: Any) -> str:
        """The error text of a finished command. netsh writes it to stdout."""
        return (proc.stderr or proc.stdout or "").strip() or f"exit code {proc.returncode}"

    def _audit(
        self,
        result: ActionResult,
        threat_id: str,
        operator: str,
        outcome: str = "",
    ) -> None:
        """Write one action to the audit log file and the audit table."""
        outcome = outcome or ("success" if result.success else "failure")
        self._audit_log.info(
            "Action {action} on {target}: {status}",
            action=result.action_type,
            target=result.target,
            status=outcome.upper(),
            threat_id=threat_id,
            operator=operator,
            result_message=result.result_message,
            error=result.error_message,
        )
        if self._event_store is None:
            return
        try:
            self._event_store.save_audit_record_sync(
                action_type=result.action_type,
                component="AutoResponder",
                target=result.target,
                threat_id=threat_id,
                operator=operator,
                result=outcome,
                details={
                    "message": result.result_message,
                    "error": result.error_message,
                    "dry_run": self._dry_run,
                },
            )
            result.audited = True
        except Exception as exc:
            self._log.error("Could not store the audit record: {exc}", exc=exc)

    def _persist(self, threat: ThreatEvent) -> None:
        """Store the threat's new response status and actions."""
        if self._event_store is None:
            return
        try:
            self._event_store.save_threat_response(threat.to_dict())
        except Exception as exc:
            self._log.error("Could not store the response status: {exc}", exc=exc)
