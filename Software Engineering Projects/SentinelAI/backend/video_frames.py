"""Evenly sampled pictures from one video, read once from start to end."""

import cv2


def frames_at(path, indices):
    """The BGR picture at each frame number, in rising order.

    Jumping to a frame makes the decoder start again from an earlier complete picture,
    which cost more than the models that used the result.
    """
    cap, at, picture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG), -1, None
    try:
        for index in indices:
            if index < at:
                raise ValueError("Sampled frames must be requested in order.")
            if index > at:
                while at < index:
                    if not cap.grab():
                        raise ValueError("A sampled video frame could not be decoded.")
                    at += 1
                ok, picture = cap.retrieve()
                if not ok:
                    raise ValueError("A sampled video frame could not be decoded.")
            yield picture
    finally:
        cap.release()
