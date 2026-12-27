"""
Image-quality assessment (PRD FR-03) and face preprocessing (FR-04).

Unlike the classifier/detector stubs, everything in this module is a
real, working implementation — no trained skin-concern model is
required to detect a face, measure blur, or measure brightness.

Face detection uses OpenCV's bundled Haar Cascade classifier
(`haarcascade_frontalface_default.xml`), which ships inside the
`opencv-python-headless` package itself, so it works fully offline.
It is a reasonable, well-understood baseline for the MVP; the PRD's
"Optional Region Analysis" (forehead/cheeks/nose/chin) can be layered
on top of the returned face box later using landmark detection if the
project adds `mediapipe` or `dlib`.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps

from app.config import settings
from app.schemas import ImageQuality, QualityCheck, QualityWarning

# Tried in order: the second is only used when the first finds nothing.
_CASCADE_FILES = ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml")
_DETECTION_SIZE = 1024  # px, longest side
_SHARPNESS_SIZE = 128  # px, face side


@dataclass
class DecodedImage:
    rgb: np.ndarray  # HxWx3, RGB, uint8
    width: int
    height: int


@dataclass
class FaceBox:
    x: int
    y: int
    w: int
    h: int


def decode_image(raw_bytes: bytes) -> DecodedImage:
    """Decode, auto-orient and scale down an uploaded image. Raises
    ValueError on an unreadable or oversized file so the router can
    return a clean 4xx."""
    try:
        pil_image = Image.open(io.BytesIO(raw_bytes), formats=("JPEG", "PNG", "WEBP"))
        too_large = pil_image.width * pil_image.height > settings.max_image_pixels
    except Exception as exc:  # noqa: BLE001 - PIL raises many types here
        raise ValueError("This file could not be read as an image.") from exc
    if too_large:
        raise ValueError(
            f"Image has too many pixels. The limit is {settings.max_image_pixels // 1_000_000} megapixels."
        )

    size = (settings.working_image_size, settings.working_image_size)
    try:
        pil_image.draft("RGB", size)  # fast JPEG downscale while decoding
        pil_image = ImageOps.exif_transpose(pil_image).convert("RGB")
        pil_image.thumbnail(size, Image.Resampling.LANCZOS)
    except Exception as exc:  # noqa: BLE001
        raise ValueError("This file could not be read as an image.") from exc

    arr = np.array(pil_image)
    return DecodedImage(rgb=arr, width=arr.shape[1], height=arr.shape[0])


def detect_faces(image: DecodedImage) -> list[FaceBox]:
    """Runs at a fixed scale. At full camera resolution the cascade both
    takes seconds and finds "faces" in fabric and background texture."""
    gray = cv2.cvtColor(image.rgb, cv2.COLOR_RGB2GRAY)
    scale = min(1.0, _DETECTION_SIZE / max(image.width, image.height))
    if scale < 1.0:
        gray = cv2.resize(gray, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
    gray = cv2.equalizeHist(gray)
    min_side = max(40, int(min(gray.shape) * 0.08))

    found: list[FaceBox] = []
    for filename in _CASCADE_FILES:
        # Built per call: a shared CascadeClassifier isn't thread-safe.
        cascade = cv2.CascadeClassifier(cv2.data.haarcascades + filename)
        raw = cascade.detectMultiScale(
            gray, scaleFactor=1.1, minNeighbors=6, minSize=(min_side, min_side)
        )
        found = [FaceBox(*(int(v / scale) for v in box)) for box in raw]
        if found:
            break

    # A much smaller second hit is background, not a second subject.
    largest = max((f.w * f.h for f in found), default=0)
    return [f for f in found if f.w * f.h >= largest * 0.25]


def _face_gray(image: DecodedImage, face: FaceBox) -> np.ndarray:
    crop = image.rgb[face.y : face.y + face.h, face.x : face.x + face.w]
    return cv2.cvtColor(crop, cv2.COLOR_RGB2GRAY)


def measure_sharpness(face_gray: np.ndarray) -> float:
    """Variance of the Laplacian at a fixed face size, divided by the
    face's own contrast. Independent of resolution and exposure."""
    small = cv2.resize(face_gray, (_SHARPNESS_SIZE, _SHARPNESS_SIZE), interpolation=cv2.INTER_AREA)
    small = small.astype(np.float32)
    return float(cv2.Laplacian(small, cv2.CV_32F).var() / (small.var() + 1.0) * 100)


def assess_quality(image: DecodedImage) -> tuple[ImageQuality, list[FaceBox]]:
    """Runs the full FR-03 checklist and returns a schema-ready
    ImageQuality object plus the detected face boxes. Every warning
    blocks the analysis, so `usable` is simply "no warnings"."""
    warnings: list[QualityWarning] = []

    def warn(code: str, message: str) -> None:
        warnings.append(QualityWarning(code=code, message=message))

    faces = detect_faces(image)
    face = max(faces, key=lambda f: f.w * f.h) if faces else None

    if face is None:
        warn("no_face_detected", "No face found. Face the camera straight on, with your whole face in the frame.")
    elif len(faces) > settings.max_faces_allowed:
        warn("multiple_faces_detected", "More than one face found. Use a photo with only you in it.")
    face_ok = not warnings

    if min(image.width, image.height) < settings.min_image_dimension:
        warn(
            "image_too_small",
            f"The photo is too small. Use one at least {settings.min_image_dimension} pixels on its shorter side.",
        )
    elif face is not None and face.w < settings.min_face_size_px:
        warn("face_too_small", "Your face is too small in the photo. Move closer or crop in.")
    resolution_ok = face is not None and not any(
        w.code in ("image_too_small", "face_too_small") for w in warnings
    )

    sharpness_ok = lighting_ok = False
    sharpness = highlight = 0.0
    if face is not None:
        gray = _face_gray(image, face)
        sharpness = measure_sharpness(gray)
        highlight = float(np.percentile(gray, 95))
        clipped = float((gray > 250).mean())

        sharpness_ok = sharpness >= settings.min_sharpness
        if not sharpness_ok:
            warn("image_too_blurry", "Your face is out of focus. Hold still and tap your face to focus.")

        if highlight < settings.min_highlight_brightness:
            warn("image_too_dark", "Your face is too dark. Turn towards a window or a lamp.")
        elif clipped > settings.max_clipped_fraction:
            warn("image_overexposed", "Your face is washed out. Move out of direct light or turn off the flash.")
        else:
            lighting_ok = True

    # A simple, explainable 0-1 blend. Not a learned metric.
    quality_score = round(
        0.4 * face_ok
        + 0.3 * min(sharpness / (settings.min_sharpness * 2), 1.0)
        + 0.3 * min(highlight / (settings.min_highlight_brightness * 2), 1.0),
        2,
    )

    checks = [
        QualityCheck(code="face", label="One face, facing the camera", passed=face_ok),
        QualityCheck(code="resolution", label="Face large enough", passed=resolution_ok),
        QualityCheck(code="sharpness", label="In focus", passed=sharpness_ok),
        QualityCheck(code="lighting", label="Well lit", passed=lighting_ok),
    ]
    return (
        ImageQuality(
            usable=not warnings,
            face_count=len(faces),
            quality_score=quality_score,
            warnings=warnings,
            checks=checks,
        ),
        faces,
    )


def face_region(image: DecodedImage, face: FaceBox, margin: float = 0.35) -> FaceBox:
    """The face box plus a margin so downstream models see forehead,
    jawline, and ears (PRD FR-04 step 3), clamped to the image."""
    mx, my = int(face.w * margin), int(face.h * margin)
    x0, y0 = max(face.x - mx, 0), max(face.y - my, 0)
    x1 = min(face.x + face.w + mx, image.width)
    y1 = min(face.y + face.h + my, image.height)
    return FaceBox(x=x0, y=y0, w=x1 - x0, h=y1 - y0)


def crop(image: DecodedImage, region: FaceBox) -> np.ndarray:
    return image.rgb[region.y : region.y + region.h, region.x : region.x + region.w]
