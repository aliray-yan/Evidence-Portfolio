"""Which way is up in a live picture.

A phone held sideways can send people lying on their side, and neither model was trained on that.
The pose model only decides how to turn the picture; it never raises or removes a finding.
Rule and results: evaluation/visual-training/picture-direction-protocol-20261225.md

A turn is the number of quarter turns to the left that put the picture upright, as in `np.rot90`.
"""

import math
import struct
import threading

import cv2
import numpy as np

from .ai_models import local_mediapipe

LOOK_EVERY = 0.5
# Once the direction is certain, until an answer disagrees. Live analysis has little time to spare.
LOOK_EVERY_WHEN_CERTAIN = 2.0
# Each answer adds one to its direction, up to the limit, and takes one from the others.
LEAD = 4
LIMIT = 10
LONG_SIDE = 640
SMALLEST_TORSO = 0.08
VISIBLE = 0.5
TOLERANCE = 30
SHOULDERS_HIPS_ANKLES = (11, 12, 23, 24, 27, 28)


def turned(rgb, turn):
    return np.ascontiguousarray(np.rot90(rgb, turn)) if turn else rgb


def quarter_turn(upper, lower):
    """The turn that puts one point above the other, or None when the line is far from every quarter turn."""
    angle = math.degrees(math.atan2(upper[0] - lower[0], lower[1] - upper[1]))
    quarter = round(angle / 90)
    return quarter % 4 if abs(angle - quarter * 90) <= TOLERANCE else None


def answer(people, long_side):
    """The turn everyone in one picture agrees on, or None. Each person is six (x, y, visibility) points."""
    turns = set()
    for points in people:
        if min(p[2] for p in points[:4]) < VISIBLE:
            continue
        shoulders, hips, ankles = (((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(points[::2], points[1::2], strict=True))
        if math.dist(shoulders, hips) < SMALLEST_TORSO * long_side:
            continue
        back = quarter_turn(shoulders, hips)
        # Someone bending over has a level back but upright legs. Hidden ankles are estimated by the model.
        turns.add(back if quarter_turn(hips, ankles) == back else None)
    return turns.pop() if len(turns) == 1 else None


class PictureDirection:
    """The current turn of one camera. `people` returns the points of everyone in an RGB picture."""

    def __init__(self, people):
        self.people = people
        self.turn = 0
        self.tally = {0: 0, 1: 0, 3: 0}
        self.next_look = float("-inf")

    def look(self, rgb, seconds):
        if seconds < self.next_look:
            return self.turn
        self.next_look = seconds + (LOOK_EVERY_WHEN_CERTAIN if self.tally[self.turn] == LIMIT else LOOK_EVERY)
        height, width = rgb.shape[:2]
        scale = min(1, LONG_SIDE / max(height, width))
        if scale < 1:
            rgb = cv2.resize(rgb, (round(width * scale), round(height * scale)), interpolation=cv2.INTER_AREA)
        found = answer(self.people(turned(rgb, self.turn)), max(rgb.shape[:2]))
        # Holding a phone sideways never turns the picture upside down.
        if found is None or (self.turn + found) % 4 == 2:
            return self.turn
        found = (self.turn + found) % 4
        for turn, count in self.tally.items():
            self.tally[turn] = min(LIMIT, count + 1) if turn == found else max(0, count - 1)
        if found != self.turn:
            self.next_look = seconds + LOOK_EVERY
        if self.tally[found] - self.tally[self.turn] >= LEAD:
            self.turn = found
        return self.turn


class PosePoints:
    """Shoulders, hips and ankles from the installed MediaPipe pose model."""

    def __init__(self, model):
        self.mp, self.lock = local_mediapipe(), threading.Lock()
        from mediapipe.tasks import python
        from mediapipe.tasks.python import vision

        self.landmarker = vision.PoseLandmarker.create_from_options(
            vision.PoseLandmarkerOptions(
                base_options=python.BaseOptions(model_asset_path=model),
                running_mode=vision.RunningMode.IMAGE,
                num_poses=3,
                min_pose_detection_confidence=0.3,
                min_pose_presence_confidence=0.3,
            )
        )

    def __call__(self, rgb):
        height, width = rgb.shape[:2]
        with self.lock:
            result = self.landmarker.detect(self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
        return [[(p[i].x * width, p[i].y * height, p[i].visibility) for i in SHOULDERS_HIPS_ANKLES] for p in result.pose_landmarks]


def tag_turn(mp4, turn):
    """Mark a replay so that players and the upload pipeline show it upright. The video data is unchanged."""
    if not turn:
        return mp4
    # The first track header belongs to the video track. ISO/IEC 14496-12, "tkhd".
    start = mp4.index(b"tkhd") + 4
    matrix = start + (52 if mp4[start] == 1 else 40)
    width, height = struct.unpack_from(">II", mp4, matrix + 36)
    one = 1 << 16
    a, b, c, d, x, y = {1: (0, -one, one, 0, 0, width), 2: (-one, 0, 0, -one, width, height), 3: (0, one, -one, 0, height, 0)}[turn]
    data = bytearray(mp4)
    struct.pack_into(">iiiiiiiii", data, matrix, a, b, 0, c, d, 0, x, y, 1 << 30)
    return bytes(data)
