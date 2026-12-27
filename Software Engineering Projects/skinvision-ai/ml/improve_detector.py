"""
Retrains the spot detector and proves whether the result is better.

Why the shipped checkpoint is weak (from the history stored inside it):
YOLOv8n at 640 px reached mAP50 0.148 and stopped improving after about 13
of 67 epochs, with box and class loss still high on its own *training*
images. That is underfitting, so more epochs of the same recipe won't help.
The two likely causes are spots only a few pixels wide at 640 px, and
classes that look alike (papules, pustules, nodules). So this trains:

  multi   a larger model at 1024 px, original classes
  single  the same, with every class merged into one "spot" class

Then it scores both, plus the current checkpoint, on the same images, and
recommends a winner only if it beats the current one.

Needs a GPU. On Kaggle, use kaggle_detector.ipynb, which wraps this file.

    python improve_detector.py --dataset /path/to/dataset --current ../backend/app/ml_models/detector/best.pt
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import shutil
import statistics
from collections import Counter, defaultdict
from pathlib import Path

import yaml

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp"}
SPLIT_NAMES = {"train": "train", "valid": "val", "val": "val", "validation": "val", "test": "test"}

# Compared with the defaults: color shifts are small, because redness is part
# of what separates these classes, and mosaic is off for the last 20 epochs.
TRAIN_ARGS = dict(
    optimizer="AdamW",
    lr0=0.001,
    cos_lr=True,
    patience=40,
    close_mosaic=20,
    hsv_h=0.005,
    hsv_s=0.3,
    hsv_v=0.3,
    degrees=10,
    scale=0.4,
)


def label_path(image: Path) -> Path:
    """YOLO's convention: the last `images` folder becomes `labels`."""
    parts = list(image.parts)
    index = len(parts) - 1 - parts[::-1].index("images")
    parts[index] = "labels"
    return Path(*parts).with_suffix(".txt")


def photo_key(image: Path) -> str:
    """Roboflow exports several augmented copies of one photo, named
    `photo_jpg.rf.<hash>.jpg`. They all share the part before `.rf.`."""
    return image.name.split(".rf.")[0]


def load_names(root: Path) -> list[str]:
    for config in sorted(root.rglob("*.yaml")):
        names = (yaml.safe_load(config.read_text(encoding="utf-8")) or {}).get("names")
        if names:
            return list(names.values()) if isinstance(names, dict) else list(names)
    raise SystemExit(f"No .yaml with class `names` under {root}. Is this a YOLO-format dataset?")


def collect_splits(root: Path, seed: int = 0) -> dict[str, list[Path]]:
    splits: dict[str, list[Path]] = defaultdict(list)
    for image in sorted(root.rglob("*")):
        if image.suffix.lower() not in IMAGE_SUFFIXES or "images" not in image.parts:
            continue
        if not label_path(image).is_file():
            continue
        split = next((SPLIT_NAMES[p.lower()] for p in image.relative_to(root).parts if p.lower() in SPLIT_NAMES), "train")
        splits[split].append(image)

    if not splits["train"]:
        raise SystemExit(f"No labeled images found under {root}.")
    if not splits["val"]:
        # Split by photo, not by file, so copies of one photo stay together.
        keys = sorted({photo_key(p) for p in splits["train"]})
        random.Random(seed).shuffle(keys)
        held_out = set(keys[: max(1, len(keys) // 6)])
        splits["val"] = [p for p in splits["train"] if photo_key(p) in held_out]
        splits["train"] = [p for p in splits["train"] if photo_key(p) not in held_out]
    return splits


def remove_leaks(splits: dict[str, list[Path]]) -> int:
    """Drops training images that also appear in val or test. Left in, they
    make every score look better than it is."""
    held_out = splits["val"] + splits.get("test", [])
    keys = {photo_key(p) for p in held_out}
    digests = {hashlib.md5(p.read_bytes()).hexdigest() for p in held_out}
    before = len(splits["train"])
    splits["train"] = [
        p for p in splits["train"] if photo_key(p) not in keys and hashlib.md5(p.read_bytes()).hexdigest() not in digests
    ]
    return before - len(splits["train"])


def describe(splits: dict[str, list[Path]], names: list[str]) -> None:
    for split, images in splits.items():
        counts: Counter[str] = Counter()
        sizes = []
        for image in images:
            for line in label_path(image).read_text().splitlines():
                values = line.split()
                if len(values) == 5:  # skip polygons, which have more
                    counts[names[int(values[0])]] += 1
                    sizes.append(max(float(values[3]), float(values[4])) * 640)
        median = f"{statistics.median(sizes):.0f} px" if sizes else "n/a"
        print(f"{split}: {len(images)} images, median spot size at 640 px input: {median}, {dict(counts)}")


def write_config(splits: dict[str, list[Path]], names: list[str], out: Path) -> Path:
    config: dict = {"path": str(out), "names": dict(enumerate(names))}
    for split, images in splits.items():
        if images:
            (out / f"{split}.txt").write_text("\n".join(str(p) for p in images), encoding="utf-8")
            config[split] = f"{split}.txt"
    path = out / "detector_data.yaml"
    path.write_text(yaml.safe_dump(config), encoding="utf-8")
    return path


def score(weights: Path, data: Path, split: str, imgsz: int, any_class: bool, work: Path) -> dict[str, float]:
    from ultralytics import YOLO

    result = YOLO(str(weights)).val(
        data=str(data), split=split, imgsz=imgsz, single_cls=any_class,
        plots=False, verbose=False, project=str(work), name="val", exist_ok=True,
    )
    f1 = result.box.f1_curve.mean(0)
    return {
        "map50": round(float(result.box.map50), 4),
        "precision": round(float(result.box.mp), 4),
        "recall": round(float(result.box.mr), 4),
        # Confidence cut-off with the best balance of misses and false alarms.
        "best_confidence": round(float(result.box.px[f1.argmax()]), 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dataset", required=True, type=Path)
    parser.add_argument("--current", type=Path, help="Checkpoint to beat, normally the shipped best.pt")
    parser.add_argument("--output-dir", type=Path, default=Path("checkpoints/detector"))
    parser.add_argument("--variants", nargs="+", choices=["multi", "single"], default=["multi", "single"])
    parser.add_argument("--base-model", default="yolo11s.pt")
    parser.add_argument("--imgsz", type=int, default=1024)
    parser.add_argument("--epochs", type=int, default=120)
    parser.add_argument("--batch", type=int, default=8)
    parser.add_argument("--max-hours", type=float, default=4.0, help="Time limit per variant (Kaggle stops at 12 h)")
    args = parser.parse_args()

    import torch
    from ultralytics import YOLO

    out = args.output_dir.resolve()
    out.mkdir(parents=True, exist_ok=True)
    names = load_names(args.dataset)
    splits = collect_splits(args.dataset.resolve())
    print(f"Removed {remove_leaks(splits)} training images that also appear in val/test.")
    describe(splits, names)
    data = write_config(splits, names, out)

    candidates: dict[str, tuple[Path, int]] = {}
    if args.current:
        candidates["current"] = (args.current, 640)
    for variant in args.variants:
        model = YOLO(args.base_model)
        model.train(
            data=str(data), imgsz=args.imgsz, epochs=args.epochs, batch=args.batch, time=args.max_hours,
            single_cls=variant == "single", project=str(out), name=variant, exist_ok=True,
            device=0 if torch.cuda.is_available() else "cpu", **TRAIN_ARGS,
        )
        candidates[variant] = (out / variant / "weights" / "best.pt", args.imgsz)

    # "Any spot" ignores the class, so all three can be compared fairly.
    split = "test" if splits.get("test") else "val"
    report: dict = {"scored_on": split, "images": len(splits[split]), "models": {}}
    for name, (weights, imgsz) in candidates.items():
        entry = {"imgsz": imgsz, "any_spot": score(weights, data, split, imgsz, True, out)}
        if name != "single" and list(YOLO(str(weights)).names.values()) == names:
            entry["by_class"] = score(weights, data, split, imgsz, False, out)
        report["models"][name] = entry
        print(name, json.dumps(entry))

    winner = max(report["models"], key=lambda name: report["models"][name]["any_spot"]["map50"])
    report["winner"] = winner
    (out / "detector_report.json").write_text(json.dumps(report, indent=2))
    if winner == "current":
        print("\nNothing beat the current checkpoint. Keep it.")
        return

    shutil.copy(candidates[winner][0], out / "best.pt")
    best = report["models"][winner]["any_spot"]
    print(
        f"\n'{winner}' wins with mAP50 {best['map50']} for finding any spot.\n"
        f"Copy {out / 'best.pt'} to backend/app/ml_models/detector/best.pt, then set in backend/.env:\n"
        f"  SKINVISION_DETECTOR_CONFIDENCE_THRESHOLD={best['best_confidence']}\n"
        f"  SKINVISION_DETECTOR_QUALITY_NOTE=<the new score, from detector_report.json>"
    )


if __name__ == "__main__":
    main()
