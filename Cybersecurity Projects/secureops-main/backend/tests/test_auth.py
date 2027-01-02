from datetime import timedelta

import pytest

from app.models.user import UserRole
from app.schemas.user import UserCreate
from app.services.auth_service import authenticate, create_user
from app.utils.security import create_access_token, create_token, decode_token


def test_user_can_authenticate(db_session):
    create_user(
        db_session,
        UserCreate(email="analyst@example.com", password="correct horse battery", full_name="Test Analyst", role=UserRole.ANALYST),
    )
    db_session.commit()

    user = authenticate(db_session, "analyst@example.com", "correct horse battery")

    assert user.email == "analyst@example.com"


def test_access_token_round_trip():
    token = create_access_token("user-1", "analyst")
    payload = decode_token(token)

    assert payload["sub"] == "user-1"
    assert payload["role"] == "analyst"


# Made by python-jose before it was replaced, with the key in conftest.py. Expires in 2100.
OLD_TOKEN = (
    "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJ1IiwidHlwZSI6ImFjY2VzcyIsImV4cCI6NDEwMjQ0NDgwMH0."
    "ni5if-lrwyxJTtnzSBja24mr2S-AwHT7sVJmmO_9Sm0"
)


def test_tokens_from_before_the_library_change_still_work():
    assert decode_token(OLD_TOKEN)["sub"] == "u"


@pytest.mark.parametrize("token", [
    "", "not-a-token", "a.b.c",
    OLD_TOKEN[:-4] + "AAAA",  # wrong signature
    "eyJhbGciOiJub25lIn0." + OLD_TOKEN.split(".")[1] + ".",  # "alg": "none"
])
def test_bad_tokens_are_refused(token):
    assert decode_token(token) is None


def test_expired_token_is_refused():
    assert decode_token(create_token("user-1", "access", timedelta(seconds=-1))) is None
