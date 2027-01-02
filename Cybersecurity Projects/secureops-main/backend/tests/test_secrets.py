"""No published secret or password may work, and one-time passwords must be changed."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import Settings, require_secure_secrets
from app.database import Base, ensure_schema, get_db
from app.main import app
from app.models.user import User, UserSession
from app.services.auth_service import ADMIN_EMAIL, PUBLISHED_PASSWORD, ensure_default_users, issue_tokens
from app.utils.rate_limiter import rate_limiter
from app.utils.security import hash_password

REPO_ROOT = Path(__file__).resolve().parents[2]
STRONG = "k" * 40
NEW_PASSWORD = "a-much-better-password"


def _settings(**values) -> Settings:
    defaults = {"secret_key": STRONG, "jwt_secret_key": STRONG + "j", "edr_ingest_api_key": None, "demo_mode": False}
    return Settings(**(defaults | values))


@pytest.mark.parametrize("bad", [
    "", "short", "your-jwt-secret-key-min-32-chars",
    "change-me-in-production-minimum-32-chars", "change-me-jwt-secret-minimum-32-chars",
])
@pytest.mark.parametrize("name", ["secret_key", "jwt_secret_key"])
def test_server_refuses_missing_weak_or_published_secrets(name, bad):
    with pytest.raises(RuntimeError, match=name.upper()):
        require_secure_secrets(_settings(**{name: bad}))


def test_strong_secrets_are_kept():
    settings = _settings()
    require_secure_secrets(settings)
    assert settings.jwt_secret_key == STRONG + "j"


def test_demo_mode_uses_random_secrets_not_published_ones():
    first, second = (_settings(demo_mode=True, secret_key="", jwt_secret_key="change-me-jwt-secret-minimum-32-chars") for _ in range(2))
    require_secure_secrets(first)
    require_secure_secrets(second)
    assert len(first.jwt_secret_key) >= 32
    assert first.jwt_secret_key != second.jwt_secret_key
    assert "change-me" not in first.jwt_secret_key


@pytest.mark.parametrize("demo_mode", [True, False])
def test_published_edr_key_is_refused(demo_mode):
    with pytest.raises(RuntimeError, match="EDR_INGEST_API_KEY"):
        require_secure_secrets(_settings(demo_mode=demo_mode, edr_ingest_api_key="change-this-for-edr-push"))


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        yield session


@pytest.fixture()
def client(db):
    rate_limiter._events.clear()
    app.dependency_overrides[get_db] = lambda: db
    yield TestClient(app)
    app.dependency_overrides.clear()


def _login(client, email, password):
    return client.post("/api/v1/auth/login", json={"email": email, "password": password})


def _auth(response):
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


def test_fresh_install_creates_only_an_admin_with_a_random_password(db, client):
    issued = ensure_default_users(db, demo_mode=False)
    assert list(issued) == [ADMIN_EMAIL]
    assert len(issued[ADMIN_EMAIL]) >= 16
    assert _login(client, ADMIN_EMAIL, PUBLISHED_PASSWORD).status_code == 401
    assert _login(client, ADMIN_EMAIL, issued[ADMIN_EMAIL]).status_code == 200
    assert ensure_default_users(db, demo_mode=False) == {}  # shown once, never reissued


def test_demo_accounts_get_different_random_passwords(db):
    issued = ensure_default_users(db, demo_mode=True)
    assert len(issued) == 5
    assert len(set(issued.values())) == 5


def test_existing_accounts_with_the_published_password_are_replaced(db, client):
    ensure_default_users(db, demo_mode=True)
    users = {u.email: u for u in db.execute(select(User)).scalars()}
    for user in users.values():
        user.must_change_password = False
    admin, viewer = users[ADMIN_EMAIL], users["viewer@secureops.local"]
    admin.password_hash = hash_password(PUBLISHED_PASSWORD)
    viewer.password_hash = hash_password("their own password")
    issue_tokens(db, admin)
    db.commit()

    issued = ensure_default_users(db, demo_mode=False)

    assert list(issued) == [ADMIN_EMAIL]
    assert db.execute(select(UserSession)).first() is None  # old logins are ended
    assert _login(client, ADMIN_EMAIL, PUBLISHED_PASSWORD).status_code == 401
    assert _login(client, "viewer@secureops.local", "their own password").status_code == 200


def test_one_time_password_must_be_changed_first(db, client):
    password = ensure_default_users(db, demo_mode=False)[ADMIN_EMAIL]
    login = _login(client, ADMIN_EMAIL, password)
    headers = _auth(login)
    assert login.json()["user"]["must_change_password"] is True
    assert client.get("/api/v1/users/me", headers=headers).status_code == 200
    assert client.get("/api/v1/alerts", headers=headers).status_code == 403
    assert client.get("/api/v1/users", headers=headers).status_code == 403

    def change(current, new):
        return client.post("/api/v1/auth/change-password", headers=headers, json={"current_password": current, "new_password": new})

    assert change("wrong", NEW_PASSWORD).status_code == 400
    assert change(password, password).status_code == 400
    assert change(password, PUBLISHED_PASSWORD).status_code == 400
    changed = change(password, NEW_PASSWORD)
    assert changed.status_code == 200
    assert changed.json()["user"]["must_change_password"] is False
    assert client.get("/api/v1/alerts", headers=_auth(changed)).status_code == 200
    assert _login(client, ADMIN_EMAIL, password).status_code == 401
    old = client.post("/api/v1/auth/refresh", json={"refresh_token": login.json()["refresh_token"]})
    assert old.status_code == 401


def test_change_password_needs_a_login(client):
    body = {"current_password": "x", "new_password": NEW_PASSWORD}
    assert client.post("/api/v1/auth/change-password", json=body).status_code == 401


def test_older_database_gets_the_new_columns():
    engine = create_engine("sqlite://", poolclass=StaticPool)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE users (id VARCHAR(36) PRIMARY KEY)"))
        connection.execute(text("INSERT INTO users VALUES ('1')"))
        connection.execute(text("CREATE TABLE alerts (source VARCHAR(120), source_ref VARCHAR(255))"))
        connection.execute(text("INSERT INTO alerts VALUES ('EDR', 'a-1')"))
        ensure_schema(connection)
        ensure_schema(connection)  # safe to repeat
        assert connection.execute(text("SELECT must_change_password FROM users")).scalar() == 0
        assert connection.execute(text("SELECT source_device FROM alerts")).scalar() is None
        assert "ix_alert_identity" in {index["name"] for index in inspect(connection).get_indexes("alerts")}


def test_repository_shows_no_working_credentials():
    example = dict(
        line.split("=", 1) for line in (REPO_ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
        if "=" in line and not line.startswith("#")
    )
    assert [example[k] for k in ("SECRET_KEY", "JWT_SECRET_KEY", "EDR_INGEST_API_KEY")] == ["", "", ""]
    for name in ("README.md", "frontend/src/pages/Login.jsx", "frontend/e2e/secureops.spec.js"):
        assert PUBLISHED_PASSWORD not in (REPO_ROOT / name).read_text(encoding="utf-8")
