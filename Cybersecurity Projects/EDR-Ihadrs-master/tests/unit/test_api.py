"""
Unit tests for Phase 6 — REST API.

Tests cover:
    APIServer:      build, auth guard, rate limiting, all endpoints
    Rate Limiter:   token bucket logic
    Health probe:   /healthz no-auth endpoint
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest


# =============================================================================
# HELPERS
# =============================================================================

def _make_config(tmp_path: Path, api_enabled: bool = True) -> Any:
    from ihadrs.core.config import IHADRSConfig
    return IHADRSConfig.model_validate({
        "app": {"require_admin": False},
        "logging": {"console_output": False, "level": "WARNING"},
        "api": {
            "enabled": api_enabled,
            "host": "127.0.0.1",
            "port": 18765,
            "token": "test-token-for-unit-tests",
            "cors_origins": ["http://localhost:18765"],
            "rate_limit_requests": 100,
            "rate_limit_window_seconds": 60,
        },
        "detection": {"rules_file": "config/rules.yaml"},
        "response": {"mode": "manual"},
        "monitors": {"file_watch_paths": [str(tmp_path)], "ip_whitelist": []},
    })


def _make_test_client(config: Any) -> Any:
    """Build a FastAPI TestClient without starting uvicorn."""
    from fastapi.testclient import TestClient
    from ihadrs.api.server import APIServer

    server = APIServer(config)
    app = server._build_app()
    return TestClient(app, raise_server_exceptions=True, base_url="http://127.0.0.1:18765"), server


AUTH_HEADERS = {"X-IHADRS-Token": "test-token-for-unit-tests"}
BAD_HEADERS = {"X-IHADRS-Token": "wrong-token"}


# =============================================================================
# RATE LIMITER TESTS
# =============================================================================

class TestRateLimiter:

    def test_passes_under_limit(self):
        from ihadrs.api.server import _RateLimiter
        rl = _RateLimiter(requests_per_window=10, window_seconds=60)
        for _ in range(10):
            rl.check("client1")  # Should not raise

    def test_raises_at_limit(self):
        from ihadrs.api.server import _RateLimiter
        from ihadrs.exceptions import RateLimitError
        rl = _RateLimiter(requests_per_window=3, window_seconds=60)
        for _ in range(3):
            rl.check("client1")
        with pytest.raises(RateLimitError):
            rl.check("client1")

    def test_different_clients_tracked_separately(self):
        from ihadrs.api.server import _RateLimiter
        rl = _RateLimiter(requests_per_window=2, window_seconds=60)
        rl.check("client1")
        rl.check("client1")
        # client2 is unaffected
        rl.check("client2")
        rl.check("client2")

    def test_limit_resets_after_window(self):
        from ihadrs.api.server import _RateLimiter
        from ihadrs.exceptions import RateLimitError
        rl = _RateLimiter(requests_per_window=2, window_seconds=1)
        rl.check("c")
        rl.check("c")
        with pytest.raises(RateLimitError):
            rl.check("c")

        time.sleep(1.1)
        # Window expired — should pass again
        rl.check("c")  # Should not raise


# =============================================================================
# HEALTH PROBE (no auth)
# =============================================================================

class TestHealthProbe:

    def test_healthz_returns_ok(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get("/healthz")
        assert response.status_code == 200
        data = response.json()
        assert data["status"] == "ok"
        assert "version" in data

    def test_healthz_no_auth_required(self, tmp_path):
        """Health probe works without any authentication token."""
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        # No headers at all
        response = client.get("/healthz")
        assert response.status_code == 200


# =============================================================================
# AUTHENTICATION TESTS
# =============================================================================

class TestAuthentication:

    def test_missing_token_returns_401(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get("/api/v1/status")
        assert response.status_code == 401

    def test_wrong_token_returns_401(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get("/api/v1/status", headers=BAD_HEADERS)
        assert response.status_code == 401

    def test_correct_token_returns_200(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get("/api/v1/status", headers=AUTH_HEADERS)
        assert response.status_code == 200

    def test_bearer_token_format_accepted(self, tmp_path):
        """Authorization: Bearer {token} format is also accepted."""
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get(
            "/api/v1/status",
            headers={"Authorization": "Bearer test-token-for-unit-tests"},
        )
        assert response.status_code == 200


# =============================================================================
# STATUS ENDPOINT
# =============================================================================

class TestStatusEndpoint:

    def test_returns_version(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get("/api/v1/status", headers=AUTH_HEADERS)
        assert response.status_code == 200
        data = response.json()
        assert "version" in data
        assert data["version"]

    def test_returns_status_field(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get("/api/v1/status", headers=AUTH_HEADERS)
        data = response.json()
        assert "status" in data
        assert data["status"] == "running"

    def test_returns_monitors_list(self, tmp_path):
        config = _make_config(tmp_path)
        client, server = _make_test_client(config)
        server.monitors = []
        response = client.get("/api/v1/status", headers=AUTH_HEADERS)
        data = response.json()
        assert "monitors" in data
        assert isinstance(data["monitors"], list)

    @staticmethod
    def _monitor(running=True, health="healthy"):
        return MagicMock(
            **{"name": "ProcessMonitor"},
            health_check=AsyncMock(return_value={
                "name": "ProcessMonitor", "running": running, "status": health, "issues": [],
            }),
        )

    @staticmethod
    def _engine(active=28, total=30):
        engine = MagicMock(rule_count=active)
        engine.get_metrics.return_value = {}
        engine._rule_evaluator._all_rules = [None] * total
        return engine

    def _status(self, tmp_path, monitors, failed=None, engine=None):
        client, server = _make_test_client(_make_config(tmp_path))
        server.monitors = monitors
        server.failed_monitors = failed or {}
        server.detection_engine = engine or self._engine()
        return client.get("/api/v1/status", headers=AUTH_HEADERS).json()

    def test_protected_only_when_every_monitor_is_healthy(self, tmp_path):
        good = self._monitor()
        assert self._status(tmp_path, [good, good])["protection"]["state"] == "protected"

        stopped = self._status(tmp_path, [good, self._monitor(running=False, health="failed")])
        assert stopped["protection"] == {
            "state": "partial", "summary": "Partly protected: 1 of 2 monitors working",
        }
        degraded = self._status(tmp_path, [good, self._monitor(health="degraded")])
        assert degraded["protection"]["state"] == "partial"

    def test_not_protected_without_monitors_or_rules(self, tmp_path):
        assert self._status(tmp_path, [])["protection"]["state"] == "unprotected"
        stopped = self._monitor(running=False, health="failed")
        assert self._status(tmp_path, [stopped])["protection"]["state"] == "unprotected"
        no_rules = self._status(tmp_path, [self._monitor()], engine=self._engine(active=0))
        assert no_rules["protection"]["state"] == "unprotected"

    def test_monitors_that_failed_are_listed(self, tmp_path):
        broken = MagicMock(health_check=AsyncMock(side_effect=RuntimeError("boom")))
        broken.name = "FileMonitor"
        data = self._status(tmp_path, [self._monitor(), broken],
                            failed={"authentication": "run as Administrator"})
        by_name = {m["name"]: m for m in data["monitors"]}
        assert by_name["FileMonitor"]["running"] is False
        assert by_name["authentication"]["issues"] == ["run as Administrator"]
        assert data["protection"]["summary"] == "Partly protected: 1 of 3 monitors working"

    def test_uptime_and_rule_totals_are_real(self, tmp_path):
        data = self._status(tmp_path, [self._monitor()])
        assert 0 <= data["uptime_seconds"] < 60
        assert (data["detection"]["rule_count"], data["detection"]["rule_total"]) == (28, 30)


# =============================================================================
# FAILURES ARE ERRORS, NOT EMPTY LISTS
# =============================================================================

class TestFailuresAreReported:

    @pytest.mark.parametrize("path", ["events", "threats", "threats/some-id", "stats", "rules"])
    def test_missing_component_is_unavailable(self, tmp_path, path):
        client, _ = _make_test_client(_make_config(tmp_path))
        assert client.get(f"/api/v1/{path}", headers=AUTH_HEADERS).status_code == 503

    @pytest.mark.parametrize("path,method", [
        ("events", "get_events"),
        ("threats", "get_threats"),
        ("threats/some-id", "get_threat_by_id"),
        ("stats", "get_threat_stats"),
    ])
    def test_database_error_is_an_error(self, tmp_path, path, method):
        client, server = _make_test_client(_make_config(tmp_path))
        server.event_store = MagicMock(**{method: AsyncMock(side_effect=RuntimeError("disk full"))})
        response = client.get(f"/api/v1/{path}", headers=AUTH_HEADERS)
        assert response.status_code == 500
        assert "disk full" not in response.text


# =============================================================================
# EVENTS ENDPOINT
# =============================================================================

class TestEventsEndpoint:

    def test_with_mock_event_store(self, tmp_path):
        config = _make_config(tmp_path)
        client, server = _make_test_client(config)

        mock_store = AsyncMock()
        mock_store.get_events = AsyncMock(return_value=[
            {"event_id": "evt-001", "event_type": "process.created"}
        ])
        server.event_store = mock_store

        response = client.get("/api/v1/events", headers=AUTH_HEADERS)
        assert response.status_code == 200
        data = response.json()
        assert len(data["events"]) == 1
        assert data["events"][0]["event_id"] == "evt-001"

    def test_pagination_params_passed_to_store(self, tmp_path):
        config = _make_config(tmp_path)
        client, server = _make_test_client(config)

        mock_store = AsyncMock()
        mock_store.get_events = AsyncMock(return_value=[])
        server.event_store = mock_store

        client.get("/api/v1/events?limit=25&offset=100", headers=AUTH_HEADERS)
        mock_store.get_events.assert_called_once_with(
            limit=25, offset=100, event_type=None, severity=None
        )

    def test_limit_capped_at_500(self, tmp_path):
        """Limit > 500 is rejected by validation."""
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get("/api/v1/events?limit=999", headers=AUTH_HEADERS)
        assert response.status_code == 422  # Unprocessable Entity


# =============================================================================
# THREATS ENDPOINT
# =============================================================================

class TestThreatsEndpoint:

    def test_get_threat_by_id_not_found(self, tmp_path):
        config = _make_config(tmp_path)
        client, server = _make_test_client(config)

        mock_store = AsyncMock()
        mock_store.get_threat_by_id = AsyncMock(return_value=None)
        server.event_store = mock_store

        response = client.get("/api/v1/threats/nonexistent-id", headers=AUTH_HEADERS)
        assert response.status_code == 404

    def test_get_threat_by_id_found(self, tmp_path):
        config = _make_config(tmp_path)
        client, server = _make_test_client(config)

        threat_data = {
            "threat_id": "threat-001",
            "severity": "HIGH",
            "attack_category": "Ransomware",
        }
        mock_store = AsyncMock()
        mock_store.get_threat_by_id = AsyncMock(return_value=threat_data)
        server.event_store = mock_store

        response = client.get("/api/v1/threats/threat-001", headers=AUTH_HEADERS)
        assert response.status_code == 200
        data = response.json()
        assert data["threat_id"] == "threat-001"

    def test_mark_false_positive(self, tmp_path):
        config = _make_config(tmp_path)
        client, server = _make_test_client(config)

        mock_store = AsyncMock()
        mock_store.mark_false_positive = AsyncMock(return_value=None)
        server.event_store = mock_store

        response = client.post(
            "/api/v1/threats/threat-001/fp",
            headers=AUTH_HEADERS,
            json={"reason": "Legitimate software update", "marked_by": "analyst"},
        )
        assert response.status_code == 200
        data = response.json()
        assert data["success"] is True
        mock_store.mark_false_positive.assert_called_once()


# =============================================================================
# STATS ENDPOINT
# =============================================================================

class TestStatsEndpoint:

    def test_with_mock_store(self, tmp_path):
        config = _make_config(tmp_path)
        client, server = _make_test_client(config)

        stats = {
            "total_threats": 42,
            "by_severity": {"CRITICAL": 5, "HIGH": 15, "MEDIUM": 22},
            "window_hours": 24,
        }
        mock_store = AsyncMock()
        mock_store.get_threat_stats = AsyncMock(return_value=stats)
        server.event_store = mock_store

        response = client.get("/api/v1/stats?hours=24", headers=AUTH_HEADERS)
        assert response.status_code == 200
        data = response.json()
        assert data["total_threats"] == 42


# =============================================================================
# RULES ENDPOINT
# =============================================================================

class TestRulesEndpoint:

    def test_returns_rules_from_engine(self, tmp_path):
        from pathlib import Path as Pth
        if not Pth("config/rules.yaml").exists():
            pytest.skip("config/rules.yaml not found")

        config = _make_config(tmp_path)
        client, server = _make_test_client(config)

        # Inject a mock detection engine with real rules
        from ihadrs.detection.rule_engine import RuleLoader, RuleEvaluator
        rules = RuleLoader.load_rules(Pth("config/rules.yaml"))
        evaluator = RuleEvaluator(rules)

        mock_engine = MagicMock()
        mock_engine._rule_evaluator = evaluator
        mock_engine._rule_evaluator._all_rules = rules
        server.detection_engine = mock_engine

        response = client.get("/api/v1/rules", headers=AUTH_HEADERS)
        assert response.status_code == 200
        data = response.json()
        assert data["total"] == 30
        assert data["active"] == 30
        rule_ids = [r["rule_id"] for r in data["rules"]]
        assert "R001" in rule_ids
        assert "R030" in rule_ids

        # Turned off in settings, not in rules.yaml
        mock_engine._rule_evaluator = RuleEvaluator(rules, disabled_rule_ids=["R029", "R030"])
        data = client.get("/api/v1/rules", headers=AUTH_HEADERS).json()
        assert (data["active"], data["total"]) == (28, 30)
        assert [r["rule_id"] for r in data["rules"] if not r["enabled"]] == ["R029", "R030"]


# =============================================================================
# RESPONSE EXECUTE ENDPOINT
# =============================================================================

class TestResponseEndpoint:

    def test_execute_without_response_engine_is_an_error(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)

        response = client.post(
            "/api/v1/response/execute",
            headers=AUTH_HEADERS,
            json={"action_type": "kill_process", "target": "4444"},
        )
        assert response.status_code == 503

    def test_execute_missing_fields_returns_422(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)

        response = client.post(
            "/api/v1/response/execute",
            headers=AUTH_HEADERS,
            json={"action_type": "kill_process"},  # Missing "target"
        )
        assert response.status_code == 422


# =============================================================================
# OPENAPI / DOCS
# =============================================================================

class TestAPIDocumentation:

    def test_openapi_schema_available(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get("/api/openapi.json")
        assert response.status_code == 200
        schema = response.json()
        assert "info" in schema
        assert schema["info"]["title"] == "IHADRS API"

    def test_swagger_docs_available(self, tmp_path):
        config = _make_config(tmp_path)
        client, _ = _make_test_client(config)
        response = client.get("/api/docs")
        assert response.status_code == 200