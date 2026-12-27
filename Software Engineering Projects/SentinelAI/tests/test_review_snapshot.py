import cv2
import numpy as np
import pytest

from backend.pipeline import review_snapshot, run_ffmpeg


def test_redacted_snapshot_at_clip_end_uses_real_last_frame_and_timestamp(tmp_path):
    review = tmp_path / "protected.mp4"
    run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=160x120:rate=15",
            "-t",
            "0.4",
            "-vf",
            "boxblur=12:3",
            "-color_range",
            "tv",
            "-pix_fmt",
            "yuv420p",
            "-c:v",
            "libx264",
            str(review),
        ]
    )
    image, timestamp = review_snapshot(review, 0.4)
    assert timestamp == pytest.approx(5 / 15)
    cap = cv2.VideoCapture(str(review), cv2.CAP_FFMPEG)
    try:
        assert cap.set(cv2.CAP_PROP_POS_FRAMES, 5)
        ok, reference = cap.read()
        assert ok
        assert image == cv2.imencode(".jpg", reference)[1].tobytes()
    finally:
        cap.release()
    assert cv2.imdecode(np.frombuffer(image, dtype=np.uint8), cv2.IMREAD_COLOR).shape == (120, 160, 3)
    assert review_snapshot(review, 0)[1] == 0
