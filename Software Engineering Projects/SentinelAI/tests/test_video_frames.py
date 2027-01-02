"""Sampling pictures from a video: the right ones, without jumping back and forth."""

import cv2
import numpy as np
import pytest

from backend.pipeline import prepare_media, run_ffmpeg
from backend.video_frames import frames_at


@pytest.fixture
def video(tmp_path):
    """Two seconds at 30 fps with one early complete picture, like the slow converted copies were."""
    path = tmp_path / "video.mp4"
    run_ffmpeg(["-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=2", "-c:v", "libx264", "-g", "250", str(path)])
    return path


def test_the_same_pictures_as_reading_every_frame(video):
    cap, every = cv2.VideoCapture(str(video), cv2.CAP_FFMPEG), []
    while (read := cap.read())[0]:
        every.append(read[1])
    cap.release()
    wanted = [0, 7, 7, 30, len(every) - 1]
    pictures = list(frames_at(video, wanted))
    assert len(pictures) == len(wanted)
    assert all(np.array_equal(p, every[i]) for p, i in zip(pictures, wanted, strict=True))


def test_a_missing_picture_is_an_error_not_a_repeat(video):
    with pytest.raises(ValueError, match="could not be decoded"):
        list(frames_at(video, [0, 500]))
    with pytest.raises(ValueError, match="in order"):
        list(frames_at(video, [9, 3]))


def test_converted_videos_have_a_complete_picture_every_half_second(video, tmp_path):
    turned = tmp_path / "turned.mp4"
    run_ffmpeg(["-display_rotation", "90", "-i", str(video), "-c", "copy", str(turned)])
    converted = prepare_media(turned, tmp_path, 120)
    assert converted.name == "normalized.mp4"
    listing = tmp_path / "complete.txt"
    # Only complete pictures are decoded, one line each.
    run_ffmpeg(["-skip_frame", "nokey", "-i", str(converted), "-fps_mode", "passthrough", "-f", "framemd5", str(listing)])
    assert len([line for line in listing.read_text().splitlines() if not line.startswith("#")]) >= 4
