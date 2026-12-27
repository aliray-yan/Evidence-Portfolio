"""Regressions found by using the running application the way a customer would (22 December 2026)."""

from datetime import datetime, timedelta, timezone
import cv2
import pytest
from backend.db import LOCAL_TIME
from backend.pipeline import inspect_media, prepare_media, run_ffmpeg
from sentinel_ml.video import video_info


@pytest.fixture(scope="module")
def clips(tmp_path_factory):
    """One intact clip and the same clip as phones, interrupted copies and cameras really deliver it."""
    folder = tmp_path_factory.mktemp("clips")
    whole = folder / "whole.mp4"
    run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x120:rate=30",
            "-t",
            "4",
            "-g",
            "30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-movflags",
            "+faststart",
            str(whole),
        ]
    )
    data = whole.read_bytes()
    (folder / "cut-off.mp4").write_bytes(data[: int(len(data) * 0.6)])
    damaged = bytearray(data)
    damaged[len(data) // 2 : len(data) // 2 + 4000] = bytes(4000)
    (folder / "damaged.mp4").write_bytes(damaged)
    run_ffmpeg(["-ss", "1.3", "-i", str(whole), "-c", "copy", str(folder / "trimmed.mp4")])
    run_ffmpeg(
        [
            "-i",
            str(whole),
            "-vf",
            "select='not(mod(n,3))+gt(n,60)'",
            "-fps_mode",
            "vfr",
            "-c:v",
            "libx264",
            str(folder / "variable-rate.mp4"),
        ]
    )
    run_ffmpeg(["-i", str(whole), "-r", "1", "-frames:v", "1", "-c:v", "libx264", str(folder / "one-frame.mp4")])
    run_ffmpeg(["-i", str(whole), "-frames:v", "3", "-c:v", "libx264", str(folder / "too-short.mp4")])
    return folder


def decodable_everywhere(path):
    """Detectors seek by frame number, so every numbered frame must be readable."""
    _, count = video_info(path)
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        for index in {0, count // 3, count // 2, count - 1}:
            capture.set(cv2.CAP_PROP_POS_FRAMES, index)
            if not capture.read()[0]:
                return False
        return True
    finally:
        capture.release()


@pytest.mark.parametrize(
    "name,least,most",
    [("trimmed", 2.5, 4), ("cut-off", 0.5, 3.2), ("damaged", 2, 4.2), ("variable-rate", 3.8, 4.2), ("one-frame", 0.9, 1.1)],
)
def test_unreliable_files_become_a_readable_steady_copy(clips, tmp_path, name, least, most):
    prepared = prepare_media(clips / f"{name}.mp4", tmp_path, 120)
    assert prepared.name == "normalized.mp4"
    assert least <= inspect_media(prepared, 120) <= most
    assert video_info(prepared)[0] == 30
    assert decodable_everywhere(prepared)


def test_intact_file_is_analyzed_as_uploaded(clips, tmp_path):
    assert prepare_media(clips / "whole.mp4", tmp_path, 120) == clips / "whole.mp4"


@pytest.mark.parametrize("stored,turn", [("160x120", 90), ("160x120", -90), ("160x120", 180), ("3840x2160", 90)])
def test_sideways_phone_video_is_analyzed_upright(tmp_path, stored, turn):
    """Phones store upright video on its side with a rotation tag, which OpenCV ignores."""
    # The upper half of what the person filmed is red. Store that picture turned, as a phone does.
    width, height = map(int, stored.split("x"))
    red = {90: "iw/2:0:iw/2:ih", -90: "0:0:iw/2:ih", 180: "0:ih/2:iw:ih/2"}[turn]
    plain, tagged = tmp_path / "plain.mp4", tmp_path / "phone.mp4"
    picture = ["-f", "lavfi", "-i", f"color=blue:size={stored}:rate=10", "-t", "1", "-vf"]
    run_ffmpeg([*picture, f"drawbox={red}:red:fill", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(plain)])
    run_ffmpeg(["-display_rotation", str(turn), "-i", str(plain), "-c", "copy", str(tagged)])
    prepared = prepare_media(tagged, tmp_path, 120)
    assert 0.8 <= inspect_media(prepared, 120) <= 1.2
    capture = cv2.VideoCapture(str(prepared), cv2.CAP_FFMPEG)
    frame = capture.read()[1]
    capture.release()
    high, wide = frame.shape[:2]
    assert (wide > high) == (turn == 180)
    assert max(high, wide) <= 1920
    assert (wide / high) == pytest.approx(width / height if turn == 180 else height / width, rel=0.02)
    blue_top, _, red_top = frame[high // 4, wide // 2]
    blue_bottom, _, red_bottom = frame[3 * high // 4, wide // 2]
    assert red_top > 200 > blue_top
    assert blue_bottom > 200 > red_bottom


def test_clip_too_short_to_analyze_is_refused_with_the_reason(clips, tmp_path):
    with pytest.raises(ValueError, match="between 0.2 and 120 seconds"):
        inspect_media(prepare_media(clips / "too-short.mp4", tmp_path, 120), 120)


def test_dashboard_counts_cases_on_the_pakistan_day(login, application, fresh_case):
    # 20:30 UTC is already 01:30 the next morning in Pakistan.
    today = datetime.now(LOCAL_TIME).date()
    just_after_midnight = datetime.combine(today, datetime.min.time(), LOCAL_TIME) + timedelta(minutes=5)
    client = login()
    before = client.get("/api/dashboard").json()["trend"][-1]
    with application.state.db.transaction() as con:
        con.execute(
            "UPDATE cases SET created_at=? WHERE id=?",
            ((just_after_midnight - timedelta(days=3)).astimezone(timezone.utc).isoformat(), fresh_case),
        )
    moved = client.get("/api/dashboard").json()["trend"]
    assert before["date"] == today.isoformat() and moved[-1]["total"] == before["total"] - 1
    day = (today - timedelta(days=3)).isoformat()
    assert fresh_case in [c["id"] for c in client.get("/api/cases", params={"since": day, "q": fresh_case}).json()["items"]]
    later = (today - timedelta(days=2)).isoformat()
    assert not client.get("/api/cases", params={"since": later, "q": fresh_case}).json()["items"]


def test_search_symbols_are_text_not_wildcards(login, fresh_case):
    client = login()
    for symbol in ("%", "_", "\\", "' OR 1=1 --"):
        assert client.get("/api/cases", params={"location": symbol}).json()["total"] == 0
        assert client.get("/api/cases", params={"q": symbol}).json()["total"] == 0
    assert login("admin").get("/api/admin/audit", params={"q": "%"}).json()["total"] == 0


def test_awaiting_review_tile_opens_the_cases_it_counts(login, application, fresh_case):
    client = login()
    for status in ("awaiting_review", "appealed", "escalated", "confirmed"):
        with application.state.db.transaction() as con:
            con.execute("UPDATE cases SET status=? WHERE id=?", (status, fresh_case))
        found = client.get("/api/cases", params={"status": "needs_review", "q": fresh_case}).json()["total"]
        assert found == (status != "confirmed")
    assert client.get("/api/dashboard").json()["awaiting_review"] == client.get("/api/cases?status=needs_review").json()["total"]


def test_escalating_again_reopens_the_resolved_alert(login, fresh_case):
    reviewer, responder = login(), login("responder")

    def escalate():
        version = reviewer.get(f"/api/cases/{fresh_case}").json()["version"]
        return reviewer.post(
            f"/api/cases/{fresh_case}/review",
            json={"action": "escalate", "reason": "New evidence needs the control room.", "version": version},
        )

    def current():
        return next(a for a in responder.get("/api/alerts").json()["items"] if a["case_id"] == fresh_case)

    assert escalate().status_code == 200
    alert = current()
    for action in ("acknowledge", "resolve"):
        body = {"action": action, "reason": "Handled by the control room.", "version": current()["version"]}
        assert responder.post(f"/api/alerts/{alert['id']}/action", json=body).status_code == 200
    assert current()["status"] == "resolved"
    assert escalate().status_code == 200
    again = current()
    assert again["id"] == alert["id"] and again["status"] == "open"
    assert "reopened" in [h["action"] for h in again["history"]]
    entries = len(again["history"])
    assert escalate().status_code == 200
    assert len(current()["history"]) == entries  # An open alert is not duplicated.


@pytest.mark.parametrize("path", ["/api/cases", "/api/alerts", "/api/admin/audit", "/api/live"])
def test_absurd_page_numbers_are_refused_not_crashed(login, path):
    client = login("admin")
    assert client.get(path, params={"page": 10**30}).status_code == 422
    assert client.get(path, params={"page": 1_000_000}).status_code == 200


def test_page_route_answers_head_requests(login):
    from backend.config import ROOT

    if not (ROOT / "dist").exists():
        pytest.skip("Interface has not been built.")
    assert login().head("/").status_code == 200


def test_printable_report_is_readable_and_escapes_what_people_typed(login, application, fresh_case):
    script = "<script>alert(1)</script>"
    client = login()
    with application.state.db.transaction() as con:
        con.execute("UPDATE cases SET title=? WHERE id=?", (script, fresh_case))
    body = {"action": "dismiss", "reason": f"Routine exchange {script}", "version": 1}
    assert client.post(f"/api/cases/{fresh_case}/review", json=body).status_code == 200
    page = client.get(f"/api/cases/{fresh_case}/report?format=html").text
    assert script not in page and "&lt;script&gt;" in page
    assert "Routine exchange" in page and "PKT" in page and '"risk_label"' not in page


def test_server_starts_without_a_complete_interface_build(tmp_path, monkeypatch):
    from backend import main
    from backend.config import Config

    (tmp_path / "dist").mkdir()  # What an interrupted build leaves behind.
    monkeypatch.setattr(main, "ROOT", tmp_path)
    app = main.create_app(Config(tmp_path / "data", workers=False))
    assert "/api/cases" in {route.path for route in app.routes}


@pytest.mark.parametrize("extra", ["", ',"\\ud800":"\\ud800"'])
def test_rejected_input_is_explained_but_never_repeated(login, extra):
    body = '{"name":"A","email":"a@b.co","role":"citizen","password":"hunter2"' + extra + "}"
    result = login("admin").post("/api/admin/users", content=body, headers={"Content-Type": "application/json"})
    assert result.status_code == 422 and result.json()["detail"][0]["msg"]
    assert "hunter2" not in result.text


def test_duplicates_say_what_is_duplicated(login):
    client = login("admin")
    account = {"name": "Twice Added", "email": "twice@example.test", "role": "citizen", "password": "a-long-test-value"}
    device = {"name": "Camera", "identifier": "CAM-TWICE"}
    for path, body, reason in (("users", account, "email address"), ("devices", device, "asset identifier")):
        assert client.post(f"/api/admin/{path}", json=body).status_code == 200
        again = client.post(f"/api/admin/{path}", json=body)
        assert again.status_code == 409 and reason in again.json()["detail"]


def test_live_service_finds_its_settings_when_the_data_folder_is_relative(application, tmp_path, monkeypatch):
    # .env.example uses a relative SENTINEL_DATA_DIR; the service starts inside another folder.
    from dataclasses import replace
    from pathlib import Path
    from backend import stream_transport

    if not (stream_transport.DESTINATION / "mediamtx.exe").is_file():
        pytest.skip("The optional live streaming runtime is not installed.")
    started = []

    def start(command, cwd, **_):
        started.append((Path(command[1]), Path(cwd)))
        raise OSError("not started in this test")

    monkeypatch.chdir(tmp_path)
    Path("data").mkdir()
    engine = stream_transport.Streaming(replace(application.state.config, data_dir=Path("data"), streaming=True), None, None, None)
    monkeypatch.setattr(stream_transport.subprocess, "Popen", start)
    engine.start()
    settings, folder = started[0]
    assert settings.is_absolute() and folder.is_absolute() and folder == tmp_path / "data" / "streaming"
