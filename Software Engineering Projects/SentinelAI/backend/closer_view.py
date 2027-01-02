"""A second look for the handover model, closer on the two nearest people.

Hands are only a few pixels wide in a whole-room picture. In recorded video the whole picture is
checked first; only when it raises nothing is the same moment checked again up close. Live video has
time for one view per window: the closer one when two people are found, otherwise the whole picture.
The person detector only chooses where to look; the handover model still makes every decision. Rule and results: evaluation/visual-training/closer-view-protocol-20261224.md
"""

from dataclasses import dataclass
import math
import time

import cv2
import numpy as np
import torch

from sentinel_ml.exchange_bundle import ResearchExchange

from .people import PeopleFinder, overlap
from .people_runtime import use_runtime

LOOK_AT = (0, 4)
SMALLEST_PERSON = 60
# Shoulders to thighs, as a share of each person's box from its top.
HANDS = (0.12, 0.90)
SIDE = 0.05
KEEP_OVERLAP = 0.7
# People are looked for in every second sample; the one between reuses the last answer.
FIND_EVERY = 2


def closest_pair(boxes):
    """The two similar-height pixel boxes with the smallest sideways gap relative to their height."""
    best = None
    for i, a in enumerate(boxes):
        for b in boxes[i + 1 :]:
            heights = a[3] - a[1], b[3] - b[1]
            if min(heights) < SMALLEST_PERSON or max(heights) > 2 * min(heights):
                continue
            gap = max(0, max(a[0], b[0]) - min(a[2], b[2])) / max(heights)
            if best is None or (gap, -sum(heights)) < best[0]:
                best = (gap, -sum(heights)), (a, b)
    return best and best[1]


def crop_for(pairs, width, height, share=HANDS):
    """One pixel crop over the chosen share of everyone in `pairs`, or None without a pair."""
    people = [box for pair in pairs if pair for box in pair]
    if not people:
        return None
    first, last = share
    side = SIDE * max(b[3] - b[1] for b in people)
    left, right = min(b[0] for b in people) - side, max(b[2] for b in people) + side
    top = min(b[1] + first * (b[3] - b[1]) for b in people)
    bottom = max(b[1] + last * (b[3] - b[1]) for b in people)
    return round(max(0, left)), round(max(0, top)), round(min(width, right)), round(min(height, bottom))


@dataclass
class Sample:
    seconds: float
    rtp: int | None
    rgb: np.ndarray
    pair: tuple | None
    crop: tuple | None = None
    feature: torch.Tensor | None = None
    whole: torch.Tensor | None = None


class CloserExchange(ResearchExchange):
    """The installed handover model with a closer view. `one_view` keeps up with live video."""

    one_view = False

    def __init__(self, directory, runtime, person_model):
        super().__init__(directory, runtime=runtime)
        self.people = PeopleFinder(person_model)
        use_runtime(self.people, person_model)
        self.reset()

    def fork(self):
        child = super().fork()
        child.reset()
        return child

    def reset(self):
        super().reset()
        self.held, self.last_pair, self.since_reset = None, None, 0

    def pair(self, rgb):
        if self.since_reset % FIND_EVERY == 0:
            self.last_pair = self.find_pair(rgb)
        self.since_reset += 1
        return self.last_pair

    def find_pair(self, rgb):
        height, width = rgb.shape[:2]
        found = self.people.find(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        return closest_pair([np.array(p["xyxy"]) * [width, height, width, height] for p in found])

    def crop(self):
        height, width = self.frames[0].rgb.shape[:2]
        crop = crop_for([self.frames[i].pair for i in LOOK_AT], width, height)
        if crop is None or self.held is None or overlap(crop, self.held) < KEEP_OVERLAP:
            self.held = crop
        return self.held

    def encode(self, pictures):
        return self.encoder(torch.stack([self.spec.preprocess(np.ascontiguousarray(p)) for p in pictures]))

    def score(self, features):
        value = float(self.head(torch.stack(features).unsqueeze(0)).softmax(1)[0, 1])
        if not math.isfinite(value):
            raise ValueError("Nonfinite exchange prediction")
        return value

    def whole_features(self):
        missing = [s for s in self.frames if s.whole is None]
        for sample, feature in zip(missing, self.encode([s.rgb for s in missing]), strict=True):
            sample.whole = feature
        return [s.whole for s in self.frames]

    def closer_features(self, crop):
        """One feature per sample, all from the same crop; only new or differently cropped samples are encoded."""
        stale = [s for s in self.frames if s.feature is None or s.crop != crop]
        if stale:
            left, top, right, bottom = crop
            for sample, feature in zip(stale, self.encode([s.rgb[top:bottom, left:right] for s in stale]), strict=True):
                sample.feature, sample.crop = feature, crop
        return [s.feature for s in self.frames]

    def observe(self, rgb, seconds, rtp=None):
        if not math.isfinite(seconds) or self.previous is not None and seconds <= self.previous:
            raise ValueError("Exchange samples require increasing source timestamps")
        if self.previous is not None and seconds - self.previous > 0.4 or self.frames and self.frames[0].rgb.shape != rgb.shape:
            self.reset()
        self.previous = seconds
        started = time.perf_counter()
        self.frames.append(Sample(float(seconds), rtp, rgb, self.pair(rgb)))
        if len(self.frames) < self.frames.maxlen:
            return None
        crop, used = self.crop(), None
        with torch.inference_mode():
            value = -1.0 if crop and self.one_view else self.score(self.whole_features())
            if crop and value < self.manifest["threshold"]:
                closer = self.score(self.closer_features(crop))
                if closer > value:
                    value, used = closer, crop
        height, width = rgb.shape[:2]
        return {
            "start": self.frames[0].seconds,
            "end": self.frames[-1].seconds,
            "sampled_seconds": [s.seconds for s in self.frames],
            "sampled_rtp": [s.rtp for s in self.frames],
            "score": value,
            "flagged": value >= self.manifest["threshold"],
            "boxes": [],
            "closer_view": used and [round(v / size, 4) for v, size in zip(used, (width, height, width, height), strict=True)],
            "inference_seconds": time.perf_counter() - started,
            "detail": "Learned window classification; precise transfer onset and spatial localization are unknown.",
        }
