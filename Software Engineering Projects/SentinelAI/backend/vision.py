"""Optional local inference for the exact bundle exported by the Kaggle notebook."""

import logging
import math
import os
import time
from .camera_movement import MARKED_SECONDS, fast_seconds_in, note
from sentinel_ml.bundle import load_network
from sentinel_ml.video import read_clip, video_info, windows

log = logging.getLogger(__name__)


def load_gpu(directory):
    """The verified integrated-GPU runtime when requested, or None for the original CPU model.

    Off by default: it shortens fight inference but did not improve measured live
    coverage, and it needs about 265 MB more memory on the development laptop.
    """
    from sentinel_ml.fight_gpu import GPUFight, runtime_directory

    if os.environ.get("SENTINEL_FIGHT_GPU", "0") != "1" or not (runtime_directory(directory) / "runtime.json").is_file():
        return None
    try:
        return GPUFight(directory)
    except Exception as exc:
        log.warning("GPU fight runtime not used, continuing on the CPU: %s", exc)
        return None


def camera_movement(path, start, end):
    """Seconds of fast camera movement behind an alert. A failure here never affects the alert."""
    try:
        return fast_seconds_in(path, start, end)
    except Exception as exc:
        log.warning("Camera movement not measured: %s", type(exc).__name__)
        return 0.0


class LocalViolence:
    def __init__(self, directory):
        import torch

        torch.set_num_threads(min(4, torch.get_num_threads()))
        self.directory = directory
        self.gpu = load_gpu(directory)
        if self.gpu:
            self.network, self.manifest = None, self.gpu.manifest
        else:
            self.network, self.manifest = load_network(directory)
        self.last_report = {}

    @property
    def runtime(self):
        return "openvino-gpu-fp32" if self.gpu else "torch-cpu"

    def model(self, clip):
        if self.gpu:
            try:
                return self.gpu(clip)
            except Exception as exc:
                # Same trained weights; the affected window is scored again on the CPU.
                log.warning("GPU fight inference failed, continuing on the CPU: %s", exc)
                self.gpu = None
        if self.network is None:
            self.network, _ = load_network(self.directory)
        return self.network(clip)

    def analyze(self, path):
        import torch

        fps, count = video_info(path)
        started, events, predictions = time.perf_counter(), [], []
        threshold = self.manifest["threshold"]
        with torch.inference_mode():
            for start, end in windows(count / fps):
                logits = self.model(torch.from_numpy(read_clip(path, start, end)).unsqueeze(0))
                if tuple(logits.shape) != (1, 2) or not torch.isfinite(logits).all():
                    raise ValueError("Vision model returned an invalid output.")
                score = float(logits.softmax(dim=1)[0, 1])
                if not math.isfinite(score):
                    raise ValueError("Vision model returned an invalid score.")
                predictions.append({"start": start, "end": end, "score": round(score, 6)})
                if score >= threshold:
                    moving = camera_movement(path, start, end)
                    events.append(
                        {
                            "start": start,
                            "end": end,
                            "kind": "visual",
                            "title": "Possible physical conflict — human review required",
                            "detail": f"Research model {self.manifest['version']} flagged this sampled {end - start:.1f}-second window. It cannot identify an aggressor, weapon, officer, or misconduct. The score is uncalibrated; inspect context. Precise action boundaries are unknown."
                            + note(moving, True),
                            "camera_moving": moving >= MARKED_SECONDS,
                            "confidence": round(score, 6),
                            "source": "model",
                            "references": [],
                            # Review cue, not a safety override or probability-to-risk conversion.
                            "signals": {"body": 80, "context": 40},
                        }
                    )
        self.last_report = {
            "version": self.manifest["version"],
            "sha256": self.manifest["sha256"],
            "architecture": self.manifest["architecture"],
            "threshold": threshold,
            "threshold_source": "development-set F1; uncalibrated",
            "windows": predictions,
            "runtime": self.runtime,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "scope": "Research fight/nonfight clip classification; no local-domain validation.",
        }
        return events
