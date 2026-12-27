"""Sign-in, sign-out and the public settings the sign-in page needs."""

from datetime import datetime, timedelta, timezone
import secrets
import time
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from .db import now
from .schemas import DemoLogin, Login
from .security import hash_password, public_user, token_hash, user, verify_password

router = APIRouter(prefix="/api")
SESSION_SECONDS = 8 * 3600
LOCKOUT_SECONDS = 15 * 60
MAX_FAILURES = 5
# "testclient" is the host name Starlette's in-process test client reports.
LOCAL_CLIENTS = {"127.0.0.1", "::1", "testclient"}


def demo_allowed(request):
    return request.app.state.config.demo and request.client.host in LOCAL_CLIENTS


def new_session(con, request, account):
    state = request.app.state
    token, csrf = secrets.token_urlsafe(48), secrets.token_urlsafe(32)
    expires = (datetime.now(timezone.utc) + timedelta(seconds=SESSION_SECONDS)).isoformat()
    con.execute("DELETE FROM sessions WHERE expires_at<?", (now(),))
    con.execute("INSERT INTO sessions VALUES (?,?,?,?)", (token_hash(token), account["id"], csrf, expires))
    state.db.audit(con, account["id"], "auth.login", account["id"], {"demo": bool(account["demo"])})
    response = JSONResponse({"user": public_user(account), "csrf": csrf})
    response.set_cookie(
        "sentinel_session", token, httponly=True, secure=state.config.secure_cookie, samesite="strict", max_age=SESSION_SECONDS, path="/"
    )
    return response


@router.get("/public/config")
def public_config(request: Request):
    config, db = request.app.state.config, request.app.state.db
    with db.connect() as con:
        clear_review = db.setting(con, "retention")["value"]["preserve_original"]
    return {
        "demo": config.demo,
        "test_uploads": config.test_uploads,
        "max_upload_mb": config.max_upload // 1024**2,
        "max_duration_seconds": config.max_duration,
        "clear_review": clear_review,
    }


@router.get("/auth/demo-users")
def demo_users(request: Request):
    if not demo_allowed(request):
        raise HTTPException(404, "Local demo is unavailable.")
    with request.app.state.db.connect() as con:
        return [public_user(r) for r in con.execute("SELECT * FROM users WHERE demo=1 AND active=1")]


@router.post("/auth/demo")
def demo_login(body: DemoLogin, request: Request):
    if not demo_allowed(request):
        raise HTTPException(403, "Demo access is restricted to this local demonstration host.")
    with request.app.state.db.transaction() as con:
        account = con.execute("SELECT * FROM users WHERE id=? AND demo=1 AND active=1", (body.user_id,)).fetchone()
        if not account:
            raise HTTPException(400, "Choose an available demo account.")
        return new_session(con, request, account)


@router.post("/auth/login")
def login(body: Login, request: Request):
    db = request.app.state.db
    key = token_hash(request.client.host + ":" + body.email.casefold())
    with db.transaction() as con:
        attempt = con.execute("SELECT * FROM login_attempts WHERE key=?", (key,)).fetchone()
        if attempt and attempt["blocked_until"] > time.time():
            raise HTTPException(429, "Too many attempts. Try again in 15 minutes.")
        account = con.execute("SELECT * FROM users WHERE lower(email)=? AND active=1 AND demo=0", (body.email.casefold(),)).fetchone()
        if account and verify_password(body.password, account["password_hash"]):
            con.execute("DELETE FROM login_attempts WHERE key=?", (key,))
            return new_session(con, request, account)
        if not account:
            # Perform the KDF even for unknown users to reduce account enumeration.
            hash_password(body.password)
        recent = attempt and attempt["blocked_until"] > time.time() - LOCKOUT_SECONDS
        failures = (attempt["failures"] if recent else 0) + 1
        blocked_until = time.time() + (LOCKOUT_SECONDS if failures >= MAX_FAILURES else 0)
        con.execute("INSERT OR REPLACE INTO login_attempts VALUES (?,?,?)", (key, failures, blocked_until))
        db.audit(con, None, "auth.failed", "session", {"attempt_key": key[:12]})
    raise HTTPException(401, "Email or password is incorrect.")


@router.get("/auth/me")
def me(actor=Depends(user)):
    return {"user": public_user(actor), "csrf": actor["csrf"]}


@router.post("/auth/logout")
def logout(request: Request, actor=Depends(user)):
    db = request.app.state.db
    with db.transaction() as con:
        con.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash(request.cookies.get("sentinel_session", "")),))
        db.audit(con, actor["id"], "auth.logout", actor["id"])
    response = JSONResponse({"ok": True})
    response.delete_cookie("sentinel_session", path="/")
    return response
