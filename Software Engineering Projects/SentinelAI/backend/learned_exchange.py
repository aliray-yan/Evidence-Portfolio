"""Screened learned transfer windows: decision support, no money/intent classifier."""

from collections import deque
from pathlib import Path
import time

from .exchange_import import verify_installation
from .visual_exchange import TITLE
from sentinel_ml.exchange_bundle import ResearchExchange
from sentinel_ml.exchange_gpu import with_gpu

SCOPE = (
    "This experimental classifier scores visible movements across eight frames. "
    "Handshakes and ordinary document transfers can trigger an alert, and real handovers can be missed. "
    "Review the source interval. The score does not identify money, intent or guilt. "
    "The classifier supplies no action bounding boxes."
)


class LearnedTracker:
    def __init__(self, model):
        self.model = model.fork()
        self.model.one_view = True
        self.last_emitted = float("-inf")
        self.windows = 0
        self.closer_windows = 0
        self.highest = None
        self.gaps = 0
        self.covered_seconds = 0.0
        self.covered_until = None
        self.recent_intervals = deque(maxlen=64)

    def reset(self):
        self.model.reset()
        self.last_emitted = float("-inf")


class LearnedExchange:
    def __init__(self, directory, person_model=""):
        """With a person model, the classifier sees a closer view of the two nearest people."""
        directory = Path(directory)
        self.identity = verify_installation(directory)
        if person_model:
            from .closer_view import CloserExchange

            self.model = CloserExchange(directory, directory / "runtime", person_model)
        else:
            self.model = ResearchExchange(directory, runtime=directory / "runtime")
        self.model.encoder = with_gpu(directory, self.model.encoder)
        self.last_report = None

    def new_tracker(self):
        return LearnedTracker(self.model)

    def event(self, value):
        return {
            "start": value["start"],
            "end": value["end"],
            "kind": "visual_exchange",
            "title": TITLE,
            "detail": "A consecutive-frame window resembles visual object transfers in the training data. "
            "Object type, precise transfer onset and intent are unknown. " + SCOPE,
            "confidence": value["score"],
            "confidence_type": "uncalibrated learned window score",
            "source": "learned-visual-transfer",
            "references": [],
            "signals": {"visual_review": 50},
            "boxes": [],
            "closer_view": value.get("closer_view"),
            "frames": [
                {"seconds": seconds, "rtp": rtp} for seconds, rtp in zip(value["sampled_seconds"], value["sampled_rtp"], strict=True)
            ],
            "peak_window": {"start": value["start"], "end": value["end"], "score": value["score"]},
            "currency_identified": False,
            "human_review_required": True,
            "model": self.identity,
            "threshold": self.model.manifest["threshold"],
        }

    def frame(self, rgb, stamp, tracker, rtp=None):
        if tracker.model.previous is not None and stamp - tracker.model.previous > 0.4:
            tracker.gaps += 1
        value = tracker.model.observe(rgb, stamp, rtp)
        if value:
            tracker.windows += 1
            tracker.closer_windows += bool(value.get("closer_view"))
            if tracker.highest is None or value["score"] > tracker.highest["score"]:
                tracker.highest = {key: round(value[key], 3) for key in ("score", "start", "end")}
            previous_end = tracker.covered_until
            start = value["start"] if previous_end is None else max(value["start"], previous_end)
            tracker.covered_seconds += max(0.0, value["end"] - start)
            tracker.covered_until = value["end"]
            if tracker.recent_intervals and value["start"] <= tracker.recent_intervals[-1][1]:
                first, _ = tracker.recent_intervals.pop()
            else:
                first = value["start"]
            tracker.recent_intervals.append((first, value["end"]))
        while tracker.recent_intervals and tracker.recent_intervals[0][1] <= stamp - 60:
            tracker.recent_intervals.popleft()
        coverage = {
            "sample_hz": 4,
            "buffered_frames": len(tracker.model.frames),
            "completed_windows": tracker.windows,
            "closer_view_windows": tracker.closer_windows,
            "highest_window": tracker.highest,
            "gap_resets": tracker.gaps,
            "scored_source_seconds": round(tracker.covered_seconds, 3),
            "recent_scored_intervals": list(tracker.recent_intervals),
            "status": "scored" if value else "warming_up",
            "currency_identified": False,
        }
        # At most one emitted overlapping candidate every two source seconds.
        # Every complete window is still scored; live findings are rate bounded.
        if value and value["flagged"] and stamp - tracker.last_emitted >= 2:
            tracker.last_emitted = stamp
            return [self.event(value)], coverage
        return [], coverage

    def analyze(self, path):
        started = time.perf_counter()
        predictions = self.model.analyze(path)
        events = []
        for value in predictions:
            if not value["flagged"]:
                continue
            event = self.event(value)
            if events and event["start"] <= events[-1]["end"]:
                events[-1]["end"] = event["end"]
                if event["confidence"] > events[-1]["confidence"]:
                    events[-1]["peak_window"] = event["peak_window"]
                    events[-1]["frames"] = event["frames"]
                    events[-1]["closer_view"] = event["closer_view"]
                events[-1]["confidence"] = max(events[-1]["confidence"], event["confidence"])
                events[-1]["supporting_windows"] += 1
            else:
                events.append({**event, "supporting_windows": 1})
        self.last_report = {
            "status": "experimental",
            "model": self.identity,
            "version": self.model.manifest["version"],
            "threshold": self.model.manifest["threshold"],
            "sample_hz": 4,
            "scored_windows": len(predictions),
            "closer_view_windows": sum(bool(p.get("closer_view")) for p in predictions),
            "events": events,
            **self.model.last_analysis,
            "confidence_type": "uncalibrated learned window score",
            "scope": SCOPE,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "coverage_note": "Eight consecutive samples required; gaps reset history. "
            "No complete window means unavailable analysis, not a negative finding.",
        }
        if not predictions:
            self.last_report["status"] = "insufficient_temporal_coverage"
        return events

    def close(self):
        self.model.reset()
