"""Administrator-only accounts, devices, policies, retention and audit access."""

import json
import math
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from .db import MAX_PAGE, contains, encode, now, uid
from .retention import candidates, purge
from .schemas import Device, Hold, Phrase, Reason, SettingsUpdate, UserCreate, UserUpdate
from .security import case_access, hash_password, public_user, require, token_hash, user


def administrator(actor=Depends(user)):
    require(actor, {"admin"})
    return actor


router = APIRouter(prefix="/api")
AUDIT_PAGE_SIZE = 30
PHRASES_REMOVED = "Audio phrase detection has been removed. Historical library is read-only."


def is_number(value):
    return type(value) in (int, float) and math.isfinite(value)


def is_count(value, low, high):
    return type(value) is int and low <= value <= high


def is_label_list(value):
    return isinstance(value, list) and 1 <= len(value) <= 30 and all(isinstance(x, str) and 1 <= len(x) <= 60 for x in value)


def valid_thresholds(value):
    levels = ("low", "ambiguous", "high", "emergency")
    if set(value) != {*levels, "weights"} or not all(is_number(value[k]) for k in levels):
        return False
    weights = value["weights"]
    return (
        0 < value["low"] < value["ambiguous"] < value["high"] < value["emergency"] <= 100
        and isinstance(weights, dict)
        and set(weights) == {"speech", "gesture", "body", "context", "temporal"}
        and all(is_number(w) and 0 <= w <= 1 for w in weights.values())
        and abs(sum(weights.values()) - 1) < 0.0001
    )


def valid_retention(value):
    return (
        set(value) == {"days", "quarantine_days", "preserve_original"}
        and is_count(value["days"], 1, 365)
        and is_count(value["quarantine_days"], 1, 7)
        and type(value["preserve_original"]) is bool
    )


def valid_categories(value):
    return set(value) == {"languages", "gestures"} and all(is_label_list(v) for v in value.values())


def valid_maintenance(value):
    return (
        set(value) == {"retention_enabled", "interval_hours"}
        and type(value["retention_enabled"]) is bool
        and is_count(value["interval_hours"], 1, 168)
    )


POLICIES = {"thresholds": valid_thresholds, "retention": valid_retention, "categories": valid_categories, "maintenance": valid_maintenance}


@router.get("/admin/users")
def users(request: Request, actor=Depends(administrator)):
    db = request.app.state.db
    with db.transaction() as con:
        db.audit(con, actor["id"], "users.view", "users")
        return [public_user(r) for r in con.execute("SELECT * FROM users ORDER BY created_at")]


@router.post("/admin/users")
def create_user(body: UserCreate, request: Request, actor=Depends(administrator)):
    db, ident = request.app.state.db, uid("usr_")
    with db.transaction() as con:
        if con.execute("SELECT 1 FROM users WHERE email=?", (body.email.casefold(),)).fetchone():
            raise HTTPException(409, "An account already uses this email address.")
        con.execute(
            "INSERT INTO users(id,name,email,role,password_hash,created_at) VALUES (?,?,?,?,?,?)",
            (ident, body.name, body.email.casefold(), body.role, hash_password(body.password), now()),
        )
        db.audit(con, actor["id"], "user.created", ident, {"role": body.role})
    return {"id": ident}


@router.patch("/admin/users/{user_id}")
def update_user(user_id: str, body: UserUpdate, request: Request, actor=Depends(administrator)):
    db = request.app.state.db
    with db.transaction() as con:
        old = con.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        if not old:
            raise HTTPException(404, "User not found.")
        if user_id == actor["id"] and (not body.active or body.role != "admin"):
            raise HTTPException(409, "You cannot remove your own administrative access.")
        if old["demo"]:
            raise HTTPException(409, "Demo personas are fixed. Create a real local account to test role changes.")
        con.execute("UPDATE users SET role=?,active=? WHERE id=?", (body.role, int(body.active), user_id))
        con.execute("DELETE FROM sessions WHERE user_id=?", (user_id,))
        db.audit(
            con,
            actor["id"],
            "user.updated",
            user_id,
            {"old_role": old["role"], "role": body.role, "active": body.active, "reason": body.reason},
        )
    return {"ok": True}


@router.get("/admin/devices")
def devices(request: Request, actor=Depends(administrator)):
    with request.app.state.db.connect() as con:
        return [dict(r) for r in con.execute("SELECT * FROM devices ORDER BY created_at DESC")]


@router.post("/admin/devices")
def create_device(body: Device, request: Request, actor=Depends(administrator)):
    db, ident = request.app.state.db, uid("dev_")
    with db.transaction() as con:
        if body.owner_id and not con.execute("SELECT 1 FROM users WHERE id=? AND active=1", (body.owner_id,)).fetchone():
            raise HTTPException(422, "Device owner is unavailable.")
        if con.execute("SELECT 1 FROM devices WHERE identifier=?", (body.identifier,)).fetchone():
            raise HTTPException(409, "A device with this asset identifier is already registered.")
        con.execute("INSERT INTO devices VALUES (?,?,?,?,?,?)", (ident, body.name, body.identifier, body.owner_id, "active", now()))
        db.audit(con, actor["id"], "device.registered", ident)
    return {"id": ident}


@router.post("/admin/devices/{device_id}/revoke")
def revoke(device_id: str, body: Reason, request: Request, actor=Depends(administrator)):
    db = request.app.state.db
    with db.transaction() as con:
        if not con.execute("UPDATE devices SET status='revoked' WHERE id=? AND status='active'", (device_id,)).rowcount:
            raise HTTPException(409, "Device is unavailable or already revoked.")
        db.audit(con, actor["id"], "device.revoked", device_id, {"reason": body.reason})
    return {"ok": True}


@router.get("/admin/settings")
def settings(request: Request, actor=Depends(administrator)):
    with request.app.state.db.connect() as con:
        return {r["key"]: {"value": json.loads(r["value"]), "version": r["version"]} for r in con.execute("SELECT * FROM settings")}


@router.put("/admin/settings/{key}")
def update_setting(key: str, body: SettingsUpdate, request: Request, actor=Depends(administrator)):
    valid = POLICIES.get(key)
    if not valid:
        raise HTTPException(404, "Unknown setting.")
    if not valid(body.value):
        raise HTTPException(
            422, "Invalid policy. Thresholds must increase; weights must sum to 1; retention must be within allowed limits."
        )
    db = request.app.state.db
    with db.transaction() as con:
        old = db.setting(con, key)
        if body.version != old["version"]:
            raise HTTPException(409, "Policy changed. Refresh before saving.")
        con.execute("UPDATE settings SET value=?,version=version+1 WHERE key=?", (encode(body.value), key))
        db.audit(
            con,
            actor["id"],
            "policy.updated",
            key,
            {"version": body.version + 1, "previous": old["value"], "value": body.value, "reason": body.reason},
        )
    return {"ok": True}


@router.get("/admin/phrases")
def phrases(request: Request, actor=Depends(administrator)):
    with request.app.state.db.connect() as con:
        return [dict(r) for r in con.execute("SELECT * FROM phrases ORDER BY category,phrase")]


@router.post("/admin/phrases")
def add_phrase(body: Phrase, actor=Depends(administrator)):
    raise HTTPException(410, PHRASES_REMOVED)


@router.post("/admin/phrases/{phrase_id}/toggle")
def toggle_phrase(phrase_id: str, body: Reason, actor=Depends(administrator)):
    raise HTTPException(410, PHRASES_REMOVED)


@router.get("/admin/audit")
def audit(request: Request, q: str = Query("", max_length=100), page: int = Query(1, ge=1, le=MAX_PAGE), actor=Depends(administrator)):
    db, pattern = request.app.state.db, contains(q)
    with db.transaction() as con:
        db.audit(con, actor["id"], "audit.search", "audit", {"query_hash": token_hash(q), "page": page})
        total = con.execute(
            "SELECT COUNT(*) FROM audit WHERE action LIKE ? ESCAPE '\\' OR resource LIKE ? ESCAPE '\\'", (pattern, pattern)
        ).fetchone()[0]
        rows = [
            dict(r)
            for r in con.execute(
                "SELECT a.*,u.name AS author FROM audit a LEFT JOIN users u ON u.id=a.actor_id "
                "WHERE action LIKE ? ESCAPE '\\' OR resource LIKE ? ESCAPE '\\' ORDER BY seq DESC LIMIT ? OFFSET ?",
                (pattern, pattern, AUDIT_PAGE_SIZE, (page - 1) * AUDIT_PAGE_SIZE),
            )
        ]
        return {"items": rows, "total": total, "page": page, "integrity": db.verify_audit(con)}


@router.post("/cases/{case_id}/hold")
def hold(case_id: str, body: Hold, request: Request, actor=Depends(administrator)):
    db = request.app.state.db
    with db.transaction() as con:
        if case_access(con, actor, case_id)["status"] == "deleted":
            raise HTTPException(409, "Deleted evidence cannot be placed on hold.")
        con.execute("UPDATE cases SET legal_hold=? WHERE id=?", (int(body.enabled), case_id))
        db.audit(con, actor["id"], "retention.hold", case_id, {"enabled": body.enabled, "reason": body.reason})
    return {"ok": True}


@router.get("/admin/retention-preview")
def retention_preview(request: Request, actor=Depends(administrator)):
    db = request.app.state.db
    with db.connect() as con:
        expired, originals = candidates(con, db)
    return {"cases": expired, "quarantined_originals": len(originals)}


@router.post("/admin/retention-run")
def retention_run(body: Reason, request: Request, actor=Depends(administrator)):
    state = request.app.state
    with state.db.transaction() as con:
        return purge(con, state.db, state.storage, actor["id"], body.reason)
