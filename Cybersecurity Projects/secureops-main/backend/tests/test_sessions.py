"""A session outlives its 30-minute access token, and ends when its refresh token does."""
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.config import settings
from app.database import Base, get_db
from app.main import app
from app.models.user import AuditLog, UserRole, UserSession
from app.schemas.user import UserCreate
from app.services.auth_service import create_user, issue_tokens
from app.utils.helpers import now_utc


@pytest.fixture()
def db():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    with sessionmaker(bind=engine)() as session:
        yield session


@pytest.fixture()
def user(db):
    user = create_user(db, UserCreate(email="a@example.com", password="correct horse", full_name="Ana Lyst", role=UserRole.ANALYST))
    db.commit()
    return user


@pytest.fixture()
def api(db):
    def fresh_state():
        db.expire_all()  # a real request starts with a new database session
        yield db
        db.rollback()

    app.dependency_overrides[get_db] = fresh_state
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


def _sign_in(db, user) -> str:
    refresh_token = issue_tokens(db, user)[1]
    db.commit()
    return refresh_token


def _refresh(api, token):
    return api.post("/api/v1/auth/refresh", json={"refresh_token": token})


def _sessions(db) -> int:
    return db.execute(select(func.count(UserSession.id))).scalar_one()


def test_refresh_gives_a_working_new_session(api, db, user):
    response = _refresh(api, _sign_in(db, user))
    assert response.status_code == 200
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    assert api.get("/api/v1/users/me", headers=headers).json()["email"] == "a@example.com"
    assert _refresh(api, response.json()["refresh_token"]).status_code == 200


def test_refresh_token_works_only_once(api, db, user):
    token = _sign_in(db, user)
    assert _refresh(api, token).status_code == 200
    assert _refresh(api, token).status_code == 401


def test_session_past_its_expiry_is_refused(api, db, user):
    token = _sign_in(db, user)
    db.execute(select(UserSession)).scalar_one().expires_at = now_utc() - timedelta(seconds=1)
    db.commit()
    assert _refresh(api, token).status_code == 401


def test_expired_refresh_token_is_refused(api, db, user, monkeypatch):
    monkeypatch.setattr(settings, "refresh_token_expire_days", -1)
    assert _refresh(api, _sign_in(db, user)).status_code == 401


def test_disabled_user_cannot_refresh(api, db, user):
    token = _sign_in(db, user)
    user.is_active = False
    db.commit()
    assert _refresh(api, token).status_code == 401


def test_signing_in_twice_in_the_same_second_works(db, user):
    assert _sign_in(db, user) != _sign_in(db, user)


def test_sign_out_ends_the_session_even_with_an_expired_access_token(api, db, user):
    token = _sign_in(db, user)
    response = api.post("/api/v1/auth/logout", json={"refresh_token": token}, headers={"Authorization": "Bearer expired"})
    assert response.status_code == 200
    assert _sessions(db) == 0
    assert db.execute(select(AuditLog.user_id).where(AuditLog.action == "logout")).scalar_one() == user.id
    assert _refresh(api, token).status_code == 401


def test_sign_out_with_an_unknown_token_changes_nothing(api, db, user):
    _sign_in(db, user)
    assert api.post("/api/v1/auth/logout", json={"refresh_token": "made-up"}).status_code == 200
    assert _sessions(db) == 1
