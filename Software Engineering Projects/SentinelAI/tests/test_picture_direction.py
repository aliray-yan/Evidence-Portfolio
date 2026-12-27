"""Finding which way is up in a live picture. Synthetic people; no model decides anything here."""

import queue
import time
from types import SimpleNamespace

import cv2
import numpy as np
import pytest

from backend import stream_analysis
from backend.picture_direction import PictureDirection, answer, tag_turn, turned
from backend.pipeline import prepare_media, run_ffmpeg
from backend.stream_analysis import StreamAnalysis
from backend.stream_timing import FightFrameWindow


HEADS = {"up": (0, -1), "right": (1, 0), "down": (0, 1), "left": (-1, 0)}


def person(x, y, direction, length=150, visibility=0.9, legs=None):
    """Shoulders, hips and ankles of someone whose head points up, right, down or left in the picture."""
    (dx, dy), (lx, ly) = HEADS[direction], HEADS[legs or direction]
    points = (x + dx * length, y + dy * length, visibility), (x, y, visibility), (x - lx * 200, y - ly * 200, 0.1)
    return [(px + s * dy * 20, py + s * dx * 20, seen) for px, py, seen in points for s in (-1, 1)]


@pytest.mark.parametrize(("direction", "turn"), [("up", 0), ("right", 1), ("down", 2), ("left", 3)])
def test_the_answer_turns_the_head_to_the_top(direction, turn):
    points = person(300, 300, direction)
    assert answer([points], 640) == turn
    # The same quarter turns applied to a real picture bring the shoulders above the hips.
    picture = np.zeros((640, 640), np.uint8)
    picture[int(points[0][1]), int(points[0][0])], picture[300, 300] = 1, 2
    upright = turned(picture, turn)
    assert np.argwhere(upright == 1)[0][0] < np.argwhere(upright == 2)[0][0]


def test_only_clear_people_who_agree_give_an_answer():
    up, left = person(200, 300, "up"), person(400, 300, "left")
    assert answer([], 640) is None and answer([up, left], 640) is None
    assert answer([up, person(400, 300, "left", length=30)], 640) == 0
    assert answer([up, person(400, 300, "left", visibility=0.2)], 640) == 0
    leaning = [(400, 200, 1)] * 2 + [(300, 300, 1)] * 2 + [(200, 400, 1)] * 2
    assert answer([leaning], 640) is None


def test_someone_bending_over_does_not_turn_the_picture():
    assert answer([person(300, 300, "left", legs="up")], 640) is None
    assert answer([person(300, 300, "left", legs="up"), person(500, 300, "up")], 640) is None


def finder(directions):
    """Feeds one direction per look, given as the head's direction in the picture as it arrives."""
    order = ["up", "right", "down", "left"]
    looks = iter(directions)
    direction = PictureDirection(None)

    def people(_):
        head = next(looks)
        return [person(300, 300, order[(order.index(head) - direction.turn) % 4])] if head else []

    direction.people = people
    return direction


def run(directions):
    direction = finder(directions)
    return [direction.look(np.zeros((640, 360, 3), np.uint8), i / 2) for i in range(len(directions))]


def after_a_minute(before, after):
    """The turn 5.5 seconds after the camera was turned; it must still be the old one after 3 seconds."""
    direction = finder([])
    people = {name: finder([name] * 200) for name in (before, after)}
    turns = {}
    for i in range(132):
        second = i / 2
        source = people[before if second < 60 else after]
        source.turn = direction.turn
        direction.people = source.people
        turns[second] = direction.look(np.zeros((640, 360, 3), np.uint8), second)
    assert turns[62.5] == turns[59.5] != turns[65.5]
    return turns[65.5]


def test_four_agreeing_looks_turn_a_sideways_picture():
    assert run(["left"] * 5) == [0, 0, 0, 3, 3]
    assert run(["right", None, "right", None, "right", "right"]) == [0] * 5 + [1]
    assert run(["left", "left", "left", "up", "left"]) == [0] * 5
    assert run(["down"] * 8) == [0] * 8


def test_a_long_seen_direction_takes_longer_to_change_but_never_too_long():
    assert run(["up"] * 4 + ["left"] * 4) == [0] * 7 + [3]
    assert after_a_minute("up", "left") == 3
    # Turned over to the other side, with the same picture size.
    assert after_a_minute("left", "right") == 1


def test_looks_become_rare_once_certain_until_an_answer_disagrees():
    direction = finder(["up"] * 10 + ["left"] * 7)
    times = []
    people = direction.people

    def counted(rgb):
        times.append(second)
        return people(rgb)

    direction.people = counted
    for i in range(200):
        second = i / 4
        if direction.look(np.zeros((640, 360, 3), np.uint8), second):
            break
    # Ten looks until certain, one after two more seconds, then twice a second until the picture turns.
    assert times == [i / 2 for i in range(10)] + [5 + i / 2 for i in range(7)]


def test_looks_are_spaced_by_source_time():
    direction = finder(["left"] * 4)
    turns = [direction.look(np.zeros((640, 360, 3), np.uint8), i / 4) for i in range(8)]
    assert turns == [0] * 6 + [3, 3]


def test_fight_frames_already_kept_follow_a_new_direction():
    current = 0

    def shrink(image):
        return cv2.resize(turned(image, current), (171, 128))

    window = FightFrameWindow(5, shrink, lambda image: turned(image, current))
    picture = np.zeros((640, 360, 3), np.uint8)
    picture[:, :120] = 255  # Heads on the left; upright they are at the top.
    for i in range(75):
        if i == 45:
            window.turn(3)
            current = 3
        window.append(i / 15, i, picture)
    rows = [r["rgb"] for r in window.finish() if "rgb" in r]
    assert {r.shape for r in rows} == {(128, 171, 3)}
    assert all(r[:35].min() > 200 and r[50:].max() < 50 for r in rows)
    assert window.still["rgb"].shape == (360, 640, 3) and window.still["rgb"][:100].min() == 255


@pytest.mark.parametrize("turn", [0, 1, 3])
def test_a_replay_is_shown_and_analyzed_upright(tmp_path, turn):
    upright = np.zeros((360, 640, 3), np.uint8)
    upright[:90, :160] = 255
    sideways = np.ascontiguousarray(np.rot90(upright, -turn))
    cv2.imwrite(str(tmp_path / "picture.png"), sideways)
    source = tmp_path / "replay.mp4"
    flags = ["-movflags", "frag_keyframe+empty_moov"]
    run_ffmpeg(
        [
            "-loop",
            "1",
            "-i",
            str(tmp_path / "picture.png"),
            "-t",
            "1",
            "-r",
            "15",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            *flags,
            str(source),
        ]
    )
    plain = source.read_bytes()
    tagged = tag_turn(plain, turn)
    assert len(tagged) == len(plain) and (tagged == plain) == (turn == 0)
    source.write_bytes(tagged)
    capture = cv2.VideoCapture(str(prepare_media(source, tmp_path, 120)), cv2.CAP_FFMPEG)
    ok, frame = capture.read()
    capture.release()
    assert ok and frame.shape == (360, 640, 3)
    assert frame[:80, :150].min() > 200 and frame[100:].max() < 50


def test_the_handover_model_and_the_reviewer_get_an_upright_picture(application, monkeypatch):
    engine = application.state.streaming
    reader = StreamAnalysis(engine, "unused", {"id": "demo-citizen"})
    reader.exchange_queue = queue.Queue(20)
    seen, results = [], []
    finding = {
        "frames": [{"rtp": 1, "seconds": 0}],
        "start": 0,
        "end": 1,
        "confidence": 0.9,
        "confidence_type": "test",
        "detail": "",
        "boxes": [],
    }

    class Tracker:
        resets = 0

        def reset(self):
            self.resets += 1

    tracker = Tracker()

    def score(rgb, seconds, _, rtp):
        seen.append(rgb.shape[:2])
        if len(seen) == 10:
            reader.stop_event.set()
        return [finding] if len(seen) == 10 else [], {"status": "scored"}

    monkeypatch.setattr(reader.processor, "exchange", SimpleNamespace(frame=score, new_tracker=lambda: tracker, identity={}))
    monkeypatch.setattr(reader, "direction", lambda: finder(["left"] * 20))
    monkeypatch.setattr(reader, "result", lambda kind, payload: results.append(payload))
    for i in range(10):
        rgb = np.zeros((640, 360, 3), np.uint8)
        reader.exchange_queue.put({"rgb": rgb, "seconds": i / 4, "rtp": i, "received": time.monotonic()})
    reader.exchange()
    assert seen == [(640, 360)] * 6 + [(360, 640)] * 4 and tracker.resets == 1
    assert (results[0]["picture_turn"], results[0]["snapshot_width"], results[0]["snapshot_height"]) == (3, 640, 360)
    assert reader.snapshot()["picture_turn"] == 3 and reader.snapshot()["picture_turns"] == [[1.5, 3]]


def test_analysis_continues_when_the_direction_cannot_be_checked(application, monkeypatch):
    reader = StreamAnalysis(application.state.streaming, "unused", {"id": "demo-citizen"})
    assert reader.direction() is None
    monkeypatch.setattr(reader.engine.config, "pose_model", "missing.task")
    monkeypatch.setattr(stream_analysis, "PosePoints", lambda _: (_ for _ in ()).throw(OSError("missing")))
    assert reader.direction() is None

    def broken(*_):
        raise RuntimeError("pose model stopped")

    scored = []

    def score(rgb, *_):
        scored.append(rgb.shape)
        reader.stop_event.set()
        return [], {}

    monkeypatch.setattr(reader, "direction", lambda: PictureDirection(broken))
    monkeypatch.setattr(reader.processor, "exchange", SimpleNamespace(frame=score))
    reader.exchange_queue.put({"rgb": np.zeros((640, 360, 3), np.uint8), "seconds": 0, "rtp": 0, "received": time.monotonic()})
    reader.exchange()
    assert scored == [(640, 360, 3)]
