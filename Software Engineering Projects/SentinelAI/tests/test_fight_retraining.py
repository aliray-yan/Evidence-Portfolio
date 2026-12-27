"""Retraining safeguards: fair splits, held-out people, selection limits and a complete small run."""

import argparse
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from backend.model_import import verify_records
from sentinel_ml.video import read_clip, sha256
from training import build_retraining_notebook, retrain_fight as rf
from training.fight_panels import summary


def video(path, seed, frames=20):
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), 10, (176, 144))
    noise = np.random.default_rng(seed)
    base = noise.integers(0, 255, (144, 176, 3), dtype=np.uint8)
    for i in range(frames):
        writer.write(np.roll(base, i * 3, axis=1))
    writer.release()
    return path


def packed(folder, split="train"):
    rows, arrays = [], {}
    for number in range(4):
        images = [np.full((128, 171, 3), 40 * number + i, np.uint8) for i in range(10)]
        encoded = [cv2.imencode(".jpg", i)[1] for i in images]
        key = f"clip{number:03}"
        arrays[key], arrays[key + "_ends"] = np.concatenate(encoded), np.cumsum([len(e) for e in encoded])
        part = split if number < 2 else "dev"
        digest = hashlib.sha256(key.encode()).hexdigest()
        rows.append(
            {
                "relative": f"sbu/{number}",
                "label": number % 2,
                "sha256": digest,
                "group": "sbu/" + part,
                "split": part,
                "duration": 0.7,
                "key": key,
            }
        )
    folder.mkdir(parents=True, exist_ok=True)
    np.savez(folder / "sbu.npz", **arrays)
    (folder / "sbu.json").write_text(json.dumps({"sha256": sha256(folder / "sbu.npz"), "rows": rows}))


def test_original_split_is_matched_by_content_and_must_be_complete(tmp_path):
    renamed = video(tmp_path / "rwf/anything/renamed.avi", 1)
    split = tmp_path / "split.json"
    row = {"relative": "train/Fight/a.avi", "label": 1, "sha256": sha256(renamed), "group": "a", "split": "dev", "duration": 2.0}
    split.write_text(json.dumps([row]))
    assert rf.rwf_rows(tmp_path / "rwf", split)[0]["split"] == "dev"
    split.write_text(json.dumps([row, {**row, "relative": "b", "sha256": "0" * 64}]))
    with pytest.raises(ValueError, match="Only 1 of 2"):
        rf.rwf_rows(tmp_path / "rwf", split)


def test_both_camera_views_of_an_action_stay_together(tmp_path):
    for number in (20, 21):
        for camera in (1, 2):
            video(tmp_path / f"violent/cam{camera}/{number}.mp4", number * 10 + camera)
    rows = rf.airtlab_rows(tmp_path)
    by_number = {}
    for row in rows:
        by_number.setdefault(Path(row["path"]).stem, set()).add(row["split"])
    assert by_number == {"21": {"dev"}, "20": {"train"}}
    groups = {}
    for number in range(1, 116):
        groups.setdefault((number - 1) // rf.AIRTLAB_BLOCK, set()).add(rf.airtlab_split(number))
    assert all(len(splits) == 1 for splits in groups.values())


def test_a_test_participant_in_the_package_stops_training(tmp_path):
    packed(tmp_path / "bad", split="test")
    with pytest.raises(ValueError, match="test participant"):
        rf.sbu_rows(tmp_path / "bad")


def test_serving_and_training_prepare_frames_identically(tmp_path):
    path = video(tmp_path / "clip.avi", 3)
    frames = rf.stored_frames(path, amount=16)
    assert np.allclose(rf.normalize(frames), read_clip(path), atol=1e-6)
    changed = rf.augment(rf.stored_frames(path), np.random.default_rng(0))
    assert changed.shape == (3, 16, 112, 112) and np.isfinite(changed).all()


def test_sampling_gives_each_source_its_share_and_balances_classes():
    rows = [
        {"source": s, "label": y}
        for s, y, n in (("rwf", 1, 7), ("rwf", 0, 3), ("airtlab", 1, 5), ("airtlab", 0, 2), ("sbu", 1, 1), ("sbu", 0, 4))
        for _ in range(n)
    ]
    weights = rf.sampling_weights(rows)
    for source, share in rf.SHARES.items():
        for label in (0, 1):
            assert sum(w for w, r in zip(weights, rows, strict=True) if (r["source"], r["label"]) == (source, label)) == pytest.approx(
                share / 2
            )


def test_threshold_choice_respects_the_false_alarm_limit():
    rows = (
        [{"source": "rwf", "label": 1}] * 10
        + [{"source": "rwf", "label": 0}] * 10
        + [{"source": "sbu", "label": 1}] * 2
        + [{"source": "sbu", "label": 0}] * 2
    )
    scores = [0.9] * 10 + [0.6] * 5 + [0.1] * 5 + [0.5, 0.95] + [0.1, 0.1]
    chosen = rf.choose(rows, scores)
    assert chosen["threshold"] > 0.6 and chosen["rwf_false_alarm_rate"] == 0
    assert rf.choose(rows, [0.995] * len(rows)) is None


def test_panel_summary_counts_catches_and_false_alarms():
    rows = [
        {"action": "kick", "violent": True, "score": 0.9},
        {"action": "hug", "violent": False, "score": 0.9},
        {"action": "hug", "violent": False, "score": 0.1},
    ]
    assert summary(rows, 0.5) == {"caught": [1, 1], "false_alarms": [1, 2], "by_action": {"hug": [1, 2], "kick": [1, 1]}}


def test_small_complete_run_exports_records_the_importer_accepts(tmp_path, monkeypatch):
    rows, seed = [], 100
    for split in ("train", "dev", "test"):
        for label in (0, 1):
            seed += 1
            path = video(tmp_path / f"rwf/{split}-{label}.avi", seed)
            rows.append(
                {"relative": path.name, "label": label, "sha256": sha256(path), "group": path.name, "split": split, "duration": 2.0}
            )
    for kind in ("violent", "non-violent"):
        for number in (1, 21):
            seed += 1
            video(tmp_path / f"airtlab/{kind}/cam1/{number}.mp4", seed)
    package = tmp_path / "package"
    packed(package)
    (package / "rwf-split.json").write_text(json.dumps(rows))
    (package / "rwf-curation.json").write_text(json.dumps({"excluded": []}))
    monkeypatch.setattr(rf, "RWF_DEV_FALSE_ALARM_LIMIT", 1.0)
    output = tmp_path / "result"
    options = {
        "rwf": tmp_path / "rwf",
        "airtlab": tmp_path / "airtlab",
        "package": package,
        "output": output,
        "version": "smoke",
        "candidates": ["C"],
    }
    limits = {
        "epochs": 1,
        "samples": 2,
        "batch_size": 2,
        "workers": 0,
        "prepare_workers": 1,
        "seed": 1,
        "authorized_datasets": True,
        "smoke": True,
    }
    rf.run(argparse.Namespace(**options, **limits))
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["purpose"] == "test_only"  # the server must refuse a plumbing test
    with pytest.raises(ValueError, match="Test-only"):
        verify_records(output)
    manifest["purpose"] = "research_trained"
    (output / "manifest.json").write_text(json.dumps(manifest))
    verified, report = verify_records(output)
    assert report["counts"] == {"train": 6, "dev": 6, "test": 2} and verified["evaluation"]["count"] == 2


def test_notebook_code_is_valid_and_private(tmp_path):
    notebook = json.loads(Path(build_retraining_notebook.build(tmp_path / "n.ipynb")).read_text(encoding="utf-8"))
    code = ["".join(c["source"]) for c in notebook["cells"] if c["cell_type"] == "code"]
    for source in code:
        compile(source, "cell", "exec")
    assert "Users" not in "".join(code)
