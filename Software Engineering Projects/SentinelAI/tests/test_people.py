"""Person boxes are a viewing aid: they follow people, stay on flagged moments and never affect a finding."""

from dataclasses import replace
import cv2
import numpy as np
import pytest
from backend import people
from backend.pipeline import Findings, Processor


class StubFinder(people.PeopleFinder):
    """A moving person at a known place, without loading a model."""

    def __init__(self):
        self.identity, self.calls = {"name": "stub"}, 0

    def find(self, bgr):
        self.calls += 1
        left = round(0.1 + 0.01 * self.calls, 4)
        return [{"xyxy": [left, 0.2, round(left + 0.2, 4), 0.9], "score": 0.9}, {"xyxy": [0.7, 0.2, 0.9, 0.9], "score": 0.8}]


@pytest.fixture
def video(tmp_path):
    path = tmp_path / "clip.mp4"
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), 30, (64, 48))
    for _ in range(20 * 30):
        writer.write(np.zeros((48, 64, 3), np.uint8))
    writer.release()
    return path


def event(start, end, kind="visual"):
    return {"kind": kind, "start": start, "end": end}


def test_only_flagged_moments_are_sampled_and_each_person_keeps_a_number(video):
    report = StubFinder().follow(str(video), [event(5, 10), event(16, 17, "visual_exchange"), event(0, 1, "gesture")])
    times = [f["seconds"] for f in report["frames"]]
    assert report["sample_hz"] == 5 and report["status"] == "completed"
    assert times[0] == 4 and times[-1] <= 18 and not any(11.01 < t < 15 for t in times)
    first = [f for f in report["frames"] if f["seconds"] <= 11]
    assert len(first) == 36 and all([p["id"] for p in f["people"]] == [1, 2] for f in first)
    assert "do not show who did what" in report["scope"]


def test_nothing_flagged_means_no_detection_work(video):
    finder = StubFinder()
    assert finder.follow(str(video), [event(0, 5, "gesture")]) is None
    assert finder.calls == 0


def test_long_findings_stay_within_the_frame_limit(video, monkeypatch):
    monkeypatch.setattr(people, "MAX_FRAMES", 20)
    report = StubFinder().follow(str(video), [event(0, 20)])
    assert 15 <= report["sampled_frames"] <= 21 and report["frames"][-1]["seconds"] > 18


def test_a_person_who_leaves_and_someone_new_do_not_share_a_number():
    before = [{"id": 1, "xyxy": [0, 0, 0.2, 1]}, {"id": 2, "xyxy": [0.5, 0, 0.7, 1]}]
    now = [{"xyxy": [0.52, 0, 0.72, 1]}, {"xyxy": [0.8, 0, 1, 1]}]
    assert people.link(before, now, 3) == 4
    assert [p["id"] for p in now] == [2, 3]


def test_one_box_around_two_people_is_dropped_but_a_person_behind_is_kept():
    # Two hands in a banknote close-up, as the detector really reported them.
    left, right = {"xyxy": [0.0008, 0.1492, 0.3246, 0.6777]}, {"xyxy": [0.6122, 0.2184, 0.9996, 0.7505]}
    both = {"xyxy": [0.0, 0.2154, 0.9985, 0.7542]}
    assert people.without_groups([left, right, both]) == [left, right]
    # Two people reaching across each other in a handshake close-up.
    reaching = [{"xyxy": [0, 0.01, 0.68, 0.99]}, {"xyxy": [0.35, 0.09, 1, 0.74]}]
    assert people.without_groups([*reaching, {"xyxy": [0, 0.01, 0.99, 0.98]}]) == reaching
    front, far = {"xyxy": [0, 0, 1, 1]}, [{"xyxy": [0.1, 0.2, 0.3, 0.5]}, {"xyxy": [0.7, 0.2, 0.9, 0.5]}]
    assert people.without_groups([front, *far]) == [front, *far]


@pytest.mark.parametrize("broken", [True, False])
def test_boxes_never_change_or_stop_findings(application, video, broken):
    class Finder(StubFinder):
        def find(self, bgr):
            if broken:
                raise RuntimeError("detector stopped")
            return super().find(bgr)

    processor = Processor(application.state.db, application.state.storage, replace(application.state.config, person_model="stub"))
    processor.people = Finder()
    findings = Findings(visual=[event(5, 10)])
    processor.box_people(video, findings)
    assert findings.visual == [event(5, 10)]
    assert findings.reports["people"]["status"] == ("failed" if broken else "completed")
    assert bool(findings.reports["people"]["frames"]) is not broken


def test_live_window_keeps_one_middle_frame_for_the_reviewer():
    from backend.stream_timing import FightFrameWindow

    window = FightFrameWindow(10, lambda image: image, still=lambda image: f"large {image}")
    for n in range(51):
        window.append(5 + n / 10 * 0.99, n, f"frame {n}")
    window.finish()
    assert window.still == {"rgb": "large frame 26", "rtp": 26}
    plain = FightFrameWindow(10, lambda image: image)
    plain.append(8, 1, "frame")
    assert plain.still is None


@pytest.mark.parametrize("state", ["ready", "loading", "broken"])
def test_live_alert_has_its_image_with_or_without_boxes(state):
    from threading import Lock
    from types import SimpleNamespace
    from backend.stream_analysis import StreamAnalysis

    class Finder(StubFinder):
        def find(self, bgr):
            if state == "broken":
                raise RuntimeError("detector stopped")
            return super().find(bgr)

    processor = SimpleNamespace(people=None if state == "loading" else Finder(), people_lock=Lock())
    analysis = SimpleNamespace(processor=processor)
    analysis.people_in = lambda rgb, rtp: StreamAnalysis.people_in(analysis, rgb, rtp)
    object_box = {"rtp": 7, "xyxy": [0, 0, 0.1, 0.1], "label": "Object"}
    fields = StreamAnalysis.snapshot_fields(analysis, np.zeros((36, 64, 3), np.uint8), 7, [object_box])
    assert fields["snapshot_jpeg"].startswith("/9j/") and fields["snapshot_width"] == 64
    assert [b["label"] for b in fields["boxes"]] == ["Object"] + ["Person"] * (2 if state == "ready" else 0)
    assert all(b["rtp"] == fields["snapshot_rtp"] == 7 for b in fields["boxes"])
