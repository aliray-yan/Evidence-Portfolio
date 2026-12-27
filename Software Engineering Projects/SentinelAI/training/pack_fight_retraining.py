"""Pack what the free-GPU notebook cannot download: code, the original split and small SBU frames.

Test participants 04 and 06 are never packed. Keep the package private: SBU is for research use only.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import zipfile

import cv2
import numpy as np

from sentinel_ml.video import sha256
from training.exchange_sources import SBU_ACTORS
from training.fight_panels import SBU_ACTIONS, VIOLENT

ROOT = Path(__file__).resolve().parents[1]
SBU = ROOT / ".local/datasets/exchange/sbu/rgb"
MODEL = ROOT / ".local/models/rwf-r3d18-v1-7d13c9d32165"
SOURCES = ["sentinel_ml/__init__.py", "sentinel_ml/video.py", "training/__init__.py", "training/data.py", "training/retrain_fight.py"]


def pack_sbu(folder, destination):
    rows, arrays = [], {}
    for path in sorted(Path(folder).glob("s*/[0-9][0-9]/*")):
        people = set(re.findall(r"s(\d{2})", path.parts[-3]))
        split = next((s for s in ("train", "dev") if people <= SBU_ACTORS[s]), None)
        files = sorted(path.glob("rgb_*.png"))
        if split is None or len(files) < 8:
            continue
        digest, encoded = hashlib.sha256(), []
        for file in files:
            digest.update(file.read_bytes())
            image = cv2.resize(cv2.imread(str(file)), (171, 128), interpolation=cv2.INTER_LINEAR)
            encoded.append(cv2.imencode(".webp", image, [cv2.IMWRITE_WEBP_QUALITY, 85])[1])
        key = f"clip{len(rows):03}"
        arrays[key], arrays[key + "_ends"] = np.concatenate(encoded), np.cumsum([len(e) for e in encoded])
        action = SBU_ACTIONS[path.parts[-2]]
        rows.append(
            {
                "relative": "sbu/" + path.relative_to(folder).as_posix(),
                "label": int(action in VIOLENT),
                "action": action,
                "sha256": digest.hexdigest(),
                "group": "sbu/" + split,
                "split": split,
                "duration": len(files) / 15,
                "key": key,
            }
        )
    np.savez(destination / "sbu.npz", **arrays)
    (destination / "sbu.json").write_text(json.dumps({"sha256": sha256(destination / "sbu.npz"), "rows": rows}), encoding="utf-8")
    return rows


def build(destination):
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=True)
    rows = pack_sbu(SBU, destination)
    for source, name in (("split.json", "rwf-split.json"), ("curation.json", "rwf-curation.json")):
        (destination / name).write_bytes((MODEL / source).read_bytes())
    archive = destination.with_suffix(".zip")
    with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as target:
        for name in ("sbu.npz", "sbu.json", "rwf-split.json", "rwf-curation.json"):
            target.write(destination / name, name)
        for name in SOURCES:
            target.write(ROOT / name, "code/" + name)
    return archive, rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", default=str(ROOT / ".local/fight-retraining/sentinel-fight-package"))
    archive, rows = build(parser.parse_args().output)
    counts = {f"{s} {'fight' if y else 'other'}": sum(r["split"] == s and r["label"] == y for r in rows) for s in ("train", "dev") for y in (1, 0)}
    print(archive, round(archive.stat().st_size / 1e6, 1), "MB", counts)
