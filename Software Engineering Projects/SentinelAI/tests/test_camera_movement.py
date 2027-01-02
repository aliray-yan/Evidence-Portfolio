"""A reviewer is told when the camera moved. The alert itself never changes."""

from types import SimpleNamespace
import queue
import time

import cv2
import numpy as np
import pytest
import torch

from backend import stream_analysis
from backend.camera_movement import MARKED_SECONDS, fast_seconds, fast_seconds_in, note, small
from backend.stream_timing import FightFrameWindow
from backend.vision import LocalViolence

rng = np.random.default_rng(5)
SCENE = cv2.resize(rng.integers(0, 255, (40, 60), np.uint8), (900, 600), interpolation=cv2.INTER_CUBIC)


def view(x, person=None):
    """A 480 x 320 camera looking at the scene from `x`, optionally with someone large moving through it."""
    picture = SCENE[100:420, round(x) : round(x) + 480].copy()
    if person is not None:
        cv2.rectangle(picture, (round(person), 60), (round(person) + 130, 320), 30, -1)
    return picture


def frames(speed, seconds=5, person=0, fps=15):
    """`speed` in picture widths per second, back and forth so that the scene is never left."""
    result = []
    for i in range(int(seconds * fps)):
        t = i / fps
        x = 10 + abs((speed * 480 * t + 380) % 760 - 380)
        result.append((t, small(view(x, 20 + abs((person * 480 * t + 300) % 600 - 300) if person else None))))
    return result


def test_a_steady_or_slowly_wobbling_camera_is_not_marked():
    assert fast_seconds(frames(0)) == 0
    assert fast_seconds(frames(0.08)) == 0


def test_a_fast_moving_camera_is_marked_with_its_length():
    assert fast_seconds(frames(0.6)) >= 3
    brief = frames(0, 2) + [(2 + t, p) for t, p in frames(0.6, 1)] + [(3 + t, p) for t, p in frames(0, 2)]
    assert MARKED_SECONDS <= fast_seconds(brief) <= 1.5


def test_a_person_moving_fast_in_front_of_a_steady_camera_is_not_marked():
    assert fast_seconds(frames(0, person=0.8)) < MARKED_SECONDS


def test_blank_or_missing_pictures_say_nothing():
    assert fast_seconds([]) == 0
    assert fast_seconds([(i / 10, np.zeros((128, 171), np.uint8)) for i in range(50)]) == 0


def test_recorded_video_gives_the_same_answer(tmp_path):
    path = tmp_path / "video.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (480, 320))
    for i in range(300):
        moving = 0 if i < 150 else 0.6 * 480 * (i - 150) / 30
        writer.write(cv2.cvtColor(view(10 + abs((moving + 380) % 760 - 380)), cv2.COLOR_GRAY2BGR))
    writer.release()
    assert fast_seconds_in(path, 0, 5) == 0
    assert fast_seconds_in(path, 5, 10) >= 3


def test_the_note_is_plain_and_depends_on_the_result():
    assert note(MARKED_SECONDS - 0.01, True) == ""
    assert "false fight alerts" in note(2.2, True)
    assert "easier to miss" in note(3, False)


def test_turning_the_picture_is_not_camera_movement():
    window = FightFrameWindow(5, lambda image: np.zeros((128, 171, 3), np.uint8), gray=small)
    for i in range(30):
        window.append(i / 15, i, view(10))
    assert 12 <= len(window.grays) <= 16
    window.turn(1)
    assert window.grays == []


FIGHT, CALM = torch.tensor([[-9.0, 9.0]]), torch.tensor([[9.0, -9.0]])


@pytest.mark.parametrize("logits, speed, words", [(FIGHT, 0.6, "false fight alerts"), (CALM, 0.6, "easier to miss"), (FIGHT, 0, None)])
@pytest.mark.parametrize("broken", [False, True])
def test_a_live_result_keeps_its_score_with_or_without_the_note(monkeypatch, logits, speed, words, broken):
    if broken:
        monkeypatch.setattr(stream_analysis, "fast_seconds", lambda frames: 1 / 0)
        words = None
    processor = SimpleNamespace(vision_lock=stream_analysis.threading.Lock(), people=None)
    engine = SimpleNamespace(
        processor=processor, config=SimpleNamespace(violence_model="x", learned_exchange_model="", exchange_model="", gesture_model="")
    )
    reader, saved = stream_analysis.StreamAnalysis(engine, "live", {"id": "someone"}), []
    model = SimpleNamespace(model=lambda clip: logits, manifest={"threshold": 0.92, "version": "x", "sha256": ""}, runtime="x")
    reader.load_vision = lambda: model
    reader.result = lambda kind, value: saved.append(value) or reader.stop_event.set()
    reader.finish_by = 0
    rows = [{"seconds": i / 15, "rtp": i * 6000, "rgb": np.zeros((128, 171, 3), np.uint8)} for i in range(75)]
    reader.vision_queue = queue.Queue()
    reader.vision_queue.put({"frames": rows, "grays": frames(speed), "turn": 0, "start": 0, "end": 5, "completed_at": time.monotonic()})
    reader.vision()
    [result] = saved
    assert result["flagged"] is (logits is FIGHT)
    assert result["confidence"] == pytest.approx(float(logits.softmax(1)[0, 1]))
    assert result["camera_moving"] is bool(words)
    assert words in result["detail"] if words else "camera was moving" not in result["detail"]


def test_an_uploaded_alert_gains_the_note(tmp_path, monkeypatch):
    path = tmp_path / "video.avi"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 30, (480, 320))
    for i in range(300):
        moving = 0 if i < 150 else 0.6 * 480 * (i - 150) / 30
        writer.write(cv2.cvtColor(view(10 + abs((moving + 380) % 760 - 380)), cv2.COLOR_GRAY2BGR))
    writer.release()
    model = object.__new__(LocalViolence)
    model.gpu, model.network = None, lambda clip: FIGHT
    model.manifest = {"threshold": 0.92, "version": "x", "sha256": "", "architecture": "x"}
    steady, moving = model.analyze(path)
    assert not steady["camera_moving"] and "camera was moving" not in steady["detail"]
    assert moving["camera_moving"] and "false fight alerts" in moving["detail"]
    assert steady["confidence"] == moving["confidence"]
