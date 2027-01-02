from collections import deque
from dataclasses import dataclass, field
import json
import logging
import math
import subprocess
import tempfile
import threading
import time
from pathlib import Path
import cv2
import imageio_ffmpeg
from .db import now, uid, encode
from .visual_exchange import SCOPE as EXCHANGE_SCOPE
from .exchange_adapter import configured as exchange_configured, create_exchange

log = logging.getLogger("sentinel.pipeline")
MAX_TIMELINE_DRIFT_SECONDS = 0.1
NORMALIZED_DETAIL = " The file had incomplete, damaged or variable frame timing, so a 30 fps copy of everything readable was analyzed."
STAGES = [
    "Upload received",
    "Media validation",
    "Visual exchange analysis",
    "Video analysis",
    "Visual review assessment",
    "Evidence summary",
    "Ready for review",
]


def run_ffmpeg(args, timeout=180):
    result = subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-hide_banner", "-loglevel", "error", "-y", *args],
        capture_output=True,
        timeout=timeout,
        check=False,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )
    if result.returncode:
        # Do not expose raw subprocess paths or uploaded metadata to clients/logs.
        raise ValueError("Media conversion failed. Re-export as an H.264 MP4 and upload again.")


def review_snapshot(redacted, requested_seconds):
    """Read the nearest actual frame of the constant-rate, privacy-protected review copy."""
    cap = cv2.VideoCapture(str(redacted), cv2.CAP_FFMPEG)
    try:
        fps, count = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        if not math.isfinite(requested_seconds) or not math.isfinite(fps) or fps <= 0 or count < 1:
            raise ValueError("Could not determine review-copy frame timing.")
        index = min(count - 1, max(0, round(requested_seconds * fps)))
        if not cap.set(cv2.CAP_PROP_POS_FRAMES, index):
            raise ValueError("Could not seek the privacy-protected review copy.")
        ok, pixels = cap.read()
        if not ok:
            raise ValueError("The selected privacy-protected frame could not be decoded.")
        ok, encoded = cv2.imencode(".jpg", pixels)
        if not ok:
            raise ValueError("The privacy-protected review snapshot could not be encoded.")
        return encoded.tobytes(), index / fps
    finally:
        cap.release()


def inspect_media(path, max_duration):
    # Do not fall back to Windows device APIs for an uploaded file. In particular,
    # an audio-only MediaRecorder MP4 can stall the default MSMF backend.
    cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 10000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 10000])
    try:
        fps = cap.get(cv2.CAP_PROP_FPS)
        frames = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        width, height = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        ok, _ = cap.read()
        if not ok or fps <= 0 or frames <= 0 or width <= 0 or height <= 0:
            raise ValueError("The uploaded file has no decodable video track.")
        duration = frames / fps
        if duration > max_duration + 0.1 or duration < 0.2:
            raise ValueError(f"Video must be between 0.2 and {max_duration} seconds.")
        if width > 3840 or height > 2160 or fps > 120:
            raise ValueError("Video exceeds 3840 × 2160 or 120 fps. Export a smaller MP4.")
        return duration
    finally:
        cap.release()


def unreliable_timeline(cap, fps, count, max_duration):
    """Whether frame number / fps is a wrong clock for this file.

    Detectors address frames by number. Phone trims hide leading frames, interrupted
    copies lose trailing ones and phone cameras vary their frame rate, so the
    container's own count and rate cannot be trusted without decoding once.
    OpenCV also cannot seek inside a single-frame file, not even to that frame.
    """
    if count < 2:
        return True
    decoded, first = 0, None
    while cap.grab():
        seconds = cap.get(cv2.CAP_PROP_POS_MSEC) / 1000
        first = seconds if first is None else first
        if seconds - first > max_duration + 1:
            return False  # inspect_media rejects the length; do not decode the rest.
        if abs(seconds - first - decoded / fps) > MAX_TIMELINE_DRIFT_SECONDS:
            return True
        decoded += 1
    return decoded != int(count)


def prepare_media(source, temporary_directory, max_duration):
    """Return a file whose frame numbers can be used as a clock, with a bound.

    MediaRecorder WebM may report a 1000 Hz timebase as FPS and a negative frame
    count; see also unreliable_timeline. Such files are decoded with FFmpeg to a
    temporary 30fps H.264 timeline before analysis. The extra second makes
    over-limit uploads fail validation instead of silently accepting a truncated
    recording. Audio-only files fail before conversion.

    Phones usually store upright video sideways with a rotation tag. OpenCV ignores
    the tag, so those files are converted too; FFmpeg turns the picture upright.
    """

    def opened():
        return cv2.VideoCapture(str(source), cv2.CAP_FFMPEG, [cv2.CAP_PROP_OPEN_TIMEOUT_MSEC, 10000, cv2.CAP_PROP_READ_TIMEOUT_MSEC, 10000])

    cap = opened()
    try:
        fps, count = cap.get(cv2.CAP_PROP_FPS), cap.get(cv2.CAP_PROP_FRAME_COUNT)
        width, height = cap.get(cv2.CAP_PROP_FRAME_WIDTH), cap.get(cv2.CAP_PROP_FRAME_HEIGHT)
        sideways = int(cap.get(cv2.CAP_PROP_ORIENTATION_META)) % 360 != 0
        ok, _ = cap.read()
        if not ok or width <= 0 or height <= 0:
            raise ValueError("The uploaded file has no decodable video track.")
        if width > 3840 or height > 2160:
            raise ValueError("Video exceeds 3840 × 2160. Export a smaller MP4.")
    finally:
        cap.release()
    if not sideways and math.isfinite(count) and count > 0 and math.isfinite(fps) and fps > 0:
        cap = opened()
        try:
            if not unreliable_timeline(cap, fps, count, max_duration):
                return source
        finally:
            cap.release()
    normalized = Path(temporary_directory) / "normalized.mp4"
    # Every detector resizes far below 1920 pixels; H.264 4:2:0 needs even dimensions.
    run_ffmpeg(
        [
            "-i",
            str(source),
            "-t",
            str(max_duration + 1),
            "-map",
            "0:v:0",
            "-an",
            "-vf",
            "scale='min(1920,iw)':'min(1920,ih)':force_original_aspect_ratio=decrease:force_divisible_by=2",
            "-r",
            "30",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            # Temporary file: fast to write, and a complete picture every half second
            # because the detectors jump to hundreds of moments in it.
            "-preset",
            "ultrafast",
            "-crf",
            "16",
            "-g",
            "15",
            str(normalized),
        ]
    )
    return normalized


def create_alert(con, db, case_id, event_id, kind, severity, reopen=False):
    """One alert per case and kind. A new human escalation reopens a resolved one."""
    stamp = now()
    existing = con.execute("SELECT id,status FROM alerts WHERE case_id=? AND kind=?", (case_id, kind)).fetchone()
    if existing:
        if event_id:
            con.execute("UPDATE alerts SET event_id=? WHERE id=?", (event_id, existing["id"]))
        if reopen and existing["status"] == "resolved":
            con.execute(
                "UPDATE alerts SET status='open',severity=?,version=version+1,updated_at=? WHERE id=?", (severity, stamp, existing["id"])
            )
            con.execute(
                "INSERT INTO alert_history VALUES (?,?,?,?,?,?)",
                (uid("ah_"), existing["id"], None, "reopened", "The case was escalated again after this alert was resolved.", stamp),
            )
            db.audit(con, None, "alert.reopened", case_id, {"alert_id": existing["id"], "kind": kind})
        return
    alert_id = uid("al_")
    con.execute(
        "INSERT INTO alerts(id,case_id,event_id,kind,severity,created_at,updated_at) VALUES (?,?,?,?,?,?,?)",
        (alert_id, case_id, event_id, kind, severity, stamp, stamp),
    )
    con.execute(
        "INSERT INTO notifications VALUES (?,?,?,?,?,?)",
        (uid("nt_"), alert_id, "dashboard", "recorded", "Recorded in the local alert center.", stamp),
    )
    con.execute(
        "INSERT INTO notifications VALUES (?,?,?,?,?,?)",
        (uid("nt_"), alert_id, "external", "unavailable", "No external delivery provider configured. No real-world dispatch.", stamp),
    )
    con.execute(
        "INSERT INTO alert_history VALUES (?,?,?,?,?,?)",
        (uid("ah_"), alert_id, None, "created", "Evidence indicator requires human assessment.", stamp),
    )
    db.audit(con, None, "alert.created", case_id, {"alert_id": alert_id, "kind": kind})


@dataclass
class Findings:
    """Events and per-model reports collected while one case is analyzed."""

    exchange: list = field(default_factory=list)
    visual: list = field(default_factory=list)
    perception: list = field(default_factory=list)
    objects: list = field(default_factory=list)
    reports: dict = field(default_factory=dict)

    @property
    def events(self):
        return self.visual + self.perception + self.objects + self.exchange

    @property
    def focus(self):
        """The event the review frame and excerpt are taken from."""
        if self.exchange:
            return self.exchange[0]
        return max(self.visual + self.objects, key=lambda e: e["confidence"], default=None)


@dataclass
class Copies:
    redacted: Path
    clip: Path
    start: float
    end: float
    frame: bytes
    frame_at: float
    face_preview: Path | None


class TurnLock:
    """A lock handed out in the order it was asked for.

    With an ordinary lock, the thread that just finished usually gets it straight back,
    so one live camera could keep a model to itself while the others wait.
    """

    def __init__(self):
        self.guard = threading.Lock()
        self.waiting = deque()
        self.held = False

    def __enter__(self):
        with self.guard:
            if not self.held:
                self.held = True
                return self
            turn = threading.Event()
            self.waiting.append(turn)
        turn.wait()
        return self

    def __exit__(self, *_):
        with self.guard:
            if self.waiting:
                self.waiting.popleft().set()
            else:
                self.held = False


class Processor:
    def __init__(self, db, storage, config):
        self.db, self.storage, self.config = db, storage, config
        self.stop_event, self.wake_event = threading.Event(), threading.Event()
        self.thread = None
        self.live_thread = None
        self.prewarm_thread = None
        self.prewarm_lock = threading.Lock()
        # Live cameras share the models, so they must get them in turn.
        self.vision_lock = TurnLock()
        self.exchange_lock = TurnLock()
        self.live_active = threading.Event()
        self.live_cameras = set()
        self.live_lock = threading.Lock()
        self.vision = None
        self.exchange = None
        self.perception = None
        self.objects = None
        self.people = None
        self.people_lock = threading.Lock()
        self.pose_points = None
        from .retrieval import SearchService

        self.search = SearchService(db, storage, config)

    def camera_started(self, camera):
        with self.live_lock:
            self.live_cameras.add(camera)
            self.live_active.set()

    def camera_stopped(self, camera):
        """Uploads continue only when no camera is live any more."""
        with self.live_lock:
            self.live_cameras.discard(camera)
            if not self.live_cameras:
                self.live_active.clear()

    def prewarm_live(self):
        """Load the live classifiers before camera video arrives. Safe to call repeatedly."""
        with self.prewarm_lock:
            if self.prewarm_thread and self.prewarm_thread.is_alive():
                return
            if (
                (self.vision is not None or not self.config.violence_model)
                and (self.exchange is not None or not getattr(self.config, "learned_exchange_model", ""))
                and (self.people is not None or not self.config.person_model)
                and (self.pose_points is not None or not getattr(self.config, "pose_model", ""))
            ):
                return
            self.prewarm_thread = threading.Thread(target=self._prewarm, name="sentinel-live-prewarm", daemon=True)
            self.prewarm_thread.start()

    def _prewarm(self):
        # One at a time: exchange samples arrive first, fight windows need five seconds.
        # A failure is retried and reported by the worker that needs the model.
        try:
            if getattr(self.config, "learned_exchange_model", ""):
                with self.exchange_lock:
                    if self.exchange is None:
                        self.exchange = create_exchange(self.config)
        except Exception:
            log.warning("Exchange classifier could not be loaded early", exc_info=True)
        try:
            if getattr(self.config, "pose_model", "") and self.pose_points is None:
                from .picture_direction import PosePoints

                self.pose_points = PosePoints(self.config.pose_model)
        except Exception:
            log.warning("Pose model could not be loaded early", exc_info=True)
        try:
            if self.config.violence_model:
                from .vision import LocalViolence

                with self.vision_lock:
                    if self.vision is None:
                        self.vision = LocalViolence(self.config.violence_model)
        except Exception:
            log.warning("Fight classifier could not be loaded early", exc_info=True)
        try:
            if self.config.person_model:
                with self.people_lock:
                    self.load_people()
        except Exception:
            log.warning("Person detector could not be loaded early", exc_info=True)

    def load_people(self):
        # Caller holds people_lock.
        if self.people is None:
            from .people import PeopleFinder

            self.people = PeopleFinder(self.config.person_model)
        return self.people

    def start(self):
        with self.db.transaction() as con:
            con.execute("UPDATE jobs SET status='queued' WHERE status='running'")
        self.thread = threading.Thread(target=self.loop, name="sentinel-media-worker", daemon=True)
        self.thread.start()
        self.live_thread = threading.Thread(target=lambda: self.loop("vision"), name="sentinel-live-vision", daemon=True)
        self.live_thread.start()

    def stop(self):
        self.stop_event.set()
        self.wake_event.set()
        if self.thread:
            self.thread.join(timeout=5)
        if self.live_thread:
            self.live_thread.join(timeout=5)

    def loop(self, lane="regular"):
        from .uploads import sweep_expired
        from .retention import run_scheduled

        last_sweep = 0
        while not self.stop_event.is_set():
            if self.live_active.is_set():
                self.stop_event.wait(0.5)
                continue
            try:
                if lane == "regular" and time.monotonic() - last_sweep >= 60:
                    sweep_expired(self.db)
                    run_scheduled(self.db, self.storage)
                    last_sweep = time.monotonic()
                if self.run_once(lane):
                    continue
                if lane == "regular" and self.search.run_once(self.stop_event):
                    continue
            except Exception:
                log.exception("Worker failure outside case processing")
            self.wake_event.wait(2)
            self.wake_event.clear()

    def stage(self, case_id, index, status="completed", detail=""):
        with self.db.transaction() as con:
            row = con.execute("SELECT stages FROM cases WHERE id=?", (case_id,)).fetchone()
            stages = json.loads(row[0]) if row else []
            stages = [s for s in stages if s["name"] != STAGES[index]]
            stages.append({"name": STAGES[index], "status": status, "detail": detail, "at": now()})
            con.execute("UPDATE cases SET stages=?,updated_at=? WHERE id=?", (encode(stages), now(), case_id))

    def run_once(self, lane="all"):
        with self.db.transaction() as con:
            live_clause = "EXISTS(SELECT 1 FROM live_segments l WHERE l.case_id=jobs.case_id AND l.lane='vision')"
            clause = "1=1" if lane == "all" else live_clause if lane == "vision" else "NOT " + live_clause
            job = con.execute(f"SELECT * FROM jobs WHERE status='queued' AND {clause} ORDER BY created_at LIMIT 1").fetchone()
            if not job:
                return False
            case_id = job["case_id"]
            con.execute("UPDATE jobs SET status='running',attempts=attempts+1,updated_at=? WHERE id=?", (now(), job["id"]))
            con.execute("UPDATE cases SET processing_status='processing',processing_error=NULL WHERE id=?", (case_id,))
        try:
            self.process(case_id)
        except Exception as exc:
            detail = (
                str(exc)
                if isinstance(exc, ValueError)
                else "Processing could not finish. Check system health and retry, or upload a compatible MP4."
            )
            with self.db.transaction() as con:
                con.execute("UPDATE jobs SET status='failed',updated_at=? WHERE case_id=?", (now(), case_id))
                row = con.execute("SELECT stages FROM cases WHERE id=?", (case_id,)).fetchone()
                stages = json.loads(row[0])
                for stage in stages:
                    if stage["status"] == "running":
                        stage.update({"status": "failed", "detail": detail, "at": now()})
                con.execute(
                    "UPDATE cases SET processing_status='failed',processing_error=?,stages=?,updated_at=? WHERE id=?",
                    (detail, encode(stages), now(), case_id),
                )
                self.db.audit(con, None, "processing.failed", case_id, {"error_type": type(exc).__name__})
            log.warning("Case %s processing failed: %s", case_id, type(exc).__name__)
        return True

    def process(self, case_id):
        with self.db.connect() as con:
            original = con.execute("SELECT * FROM evidence WHERE case_id=? AND kind='original'", (case_id,)).fetchone()
            live = con.execute("SELECT lane FROM live_segments WHERE case_id=? LIMIT 1", (case_id,)).fetchone()
        live_lane = live["lane"] if live else None
        if not original:
            raise ValueError("Original source is unavailable or expired. Upload a new recording.")
        # Temporary plaintext is restricted to processing, deleted on exit; deploy on an
        # encrypted volume to protect temp files and SQLite as well as encrypted media.
        temp_root = self.config.data_dir / "processing"
        temp_root.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(dir=temp_root) as tmp:
            source = Path(tmp) / "source.mp4"
            source.write_bytes(self.storage.read(original))
            self.stage(case_id, 1, "running")
            source = prepare_media(source, tmp, self.config.max_duration)
            duration = inspect_media(source, self.config.max_duration)
            self.stage(
                case_id,
                1,
                detail=f"Validated {duration:.1f} seconds of video." + (NORMALIZED_DETAIL if source.name == "normalized.mp4" else ""),
            )
            findings = Findings()
            self.detect_exchange(case_id, source, duration, findings)
            self.stage(case_id, 3, "running", "Creating a silent, fully blurred review copy.")
            self.detect_other(source, live_lane, findings)
            self.box_people(source, findings)
            copies = self.review_copies(source, tmp, duration, live_lane, findings)
            self.stage(case_id, 3, detail=self.video_detail(findings, copies))
            self.stage(case_id, 4, "running")
            with self.db.transaction() as con:
                self.remove_derived(con, case_id)
                self.store_copies(con, case_id, copies, source, duration, live_lane, findings)
                self.store_events(con, case_id, findings.events)
                self.store_assessment(con, case_id, duration, findings)
            self.stage(case_id, 4, detail="Vision-only assessment persisted; no speech or audio-video fusion was performed.")
            self.stage(case_id, 5, detail="Evidence references indexed for deterministic summary.")
            self.stage(case_id, 6, detail="Ready for human review with partial analysis.")
            self.finish(case_id, original, findings.reports.get("vision"))

    def detect_exchange(self, case_id, source, duration, findings):
        from .live_evidence import preserved_exchange

        self.stage(case_id, 2, "running")
        with self.db.connect() as con:
            preserved = con.execute("SELECT * FROM evidence WHERE case_id=? AND kind='live_finding'", (case_id,)).fetchall()
        retained = [event for row in preserved if (event := preserved_exchange(json.loads(self.storage.read(row)), row["id"], duration))]
        events, report = [], None
        if exchange_configured(self.config):
            try:
                with self.exchange_lock:
                    if self.exchange is None:
                        self.exchange = create_exchange(self.config)
                    events = self.exchange.analyze(str(source))
                    report = self.exchange.last_report
            except Exception as exc:
                raise ValueError(
                    "Configured visual exchange analysis failed. Check the selected local detector and retry; no negative result was inferred."
                ) from exc
        if retained:
            # Preserve the original live decision even if the replay's sampling differs.
            events = retained + [e for e in events if not any(abs(e["end"] - r["end"]) < 1 for r in retained)]
            report = {**(report or {"status": "preserved_only", "scope": EXCHANGE_SCOPE}), "events": events}
        findings.exchange, findings.reports["exchange"] = events, report
        self.stage(
            case_id,
            2,
            "completed" if report else "unavailable",
            report.get("scope", EXCHANGE_SCOPE) if report else "Visual exchange models unavailable. No audio analysis is performed.",
        )

    def detect_other(self, source, live_lane, findings):
        """Fight, hand/pose and object models. A configured model that fails stops the case:
        the encrypted source stays available for retry, never replaced by a negative result."""
        if self.config.violence_model:
            try:
                from .vision import LocalViolence

                with self.vision_lock:
                    if self.vision is None:
                        self.vision = LocalViolence(self.config.violence_model)
                    findings.visual = self.vision.analyze(str(source))
                    findings.reports["vision"] = self.vision.last_report
            except Exception as exc:
                raise ValueError(
                    "Configured vision analysis failed. Verify the model bundle with backend.model_check, restart the server and retry this case before the source expires."
                ) from exc
        if live_lane:
            return
        if self.config.gesture_model or self.config.pose_model:
            try:
                from .perception import LocalPerception

                if self.perception is None:
                    self.perception = LocalPerception(self.config.gesture_model, self.config.pose_model)
                findings.perception = self.perception.analyze(str(source))
                findings.reports["perception"] = self.perception.last_report
            except Exception as exc:
                raise ValueError(
                    "Configured hand/pose analysis failed. Verify local models and runtime, restart and retry before the source expires."
                ) from exc
        if self.config.object_model:
            try:
                from .objects import LocalObjects

                if self.objects is None:
                    self.objects = LocalObjects(self.config.object_model)
                findings.objects = self.objects.analyze(str(source))
                findings.reports["objects"] = self.objects.last_report
            except Exception as exc:
                raise ValueError(
                    "Configured object analysis failed. Verify the local detector, restart and retry before the source expires."
                ) from exc

    def box_people(self, source, findings):
        """A viewing aid for findings that already exist, so a failure here never stops a case."""
        if not self.config.person_model:
            return
        try:
            with self.people_lock:
                report = self.load_people().follow(str(source), findings.events)
        except Exception as exc:
            log.warning("Person boxes unavailable: %s", type(exc).__name__)
            report = {"status": "failed", "frames": [], "scope": "People could not be boxed in this video. The findings are unaffected."}
        if report:
            findings.reports["people"] = report

    def review_copies(self, source, tmp, duration, live_lane, findings):
        """Blurred video, one frame and one excerpt around the main finding, optional face-masked copy."""
        redacted, clip = Path(tmp) / "redacted.mp4", Path(tmp) / "clip.mp4"
        run_ffmpeg(
            [
                "-i",
                str(source),
                "-map",
                "0:v:0",
                "-vf",
                "scale=640:-2,boxblur=24:3",
                "-r",
                "15",
                "-an",
                "-c:v",
                "libx264",
                "-preset",
                "fast",
                "-crf",
                "25",
                "-movflags",
                "+faststart",
                str(redacted),
            ]
        )
        face_preview = None
        if self.config.face_model and not live_lane:
            from .redaction import face_review_copy

            face_preview = Path(tmp) / "face-review.mp4"
            findings.reports["privacy"] = face_review_copy(source, face_preview, self.config.face_model, tmp)
        frame_at, start, end = 0, 0, min(duration, 12)
        focus = findings.focus
        if focus:
            interval = focus.get("peak_window", focus)
            frame_at = interval["end"] if focus["kind"] == "visual_exchange" else (interval["start"] + interval["end"]) / 2
            start, end = max(0, interval["start"] - 1), min(duration, interval["end"] + 1)
        frame, frame_at = review_snapshot(redacted, frame_at)
        run_ffmpeg(["-i", str(redacted), "-ss", str(start), "-t", str(end - start), "-c:v", "libx264", "-an", str(clip)])
        return Copies(redacted, clip, start, end, frame, frame_at, face_preview)

    @staticmethod
    def video_detail(findings, copies):
        reports = findings.reports
        return (
            ("Research fight classifier ran. " if reports.get("vision") else "Fight model unavailable. ")
            + ("Hand/pose observations recorded. " if reports.get("perception") else "Hand/pose models unavailable. ")
            + "Default evidence is fully blurred and silent."
            + (" Selective face copy awaits privacy review." if copies.face_preview else "")
        )

    def remove_derived(self, con, case_id):
        # Retry replaces only derived artifacts, never duplicates events or alerts.
        for row in con.execute("SELECT * FROM evidence WHERE case_id=? AND kind NOT IN ('original','live_finding')", (case_id,)).fetchall():
            self.storage.delete(row)
        con.execute("DELETE FROM evidence WHERE case_id=? AND kind NOT IN ('original','live_finding')", (case_id,))
        con.execute("DELETE FROM segments WHERE case_id=?", (case_id,))
        con.execute("DELETE FROM search_indexes WHERE case_id=?", (case_id,))
        con.execute("UPDATE alerts SET event_id=NULL WHERE case_id=?", (case_id,))
        con.execute("DELETE FROM events WHERE case_id=?", (case_id,))

    def store_copies(self, con, case_id, copies, source, duration, live_lane, findings):
        def put(kind, data, mime, origin, **times):
            return self.storage.put(con, case_id, kind, data, mime, origin, **times)

        video_id = put("video", copies.redacted.read_bytes(), "video/mp4", "redacted", end=duration)
        if live_lane == "context":
            # Explicit live-session consent covers a short-lived encrypted
            # clear buffer for authorized reviewers and aligned playback.
            put("live_review", source.read_bytes(), "video/mp4", "live_clear_buffer_60_minutes", end=duration)
        frame_id = put("frame", copies.frame, "image/jpeg", "redacted", start=copies.frame_at)
        clip_id = put("clip", copies.clip.read_bytes(), "video/mp4", "redacted", start=copies.start, end=copies.end)
        if copies.face_preview:
            put("face_preview", copies.face_preview.read_bytes(), "video/mp4", "face_redaction_pending_review", end=duration)
        for event in findings.events:
            event["references"] = [video_id, *event["references"]] if event.get("preserved") else [video_id]
            if event is findings.focus:
                event["references"].extend([frame_id, clip_id])

    @staticmethod
    def store_events(con, case_id, events):
        for event in events:
            event["id"] = uid("evt_")
            con.execute(
                "INSERT INTO events VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (
                    event["id"],
                    case_id,
                    event["start"],
                    event["end"],
                    event["kind"],
                    event["title"],
                    event["detail"],
                    event["confidence"],
                    event["source"],
                    encode(event["references"]),
                    encode(event["signals"]),
                ),
            )

    def store_assessment(self, con, case_id, duration, findings):
        """Versioned visual-only review priority; audio cannot enter this calculation."""
        policy, reports = self.db.setting(con, "thresholds"), findings.reports
        flagged = [e["id"] for e in findings.events if e["kind"] in ("visual_exchange", "visual", "object")]
        score = policy["value"]["ambiguous"] if flagged else None
        label = "Ambiguous" if flagged else "Unassessed"
        missing = ["currency-vs-document recognition", "intent or illegality determination", "independent exchange accuracy validation"]
        if not reports.get("vision"):
            missing.append("violence")
        if reports.get("objects"):
            missing.append("firearm/weapon-use detection")
        assessment = {
            "score": score,
            "label": label,
            "review_required": True,
            "contributions": {"visual_review": score} if flagged else {},
            "references": flagged,
            "version": policy["version"],
            "policy": policy["value"],
            "method": "vision-only-review-v1",
            "limitations": "Visual review priority, not a probability or determination of bribery. No audio analysis.",
            "missing": missing,
            "exchange": reports.get("exchange") or {"status": "unavailable", "scope": EXCHANGE_SCOPE},
            **{name: reports[name] for name in ("vision", "perception", "privacy", "objects", "people") if reports.get(name)},
        }
        con.execute(
            "UPDATE cases SET assessment=?,risk_score=?,risk_label=?,duration=?,privacy_status='full_frame_blurred',updated_at=? WHERE id=?",
            (encode(assessment), score, label, duration, now(), case_id),
        )
        if flagged:
            kind = "visual_exchange" if findings.exchange else "possible_conflict" if findings.visual else "visual_review"
            create_alert(con, self.db, case_id, flagged[0], kind, label)

    def finish(self, case_id, original, vision_report):
        with self.db.transaction() as con:
            con.execute(
                "UPDATE cases SET processing_status='partial',processing_error=NULL,status='awaiting_review',updated_at=? WHERE id=?",
                (now(), case_id),
            )
            con.execute("UPDATE jobs SET status='completed',updated_at=? WHERE case_id=?", (now(), case_id))
            consent = con.execute("SELECT clear_review_consent FROM cases WHERE id=?", (case_id,)).fetchone()[0]
            retained = bool(consent and self.db.setting(con, "retention")["value"]["preserve_original"])
            if not retained:
                con.execute("DELETE FROM evidence WHERE id=?", (original["id"],))
            self.db.audit(
                con,
                None,
                "processing.completed",
                case_id,
                {"partial": True, "original_deleted": not retained, "vision_model": vision_report["sha256"] if vision_report else None},
            )
        if not retained:
            self.storage.delete(original)
