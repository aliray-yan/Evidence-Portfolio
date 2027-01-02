"""The local API must only answer its own dashboard, with a private token."""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from ihadrs.api.server import APIServer
from ihadrs.core.config import ConfigLoader, IHADRSConfig

URL = "http://127.0.0.1:8765"
STATUS = "/api/v1/status"


def _server(tmp_path, **api):
    return APIServer(IHADRSConfig.model_validate({
        "app": {"require_admin": False, "data_dir": str(tmp_path)},
        "detection": {"rules_file": "config/rules.yaml"},
        "api": {"enabled": True, **api},
    }))


def _client(server):
    return TestClient(server._build_app(), base_url=URL)


def _token(tmp_path):
    return (tmp_path / "api_token").read_text(encoding="utf-8").strip()


# ── Token ─────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("old", [None, "", "ihadrs", "ihadrs-changeme", "change-me"])
def test_first_run_replaces_a_missing_or_known_token(tmp_path, old):
    client = _client(_server(tmp_path, token=old))
    assert len(_token(tmp_path)) >= 32
    for guess in ({}, {"X-IHADRS-Token": old or "ihadrs"}):
        assert client.get(STATUS, headers=guess).status_code == 401
    assert client.get(STATUS, headers={"X-IHADRS-Token": _token(tmp_path)}).status_code == 200


def test_token_survives_a_restart_and_differs_between_installs(tmp_path):
    _server(tmp_path)
    first = _token(tmp_path)
    _server(tmp_path)
    assert _token(tmp_path) == first
    (tmp_path / "other").mkdir()
    _server(tmp_path / "other")
    assert _token(tmp_path / "other") != first


def test_a_damaged_token_file_is_replaced(tmp_path):
    (tmp_path / "api_token").write_text("\n", encoding="utf-8")
    _server(tmp_path)
    assert len(_token(tmp_path)) >= 32


def test_own_token_is_used_and_not_copied_to_disk(tmp_path):
    client = _client(_server(tmp_path, token="my-own-private-token"))
    assert client.get(STATUS, headers={"X-IHADRS-Token": "my-own-private-token"}).status_code == 200
    assert not (tmp_path / "api_token").exists()


def test_tokens_are_compared_in_constant_time(tmp_path):
    client = _client(_server(tmp_path, token="my-own-private-token"))
    with patch("secrets.compare_digest", return_value=False) as compare:
        assert client.get(STATUS, headers={"X-IHADRS-Token": "my-own-private-token"}).status_code == 401
    compare.assert_called_once()
    assert client.get(STATUS, headers={"X-IHADRS-Token": "caf\u00e9".encode()}).status_code == 401


def test_shipped_settings_contain_no_token_and_no_open_origin(recwarn):
    api = ConfigLoader.load(Path("config/settings.yaml")).api
    assert api.token is None
    assert "*" not in api.cors_origins
    assert not [w for w in recwarn if "token" in str(w.message).lower()]


# ── Origin and host ───────────────────────────────────────────────────────

@pytest.fixture
def client(tmp_path):
    return _client(_server(tmp_path, token="my-own-private-token"))


OK = {"X-IHADRS-Token": "my-own-private-token"}


@pytest.mark.parametrize("origin", [
    "https://evil.example", "null", "http://127.0.0.1:3000", "http://localhost",
    "https://127.0.0.1:8765", "http://127.0.0.1:8765.evil.example"])
def test_other_origins_are_rejected(client, origin):
    for path in (STATUS, "/", "/healthz"):
        reply = client.get(path, headers={**OK, "Origin": origin})
        assert reply.status_code == 403
        assert "access-control-allow-origin" not in reply.headers
    preflight = client.options(STATUS, headers={
        "Origin": origin, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "X-IHADRS-Token"})
    assert "access-control-allow-origin" not in preflight.headers


@pytest.mark.parametrize("origin", ["http://127.0.0.1:8765", "http://localhost:8765"])
def test_the_dashboards_own_origin_works(client, origin):
    reply = client.get(STATUS, headers={**OK, "Origin": origin})
    assert reply.status_code == 200
    assert reply.headers["access-control-allow-origin"] == origin
    preflight = client.options(STATUS, headers={
        "Origin": origin, "Access-Control-Request-Method": "GET",
        "Access-Control-Request-Headers": "X-IHADRS-Token"})
    assert preflight.status_code == 200


@pytest.mark.parametrize("host", [
    "evil.example", "evil.example:8765", "127.0.0.1.evil.example", "192.168.1.5:8765", "", "["])
def test_other_hosts_are_rejected(client, host):
    for path in (STATUS, "/", "/static/js/dashboard.js"):
        assert client.get(path, headers={**OK, "Host": host}).status_code == 400


@pytest.mark.parametrize("host", ["127.0.0.1:8765", "localhost:8765", "LOCALHOST", "[::1]:8765"])
def test_local_hosts_work(client, host):
    assert client.get(STATUS, headers={**OK, "Host": host}).status_code == 200


def test_star_is_ignored_and_a_named_origin_also_allows_its_host(tmp_path):
    client = _client(_server(tmp_path, token="my-own-private-token", host="0.0.0.0",
                             cors_origins=["*", "http://192.168.1.5:8765"]))
    assert client.get(STATUS, headers={**OK, "Origin": "https://evil.example"}).status_code == 403
    reply = client.get(STATUS, headers={
        **OK, "Host": "192.168.1.5:8765", "Origin": "http://192.168.1.5:8765"})
    assert reply.status_code == 200


# ── Opening the dashboard ─────────────────────────────────────────────────

def test_launch_code_gives_the_token_once(client):
    assert client.post("/api/v1/dashboard/code").status_code == 401
    code = client.post("/api/v1/dashboard/code", headers=OK).json()["code"]
    assert re.fullmatch(r"[\w-]{32,}", code)
    assert "my-own-private-token" not in code
    first = client.post("/dashboard/session", json={"code": code})
    assert first.status_code == 200
    assert first.json()["token"] == "my-own-private-token"
    assert client.post("/dashboard/session", json={"code": code}).status_code == 401
    assert client.post("/dashboard/session", json={"code": "guess"}).status_code == 401


def test_launch_code_expires_and_is_only_for_the_dashboard(client):
    code = client.post("/api/v1/dashboard/code", headers=OK).json()["code"]
    assert client.post("/dashboard/session", json={"code": code},
                       headers={"Origin": "https://evil.example"}).status_code == 403
    import time
    later = time.monotonic() + 61
    with patch("ihadrs.api.server.time.monotonic", return_value=later):
        assert client.post("/dashboard/session", json={"code": code}).status_code == 401


def test_dashboard_page_does_not_contain_the_token(client):
    assert "my-own-private-token" not in client.get("/").text
