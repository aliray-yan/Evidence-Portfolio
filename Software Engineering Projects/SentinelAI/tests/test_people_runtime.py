"""The converted person finder is used only while it agrees with the original."""

import json
from types import SimpleNamespace

import numpy as np
import pytest

from backend import people_runtime
from sentinel_ml.exchange_runtime import sha

torch = pytest.importorskip("torch")
AGREED = {
    "pictures": 600,
    "different_number_of_people": 0,
    "different_repeats": 0,
    "largest_box_difference": 0.0005,
    "largest_score_difference": 0.001,
}
SIDEWAYS = people_runtime.SHAPES["sideways"]


def prepared(folder, **changes):
    folder.mkdir()
    model = folder / "people.pt"
    model.write_bytes(b"test weights")
    directory = people_runtime.runtime_directory(model)
    directory.mkdir()
    for name in people_runtime.FILES:
        (directory / name).write_bytes(b"test fixture " + name.encode())
    record = {
        "schema": 1,
        "profile": people_runtime.PROFILE,
        "config": people_runtime.CPU_CONFIG,
        "source_sha256": sha(model),
        "openvino": "unit",
        "ultralytics": "unit",
        "device": "unit CPU",
        "files": {n: sha(directory / n) for n in people_runtime.FILES},
        "agreement": AGREED,
        **changes,
    }
    (directory / "runtime.json").write_text(json.dumps(record))
    return model


@pytest.fixture(autouse=True)
def library_versions(monkeypatch):
    monkeypatch.setattr(people_runtime, "version", lambda name: "unit")
    monkeypatch.delenv("SENTINEL_PEOPLE_RUNTIME", raising=False)


def original(pictures, **_):
    return torch.zeros(people_runtime.OUTPUT), {}


class Request:
    """Stands in for the compiled graph; `answers` are used in turn and the last one repeats."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), 0

    def infer(self, inputs):
        self.calls += 1
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return [np.full(people_runtime.OUTPUT, answer, np.float32)]


def finder():
    """A finder whose library network is the stand-in."""
    backend = SimpleNamespace(forward=original)
    predictor = SimpleNamespace(model=SimpleNamespace(backend=backend))
    return SimpleNamespace(find=lambda bgr: [], detector=SimpleNamespace(predictor=predictor)), backend


def fake_runtime(monkeypatch, answer=0.0, device="unit CPU"):
    class Core:
        def get_property(self, *_):
            return device

        def read_model(self, *_):
            return None

    monkeypatch.setattr(people_runtime, "private_openvino", lambda: SimpleNamespace(Core=Core))
    monkeypatch.setattr(people_runtime, "compiled", lambda *_: Request(answer))


@pytest.mark.parametrize(
    "change",
    [
        {"source_sha256": "0" * 64},
        {"openvino": "another"},
        {"ultralytics": "another"},
        {"config": {}},
        {"agreement": None},
        {"agreement": {**AGREED, "pictures": 499}},
        {"agreement": {**AGREED, "different_number_of_people": 1}},
        {"agreement": {**AGREED, "different_repeats": 1}},
        {"agreement": {**AGREED, "largest_box_difference": 0.1}},
        {"agreement": {**AGREED, "largest_score_difference": float("nan")}},
    ],
)
def test_another_model_library_or_unmeasured_agreement_keeps_the_original(tmp_path, monkeypatch, change):
    fake_runtime(monkeypatch)
    model = prepared(tmp_path / "model", **change)
    with pytest.raises(ValueError):
        people_runtime.receipt(model)
    people, backend = finder()
    assert not people_runtime.use_runtime(people, model) and backend.forward is original


def test_changed_files_are_refused(tmp_path):
    model = prepared(tmp_path / "model")
    assert people_runtime.receipt(model)["device"] == "unit CPU"
    (people_runtime.runtime_directory(model) / "upright.bin").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        people_runtime.receipt(model)


def test_the_conversion_is_used_only_when_prepared_agreeing_and_not_switched_off(tmp_path, monkeypatch):
    model = prepared(tmp_path / "model")
    for answer, device in ((0.1, "unit CPU"), (0.0, "another CPU")):
        fake_runtime(monkeypatch, answer, device)
        people, backend = finder()
        assert not people_runtime.use_runtime(people, model) and backend.forward is original
    fake_runtime(monkeypatch)
    people, backend = finder()
    assert not people_runtime.use_runtime(people, tmp_path / "unprepared.pt")
    monkeypatch.setenv("SENTINEL_PEOPLE_RUNTIME", "0")
    assert not people_runtime.use_runtime(people, model) and backend.forward is original
    monkeypatch.delenv("SENTINEL_PEOPLE_RUNTIME")
    assert people_runtime.use_runtime(people, model) and isinstance(backend.forward, people_runtime.ConvertedForward)


def test_other_picture_shapes_use_the_original():
    request = Request(1.0)
    forward = people_runtime.ConvertedForward(original, {SIDEWAYS: request})
    assert forward(torch.zeros(SIDEWAYS)).max() == 1 and request.calls == 1
    assert forward(torch.zeros(1, 3, 384, 480))[0].max() == 0 and request.calls == 1


@pytest.mark.parametrize("failure", [RuntimeError("device lost"), float("nan")])
def test_a_failure_hands_the_same_picture_to_the_original_for_good(failure):
    request = Request(1.0, failure)
    forward = people_runtime.ConvertedForward(original, {SIDEWAYS: request})
    forward(torch.zeros(SIDEWAYS))
    assert forward(torch.zeros(SIDEWAYS))[0].max() == 0
    calls = request.calls
    assert forward(torch.zeros(SIDEWAYS))[0].max() == 0 and request.calls == calls
