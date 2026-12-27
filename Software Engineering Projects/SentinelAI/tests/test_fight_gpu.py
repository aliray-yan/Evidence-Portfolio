"""The GPU runtime must match the installed model or give way to the CPU."""

import json

import numpy as np
import pytest

from sentinel_ml import fight_gpu
from sentinel_ml.exchange_runtime import sha
from sentinel_ml.video import PREPROCESS

torch = pytest.importorskip("torch")


def prepared(root, **changes):
    root.mkdir()
    (root / "weights.pt").write_bytes(b"TEST FIXTURE ONLY")
    manifest = {
        "schema": 1,
        "architecture": "torchvision-r3d_18",
        "version": "unit-fixture",
        "labels": ["nonfight", "fight"],
        "preprocess": PREPROCESS,
        "purpose": "research_trained",
        "threshold": 0.7,
        "weights": "weights.pt",
        "sha256": sha(root / "weights.pt"),
        "training": {"dataset": "unit fixture"},
        "evaluation": {"count": 2},
    }
    (root / "manifest.json").write_text(json.dumps(manifest))
    directory = fight_gpu.runtime_directory(root)
    directory.mkdir()
    for name in fight_gpu.FILES:
        (directory / name).write_bytes(b"test fixture " + name.encode())
    record = {
        "schema": 1,
        "profile": fight_gpu.PROFILE,
        "config": fight_gpu.CONFIG,
        "source_sha256": manifest["sha256"],
        "openvino": fight_gpu.version("openvino"),
        "device": "unit GPU",
        "probe_score": 0.5,
        "files": {n: sha(directory / n) for n in fight_gpu.FILES},
        "equivalence": {"decision_changes": 0, "largest_score_difference": 1e-6},
        **changes,
    }
    (directory / "runtime.json").write_text(json.dumps(record))
    return directory


@pytest.fixture(autouse=True)
def openvino_version(monkeypatch):
    monkeypatch.setattr(fight_gpu, "version", lambda name: "2025.4.1")
    monkeypatch.setenv("SENTINEL_FIGHT_GPU", "1")


def test_receipt_accepts_only_the_verified_conversion(tmp_path):
    directory = prepared(tmp_path / "good")
    record, manifest = fight_gpu.receipt(tmp_path / "good")
    assert record["source_sha256"] == manifest["sha256"]
    (directory / "fight.bin").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        fight_gpu.receipt(tmp_path / "good")


@pytest.mark.parametrize(
    "change",
    [
        {"source_sha256": "0" * 64},
        {"openvino": "2026.0"},
        {"config": {}},
        {"profile": "other"},
        {"equivalence": None},
        {"equivalence": {"decision_changes": 1, "largest_score_difference": 1e-6}},
        {"equivalence": {"decision_changes": 0, "largest_score_difference": 0.2}},
        {"equivalence": {"decision_changes": 0, "largest_score_difference": float("nan")}},
    ],
)
def test_receipt_rejects_another_model_library_or_unmeasured_agreement(tmp_path, change):
    prepared(tmp_path / "bundle", **change)
    with pytest.raises(ValueError):
        fight_gpu.receipt(tmp_path / "bundle")


def cpu_network(monkeypatch):
    loads = []

    def load(directory):
        loads.append(directory)
        return (lambda clip: torch.tensor([[0.0, 2.0]])), {"threshold": 0.7}

    monkeypatch.setattr("backend.vision.load_network", load)
    return loads


def test_unusable_runtime_and_default_setting_use_the_cpu_model(tmp_path, monkeypatch):
    from backend.vision import LocalViolence

    prepared(tmp_path / "bundle", openvino="2026.0")
    loads = cpu_network(monkeypatch)
    model = LocalViolence(tmp_path / "bundle")
    assert model.runtime == "torch-cpu" and len(loads) == 1
    monkeypatch.setattr(fight_gpu, "GPUFight", lambda directory: pytest.fail("GPU was not requested"))
    monkeypatch.delenv("SENTINEL_FIGHT_GPU")
    assert LocalViolence(tmp_path / "bundle").runtime == "torch-cpu"


def test_failure_during_inference_scores_the_same_window_on_the_cpu(tmp_path, monkeypatch):
    from backend.vision import LocalViolence

    prepared(tmp_path / "bundle")
    loads = cpu_network(monkeypatch)

    class GPU:
        manifest = {"threshold": 0.7}
        calls = 0

        def __init__(self, directory):
            pass

        def __call__(self, clip):
            GPU.calls += 1
            if GPU.calls > 1:
                raise RuntimeError("device lost")
            return torch.tensor([[2.0, 0.0]])

    monkeypatch.setattr(fight_gpu, "GPUFight", GPU)
    model = LocalViolence(tmp_path / "bundle")
    clip = torch.zeros(fight_gpu.SHAPE)
    assert model.runtime == "openvino-gpu-fp32" and not loads
    assert model.model(clip)[0, 0] == 2
    assert model.model(clip)[0, 1] == 2 and model.runtime == "torch-cpu"
    model.model(clip)
    assert GPU.calls == 2 and len(loads) == 1


def test_invalid_input_or_result_is_never_scored():
    gpu = object.__new__(fight_gpu.GPUFight)

    class Request:
        def infer(self, _):
            return {0: np.array([[np.nan, 1.0]], np.float32)}

    gpu.request = Request()
    with pytest.raises(ValueError, match="16-frame"):
        gpu.logits(np.zeros((1, 3, 8, 112, 112), np.float32))
    with pytest.raises(ValueError, match="Invalid GPU"):
        gpu.logits(np.zeros(fight_gpu.SHAPE, np.float32))
