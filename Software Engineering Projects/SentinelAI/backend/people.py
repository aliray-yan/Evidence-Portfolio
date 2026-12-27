"""Boxes around people during moments another model already flagged.

A reviewing aid only. The person detector never raises, removes or scores a finding,
and it cannot tell who started anything. If it fails, the finding stands without boxes.
"""

import math
import time
import cv2
from sentinel_ml.video import video_info
from .visual_exchange import load_person_detector

SAMPLE_HZ = 5
# About 20 seconds of video at full rate; longer findings are sampled more sparsely.
MAX_FRAMES = 100
PADDING_SECONDS = 1.0
MIN_SCORE = 0.35
SAME_PERSON_OVERLAP = 0.2
FLAGGED_KINDS = ("visual", "visual_exchange")
SCOPE = (
    "Boxes mark people found by a general person detector during flagged moments. They do not show who did what. "
    "People can be missed, especially in dark, distant or low-quality video."
)


def overlap(a, b):
    width = min(a[2], b[2]) - max(a[0], b[0])
    height = min(a[3], b[3]) - max(a[1], b[1])
    if width <= 0 or height <= 0:
        return 0.0
    shared = width * height
    return shared / ((a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - shared)


def inside(inner, outer):
    """How much of one box lies within another."""
    width = min(inner[2], outer[2]) - max(inner[0], outer[0])
    height = min(inner[3], outer[3]) - max(inner[1], outer[1])
    return max(0.0, width) * max(0.0, height) / ((inner[2] - inner[0]) * (inner[3] - inner[1]))


def area(box):
    return (box[2] - box[0]) * (box[3] - box[1])


def is_group(box, others):
    """Whether two different people inside this box already account for most of it."""
    parts = [o for o in others if inside(o, box) >= 0.8]
    return any(overlap(a, b) < 0.3 and area(a) + area(b) >= area(box) / 2 for i, a in enumerate(parts) for b in parts[i + 1 :])


def without_groups(people):
    """Drop a box drawn around two people who also have their own boxes."""
    return [p for p in people if not is_group(p["xyxy"], [o["xyxy"] for o in people if o is not p])]


def link(previous, current, next_id):
    """Give each box the number of the best-overlapping box in the previous sample."""
    pairs = sorted(((overlap(p["xyxy"], c["xyxy"]), i, j) for i, p in enumerate(previous) for j, c in enumerate(current)), reverse=True)
    used, matched = set(), {}
    for score, i, j in pairs:
        if score >= SAME_PERSON_OVERLAP and i not in used and j not in matched:
            used.add(i)
            matched[j] = previous[i]["id"]
    for j, person in enumerate(current):
        if j not in matched:
            matched[j] = next_id
            next_id += 1
        person["id"] = matched[j]
    return next_id


def spans(events, duration):
    """Flagged moments with a little lead-in, joined where they touch."""
    result = []
    for event in sorted((e for e in events if e["kind"] in FLAGGED_KINDS), key=lambda e: e["start"]):
        start, end = max(0.0, event["start"] - PADDING_SECONDS), min(duration, event["end"] + PADDING_SECONDS)
        if result and start <= result[-1][1]:
            result[-1][1] = max(result[-1][1], end)
        else:
            result.append([start, end])
    return result


class PeopleFinder:
    def __init__(self, model):
        self.detector, self.identity = load_person_detector(model)

    def find(self, bgr):
        prediction = self.detector.predict(
            bgr, imgsz=480, device="cpu", classes=[0], conf=MIN_SCORE, max_det=12, verbose=False, save=False
        )[0]
        people = []
        for box in prediction.boxes:
            xyxy = [round(min(1.0, max(0.0, float(v))), 4) for v in box.xyxyn[0].tolist()]
            if all(math.isfinite(v) for v in xyxy) and xyxy[2] > xyxy[0] and xyxy[3] > xyxy[1]:
                people.append({"xyxy": xyxy, "score": round(float(box.conf[0]), 3)})
        return without_groups(people)

    def follow(self, path, events):
        """Sampled person boxes for the flagged moments of one video, or None when nothing is flagged."""
        fps, count = video_info(path)
        moments = spans(events, count / fps)
        if not moments:
            return None
        started = time.perf_counter()
        hz = min(SAMPLE_HZ, MAX_FRAMES / max(0.2, sum(end - start for start, end in moments)))
        step = max(1, math.ceil(fps / hz - 1e-6))
        frames, next_id = [], 1
        capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
        try:
            for start, end in moments:
                previous = []
                first, last = math.floor(start * fps), min(count - 1, math.ceil(end * fps))
                capture.set(cv2.CAP_PROP_POS_FRAMES, first)
                for index in range(first, last + 1):
                    if not capture.grab():
                        break
                    if (index - first) % step:
                        continue
                    ok, bgr = capture.retrieve()
                    if not ok:
                        break
                    people = self.find(bgr)
                    next_id = link(previous, people, next_id)
                    previous = people
                    frames.append({"seconds": round(index / fps, 3), "people": people})
        finally:
            capture.release()
        return {
            "status": "completed",
            "version": "people-boxes-v1",
            "model": self.identity,
            "sample_hz": round(fps / step, 2),
            "sampled_frames": len(frames),
            "frames": frames,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "scope": SCOPE,
        }

    def still(self, rgb, rtp):
        """People in one live frame, in the live page's box format."""
        return [{"rtp": rtp, "xyxy": p["xyxy"], "label": "Person"} for p in self.find(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))]
