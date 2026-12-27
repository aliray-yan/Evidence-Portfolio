import json
import numpy as np
import pytest

from training.exchange_action_features import tensor
from training.exchange_action_study import confusion, design, fitting_views, score, uses_original
from training.exchange_camera_challenge import HASHES, MANIFEST, episode, matched, validate
from training.evaluate_limu_exchange import first_panel
from training.limu_exchange import NAMES
from training.exchange_result_file import publish


def test_camera_challenge_pairs_each_camera_without_repeating_a_time_block():
    rows = []
    for cam_index, cam in enumerate(("G1", "G2", "G3", "G4")):
        for i in range(4):
            name = f"2018-03-15.{cam_index + 10:02}-{i * 5:02}-01.12-40-00.school.{cam}"
            rows.append({"name": name, "camera": cam, "label": i % 2})
    chosen = matched(rows, 4, 2)
    assert len(chosen) == len({episode(r["name"]) for r in chosen}) == 16
    for cam in ("G1", "G2", "G3", "G4"):
        assert sorted(r["label"] for r in chosen if r["camera"] == cam) == [0, 0, 1, 1]
    assert matched([r for r in rows if r["label"] == 1], 4, 2) == []


def test_features_keep_temporal_order_and_require_eight_real_frames():
    frames = [np.full((64, 128, 3), 25 * i, dtype=np.uint8) for i in range(8)]
    v = tensor(frames)
    assert tuple(v.shape) == (3, 8, 112, 112)
    assert np.all(np.diff(v[0, :, 56, 56].numpy()) > 0)
    with pytest.raises(ValueError):
        tensor(frames[:7])


def test_branch_selection_and_metrics_keep_negative_contacts_separate():
    x = np.zeros((2, 2108), np.float32)
    x[1, 1024:1536] = 1
    assert list(uses_original(x, "pair_only")) == [True, False]
    assert not uses_original(x, "all_views").any()
    n = design(x, "local").shape[1]
    head = dict(variant="local", mean=np.zeros(n), scale=np.ones(n), coef=np.zeros(n), bias=0)
    assert np.allclose(score(x, head), [0.5, 0.5])
    rows = [{"dataset": "camera", "label": l} for l in [1, 0, 0, 1]]
    assert confusion(rows, [0.9, 0.8, 0.2, 0.1], 0.5) == {"camera": {"tn": 1, "fp": 1, "fn": 1, "tp": 1}}


def test_reloaded_radial_basis_head_reproduces_training_transform():
    rng = np.random.default_rng(73)
    x = rng.normal(size=(12, 2108)).astype(np.float32)
    features = design(x, "local")
    rows = [dict(id=str(i), dataset="a", label=i % 2) for i in range(12)]
    _, projected, _, centers, _ = list(fitting_views(features, features, rows))[1]
    coef = rng.normal(size=projected.shape[1])
    head = dict(
        variant="local",
        family="rbf",
        centers=centers.tolist(),
        mean=np.zeros(features.shape[1]),
        scale=np.ones(features.shape[1]),
        coef=coef.tolist(),
        bias=0.1,
    )
    assert np.allclose(score(x, head), 1 / (1 + np.exp(-(projected @ coef + 0.1))), atol=1e-6)


def test_first_external_panel_is_balanced_and_excludes_reserved_clips():
    rows = [dict(file=name) for name in reversed(NAMES)]
    chosen = [row["file"] for row in first_panel(rows)]
    assert len(chosen) == len(set(chosen)) == 10
    assert sum(name.startswith("handover_") for name in chosen) == 5
    assert all(int(name.split("_")[1].split(".")[0]) % 2 == 1 for name in chosen)
    with pytest.raises(ValueError):
        first_panel(rows + [rows[0]])


def test_frozen_camera_manifest_matches_pixels_and_partition_rules():
    entries = json.loads(MANIFEST.read_text())["windows"]
    receipts = json.loads(HASHES.read_text())
    validate(entries)
    assert set(receipts) == {row["name"] for row in entries}
    assert all(len(checksums) == 8 and all(len(value) == 64 for value in checksums) for checksums in receipts.values())
    held_out = [row for row in entries if row["split"] == "test"]
    with pytest.raises(ValueError):
        validate([row for row in entries if row is not held_out[0]])


def test_interrupted_or_competing_results_cannot_replace_the_first(tmp_path):
    file = tmp_path / "result.json"
    with pytest.raises(ValueError):
        publish(file, {"score": float("nan")})
    assert not file.exists()
    publish(file, {"score": 0.7})
    with pytest.raises(FileExistsError):
        publish(file, {"score": 0.1})
    assert json.loads(file.read_text()) == {"score": 0.7}
