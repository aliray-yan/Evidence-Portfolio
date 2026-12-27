"""The photo check, against a real face. The original version only had
no-face tests, which is how "sharp phone photos are rejected as blurry"
went unnoticed."""

import io

import numpy as np
import pytest
from PIL import Image, ImageFilter

from app.config import settings
from app.services import quality


def _assess(image: Image.Image):
    buf = io.BytesIO()
    image.save(buf, format="JPEG", quality=92)
    return quality.assess_quality(quality.decode_image(buf.getvalue()))


def _codes(result) -> set[str]:
    return {w.code for w in result.warnings}


@pytest.mark.parametrize("width", [512, 1500, 3000])
def test_same_photo_passes_at_any_resolution(portrait, width):
    height = round(portrait.height * width / portrait.width)
    result, faces = _assess(portrait.resize((width, height), Image.Resampling.LANCZOS))
    assert result.usable, _codes(result)
    assert len(faces) == 1
    assert all(check.passed for check in result.checks)


@pytest.mark.parametrize("factor", [0.5, 0.35])
def test_moderately_dark_face_is_not_rejected(portrait, factor):
    """Mean face brightness here is 58 and 40 of 255, which is ordinary for
    darker skin. A mean-based limit would turn those photos away."""
    result, _ = _assess(portrait.point(lambda v: int(v * factor)))
    assert result.usable, _codes(result)


def test_blurry_dark_and_washed_out_faces_are_rejected(portrait):
    assert _codes(_assess(portrait.filter(ImageFilter.GaussianBlur(5)))[0]) == {"image_too_blurry"}
    assert "image_too_dark" in _codes(_assess(portrait.point(lambda v: int(v * 0.15)))[0])
    assert "image_overexposed" in _codes(_assess(portrait.point(lambda v: min(255, v * 3)))[0])


def test_two_people_are_rejected(portrait):
    pair = Image.new("RGB", (portrait.width * 2, portrait.height))
    pair.paste(portrait, (0, 0))
    pair.paste(portrait, (portrait.width, 0))
    result, faces = _assess(pair)
    assert len(faces) == 2
    assert _codes(result) == {"multiple_faces_detected"}


def test_failed_checks_match_the_warnings(portrait):
    result, _ = _assess(portrait.filter(ImageFilter.GaussianBlur(5)))
    assert {c.code for c in result.checks if not c.passed} == {"sharpness"}


def test_large_photos_are_scaled_down_and_rotated_upright(portrait):
    big = portrait.resize((3000, 3516))
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90 degrees clockwise to display"
    buf = io.BytesIO()
    big.save(buf, format="JPEG", exif=exif)
    decoded = quality.decode_image(buf.getvalue())
    assert max(decoded.width, decoded.height) == settings.working_image_size
    assert decoded.width > decoded.height


def test_too_many_pixels_is_refused_before_decoding(monkeypatch):
    monkeypatch.setattr(settings, "max_image_pixels", 100)
    buf = io.BytesIO()
    Image.fromarray(np.zeros((20, 20, 3), dtype=np.uint8)).save(buf, format="PNG")
    with pytest.raises(ValueError, match="too many pixels"):
        quality.decode_image(buf.getvalue())


def test_other_formats_are_refused_whatever_they_claim_to_be():
    buf = io.BytesIO()
    Image.new("RGB", (300, 300)).save(buf, format="BMP")
    with pytest.raises(ValueError):
        quality.decode_image(buf.getvalue())
