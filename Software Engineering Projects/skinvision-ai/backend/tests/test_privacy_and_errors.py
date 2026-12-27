"""Checks for promises made in docs/privacy.md, plus the error responses
the frontend depends on."""

import io
import os
import subprocess
import sys
import tempfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.config import BACKEND_DIR, settings
from app.main import app
from app.services import model_loader, quality

client = TestClient(app)
ORIGIN = {"Origin": settings.allowed_origins[0]}


def _big_png() -> bytes:
    """About 3 MB, so well past Starlette's default 1 MB spool limit."""
    buf = io.BytesIO()
    Image.frombytes("RGB", (1000, 1000), os.urandom(3_000_000)).save(buf, format="PNG")
    return buf.getvalue()


def test_uploads_never_touch_the_disk(monkeypatch):
    def fail(*args, **kwargs):
        raise AssertionError("upload was written to a temp file")

    monkeypatch.setattr(tempfile, "TemporaryFile", fail)
    monkeypatch.setattr(tempfile, "_TemporaryFileWrapper", fail, raising=False)
    original_rollover = tempfile.SpooledTemporaryFile.rollover
    monkeypatch.setattr(tempfile.SpooledTemporaryFile, "rollover", fail)
    assert original_rollover is not fail

    resp = client.post("/analyze", files={"image": ("p.png", _big_png(), "image/png")})
    assert resp.status_code == 200


@pytest.mark.skipif(
    not os.path.isfile(settings.detector_checkpoint_path), reason="no trained detector checkpoint"
)
def test_detector_library_sends_no_analytics():
    """In a fresh process, because the setting is read at import time."""
    pytest.importorskip("ultralytics")
    code = (
        "from app.services.model_loader import get_detector; assert get_detector() is not None;"
        "from ultralytics import utils; from ultralytics.utils.events import events;"
        "assert not events.enabled; assert not utils.AUTOINSTALL"
    )
    subprocess.run([sys.executable, "-c", code], cwd=BACKEND_DIR, check=True, timeout=120)


def test_oversized_upload_is_refused_before_it_is_read():
    resp = client.post(
        "/analyze",
        content=b"",
        headers={**ORIGIN, "content-length": str(50 * 1024 * 1024), "content-type": "multipart/form-data; boundary=x"},
    )
    assert resp.status_code == 413
    assert "10 MB" in resp.json()["message"]
    assert resp.headers["access-control-allow-origin"] == ORIGIN["Origin"]


def test_unexpected_errors_are_readable_by_the_browser(monkeypatch):
    """Without CORS headers the browser hides a 500 and the frontend
    wrongly reports that the backend isn't running."""

    def boom(_):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(quality, "decode_image", boom)
    resp = client.post("/analyze", files={"image": ("a.jpg", b"x", "image/jpeg")}, headers=ORIGIN)
    assert resp.status_code == 500
    assert "secret" not in resp.text
    assert resp.headers["access-control-allow-origin"] == ORIGIN["Origin"]


def test_settings_do_not_depend_on_the_working_directory(tmp_path):
    code = "from app.config import settings; print(settings.models_are_trained, settings.classifier_checkpoint_path)"
    out = subprocess.run(
        [sys.executable, "-c", code],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(BACKEND_DIR)},
        capture_output=True,
        text=True,
        check=True,
    )
    assert out.stdout.strip() == f"{settings.models_are_trained} {settings.classifier_checkpoint_path}"


def test_health_reports_ready_after_warm_up(monkeypatch):
    monkeypatch.setattr(settings, "models_are_trained", False)
    model_loader.warm_up()
    assert client.get("/health").json()["ready"] is True
