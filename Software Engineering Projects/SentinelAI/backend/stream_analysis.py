"""Bounded, independent analysis of the original H264/Opus source stream.

No MediaRecorder uploads and no completed file is required for inference.
RTP is the video presentation clock. Audio packets are ignored by analysis.
"""

import base64
from collections import deque
from fractions import Fraction
import json
import logging
import math
import queue
import subprocess
import threading
import time
import numpy as np
from .config import ROOT
from .cpu_runtime import settings
from .db import now, uid
from .camera_movement import MARKED_SECONDS, fast_seconds, note, small
from .stream_timing import FightFrameWindow, PacketRing, clip_tensor, rtp_delta
from .exchange_adapter import configured as exchange_configured, sample_hz, create_exchange
from .picture_direction import PictureDirection, PosePoints, turned

log = logging.getLogger(__name__)

# Four seconds of maximum viewing buffer plus one two-second exchange window.
EXCHANGE_MAX_QUEUE_SECONDS = 6.0
EXCHANGE_MAX_SAMPLES = 8
# Longest wait, for each worker, for checks still running when a session is stopped.
FINISH_SECONDS = 20


def camera_size_allowed(width, height):
    """Up to 1280 × 720, whichever way the phone is held."""
    return max(width, height) <= 1280 and min(width, height) <= 720


class FrameCadence:
    """Source-time cadence without cumulative rounding drift at 15/30 camera fps."""

    def __init__(self, hz):
        self.period = 1 / hz
        self.next = None
        self.missed = 0

    def take(self, seconds):
        if self.next is None:
            self.next = seconds
        if seconds + 1e-6 < self.next:
            return False
        steps = max(1, math.floor((seconds - self.next + 1e-6) / self.period) + 1)
        self.missed += steps - 1
        self.next += steps * self.period
        return True


class StreamAnalysis:
    def __init__(self, engine, ident, actor):
        self.engine, self.ident, self.actor = engine, ident, dict(actor)
        self.processor = engine.processor
        self.stop_event = threading.Event()
        # Set when nothing more may be checked or saved, not even video already received.
        self.discard_event = threading.Event()
        self.receiver = None
        self.workers = []
        self.lock = threading.RLock()
        self.ring = PacketRing()
        # Preserve a full run of consecutive samples during CPU contention.
        # The single producer resumes admission once the worker drains the burst.
        exchange_capacity = EXCHANGE_MAX_SAMPLES if getattr(engine.config, "learned_exchange_model", "") else 1
        self.exchange_shedding = False
        self.vision_queue, self.exchange_queue = queue.Queue(1), queue.Queue(exchange_capacity)
        self.process = None
        self.started = time.monotonic()
        self.stopped_at = None
        self.video_anchor = None
        self.video_origin = None
        self.latencies = deque(maxlen=120)
        self.exchange_latencies = deque(maxlen=120)
        self.exchange_inferences = deque(maxlen=120)
        import psutil

        self.host_process = psutil.Process()
        self.host_process.cpu_percent()
        self.resource_at = 0
        self.resource_stats = {}
        self.epoch = uid("clock_")
        # Quarter turns to the left that put the picture upright. Set by the exchange worker only.
        self.turn = 0
        self.state = {
            "status": "connecting",
            "detail": "Waiting for source packets.",
            "decoded_frames": 0,
            "decode_errors": 0,
            "bridge_dropped": 0,
            "skipped_video_windows": 0,
            "skipped_exchange_frames": 0,
            "picture_sides": None,
            "picture_turn": 0,
            "picture_turns": [],
            "video_windows": 0,
            "exchange_frames": 0,
            "vision": "waiting" if engine.config.violence_model else "unavailable",
            "exchange": "waiting" if exchange_configured(engine.config) else "unavailable",
            "exchange_sample_hz": sample_hz(engine.config),
            "exchange_unsampled_slots": 0,
            "expired_exchange_frames": 0,
            "exchange_max_queue_seconds": EXCHANGE_MAX_QUEUE_SECONDS,
            "exchange_queue_capacity": exchange_capacity,
            "exchange_method": "learned windows" if getattr(engine.config, "learned_exchange_model", "") else "temporal rules",
            "scope": "Five-second fight/nonfight classification; no violence boxes, identity or guilt inference. Visual exchanges are experimental review indicators; no currency or bribery confirmation. No audio inference.",
        }
        self.state["cpu_scheduling"] = settings()

    def start(self):
        self.processor.camera_started(self.epoch)
        self.processor.prewarm_live()
        self.receiver, *self.workers = (
            threading.Thread(target=target, name="stream-" + name, daemon=True)
            for target, name in ((self.receive, "receive"), (self.vision, "vision"), (self.exchange, "exchange"))
        )
        for thread in (self.receiver, *self.workers):
            thread.start()

    def stop(self, finish=True):
        """End the camera feed. Video received before the stop is still checked, unless the server is closing."""
        if not finish:
            self.discard_event.set()
        self.stop_event.set()
        if self.process and self.process.poll() is None:
            self.process.terminate()
        first_stop = self.stopped_at is None
        self.stopped_at = self.stopped_at or time.monotonic()
        self.processor.camera_stopped(self.epoch)
        with self.lock:
            self.state["status"] = "stopped"
        if first_stop:
            if finish and self.workers:
                threading.Thread(target=self.finish, name="stream-finish", daemon=True).start()
            else:
                self.record_coverage()

    def finish(self):
        for worker in self.workers:
            worker.join(FINISH_SECONDS)
        self.discard_event.set()
        self.record_coverage()

    def more_to_check(self, waiting):
        """Whether a worker should go on: always while live, and after a stop until its queue is empty."""
        if self.discard_event.is_set():
            return False
        return not self.stop_event.is_set() or not waiting.empty() or bool(self.receiver and self.receiver.is_alive())

    def record_coverage(self):
        """Keep how much was checked. Without it, a missed event looks the same as unchecked video."""
        with self.lock:
            state = dict(self.state)
        exchange = state.get("exchange_coverage", {})
        summary = {
            "video_seconds": state.get("last_video_seconds", 0),
            "fight_windows": state["video_windows"],
            "fight_windows_skipped": state["skipped_video_windows"],
            "exchange_windows": exchange.get("completed_windows", 0),
            "exchange_seconds": exchange.get("scored_source_seconds", 0),
            "exchange_frames_skipped": state["skipped_exchange_frames"],
            "exchange_closer_windows": exchange.get("closer_view_windows", 0),
            "exchange_highest_window": exchange.get("highest_window"),
            "picture_short_side": state["picture_sides"],
            "picture_turns": state["picture_turns"],
            "decode_errors": state["decode_errors"],
        }
        try:
            with self.engine.db.transaction() as con:
                self.engine.db.audit(con, None, "stream.coverage", self.ident, summary)
        except Exception:
            log.warning("Live coverage could not be recorded", exc_info=True)

    def snapshot(self):
        if time.monotonic() - self.resource_at >= 1:
            import psutil

            memory = psutil.virtual_memory()
            self.resource_stats = {
                "backend_rss_mb": round(self.host_process.memory_info().rss / 1024**2, 1),
                "backend_cpu_percent": round(self.host_process.cpu_percent() / psutil.cpu_count(), 1),
                "system_ram_percent": memory.percent,
                "system_available_mb": round(memory.available / 1024**2, 1),
            }
            self.resource_at = time.monotonic()
        with self.lock:
            value = dict(self.state)
            value.update(
                ring_bytes=self.ring.bytes,
                elapsed_seconds=round(time.monotonic() - self.started, 2),
                video_pending=self.vision_queue.qsize(),
                exchange_pending=self.exchange_queue.qsize(),
                epoch=self.epoch,
                resources=self.resource_stats,
            )
            if self.latencies:
                value["vision_latency_p95_seconds"] = round(float(np.percentile(self.latencies, 95)), 3)
                # This is a recommendation, never a promise to finish before playback.
                value["recommended_buffer_ms"] = min(4000, max(2000, round(np.percentile(self.latencies, 95) * 1000 + 500)))
            if self.exchange_latencies:
                value["exchange_latency_p95_seconds"] = round(float(np.percentile(self.exchange_latencies, 95)), 3)
                value["exchange_inference_p95_seconds"] = round(float(np.percentile(self.exchange_inferences, 95)), 3)
                value["recommended_buffer_ms"] = min(
                    4000, max(value.get("recommended_buffer_ms", 2000), round(np.percentile(self.exchange_latencies, 95) * 1000 + 500))
                )
        return value

    def result(self, kind, payload):
        if self.discard_event.is_set():
            return
        ident = uid("lr_")
        payload.update(id=ident, kind=kind, created_at=now(), clock_rate=90000, epoch=self.epoch, source="original_webrtc_stream")
        encrypted = self.engine.storage.cipher.encrypt(json.dumps(payload, allow_nan=False).encode()).decode()
        with self.engine.db.transaction() as con:
            con.execute(
                "INSERT INTO live_results(id,session_id,kind,payload,created_at) VALUES (?,?,?,?,?)",
                (ident, self.ident, kind, encrypted, payload["created_at"]),
            )
            if payload.get("flagged"):
                self.engine.db.audit(
                    con, None, "stream.finding", self.ident, {"result": ident, "kind": kind, "human_review_required": True}
                )
        return ident

    def admit_exchange(self):
        # Single receiver thread. A consumer can only free space after this check.
        if self.exchange_queue.maxsize == 1:
            return True
        if self.exchange_shedding and self.exchange_queue.empty():
            self.exchange_shedding = False
        if self.exchange_queue.full():
            self.exchange_shedding = True
        if self.exchange_shedding:
            with self.lock:
                self.state["skipped_exchange_frames"] += 1
            return False
        return True

    def enqueue(self, target, item, counter):
        try:
            target.put_nowait(item)
        except queue.Full:
            try:
                target.get_nowait()
            except queue.Empty:
                pass
            else:
                with self.lock:
                    self.state[counter] += 1
            target.put_nowait(item)

    def receive(self):
        import av
        import cv2

        binary = ROOT / ".local/tools/sentinel-stream-bridge.exe"
        decoder = av.CodecContext.create("h264", "r")
        decoder.thread_count = 1
        from av.video.reformatter import VideoReformatter

        rgb_converter = VideoReformatter()
        converter_options = {"threads": 1} if int(av.__version__.split(".")[0]) >= 18 else {}
        cv2.setNumThreads(1)

        def original_rgb(frame):
            return rgb_converter.reformat(frame, format="rgb24", **converter_options).to_ndarray()

        turn = self.turn

        def upright_rgb(image):
            return turned(image if isinstance(image, np.ndarray) else original_rgb(image), turn)

        def fight_resize(image):
            rgb = upright_rgb(image)
            return cv2.resize(rgb, (171, 128), interpolation=cv2.INTER_LINEAR)

        def review_still(image):
            rgb = upright_rgb(image)
            height, width = rgb.shape[:2]
            scale = min(1, 640 / max(height, width))
            return cv2.resize(rgb, (max(1, round(width * scale)), max(1, round(height * scale))), interpolation=cv2.INTER_AREA)

        def small_gray(image):
            if isinstance(image, np.ndarray):
                gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY)
            else:
                # The brightness part of the decoded picture is already gray.
                plane = image.planes[0]
                gray = np.frombuffer(plane, np.uint8).reshape(-1, plane.line_size)[: image.height, : image.width]
            return small(turned(gray, turn))

        def new_window(end):
            return FightFrameWindow(end, fight_resize, review_still, small_gray)

        frames = new_window(5)
        cadence = FrameCadence(sample_hz(self.engine.config))
        origin = None
        window_start = 0.0
        video_ssrc = None
        picture_side = None
        last_drop = 0
        need_key = True
        try:
            # WHIP returns before ICE and publication are fully ready.
            for _ in range(20):
                if self.stop_event.is_set():
                    return
                self.process = subprocess.Popen(
                    [str(binary)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                url = f"rtsp://sentinel:{self.engine.password}@127.0.0.1:{self.engine.rtsp_port}/{self.ident}"
                self.process.stdin.write((json.dumps({"url": url}) + "\n").encode())
                self.process.stdin.close()
                first = self.process.stdout.readline(3 * 1024 * 1024)
                if first:
                    break
                self.process.wait(timeout=2)
                self.stop_event.wait(0.5)
            else:
                raise ValueError("The original stream could not be opened for analysis.")

            def units():
                yield first
                while not self.stop_event.is_set():
                    line = self.process.stdout.readline(3 * 1024 * 1024)
                    if not line:
                        return
                    yield line

            for raw in units():
                item = json.loads(raw)
                item["data"] = base64.b64decode(item["data"], validate=True)
                item["config"] = base64.b64decode(item.get("config", ""), validate=True)
                dropped = item.get("bridge_dropped", 0)
                if dropped != last_drop:
                    frames = new_window(window_start + 5)
                    need_key = True
                    decoder = av.CodecContext.create("h264", "r")
                    decoder.thread_count = 1
                    with self.lock:
                        self.state["bridge_dropped"] = dropped
                    last_drop = dropped
                if item["kind"] == "video":
                    if video_ssrc is not None and video_ssrc != item["ssrc"]:
                        raise ValueError("The source clock changed. Restart the camera session to establish a new timeline.")
                    video_ssrc = item["ssrc"]
                    if origin is None:
                        origin = item["rtp"]
                        self.video_origin = origin
                    if item["ntp"]:
                        self.video_anchor = (item["ntp"], item["rtp"])
                    if need_key and not item["key"]:
                        continue
                    if item["key"]:
                        need_key = False
                        if item["config"]:
                            decoder.extradata = item["config"]
                    packet = av.Packet(item["data"])
                    packet.pts = packet.dts = rtp_delta(item["rtp"], origin)
                    packet.time_base = Fraction(1, 90000)
                    try:
                        decoded = decoder.decode(packet)
                    except av.FFmpegError:
                        with self.lock:
                            self.state["decode_errors"] += 1
                        frames = new_window(window_start + 5)
                        need_key = True
                        continue
                    for frame in decoded:
                        if not camera_size_allowed(frame.width, frame.height):
                            raise ValueError("Live analysis accepts cameras up to 1280 × 720.")
                        pts = int(frame.pts) if frame.pts is not None else packet.pts
                        frame_seconds = pts / 90000
                        frame_rtp = (origin + pts) % (2**32)
                        item.update(width=frame.width, height=frame.height)
                        if turn != self.turn:
                            previous, turn = turn, self.turn
                            frames.turn(turn - previous)
                        side = min(frame.width, frame.height)
                        if side != picture_side:
                            picture_side = side
                            with self.lock:
                                sides = self.state["picture_sides"]
                                self.state["picture_sides"] = [min(sides[0], side), max(sides[1], side)] if sides else [side, side]
                        if frame_seconds >= window_start + 5:
                            closed_windows = math.floor(frame_seconds / 5) - math.floor(window_start / 5)
                            if frames.rows and self.engine.config.violence_model:
                                self.enqueue(
                                    self.vision_queue,
                                    {
                                        "frames": frames.finish(),
                                        "still": frames.still,
                                        "grays": frames.grays,
                                        "turn": turn,
                                        "start": window_start,
                                        "end": window_start + 5,
                                        "completed_at": time.monotonic(),
                                        "received": item["received"],
                                    },
                                    "skipped_video_windows",
                                )
                            if self.engine.config.violence_model:
                                with self.lock:
                                    self.state["skipped_video_windows"] += max(0, closed_windows - (1 if frames.rows else 0))
                            window_start = math.floor(frame_seconds / 5) * 5
                            frames = new_window(window_start + 5)
                        # Reuse swscale's conversion context on the receiver thread.
                        # A new automatic thread pool per frame competes with inference.
                        rgb = None
                        if exchange_configured(self.engine.config) and cadence.take(frame_seconds):
                            with self.lock:
                                self.state["exchange_unsampled_slots"] = cadence.missed
                            if self.admit_exchange():
                                rgb = original_rgb(frame)
                                exchange_rgb = rgb
                                if not getattr(self.engine.config, "learned_exchange_model", ""):
                                    eh, ew = rgb.shape[:2]
                                    exchange_rgb = cv2.resize(rgb, (min(640, ew), max(1, round(eh * min(1, 640 / ew)))))
                                self.enqueue(
                                    self.exchange_queue,
                                    {"rgb": exchange_rgb, "seconds": frame_seconds, "rtp": frame_rtp, "received": time.monotonic()},
                                    "skipped_exchange_frames",
                                )
                        if self.engine.config.violence_model:
                            frames.append(frame_seconds, frame_rtp, frame if rgb is None else rgb)
                        with self.lock:
                            self.state.update(
                                status="receiving",
                                detail="Original video stream; vision-only analysis does not delay playback.",
                                decoded_frames=self.state["decoded_frames"] + 1,
                                last_video_rtp=frame_rtp,
                                last_video_seconds=round(frame_seconds, 3),
                            )
                else:
                    # Even an older client sending audio cannot activate ASR.
                    continue
                self.ring.append(item)
            if not self.stop_event.is_set():
                raise ValueError("The original stream disconnected; analysis stopped.")
        except Exception as exc:
            with self.lock:
                self.state.update(
                    status="failed",
                    detail=str(exc)
                    if isinstance(exc, ValueError)
                    else "Stream decoding failed. Check the local bridge and codec; reconnect the camera.",
                )
        finally:
            if self.process and self.process.poll() is None:
                self.process.terminate()

    def direction(self):
        """Finds which way is up, or None. Without it the picture is analyzed as it arrives."""
        if not self.engine.config.pose_model:
            return None
        try:
            self.processor.pose_points = self.processor.pose_points or PosePoints(self.engine.config.pose_model)
            return PictureDirection(self.processor.pose_points)
        except Exception:
            log.warning("Picture direction is not checked: the pose model could not be loaded", exc_info=True)
            return None

    def set_turn(self, turn, seconds):
        self.turn = turn
        with self.lock:
            self.state["picture_turn"] = turn
            self.state["picture_turns"] = [*self.state["picture_turns"], [round(seconds, 1), turn]][-20:]

    def load_vision(self):
        # Caller holds vision_lock.
        if self.processor.vision is None:
            from .vision import LocalViolence

            self.processor.vision = LocalViolence(self.engine.config.violence_model)
        return self.processor.vision

    def people_in(self, rgb, rtp):
        """Person boxes for an alert that is already decided. Never waits for the model to load."""
        people = self.processor.people
        if people is None:
            return []
        try:
            with self.processor.people_lock:
                return people.still(rgb, rtp)
        except Exception as exc:
            log.warning("Live person boxes unavailable: %s", type(exc).__name__)
            return []

    @staticmethod
    def camera_movement(item):
        """Seconds of fast camera movement in a window. A failure here never affects the alert."""
        try:
            return fast_seconds(item.get("grays") or [])
        except Exception as exc:
            log.warning("Camera movement not measured: %s", type(exc).__name__)
            return 0.0

    def snapshot_fields(self, rgb, rtp, boxes=()):
        """The saved image a reviewer sees with an alert, with the people in it boxed."""
        import cv2

        ok, jpeg = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, 75])
        if not ok:
            raise ValueError("The visual evidence snapshot could not be encoded.")
        return {
            "boxes": [*boxes, *self.people_in(rgb, rtp)],
            "snapshot_jpeg": base64.b64encode(jpeg).decode(),
            "snapshot_rtp": rtp,
            "snapshot_width": rgb.shape[1],
            "snapshot_height": rgb.shape[0],
        }

    def vision(self):
        while self.more_to_check(self.vision_queue):
            try:
                item = self.vision_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            try:
                tensor, samples, error = clip_tensor(item["frames"], item["start"], item["end"])
                import torch

                with self.processor.vision_lock:
                    model = self.load_vision()
                    torch.set_num_threads(2)
                    started = time.monotonic()
                    with torch.inference_mode():
                        score = float(model.model(torch.from_numpy(tensor).unsqueeze(0)).softmax(1)[0, 1])
                    if not math.isfinite(score):
                        raise ValueError("The model returned a nonfinite score.")
                    inference = time.monotonic() - started
                    runtime = model.runtime
                latency = time.monotonic() - item["completed_at"]
                flagged = score >= model.manifest["threshold"]
                still = item.get("still") if flagged else None
                moving = self.camera_movement(item)
                self.result(
                    "violence",
                    {
                        "category": "possible_physical_conflict" if flagged else "below_model_threshold",
                        "flagged": flagged,
                        "confidence": score,
                        "confidence_type": "uncalibrated clip score",
                        "threshold": model.manifest["threshold"],
                        "model": model.manifest["version"],
                        "sha256": model.manifest["sha256"],
                        "start_rtp": samples[0],
                        "end_rtp": samples[-1],
                        "start_seconds": item["start"],
                        "end_seconds": item["end"],
                        "sampled_rtp": samples,
                        "sampling_error_seconds": error,
                        "runtime": runtime,
                        "inference_seconds": inference,
                        "result_latency_seconds": latency,
                        "boxes": [],
                        "picture_turn": item["turn"],
                        **(self.snapshot_fields(still["rgb"], still["rtp"]) if still else {}),
                        "camera_moving": moving >= MARKED_SECONDS,
                        "camera_moving_seconds": moving,
                        "detail": "Five-second clip classification. The exact moment and place of any action are unknown; boxes only mark people in one frame. A below-threshold score is not proof of safety."
                        + note(moving, flagged),
                    },
                )
                with self.lock:
                    self.latencies.append(latency)
                    self.state.update(
                        vision="running",
                        vision_runtime=runtime,
                        video_windows=self.state["video_windows"] + 1,
                        last_inference_seconds=round(inference, 3),
                    )
                    self.state.pop("vision_error", None)
            except Exception as exc:
                with self.lock:
                    self.state.update(
                        vision="degraded",
                        vision_error=str(exc) if isinstance(exc, ValueError) else "The configured model could not finish this window.",
                    )
                    self.state["skipped_video_windows"] += 1

    def exchange(self):
        from .visual_exchange import ExchangeTracker, TITLE

        tracker = None
        direction = self.direction()
        while self.more_to_check(self.exchange_queue):
            try:
                item = self.exchange_queue.get(timeout=0.5)
            except queue.Empty:
                continue
            if direction and time.monotonic() - item["received"] <= EXCHANGE_MAX_QUEUE_SECONDS:
                try:
                    turn = direction.look(item["rgb"], item["seconds"])
                except Exception:
                    log.warning("Picture direction is no longer checked", exc_info=True)
                    direction, turn = None, self.turn
                if turn != self.turn:
                    self.set_turn(turn, item["seconds"])
                    if tracker is not None:
                        tracker.reset()
            try:
                rgb = turned(item["rgb"], self.turn)
                with self.processor.exchange_lock:
                    if self.processor.exchange is None:
                        self.processor.exchange = create_exchange(self.engine.config)
                    started = time.monotonic()
                    if started - item["received"] > EXCHANGE_MAX_QUEUE_SECONDS:
                        with self.lock:
                            self.state["skipped_exchange_frames"] += 1
                            self.state["expired_exchange_frames"] += 1
                        continue
                    if tracker is None:
                        tracker = (
                            self.processor.exchange.new_tracker() if hasattr(self.processor.exchange, "new_tracker") else ExchangeTracker()
                        )
                    findings, coverage = self.processor.exchange.frame(rgb, item["seconds"], tracker, item["rtp"])
                inference = time.monotonic() - started
                for finding in findings:
                    self.result(
                        "visual_exchange",
                        {
                            "category": "possible_visual_exchange",
                            "title": TITLE,
                            "flagged": True,
                            "start_rtp": finding["frames"][0]["rtp"],
                            "end_rtp": item["rtp"],
                            "start_seconds": finding["start"],
                            "end_seconds": finding["end"],
                            "confidence": finding["confidence"],
                            "confidence_type": finding["confidence_type"],
                            "detail": finding["detail"],
                            "currency_identified": False,
                            "human_review_required": True,
                            "model": self.processor.exchange.identity,
                            "inference_source": finding.get("source", "visual-transfer-rules-v1"),
                            "threshold": finding.get("threshold"),
                            "sampled_rtp": [f["rtp"] for f in finding["frames"]],
                            "sampled_seconds": [f["seconds"] for f in finding["frames"]],
                            "picture_turn": self.turn,
                            **self.snapshot_fields(rgb, item["rtp"], finding["boxes"]),
                            "inference_seconds": inference,
                            "result_latency_seconds": time.monotonic() - item["received"],
                        },
                    )
                with self.lock:
                    self.exchange_latencies.append(time.monotonic() - item["received"])
                    self.exchange_inferences.append(inference)
                    self.state.update(
                        exchange="experimental",
                        exchange_frames=self.state["exchange_frames"] + 1,
                        exchange_last_inference_seconds=round(inference, 3),
                        exchange_coverage=coverage,
                    )
                    self.state.pop("exchange_error", None)
            except Exception:
                if tracker is not None:
                    tracker.reset()
                with self.lock:
                    self.state.update(
                        exchange="degraded",
                        exchange_error="Visual exchange analysis could not finish this sample. Check the selected local detector; no negative finding was inferred.",
                    )
                    self.state["skipped_exchange_frames"] += 1
