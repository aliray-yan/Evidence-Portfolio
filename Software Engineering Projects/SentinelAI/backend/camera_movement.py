"""How long the whole picture was moving fast, so a reviewer can judge a fight alert.

Picking up or swinging a phone often looks like a fight to the installed model, and panning
can hide a real one. This never raises, removes or changes an alert. Rule and results:
evaluation/visual-training/camera-movement-protocol-20261228.md
"""

import math

import cv2
import numpy as np

SIZE = (171, 128)
SAMPLE_SECONDS = 0.095
FAST = 0.25  # Picture widths per second.
MARKED_SECONDS = 0.5
MIN_POINTS = 10
MIN_AGREEING = 0.4
FLOW = {"winSize": (15, 15), "maxLevel": 3}


def small(gray):
    return cv2.resize(gray, SIZE, interpolation=cv2.INTER_AREA)


def shift(before, after):
    """Mean movement of the picture's corners and centre in picture widths, or None when unclear."""
    points = cv2.goodFeaturesToTrack(before, 150, 0.01, 5)
    if points is None:
        return None
    moved, found, _ = cv2.calcOpticalFlowPyrLK(before, after, points, None, **FLOW)
    back, returned, _ = cv2.calcOpticalFlowPyrLK(after, before, moved, None, **FLOW)
    good = (found[:, 0] == 1) & (returned[:, 0] == 1) & (np.linalg.norm(points - back, axis=2)[:, 0] < 1)
    if good.sum() < MIN_POINTS:
        return None
    fit, agreeing = cv2.estimateAffinePartial2D(points[good], moved[good], method=cv2.RANSAC, ransacReprojThreshold=1.0)
    if fit is None or agreeing.mean() < MIN_AGREEING:
        return None
    height, width = before.shape
    places = np.array([[0, 0], [width, 0], [0, height], [width, height], [width / 2, height / 2]], float)
    return float(np.linalg.norm(np.c_[places, np.ones(5)] @ fit.T - places, axis=1).mean() / width)


def fast_seconds(frames):
    """Seconds of fast whole-picture movement in (seconds, small gray picture) pairs, in time order."""
    total, before, at = 0.0, None, None
    for seconds, gray in frames:
        if at is not None and seconds - at < SAMPLE_SECONDS:
            continue
        if before is not None:
            moved = shift(before, gray)
            if moved is not None and moved >= FAST * (seconds - at):
                total += seconds - at
        before, at = gray, seconds
    return round(total, 2)


def fast_seconds_in(path, start, end):
    """The same measure for one part of a recorded video."""
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        first, last = round(start * fps), round(end * fps)
        capture.set(cv2.CAP_PROP_POS_FRAMES, first)
        step, frames = max(1, math.ceil(SAMPLE_SECONDS * fps)), []
        for index in range(last - first):
            if not capture.grab():
                break
            if index % step == 0:
                frames.append((index / fps, small(cv2.cvtColor(capture.retrieve()[1], cv2.COLOR_BGR2GRAY))))
        return fast_seconds(frames)
    finally:
        capture.release()


def note(seconds, flagged):
    """The sentence a reviewer reads, or nothing when the camera was steady enough."""
    if seconds < MARKED_SECONDS:
        return ""
    effect = (
        "This often causes false fight alerts, so check the video carefully." if flagged else "A fight is easier to miss while it moves."
    )
    return f" The camera was moving fast during part of this moment. {effect}"
