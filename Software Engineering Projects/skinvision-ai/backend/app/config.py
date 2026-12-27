"""
Centralized configuration for SkinVision AI backend.

Kept separate from route/service logic per PRD Non-Functional
Requirements ("Keep configuration centralized"). All MVP limits from
PRD section 5 (FR-02) live here so they are defined exactly once.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Paths are anchored here, not to the working directory: starting the
# server from the repo root used to skip .env and the checkpoints and
# silently serve heuristic results.
BACKEND_DIR = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SKINVISION_",
        protected_namespaces=(),
        env_file=BACKEND_DIR / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        validate_default=True,
    )

    # --- App metadata -------------------------------------------------
    app_name: str = "SkinVision AI API"
    api_version: str = "0.1.0-mvp"
    model_registry_version: str = "unversioned-stub"

    # --- CORS -----------------------------------------------------------
    allowed_origins: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # --- Upload limits (PRD FR-02 "Suggested MVP Limits") ---------------
    max_upload_size_bytes: int = 10 * 1024 * 1024  # 10 MB
    min_image_dimension: int = 256  # px, shorter edge
    recommended_image_dimension: int = 512  # px
    max_faces_allowed: int = 1
    # Refuse to decode anything larger than this (decompression bombs).
    max_image_pixels: int = 60_000_000
    # Photos are scaled down to this longest side before any analysis, so
    # results don't depend on how many megapixels the camera has.
    working_image_size: int = 2048
    allowed_content_types: tuple[str, ...] = (
        "image/jpeg",
        "image/png",
        "image/webp",
    )

    # --- Image quality thresholds (FR-03) --------------------------------
    # All three are measured on the face, not the whole frame. See
    # services/quality.py for how, and docs/model_card.md for why.
    # Contrast-normalized sharpness at a fixed face size.
    min_sharpness: float = 2.0
    # 95th-percentile face brightness (0-255). Highlights rather than the
    # mean, so darker skin in good light isn't reported as "too dark".
    min_highlight_brightness: float = 60.0
    # Fraction of face pixels blown out to white.
    max_clipped_fraction: float = 0.25
    # Face width in pixels (after scaling to working_image_size).
    min_face_size_px: int = 120

    # --- Feature flags ----------------------------------------------------
    # The trained deep-learning classifier/detector described in PRD
    # phases 5-10 require licensed datasets and GPU training that are
    # not available in this environment. This flag makes that fact
    # visible in every API response rather than hiding it. Flip it to
    # true once you've trained models and dropped checkpoints in the
    # paths below (see QUICKSTART.md) — if a checkpoint is missing or
    # torch/ultralytics aren't installed, the code falls back to the
    # heuristic placeholder automatically and logs a warning rather
    # than crashing.
    models_are_trained: bool = False

    # --- Trained model checkpoint locations --------------------------------
    classifier_checkpoint_path: str = "app/ml_models/classifier/best.pt"
    detector_checkpoint_path: str = "app/ml_models/detector/best.pt"
    # Probability threshold above which a classifier label counts as
    # "detected" rather than "possible" (only used once a real trained
    # model is loaded — see services/classifier.py).
    classifier_detected_threshold: float = 0.5
    classifier_possible_threshold: float = 0.3
    classifier_high_confidence_threshold: float = 0.75
    detector_confidence_threshold: float = 0.35
    # Labels the shipped classifier outputs but never learned: acne_scars
    # had an F1 of 0.0 on validation in every training epoch. Reporting it
    # as "not detected" would be false reassurance, so it is left out.
    # Set to [] in .env once a checkpoint has learned it.
    classifier_unsupported_labels: list[str] = ["acne_scars"]
    # Each photo is scored from several views (as is, mirrored, cropped
    # closer). If a label's scores differ by more than this, the result is
    # reported as unsteady and never as high confidence.
    classifier_max_steady_spread: float = 0.25
    # Optional free-text caveat appended to model_status.note whenever
    # the trained detector actually serves a response — e.g. to record
    # a known-low validation score so nobody downstream (including the
    # UI) accidentally presents an experimental checkpoint as reliable.
    # Empty by default; set via SKINVISION_DETECTOR_QUALITY_NOTE.
    detector_quality_note: str = ""

    @field_validator("classifier_checkpoint_path", "detector_checkpoint_path")
    @classmethod
    def _anchor_to_backend(cls, value: str) -> str:
        return str(BACKEND_DIR / value)


settings = Settings()
