"""Retrain the R3D-18 fight model with staged fights and ordinary contact added.

Rules are fixed in evaluation/visual-training/fight-retraining-protocol-20261223.md.
The network, frame sampling and input size are unchanged, so serving speed is unchanged.
Research use only; the score is not a calibrated probability.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import shutil
import time
import urllib.parse
import urllib.request

import cv2
import numpy as np
import torch
import torchvision
from torchvision.models.video import R3D_18_Weights, r3d_18

from sentinel_ml.video import PREPROCESS, read_clip, sha256, video_info
from training.data import EXTENSIONS, metrics

VERSION = "fight-r3d18-v2"
AIRTLAB_COMMIT = "1f7747e104301ccaa82ef5a2f6804b51ced1c398"
AIRTLAB_REPO = "airtlab/A-Dataset-for-Automatic-Violence-Detection-in-Videos"
AIRTLAB_COUNTS = {"violent": 230, "non-violent": 120}
AIRTLAB_BLOCK = 5  # neighbouring clip numbers often repeat a scene
STORED_FRAMES = 40
SHARES = {"rwf": 0.60, "airtlab": 0.25, "sbu": 0.15}
RWF_DEV_FALSE_ALARM_LIMIT = 30 / 162  # the installed model's development result
CANDIDATES = {
    "A": {"rates": {"layer4": 1e-4, "fc": 1e-4}, "epochs": 10},
    "B": {"rates": {"layer3": 3e-5, "layer4": 1e-4, "fc": 1e-4}, "epochs": 10},
    "C": {"rates": {"stem": 1e-5, "layer1": 1e-5, "layer2": 1e-5, "layer3": 3e-5, "layer4": 1e-4, "fc": 1e-4}, "epochs": 12},
}


# ---------- sources ----------


def rwf_rows(folder, split_file):
    """The first model's exact split, matched by content rather than by filename."""
    wanted = {r["sha256"]: r for r in json.loads(Path(split_file).read_text(encoding="utf-8"))}
    files = [p for p in sorted(Path(folder).rglob("*")) if p.suffix.casefold() in EXTENSIONS]
    with ThreadPoolExecutor(8) as pool:
        digests = list(pool.map(sha256, files))
    found = {}
    for path, digest in zip(files, digests):
        if digest in wanted:
            found.setdefault(digest, path)
    if len(found) != len(wanted):
        raise ValueError(f"Only {len(found)} of {len(wanted)} original RWF-2000 clips were found; attach the same dataset.")
    return [{**row, "source": "rwf", "path": str(found[digest])} for digest, row in wanted.items()]


def airtlab_split(number):
    """Every fifth block of neighbouring clips is development; both cameras follow the number."""
    return "dev" if ((number - 1) // AIRTLAB_BLOCK) % 5 == 4 else "train"


def airtlab_download(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    api = f"https://api.github.com/repos/{AIRTLAB_REPO}/git/trees/{AIRTLAB_COMMIT}?recursive=1"
    with urllib.request.urlopen(api, timeout=60) as reply:
        listing = json.load(reply)
    items = [x for x in listing["tree"] if x["type"] == "blob" and x["path"].endswith(".mp4")]
    if listing.get("truncated") or len(items) != sum(AIRTLAB_COUNTS.values()):
        raise ValueError("The AIRTLab file list is not the reviewed version.")

    def fetch(item):
        kind, camera, name = item["path"].split("/")[-3:]
        target = folder / kind / camera / name
        for attempt in range(4):
            try:
                if not target.is_file():
                    target.parent.mkdir(parents=True, exist_ok=True)
                    url = f"https://raw.githubusercontent.com/{AIRTLAB_REPO}/{AIRTLAB_COMMIT}/" + urllib.parse.quote(item["path"])
                    with urllib.request.urlopen(url, timeout=120) as reply:
                        target.write_bytes(reply.read())
                content = target.read_bytes()
                if hashlib.sha1(b"blob %d\0" % len(content) + content).hexdigest() == item["sha"]:
                    return
                target.unlink()
            except OSError:
                time.sleep(2 * (attempt + 1))
        raise ValueError(f"Could not download a verified copy of {item['path']}")

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(fetch, items))
    return folder


def airtlab_rows(folder):
    rows, seen = [], set()
    for kind, label in (("violent", 1), ("non-violent", 0)):
        for path in sorted(Path(folder).glob(f"{kind}/cam[12]/*.mp4")):
            digest = sha256(path)
            if digest in seen:
                continue
            seen.add(digest)
            fps, count = video_info(path)
            number = int(path.stem)
            rows.append(
                {
                    "relative": f"airtlab/{kind}/{path.parent.name}/{path.name}",
                    "label": label,
                    "sha256": digest,
                    "group": f"airtlab/{kind}/{(number - 1) // AIRTLAB_BLOCK}",
                    "split": airtlab_split(number),
                    "duration": count / fps,
                    "source": "airtlab",
                    "path": str(path),
                }
            )
    return rows


def sbu_rows(package):
    index = json.loads((Path(package) / "sbu.json").read_text(encoding="utf-8"))
    if sha256(Path(package) / "sbu.npz") != index["sha256"]:
        raise ValueError("The packed SBU frames do not match their record.")
    if any(row["split"] not in ("train", "dev") for row in index["rows"]):
        raise ValueError("A test participant is present in the training package.")
    return [{**row, "source": "sbu", "path": str(Path(package) / "sbu.npz")} for row in index["rows"]]


# ---------- frames ----------


def normalize(frames):
    """The serving preparation applied to 128 x 171 RGB frames."""
    value = np.stack(frames)[:, 8:120, 29:141].astype(np.float32) / 255.0
    value = (value - np.array(PREPROCESS["mean"], np.float32)) / np.array(PREPROCESS["std"], np.float32)
    return np.ascontiguousarray(value.transpose(3, 0, 1, 2))


def stored_frames(path, seconds=5.0, amount=STORED_FRAMES):
    """Uniform 128 x 171 RGB frames from the first window, read in order."""
    fps, count = video_info(path)
    last = min(count - 1, max(0, int(np.ceil(min(count / fps, seconds) * fps)) - 1))
    indices = np.linspace(0, last, amount).round().astype(int)
    cap, frames, position, image = cv2.VideoCapture(str(path)), [], -1, None
    try:
        for index in indices:
            while position < index:
                ok, current = cap.read()
                if not ok:
                    break
                position, image = position + 1, current
            if image is None:
                raise ValueError(f"No frame could be read from {path}")
            frames.append(cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2RGB), (171, 128), interpolation=cv2.INTER_LINEAR))
    finally:
        cap.release()
    return np.stack(frames)


def packed_frames(row):
    with np.load(row["path"]) as archive:
        data, ends = archive[row["key"]], archive[row["key"] + "_ends"]
    parts = np.split(data, ends[:-1])
    return np.stack([cv2.cvtColor(cv2.imdecode(p, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB) for p in parts])


def prepare(row):
    """Training rows keep spare frames for augmentation. Others get the exact serving input."""
    cv2.setNumThreads(1)
    if row["source"] == "sbu":
        frames = packed_frames(row)
        if row["split"] == "train":
            return frames[np.linspace(0, len(frames) - 1, STORED_FRAMES).round().astype(int)]
        return normalize(frames[np.linspace(0, len(frames) - 1, PREPROCESS["frames"]).round().astype(int)])
    if row["split"] == "train":
        return stored_frames(row["path"])
    return read_clip(row["path"], 0, min(5, row["duration"]))


def augment(frames, rng):
    """Random time span, crop, flip and brightness on one stored training clip."""
    span = rng.uniform(0.6, 1.0) * (len(frames) - 1)
    start = rng.uniform(0, len(frames) - 1 - span)
    picked = frames[np.linspace(start, start + span, PREPROCESS["frames"]).round().astype(int)]
    side = int(rng.integers(88, 129))
    top, left = int(rng.integers(0, 128 - side + 1)), int(rng.integers(0, 171 - side + 1))
    picked = picked[:, top : top + side, left : left + side]
    if rng.random() < 0.5:
        picked = picked[:, :, ::-1]
    size = PREPROCESS["crop"]
    value = np.stack([cv2.resize(np.ascontiguousarray(f), (size, size), interpolation=cv2.INTER_LINEAR) for f in picked]).astype(np.float32) / 255.0
    value = np.clip((value - 0.5) * rng.uniform(0.8, 1.2) + 0.5 + rng.uniform(-0.1, 0.1), 0, 1)
    value = (value - np.array(PREPROCESS["mean"], np.float32)) / np.array(PREPROCESS["std"], np.float32)
    return np.ascontiguousarray(value.transpose(3, 0, 1, 2).astype(np.float32))


class TrainingClips(torch.utils.data.Dataset):
    def __init__(self, rows, values, seed):
        self.rows, self.values, self.seed = rows, values, seed
        self.epoch = 0

    def __len__(self):
        return len(self.rows)

    def __getitem__(self, index):
        rng = np.random.default_rng([self.seed, self.epoch, index, int(torch.randint(0, 2**31, (1,)))])
        return torch.from_numpy(augment(self.values[index], rng)), self.rows[index]["label"]


def sampling_weights(rows, shares=SHARES):
    """Fixed share per source, with fights and other clips equally likely inside each source."""
    present = {s: shares[s] for s in {r["source"] for r in rows}}
    total = sum(present.values())
    counts = {}
    for row in rows:
        counts[row["source"], row["label"]] = counts.get((row["source"], row["label"]), 0) + 1
    if any((source, label) not in counts for source in present for label in (0, 1)):
        raise ValueError("Every training source needs both classes.")
    return [present[r["source"]] / total / 2 / counts[r["source"], r["label"]] for r in rows]


# ---------- training and selection ----------


def rates(labels, scores, threshold):
    scores, labels = np.asarray(scores), np.asarray(labels)
    return float((scores[labels == 1] >= threshold).mean()), float((scores[labels == 0] >= threshold).mean())


def choose(rows, scores):
    """Development only: best mean balanced accuracy within the RWF false-alarm limit."""
    groups = {}
    for name in ("rwf", "staged"):
        part = [i for i, r in enumerate(rows) if (r["source"] == "rwf") == (name == "rwf")]
        groups[name] = ([rows[i]["label"] for i in part], [scores[i] for i in part])
    best = None
    for step in range(5, 100):
        threshold = step / 100
        rwf_recall, rwf_false = rates(*groups["rwf"], threshold)
        staged_recall, staged_false = rates(*groups["staged"], threshold)
        if rwf_false > RWF_DEV_FALSE_ALARM_LIMIT + 1e-9:
            continue
        value = ((1 + rwf_recall - rwf_false) / 2 + (1 + staged_recall - staged_false) / 2) / 2
        result = {
            "objective": value,
            "threshold": threshold,
            "rwf_recall": rwf_recall,
            "rwf_false_alarm_rate": rwf_false,
            "staged_recall": staged_recall,
            "staged_false_alarm_rate": staged_false,
        }
        if best is None or (value, threshold) > (best["objective"], best["threshold"]):
            best = result
    return best


def predict(model, values, device, batch=16):
    model.eval()
    scores = []
    with torch.inference_mode():
        for start in range(0, len(values), batch):
            out = model(torch.from_numpy(np.stack(values[start : start + batch])).float().to(device)).softmax(1)[:, 1]
            if not torch.isfinite(out).all():
                raise ValueError("The model produced invalid scores; nothing was exported.")
            scores.extend(out.cpu().tolist())
    return scores


def network(pretrained, device):
    # A failed weight download is an error, never a silent random start.
    model = r3d_18(weights=R3D_18_Weights.KINETICS400_V1 if pretrained else None)
    model.fc = torch.nn.Linear(model.fc.in_features, 2)
    return model.to(device)


def train_candidate(name, train_rows, train_values, dev_rows, dev_values, args, device):
    plan = CANDIDATES[name]
    epochs = args.epochs or plan["epochs"]
    torch.manual_seed(args.seed)
    model = network(not args.smoke, device)
    groups = []
    for part, rate in plan["rates"].items():
        groups.append({"params": list(getattr(model, part).parameters()), "lr": rate})
    for parameter in model.parameters():
        parameter.requires_grad = False
    for group in groups:
        for parameter in group["params"]:
            parameter.requires_grad = True
    optimizer = torch.optim.AdamW(groups, weight_decay=0.01)
    dataset = TrainingClips(train_rows, train_values, args.seed)
    generator = torch.Generator().manual_seed(args.seed)
    sampler = torch.utils.data.WeightedRandomSampler(sampling_weights(train_rows), args.samples or len(train_rows), generator=generator)
    loader = torch.utils.data.DataLoader(
        dataset, batch_size=args.batch_size, sampler=sampler, num_workers=args.workers, pin_memory=device.type == "cuda", generator=generator
    )
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, epochs * len(loader))
    criterion = torch.nn.CrossEntropyLoss(label_smoothing=0.05)
    scaler = torch.amp.GradScaler("cuda", enabled=device.type == "cuda")
    history, best, weights = [], None, None
    for epoch in range(epochs):
        dataset.epoch = epoch
        model.eval()  # batch-norm statistics stay at their pretrained values for small batches
        total = seen = 0
        for value, label in loader:
            value, label = value.to(device, non_blocking=True), label.to(device, non_blocking=True)
            optimizer.zero_grad(set_to_none=True)
            with torch.autocast(device_type=device.type, enabled=device.type == "cuda"):
                loss = criterion(model(value), label)
            if not torch.isfinite(loss):
                raise ValueError("Training loss became invalid.")
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_([p for g in groups for p in g["params"]], 1.0)
            scaler.step(optimizer)
            scaler.update()
            schedule.step()
            total, seen = total + loss.item() * len(label), seen + len(label)
        selected = choose(dev_rows, predict(model, dev_values, device))
        history.append({"candidate": name, "epoch": epoch + 1, "train_loss": total / seen, "development": selected})
        print(json.dumps(history[-1]), flush=True)
        if selected and (best is None or selected["objective"] > best["objective"]):
            best = {**selected, "candidate": name, "epoch": epoch + 1}
            weights = {k: v.detach().cpu().clone() for k, v in model.state_dict().items()}
    return history, best, weights


def prepare_all(rows, workers):
    if workers > 1:
        with ProcessPoolExecutor(workers) as pool:
            values = list(pool.map(prepare, rows, chunksize=8))
    else:
        values = [prepare(row) for row in rows]
    print(json.dumps({"clips_prepared": len(values)}), flush=True)
    return values


def run(args):
    if not torch.cuda.is_available() and not args.smoke:
        raise RuntimeError("Turn on a GPU accelerator before training.")
    if not args.authorized_datasets:
        raise ValueError("Review the dataset terms, then pass --authorized-datasets.")
    output = Path(args.output)
    output.mkdir(parents=True, exist_ok=True)
    if any(output.iterdir()):
        raise ValueError("The output folder must be empty; earlier results are kept.")
    started = time.perf_counter()
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    torch.backends.cudnn.benchmark, torch.backends.cudnn.deterministic = False, True
    package = Path(args.package)
    rows = rwf_rows(args.rwf, package / "rwf-split.json") + airtlab_rows(args.airtlab) + sbu_rows(package)
    if len({r["sha256"] for r in rows}) != len(rows):
        raise ValueError("The same clip appears twice across sources.")
    parts = {s: [r for r in rows if r["split"] == s] for s in ("train", "dev", "test")}
    counts = {f"{s} {x} {'fight' if y else 'other'}": sum(r["source"] == x and r["label"] == y for r in parts[s]) for s in parts for x in SHARES for y in (1, 0)}
    print(json.dumps({"clips": {k: v for k, v in counts.items() if v}}), flush=True)
    train_values, dev_values = prepare_all(parts["train"], args.prepare_workers), prepare_all(parts["dev"], args.prepare_workers)
    history, best, weights = [], None, None
    for name in args.candidates:
        added, result, state = train_candidate(name, parts["train"], train_values, parts["dev"], dev_values, args, device)
        history += added
        if result and (best is None or result["objective"] > best["objective"]):
            best, weights = result, state
        (output / "history.json").write_text(json.dumps(history, indent=1), encoding="utf-8")
    if best is None:
        raise ValueError("No candidate met the development false-alarm limit; nothing was exported.")
    print(json.dumps({"chosen_on_development": best}), flush=True)
    export(output, package, rows, parts, best, weights, args, device, started)


def export(output, package, rows, parts, best, weights, args, device, started):
    """The held-out RWF clips are decoded and scored here, once, after the choice is final."""
    model = network(False, device)
    model.load_state_dict(weights)
    torch.save(weights, output / "weights.pt")
    scores = predict(model, prepare_all(parts["test"], args.prepare_workers), device)
    labels = [r["label"] for r in parts["test"]]
    evaluation = metrics(labels, scores, best["threshold"])

    def write(name, value):
        (output / name).write_text(json.dumps(value, indent=1), encoding="utf-8")

    write("split.json", [{k: v for k, v in r.items() if k not in ("path", "key")} for r in rows])
    write("test_predictions.json", [{"relative": r["relative"], "label": y, "score": s} for r, y, s in zip(parts["test"], labels, scores)])
    excluded = json.loads((package / "rwf-curation.json").read_text(encoding="utf-8")).get("excluded", [])
    write(
        "curation.json",
        {
            "schema": 2,
            "policy": "original RWF curation reused; added sources have no exact duplicates",
            "source_count": len(rows) + len(excluded),
            "kept_count": len(rows),
            "excluded_count": len(excluded),
            "excluded": excluded,
        },
    )
    write(
        "manifest.json",
        {
            "schema": 1,
            "architecture": "torchvision-r3d_18",
            "version": args.version,
            "purpose": "test_only" if args.smoke else "research_trained",
            "labels": ["nonfight", "fight"],
            "weights": "weights.pt",
            "sha256": sha256(output / "weights.pt"),
            "preprocess": PREPROCESS,
            "threshold": best["threshold"],
            "evaluation": evaluation,
            "training": {
                "dataset": "RWF-2000 (original split) + AIRTLab violence dataset + SBU Kinect Interaction participants 01/02/07",
                "protocol": "fight-retraining-protocol-20261223",
                "seed": args.seed,
                "epochs": best["epoch"],
                "pretrained": not args.smoke,
                "split_sha256": sha256(output / "split.json"),
                "curation_sha256": sha256(output / "curation.json"),
                "grouped": False,
                "counts": {s: len(parts[s]) for s in parts},
                "development": best,
                "airtlab_commit": AIRTLAB_COMMIT,
                "seconds": round(time.perf_counter() - started, 1),
                "device": str(device),
                "hardware": torch.cuda.get_device_name(0) if device.type == "cuda" else "CPU",
                "torch": torch.__version__,
                "torchvision": torchvision.__version__,
                "created_at": datetime.now(timezone.utc).isoformat(),
            },
            "limitations": [
                "Uncalibrated clip score, not misconduct probability.",
                "Not validated on Pakistani mobile/police interactions.",
                "AIRTLab development clips may share actors with its training clips.",
                "No weapon, identity, gesture, audio or bribery classification.",
            ],
        },
    )
    shutil.make_archive(str(output), "zip", output)
    print(f"Exported {output}.zip. Held-out RWF-2000: {json.dumps(evaluation)}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rwf", required=True, help="Folder that contains the RWF-2000 clips")
    parser.add_argument("--airtlab", required=True, help="Folder with violent/ and non-violent/")
    parser.add_argument("--package", required=True, help="Unpacked folder made by training.pack_fight_retraining")
    parser.add_argument("--output", required=True)
    parser.add_argument("--version", default=VERSION)
    parser.add_argument("--candidates", nargs="+", default=list(CANDIDATES), choices=list(CANDIDATES))
    parser.add_argument("--epochs", type=int, help="Override for plumbing tests only")
    parser.add_argument("--samples", type=int, help="Clips per epoch; default is the training count")
    parser.add_argument("--batch-size", type=int, default=16)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--prepare-workers", type=int, default=4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--authorized-datasets", action="store_true")
    parser.add_argument("--smoke", action="store_true", help="CPU plumbing test with random weights; the server rejects the result")
    run(parser.parse_args())


if __name__ == "__main__":
    main()
