"""Case exports: structured JSON and a readable page for printing or saving as PDF."""

from datetime import datetime
from html import escape
from .db import LOCAL_TIME

# Owner IDs and exact coordinates are deliberately absent.
EXPORTED = (
    "id",
    "title",
    "synthetic",
    "test_recording",
    "created_at",
    "status",
    "processing_status",
    "privacy_status",
    "risk_label",
    "risk_score",
    "assessment",
    "evidence",
    "segments",
    "events",
    "reviews",
    "summary",
    "related",
)
NOTICE = (
    "Decision support only. Not a legal determination. Authored seed findings are simulated. "
    "Uploaded test recordings may have actual model outputs but are not operational evidence."
)
STYLE = """body{font:15px/1.6 system-ui;max-width:900px;margin:40px auto;padding:24px;color:#172d38}
h1{font-size:26px;margin-bottom:0}h2{font-size:18px;margin-top:32px;border-bottom:1px solid #cbd5dc;padding-bottom:6px}
table{border-collapse:collapse;width:100%}th,td{text-align:left;vertical-align:top;padding:8px 10px;border-bottom:1px solid #dfe6ea;overflow-wrap:anywhere}
th{font-size:13px;color:#4a5f6b}.notice{background:#f3f6f8;padding:12px 16px}.id{font:12px ui-monospace,monospace}
@media print{body{margin:0;padding:0}tr{break-inside:avoid}}"""


def exported_case(case):
    return {**{key: case[key] for key in EXPORTED}, "notice": NOTICE}


def words(value):
    return str(value or "Not recorded").replace("_", " ").capitalize()


def local_time(value):
    return datetime.fromisoformat(value).astimezone(LOCAL_TIME).strftime("%d %b %Y, %H:%M:%S PKT")


def clock(seconds):
    if seconds is None:
        return "—"
    minutes, rest = divmod(float(seconds), 60)
    return f"{int(minutes):02d}:{rest:04.1f}"


def table(headings, rows, empty):
    if not rows:
        return f"<p>{escape(empty)}</p>"
    head = "".join(f'<th scope="col">{escape(h)}</th>' for h in headings)
    body = "".join("<tr>" + "".join(f"<td>{escape(str(cell))}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def score(event):
    if event["confidence"] is None:
        return "No score"
    return f"{event['confidence']:.3f} ({event.get('confidence_type') or 'uncalibrated score'})"


def html_report(case):
    data = exported_case(case)
    kind = "Synthetic scenario" if data["synthetic"] else "Test recording" if data["test_recording"] else "Uploaded recording"
    priority = data["risk_label"] + (f" ({data['risk_score']} of 100)" if data["risk_score"] is not None else " (no score)")
    facts = [
        ("Case", data["id"]),
        ("Recording type", kind),
        ("Received", local_time(data["created_at"])),
        ("Case status", words(data["status"])),
        ("Processing", words(data["processing_status"])),
        ("Privacy", words(data["privacy_status"])),
        ("Review priority", priority),
    ]
    events = [(clock(e["start"]) + "–" + clock(e["end"]), e["title"], score(e), e["detail"]) for e in data["events"]]
    reviews = [
        (local_time(r["created_at"]), words(r["action"]), r["author"], r["reason"], words(r["from_status"]) + " → " + words(r["to_status"]))
        for r in data["reviews"]
    ]
    artifacts = [(words(e["kind"]), words(e["source"]), clock(e["start"]) + "–" + clock(e["end"]), e["sha256"]) for e in data["evidence"]]
    transcript = [(clock(s["start"]), s["speaker"] or "Speaker unknown", s["text"]) for s in data["segments"]]
    missing = "".join(f"<li>{escape(item)}</li>" for item in data["summary"]["missing"])
    related = [(r["id"], r["title"], words(r["relation"])) for r in data["related"]]
    parts = [
        f'<h1>{escape(data["title"])}</h1><p class="id">SentinelAI evidence report · {escape(data["id"])}</p>',
        f'<p class="notice"><strong>{escape(NOTICE)}</strong><br>Use your browser’s Print command to save a PDF.</p>',
        "<h2>Case</h2>" + table(("Item", "Record"), facts, ""),
        "<h2>Events for review</h2>"
        + table(
            ("Video time", "Event", "Model score", "What this means"),
            events,
            "No events were recorded. This does not establish that the interaction was safe or routine.",
        ),
        "<h2>Human decisions</h2>"
        + table(("When", "Decision", "Reviewer", "Reason", "Status change"), reviews, "No human decision has been recorded."),
        f"<h2>Uncertainty and missing evidence</h2><p>{escape(data['summary']['uncertainty'])}</p><ul>{missing}</ul>",
        "<h2>Evidence files</h2>"
        + table(("File", "Source", "Video time", "SHA-256 checksum"), artifacts, "No evidence files are available."),
    ]
    if transcript:
        parts.append("<h2>Transcript</h2>" + table(("Video time", "Speaker", "Text"), transcript, ""))
    if related:
        parts.append("<h2>Related recordings</h2>" + table(("Case", "Title", "Relation"), related, ""))
    return (
        f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{escape(data["id"])} report</title>'
        f"<style>{STYLE}</style></head><body>{''.join(parts)}</body></html>"
    )
