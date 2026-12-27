"""What a flagged or unflagged concern says about itself."""

import io
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services import classifier

client = TestClient(app)

needs_classifier = pytest.mark.skipif(
    not Path(settings.classifier_checkpoint_path).is_file(), reason="no trained classifier checkpoint"
)


@pytest.fixture
def analyzed(portrait, monkeypatch) -> dict:
    monkeypatch.setattr(settings, "models_are_trained", True)
    buf = io.BytesIO()
    portrait.save(buf, format="JPEG", quality=95)
    resp = client.post("/analyze", files={"image": ("p.jpg", buf.getvalue(), "image/jpeg")})
    assert resp.status_code == 200
    return resp.json()


@needs_classifier
def test_full_analysis_of_a_real_face(analyzed):
    assert analyzed["quality"]["usable"] is True
    assert analyzed["model_status"]["classifier"] == "trained"
    # Nine outputs, minus acne_scars, which the checkpoint never learned.
    labels = {c["label"] for c in analyzed["concerns"]}
    assert len(labels) == 8 and "acne_scars" not in labels

    region = analyzed["analyzed_region"]
    assert region["x"] + region["width"] <= 1.0 and region["y"] + region["height"] <= 1.0

    for concern in analyzed["concerns"]:
        assert isinstance(concern["steady"], bool)
        if concern["status"] == "not_detected":
            assert concern["attention"] is None
        else:
            grid = np.array(concern["attention"])
            assert grid.shape == (7, 7)
            assert grid.min() >= 0.0 and grid.max() == 1.0


@needs_classifier
def test_attention_points_at_the_face_not_the_background(analyzed):
    """In this portrait the outer columns of the region are flag and sky."""
    flagged = [c for c in analyzed["concerns"] if c["attention"]]
    assert flagged
    for concern in flagged:
        grid = np.array(concern["attention"])
        assert grid[:, 2:5].mean() > grid[:, [0, 6]].mean()


@needs_classifier
def test_scores_that_change_between_views_are_never_high_confidence(sample_face_rgb, monkeypatch):
    monkeypatch.setattr(settings, "models_are_trained", True)
    monkeypatch.setattr(settings, "classifier_max_steady_spread", -1.0)
    concerns, source = classifier.classify(sample_face_rgb)
    assert source == "trained"
    assert all(c.steady is False and c.confidence_level != "high" for c in concerns)


@pytest.mark.parametrize("trained", [False, pytest.param(True, marks=needs_classifier)])
def test_unflagged_concerns_do_not_claim_a_finding(sample_face_rgb, monkeypatch, trained):
    """"Not detected" cards used to read "The model detected visible
    features associated with acne"."""
    monkeypatch.setattr(settings, "models_are_trained", trained)
    concerns, _ = classifier.classify(sample_face_rgb)
    unflagged = [c for c in concerns if c.status == "not_detected"]
    assert unflagged
    assert all(c.explanation.startswith("The model did not pick out") for c in unflagged)
