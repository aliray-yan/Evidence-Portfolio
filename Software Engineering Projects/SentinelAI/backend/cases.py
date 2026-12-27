"""Case queue, dashboard, direct upload, case detail, notes, decisions, evidence files and reports."""

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import re
from cryptography.fernet import InvalidToken
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import JSONResponse, Response
from pydantic import ValidationError
from .db import LOCAL_TIME, MAX_PAGE, contains, local_day_start, now, uid
from .pipeline import create_alert
from .report import exported_case, html_report
from .retention import review_original_allowed
from .schemas import Decision, Note, PrivacyDecision
from .security import REVIEWERS, case_access, require, scope, token_hash, user
from .submission import SUBMITTERS, Submission, accept_submission

router = APIRouter(prefix="/api")
RISK_LABELS = ("Normal", "Low Risk", "Ambiguous", "High Risk", "Emergency", "Unassessed")
FLAGGED_LABELS = ("Ambiguous", "High Risk", "Emergency")
SORT_ORDERS = {"risk": "c.risk_score DESC,c.created_at DESC", "newest": "c.created_at DESC", "oldest": "c.created_at ASC"}
DECIDED = ("confirmed", "dismissed")
NEEDS_REVIEW = ("awaiting_review", "appealed", "escalated")
RESULTING_STATUS = {"confirm": "confirmed", "dismiss": "dismissed", "escalate": "escalated", "request_evidence": "evidence_requested"}
PLAYABLE_PRIVACY = ("full_frame_blurred", "synthetic_no_people", "faces_reviewed")
LIVE_BUFFER = timedelta(minutes=60)
UPLOAD_CHUNK = 1024 * 1024


def case_dict(row):
    case = dict(row)
    case["assessment"] = json.loads(case.get("assessment", "{}"))
    case["stages"] = json.loads(case.get("stages", "[]"))
    case.pop("sha256", None)
    return case


def list_entry(row):
    """A case for lists: person boxes are only drawn on the case page and would swell every row."""
    case = case_dict(row)
    case["assessment"].pop("people", None)
    return case


def rows(con, sql, *params):
    return [dict(r) for r in con.execute(sql, params)]


def has_original(con, case_id):
    return con.execute("SELECT id FROM evidence WHERE case_id=? AND kind='original'", (case_id,)).fetchone()


def visible_evidence(con, actor, case):
    evidence = rows(
        con, "SELECT id,kind,mime,size,sha256,source,start,end,created_at FROM evidence WHERE case_id=? AND kind!='original'", case["id"]
    )
    if actor["role"] in REVIEWERS:
        return evidence
    hidden = {"live_review", "live_finding"}
    if case["privacy_status"] != "faces_reviewed":
        hidden.add("face_preview")
    return [e for e in evidence if e["kind"] not in hidden]


def case_events(con, case):
    events = rows(con, "SELECT * FROM events WHERE case_id=? ORDER BY start", case["id"])
    exchanges = case["assessment"].get("exchange", {}).get("events", [])
    for event in events:
        event["references"] = json.loads(event.pop("references_json"))
        event["signals"] = json.loads(event["signals"])
        if event["kind"] == "visual_exchange":
            record = next((e for e in exchanges if e["start"] == event["start"] and e["end"] == event["end"]), {})
            event["boxes"] = record.get("boxes", [])
            event["confidence_type"] = record.get("confidence_type", "heuristic temporal support")
    return events


def related_cases(con, actor, case_id):
    visible, params = scope(actor)
    return rows(
        con,
        f"""SELECT c.id,c.title,c.status,c.processing_status,
        CASE WHEN l.parent_id=? THEN 'supplement' ELSE 'parent' END AS relation
        FROM case_links l JOIN cases c ON c.id=CASE WHEN l.parent_id=? THEN l.child_id ELSE l.parent_id END
        WHERE (l.parent_id=? OR l.child_id=?) AND {visible}""",
        case_id,
        case_id,
        case_id,
        case_id,
        *params,
    )


def summarize(case):
    return {
        "observed": [
            {"text": f"{e['kind'].title()} artifact available ({e['source']}).", "references": [e["id"]]} for e in case["evidence"]
        ],
        "interpretations": [
            {"text": e["detail"], "references": [e["id"], *e["references"]], "source": e["source"]} for e in case["events"]
        ],
        "uncertainty": "These are review indicators, not findings of guilt. Read surrounding context and consider conflicting evidence.",
        "missing": case["assessment"].get("missing", ["Assessment not completed"]),
        "human_conclusions": [
            {"text": r["reason"], "action": r["action"], "author": r["author"], "reference": r["id"]}
            for r in case["reviews"]
            if r["action"] != "assign"
        ],
    }


def detail(con, actor, case_id):
    case = case_dict(case_access(con, actor, case_id))
    case["evidence"] = visible_evidence(con, actor, case)
    case["segments"] = rows(con, "SELECT * FROM segments WHERE case_id=? ORDER BY start", case_id)
    case["events"] = case_events(con, case)
    case["notes"] = rows(
        con, "SELECT n.*,u.name AS author FROM notes n JOIN users u ON u.id=n.actor_id WHERE n.case_id=? ORDER BY created_at DESC", case_id
    )
    case["reviews"] = rows(
        con,
        "SELECT r.*,u.name AS author FROM reviews r JOIN users u ON u.id=r.actor_id WHERE r.case_id=? ORDER BY created_at DESC",
        case_id,
    )
    case["alerts"] = rows(con, "SELECT * FROM alerts WHERE case_id=?", case_id)
    case["related"] = related_cases(con, actor, case_id)
    case["audit"] = rows(
        con,
        "SELECT a.seq,a.action,a.created_at,u.name AS author FROM audit a LEFT JOIN users u ON u.id=a.actor_id WHERE resource=? ORDER BY seq DESC LIMIT 100",
        case_id,
    )
    case["summary"] = summarize(case)
    may_retry = actor["role"] in REVIEWERS or case["owner_id"] == actor["id"]
    case["can_retry"] = may_retry and case["processing_status"] == "failed" and bool(has_original(con, case_id))
    return case


def filters(actor, q="", risk="", status="", location="", category="", assigned="", since=""):
    clause, params = scope(actor)
    clauses = [clause]
    if status == "needs_review":
        clauses.append(f"c.status IN {NEEDS_REVIEW}")
        status = ""
    for column, value in (("risk_label", risk), ("status", status), ("category", category), ("assigned_to", assigned)):
        if value:
            clauses.append(f"c.{column}=?")
            params.append(value)
    if q:
        clauses.append("(c.title LIKE ? ESCAPE '\\' OR c.id LIKE ? ESCAPE '\\')")
        params.extend([contains(q)] * 2)
    if location:
        clauses.append("c.location LIKE ? ESCAPE '\\'")
        params.append(contains(location))
    if since:
        try:
            start = local_day_start(datetime.fromisoformat(since).date())
        except (ValueError, OverflowError) as exc:
            raise HTTPException(422, "Choose a valid start date.") from exc
        clauses.append("c.created_at>=?")
        params.append(start)
    return " AND ".join(clauses), params


@router.get("/cases")
def cases(
    request: Request,
    q: str = Query("", max_length=100),
    risk: str = "",
    status: str = "",
    location: str = Query("", max_length=200),
    category: str = "",
    assigned: str = "",
    since: str = "",
    sort: str = "risk",
    page: int = Query(1, ge=1, le=MAX_PAGE),
    page_size: int = Query(10, ge=1, le=100),
    actor=Depends(user),
):
    where, params = filters(actor, q, risk, status, location, category, assigned, since)
    if sort not in SORT_ORDERS:
        raise HTTPException(422, "Choose a supported sort order.")
    db = request.app.state.db
    named = {"risk": risk, "status": status, "location": location, "category": category, "assigned": assigned, "since": since}
    with db.transaction() as con:
        total = con.execute(f"SELECT COUNT(*) FROM cases c WHERE {where}", params).fetchone()[0]
        found = rows(
            con,
            f"""SELECT c.*,u.name AS assigned_name FROM cases c LEFT JOIN users u ON u.id=c.assigned_to
            WHERE {where} ORDER BY {SORT_ORDERS[sort]} LIMIT ? OFFSET ?""",
            *params,
            page_size,
            (page - 1) * page_size,
        )
        db.audit(
            con,
            actor["id"],
            "cases.search",
            "cases",
            {"query_hash": token_hash(q), "page": page, "filters": [k for k, v in named.items() if v]},
        )
    return {"items": [list_entry(r) for r in found], "total": total, "page": page, "page_size": page_size}


def local_date(stamp):
    return datetime.fromisoformat(stamp).astimezone(LOCAL_TIME).date().isoformat()


def weekly_trend(found):
    """Cases per Pakistan calendar day, matching the times shown everywhere else."""
    today = datetime.now(LOCAL_TIME).date()
    days = {(today - timedelta(days=age)).isoformat(): {"total": 0, "review": 0} for age in range(6, -1, -1)}
    for case in found:
        day = days.get(local_date(case["created_at"]))
        if day:
            day["total"] += 1
            day["review"] += case["risk_label"] in FLAGGED_LABELS
    return [{"date": date, **counts} for date, counts in days.items()]


def processing_seconds(found):
    """Upload-to-finish times of completed operational recordings."""
    return [
        (datetime.fromisoformat(c["stages"][-1]["at"]) - datetime.fromisoformat(c["created_at"])).total_seconds()
        for c in found
        if c["stages"] and c["processing_status"] in ("partial", "completed") and not c["synthetic"] and not c["test_recording"]
    ]


@router.get("/dashboard")
def dashboard(
    request: Request,
    since: str = "",
    location: str = Query("", max_length=200),
    category: str = "",
    assigned: str = "",
    status: str = "",
    actor=Depends(user),
):
    where, params = filters(actor, location=location, category=category, assigned=assigned, since=since, status=status)
    db = request.app.state.db
    with db.transaction() as con:
        found = [list_entry(r) for r in con.execute(f"SELECT c.* FROM cases c WHERE {where} ORDER BY created_at DESC", params)]
        alerts = rows(
            con,
            f"""SELECT a.*,c.title,c.location,c.synthetic,c.test_recording FROM alerts a JOIN cases c ON c.id=a.case_id
            WHERE {where} AND a.status!='resolved' ORDER BY a.created_at DESC""",
            *params,
        )
        db.audit(con, actor["id"], "dashboard.view", "dashboard")
    timings = processing_seconds(found)
    return {
        "total": len(found),
        "awaiting_review": sum(c["status"] in NEEDS_REVIEW for c in found),
        "active_alerts": len(alerts),
        "failed": sum(c["processing_status"] == "failed" for c in found),
        "incomplete": sum(c["processing_status"] in ("failed", "partial", "queued", "processing") for c in found),
        "distribution": {label: sum(c["risk_label"] == label for c in found) for label in RISK_LABELS},
        "trend": weekly_trend(found),
        "recent": found[:6],
        "alerts": alerts[:4],
        "processing_seconds": round(sum(timings) / len(timings), 1) if timings else None,
        "processing_samples": len(timings),
    }


async def bounded_file(file, limit):
    parts, total = [], 0
    while part := await file.read(UPLOAD_CHUNK):
        total += len(part)
        if total > limit:
            raise HTTPException(413, "Video exceeds 100 MB. Export a smaller recording.")
        parts.append(part)
    return b"".join(parts)


@router.post("/cases/upload")
async def upload(
    request: Request,
    file: UploadFile = File(...),
    title: str = Form(...),
    location: str = Form(""),
    consent: bool = Form(False),
    category: str = Form("interaction"),
    captured_at: str = Form(""),
    latitude: float | None = Form(None),
    longitude: float | None = Form(None),
    parent_case_id: str = Form(""),
    test_recording: bool = Form(False),
    clear_review_consent: bool = Form(False),
    actor=Depends(user),
):
    """Single-request alternative to the resumable uploads the browser uses."""
    require(actor, SUBMITTERS)
    try:
        metadata = Submission(
            title=title,
            location=location,
            consent=consent,
            clear_review_consent=clear_review_consent,
            category=category,
            captured_at=captured_at,
            latitude=latitude,
            longitude=longitude,
            parent_case_id=parent_case_id,
            test_recording=test_recording,
        )
    except ValidationError as exc:
        raise HTTPException(422, "Confirm consent and check the title, category, capture time and location before submitting.") from exc
    state = request.app.state
    data = await bounded_file(file, state.config.max_upload)
    extension = Path(file.filename or "").suffix.casefold()
    with state.db.transaction() as con:
        result = accept_submission(con, state.db, state.storage, actor, metadata, data, extension, force_test=state.config.test_uploads)
    state.processor.wake_event.set()
    return JSONResponse(result, status_code=200 if result["duplicate"] else 201)


@router.get("/cases/{case_id}")
def get_case(case_id: str, request: Request, actor=Depends(user)):
    state = request.app.state
    with state.db.transaction() as con:
        case_access(con, actor, case_id)
        state.db.audit(con, actor["id"], "case.view", case_id)
        record = detail(con, actor, case_id)
        if actor["role"] in REVIEWERS:
            source = has_original(con, case_id) if review_original_allowed(con, state.db, record) else None
            if source:
                record["review_original_id"] = source["id"]
            if record["test_recording"] and getattr(state, "practice_reference_case", None) == case_id:
                record["staged_reference_available"] = True
        return record


@router.post("/cases/{case_id}/notes")
def add_note(case_id: str, body: Note, request: Request, actor=Depends(user)):
    db = request.app.state.db
    with db.transaction() as con:
        if case_access(con, actor, case_id)["status"] == "deleted":
            raise HTTPException(409, "This case has been deleted under retention policy.")
        con.execute("INSERT INTO notes VALUES (?,?,?,?,?)", (uid("no_"), case_id, actor["id"], body.body, now()))
        db.audit(con, actor["id"], "case.note", case_id)
    return {"ok": True}


def decided_status(con, actor, case, action):
    """Resulting case status, or the reason this account may not take the action now."""
    if action == "appeal":
        require(actor, {"citizen", "officer"})
        if case["owner_id"] != actor["id"] or case["status"] not in DECIDED:
            raise HTTPException(409, "You can contest a completed decision on your own case.")
        return "appealed"
    require(actor, REVIEWERS)
    if case["status"] in DECIDED and action != "assign":
        raise HTTPException(409, "A completed decision must be appealed before re-review.")
    if case["status"] == "appealed" and action in ("confirm", "dismiss"):
        previous = con.execute(
            "SELECT actor_id FROM reviews WHERE case_id=? AND action IN ('confirm','dismiss') ORDER BY created_at DESC LIMIT 1",
            (case["id"],),
        ).fetchone()
        if previous and previous["actor_id"] == actor["id"]:
            raise HTTPException(403, "An appeal must be decided by a different authorized reviewer.")
    return RESULTING_STATUS.get(action, case["status"])


@router.post("/cases/{case_id}/review")
def review(case_id: str, body: Decision, request: Request, actor=Depends(user)):
    db = request.app.state.db
    with db.transaction() as con:
        case = case_access(con, actor, case_id)
        if case["version"] != body.version:
            raise HTTPException(409, "This case changed. Refresh before submitting your decision.")
        if case["status"] in ("deleted", "processing"):
            raise HTTPException(409, "Case is not ready for a review decision.")
        target = decided_status(con, actor, case, body.action)
        if body.action == "assign":
            if not con.execute(
                "SELECT 1 FROM users WHERE id=? AND role IN ('supervisor','admin') AND active=1", (body.assigned_to,)
            ).fetchone():
                raise HTTPException(422, "Select an active supervisor or administrator.")
            con.execute("UPDATE cases SET assigned_to=? WHERE id=?", (body.assigned_to, case_id))
        if body.action == "appeal":
            con.execute("UPDATE cases SET assigned_to=NULL WHERE id=?", (case_id,))
        con.execute("UPDATE cases SET status=?,version=version+1,updated_at=? WHERE id=?", (target, now(), case_id))
        con.execute(
            "INSERT INTO reviews VALUES (?,?,?,?,?,?,?,?)",
            (uid("rv_"), case_id, actor["id"], body.action, body.reason, case["status"], target, now()),
        )
        if body.action == "escalate":
            create_alert(con, db, case_id, None, "human_escalation", case["risk_label"], reopen=True)
        db.audit(
            con, actor["id"], "review." + body.action, case_id, {"from": case["status"], "to": target, "assigned_to": body.assigned_to}
        )
    return {"ok": True, "status": target}


@router.post("/cases/{case_id}/retry")
def retry(case_id: str, request: Request, actor=Depends(user)):
    state = request.app.state
    with state.db.transaction() as con:
        case = case_access(con, actor, case_id)
        if actor["role"] not in REVIEWERS and case["owner_id"] != actor["id"]:
            raise HTTPException(403, "Only the uploader or reviewer may retry.")
        if case["processing_status"] != "failed" or not has_original(con, case_id):
            raise HTTPException(409, "No retryable source remains. Upload a new recording.")
        con.execute("UPDATE jobs SET status='queued',updated_at=? WHERE case_id=?", (now(), case_id))
        con.execute("UPDATE cases SET processing_status='queued',processing_error=NULL WHERE id=?", (case_id,))
        con.execute("DELETE FROM search_indexes WHERE case_id=?", (case_id,))
        state.db.audit(con, actor["id"], "processing.retry", case_id)
    state.processor.wake_event.set()
    return {"ok": True}


def check_evidence_access(con, db, actor, evidence, case):
    kind = evidence["kind"]
    if kind == "original" and (actor["role"] not in REVIEWERS or not review_original_allowed(con, db, case)):
        raise HTTPException(404, "Evidence is unavailable or access is restricted.")
    if kind in ("live_finding", "live_review"):
        require(actor, REVIEWERS)
    if kind == "live_review" and datetime.fromisoformat(evidence["created_at"]) < datetime.now(timezone.utc) - LIVE_BUFFER:
        raise HTTPException(410, "The clear live buffer expired. The protected evidence remains available.")
    if kind == "face_preview" and case["privacy_status"] != "faces_reviewed" and actor["role"] not in REVIEWERS:
        raise HTTPException(403, "Selective redaction is restricted until privacy review is approved.")
    if case["privacy_status"] not in PLAYABLE_PRIVACY or case["status"] == "deleted":
        raise HTTPException(423, "Evidence is held until privacy processing completes.")


def ranged(data, mime, byte_range):
    """Whole file, or the single byte range video players ask for when seeking."""
    headers = {"Accept-Ranges": "bytes", "Content-Disposition": "inline", "Cache-Control": "no-store"}
    if not byte_range:
        return Response(data, media_type=mime, headers=headers)
    match = re.fullmatch(r"bytes=(\d{0,18})-(\d{0,18})", byte_range)
    first, last = match.groups() if match else ("", "")
    if first or last:
        start = int(first) if first else max(0, len(data) - int(last))
        end = min(int(last) if first and last else len(data) - 1, len(data) - 1)
        if start <= end:
            headers["Content-Range"] = f"bytes {start}-{end}/{len(data)}"
            return Response(data[start : end + 1], status_code=206, media_type=mime, headers=headers)
    return Response(status_code=416, headers={"Content-Range": f"bytes */{len(data)}"})


@router.get("/evidence/{evidence_id}")
def media(evidence_id: str, request: Request, actor=Depends(user)):
    db, storage = request.app.state.db, request.app.state.storage
    with db.transaction() as con:
        evidence = con.execute("SELECT * FROM evidence WHERE id=?", (evidence_id,)).fetchone()
        if not evidence:
            raise HTTPException(404, "Evidence is unavailable or access is restricted.")
        case = case_access(con, actor, evidence["case_id"])
        check_evidence_access(con, db, actor, evidence, case)
        try:
            data = storage.read(evidence)
        except InvalidToken as exc:
            raise HTTPException(
                503, "Evidence integrity verification failed. An administrator must check the storage key and artifact."
            ) from exc
        except (FileNotFoundError, ValueError) as exc:
            raise HTTPException(410, "The evidence artifact is no longer available.") from exc
        db.audit(
            con,
            actor["id"],
            "evidence.original_view" if evidence["kind"] == "original" else "evidence.view",
            case["id"],
            {"evidence_id": evidence_id},
        )
    return ranged(data, evidence["mime"], request.headers.get("range"))


@router.post("/cases/{case_id}/privacy-review")
def privacy_review(case_id: str, body: PrivacyDecision, request: Request, actor=Depends(user)):
    require(actor, REVIEWERS)
    db = request.app.state.db
    with db.transaction() as con:
        case = case_access(con, actor, case_id)
        if case["version"] != body.version or case["processing_status"] not in ("partial", "completed") or case["status"] == "deleted":
            raise HTTPException(409, "Case changed or is not ready. Refresh before reviewing privacy.")
        artifact = con.execute("SELECT id FROM evidence WHERE case_id=? AND kind='face_preview'", (case_id,)).fetchone()
        if not artifact:
            raise HTTPException(409, "No selective-redaction copy exists for this case.")
        target = "faces_reviewed" if body.action == "approve" else "full_frame_blurred"
        if case["privacy_status"] == target:
            raise HTTPException(409, "This privacy state is already recorded.")
        con.execute("UPDATE cases SET privacy_status=?,version=version+1,updated_at=? WHERE id=?", (target, now(), case_id))
        con.execute(
            "INSERT INTO reviews VALUES (?,?,?,?,?,?,?,?)",
            (uid("rv_"), case_id, actor["id"], "privacy_" + body.action, body.reason, case["status"], case["status"], now()),
        )
        db.audit(con, actor["id"], "privacy." + body.action, case_id, {"evidence_id": artifact["id"]})
    return {"ok": True, "privacy_status": target}


@router.get("/cases/{case_id}/report")
def report(case_id: str, request: Request, format: str = "json", actor=Depends(user)):
    if format not in ("json", "html"):
        raise HTTPException(422, "Choose JSON or HTML report format.")
    db = request.app.state.db
    with db.transaction() as con:
        data = detail(con, actor, case_id)
        if data["status"] == "deleted":
            raise HTTPException(410, "Case content has expired.")
        db.audit(con, actor["id"], "case.export", case_id, {"format": format})
    content = html_report(data) if format == "html" else json.dumps(exported_case(data), ensure_ascii=False, indent=2)
    return Response(
        content,
        media_type="text/html" if format == "html" else "application/json",
        headers={"Content-Disposition": f'attachment; filename="{case_id}.{format}"'},
    )
