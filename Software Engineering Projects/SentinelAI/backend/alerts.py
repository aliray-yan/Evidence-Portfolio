"""Alert center: list, respond to and assign alerts. Nothing here contacts anyone externally."""

import json
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from .db import MAX_PAGE, now, uid
from .schemas import AlertAction
from .security import RESPONDERS, REVIEWERS, require, user

router = APIRouter(prefix="/api")
PAGE_SIZE = 20
RESULTING_STATUS = {"acknowledge": "acknowledged", "escalate": "escalated", "resolve": "resolved"}
ALERT_ROWS = """SELECT a.*,c.title,c.location,c.synthetic,c.test_recording,c.risk_score,u.name AS assigned_name,
    (SELECT count(*) FROM evidence e WHERE e.case_id=c.id AND kind!='original') AS evidence_count
    FROM alerts a JOIN cases c ON c.id=a.case_id LEFT JOIN users u ON u.id=a.assigned_to
    WHERE ?='' OR a.status=?
    ORDER BY CASE WHEN a.status='resolved' THEN 1 ELSE 0 END, CASE WHEN severity='Emergency' THEN 0 ELSE 1 END,
    a.created_at DESC LIMIT ? OFFSET ?"""
LIVE_FIELDS = ("id", "title", "created_at", "start_seconds", "end_seconds", "confidence", "confidence_type")


@router.get("/team")
def team(request: Request, actor=Depends(user)):
    require(actor, RESPONDERS)
    with request.app.state.db.connect() as con:
        return [
            dict(r)
            for r in con.execute(
                "SELECT id,name,role FROM users WHERE active=1 AND role IN ('supervisor','admin','responder') ORDER BY name"
            )
        ]


@router.get("/alerts")
def alerts(request: Request, status: str = "", page: int = Query(1, ge=1, le=MAX_PAGE), actor=Depends(user)):
    require(actor, RESPONDERS)
    db = request.app.state.db
    with db.transaction() as con:
        total = con.execute("SELECT COUNT(*) FROM alerts WHERE ?='' OR status=?", (status, status)).fetchone()[0]
        rows = [dict(r) for r in con.execute(ALERT_ROWS, (status, status, PAGE_SIZE, (page - 1) * PAGE_SIZE))]
        for alert in rows:
            alert["history"] = [
                dict(r)
                for r in con.execute(
                    "SELECT h.*,u.name AS author FROM alert_history h LEFT JOIN users u ON u.id=h.actor_id "
                    "WHERE alert_id=? ORDER BY created_at DESC",
                    (alert["id"],),
                )
            ]
            alert["notifications"] = [dict(r) for r in con.execute("SELECT * FROM notifications WHERE alert_id=?", (alert["id"],))]
        db.audit(con, actor["id"], "alerts.search", "alerts", {"status": status, "page": page})
    return {"items": rows, "total": total, "page": page}


@router.post("/alerts/{alert_id}/action")
def alert_action(alert_id: str, body: AlertAction, request: Request, actor=Depends(user)):
    require(actor, RESPONDERS)
    db = request.app.state.db
    with db.transaction() as con:
        alert = con.execute("SELECT * FROM alerts WHERE id=?", (alert_id,)).fetchone()
        if not alert:
            raise HTTPException(404, "Alert not found.")
        if alert["version"] != body.version or alert["status"] == "resolved":
            raise HTTPException(409, "Alert changed or is already resolved. Refresh to see its current state.")
        if body.action == "acknowledge" and alert["status"] != "open":
            raise HTTPException(409, "Only an open alert can be acknowledged.")
        if body.action == "resolve" and alert["status"] == "open":
            raise HTTPException(409, "Acknowledge or escalate the alert before resolving it.")
        assigned = alert["assigned_to"]
        if body.action == "assign":
            eligible = con.execute(
                "SELECT 1 FROM users WHERE id=? AND role IN ('responder','supervisor','admin') AND active=1", (body.assigned_to,)
            ).fetchone()
            if not eligible:
                raise HTTPException(422, "Select an active responder or reviewer.")
            assigned = body.assigned_to
        status = RESULTING_STATUS.get(body.action, alert["status"])
        con.execute(
            "UPDATE alerts SET status=?,assigned_to=?,version=version+1,updated_at=? WHERE id=?", (status, assigned, now(), alert_id)
        )
        con.execute("INSERT INTO alert_history VALUES (?,?,?,?,?,?)", (uid("ah_"), alert_id, actor["id"], body.action, body.reason, now()))
        db.audit(con, actor["id"], "alert." + body.action, alert["case_id"], {"alert_id": alert_id, "assigned_to": assigned})
    return {"ok": True}


@router.get("/live-review-alerts")
def live_review_alerts(request: Request, actor=Depends(user)):
    require(actor, REVIEWERS)
    db, storage = request.app.state.db, request.app.state.storage
    with db.transaction() as con:
        rows = con.execute(
            "SELECT payload,case_id,session_id FROM live_results WHERE kind='visual_exchange' ORDER BY seq DESC LIMIT 20"
        ).fetchall()
        db.audit(con, actor["id"], "stream.alerts_access", "live-review-alerts")
    items = []
    for row in rows:
        value = json.loads(storage.cipher.decrypt(row["payload"].encode()))
        if value.get("flagged"):
            items.append({**{key: value.get(key) for key in LIVE_FIELDS}, "session_id": row["session_id"], "case_id": row["case_id"]})
    return {"items": items}
