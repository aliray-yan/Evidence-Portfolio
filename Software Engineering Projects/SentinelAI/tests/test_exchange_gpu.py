"""The handover encoder may use the GPU only while it agrees with the CPU model."""

import json

import numpy as np
import pytest

from sentinel_ml import exchange_gpu
from sentinel_ml.exchange_runtime import sha

torch = pytest.importorskip("torch")
AGREED = {"decision_changes": 0, "largest_feature_difference": 1e-5, "largest_score_difference": 1e-6}


def prepared(root, **changes):
    root.mkdir()
    (root / "manifest.json").write_text("{}")
    directory = exchange_gpu.runtime_directory(root)
    directory.mkdir()
    for name in exchange_gpu.FILES:
        (directory / name).write_bytes(b"test fixture " + name.encode())
    record = {
        "schema": 1,
        "profile": exchange_gpu.PROFILE,
        "config": exchange_gpu.CONFIG,
        "source_manifest_sha256": sha(root / "manifest.json"),
        "openvino": "2025.4.1",
        "device": "unit GPU",
        "files": {n: sha(directory / n) for n in exchange_gpu.FILES},
        "equivalence": AGREED,
        **changes,
    }
    (directory / "runtime.json").write_text(json.dumps(record))
    return directory


@pytest.fixture(autouse=True)
def openvino_version(monkeypatch):
    monkeypatch.setattr(exchange_gpu, "version", lambda name: "2025.4.1")
    monkeypatch.delenv("SENTINEL_EXCHANGE_GPU", raising=False)


def cpu(frames):
    return torch.ones(len(frames), 768)


class Request:
    """Stands in for the compiled graph; `answers` are used in turn and the last one repeats."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    def infer(self, inputs):
        self.calls += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return [np.full((1, 768), answer, np.float32)]


def fake_gpu(monkeypatch, request, device="unit GPU"):
    class Core:
        available_devices = ("CPU", "GPU")

        def get_property(self, *_):
            return device

        def read_model(self, *_):
            return None

    monkeypatch.setattr(exchange_gpu, "private_openvino", lambda: type("OV", (), {"Core": Core}))
    monkeypatch.setattr(exchange_gpu, "compiled", lambda *_: request)


def test_changed_files_are_refused(tmp_path):
    directory = prepared(tmp_path / "bundle")
    assert exchange_gpu.receipt(tmp_path / "bundle")["device"] == "unit GPU"
    (directory / "encoder.bin").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        exchange_gpu.receipt(tmp_path / "bundle")


@pytest.mark.parametrize(
    "change",
    [
        {"source_manifest_sha256": "0" * 64},
        {"openvino": "2026.0"},
        {"config": {}},
        {"equivalence": None},
        {"equivalence": {**AGREED, "decision_changes": 1}},
        {"equivalence": {**AGREED, "largest_feature_difference": 0.1}},
        {"equivalence": {**AGREED, "largest_score_difference": float("nan")}},
    ],
)
def test_another_model_library_or_unmeasured_agreement_uses_the_cpu(tmp_path, change):
    prepared(tmp_path / "bundle", **change)
    with pytest.raises(ValueError):
        exchange_gpu.receipt(tmp_path / "bundle")
    assert exchange_gpu.with_gpu(tmp_path / "bundle", cpu) is cpu


def test_the_gpu_is_used_only_when_prepared_agreeing_and_not_switched_off(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    fake_gpu(monkeypatch, Request(1.0))
    assert exchange_gpu.with_gpu(tmp_path / "unprepared", cpu) is cpu
    prepared(bundle)
    encoder = exchange_gpu.with_gpu(bundle, cpu)
    assert isinstance(encoder, exchange_gpu.GPUEncoder)
    assert encoder(torch.zeros(3, 3, 224, 224)).shape == (3, 768)
    fake_gpu(monkeypatch, Request(1.1))
    assert exchange_gpu.with_gpu(bundle, cpu) is cpu
    fake_gpu(monkeypatch, Request(1.0), device="another GPU")
    assert exchange_gpu.with_gpu(bundle, cpu) is cpu
    monkeypatch.setenv("SENTINEL_EXCHANGE_GPU", "0")
    fake_gpu(monkeypatch, Request(1.0))
    assert exchange_gpu.with_gpu(bundle, cpu) is cpu


@pytest.mark.parametrize("failure", [RuntimeError("device lost"), float("nan")])
def test_a_failing_gpu_hands_the_same_pictures_to_the_cpu_for_good(tmp_path, monkeypatch, failure):
    prepared(tmp_path / "bundle")
    request = Request(1.0, failure)
    fake_gpu(monkeypatch, request)
    encoder = exchange_gpu.with_gpu(tmp_path / "bundle", cpu)
    frames = torch.zeros(2, 3, 224, 224)
    assert torch.equal(encoder(frames), cpu(frames))
    calls = request.calls
    assert torch.equal(encoder(frames), cpu(frames)) and request.calls == calls
