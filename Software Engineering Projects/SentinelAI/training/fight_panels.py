"""Score a fight model on local test panels that are never used to train or tune it.

Inputs are decoded once and cached, so every model sees identical frames.
"""

import argparse
import hashlib
import json
from pathlib import Path
import re
import tempfile

import cv2
import numpy as np

from sentinel_ml.video import PREPROCESS, read_clip, video_info, windows

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / ".local/datasets/exchange"
CACHE = ROOT / ".local/fight-panels"
UT_ACTIONS = ("handshake", "hug", "kick", "point", "punch", "push")
SBU_ACTIONS = {"01": "approach", "02": "depart", "03": "kick", "04": "push", "05": "handshake", "06": "hug", "07": "handover", "08": "punch"}
VIOLENT = {"kick", "punch", "push"}
SBU_TEST = {"04", "06"}


def frame_folder(folder):
    """Sixteen uniform frames from an SBU image sequence, prepared like read_clip."""
    files = sorted(Path(folder).glob("rgb_*.png"))
    frames = []
    for index in np.linspace(0, len(files) - 1, PREPROCESS["frames"]).round().astype(int):
        image = cv2.imread(str(files[index]))
        if image is None:
            raise ValueError("Unreadable SBU frame")
        frames.append(cv2.resize(cv2.cvtColor(image, cv2.COLOR_BGR2RGB), (171, 128), interpolation=cv2.INTER_LINEAR)[8:120, 29:141])
    value = np.stack(frames).astype(np.float32) / 255.0
    value = (value - np.array(PREPROCESS["mean"], np.float32)) / np.array(PREPROCESS["std"], np.float32)
    return np.ascontiguousarray(value.transpose(3, 0, 1, 2))


def as_served(path):
    """Every five-second window of the file the server would analyse.

    The server's preparation repairs broken timelines and turns sideways phone video upright.
    """
    from backend.pipeline import prepare_media

    def read(source):
        fps, count = video_info(source)
        return np.stack([read_clip(source, a, b) for a, b in windows(count / fps)])

    with tempfile.TemporaryDirectory() as folder:
        try:
            return read(prepare_media(Path(path), folder, 120))
        except (RuntimeError, OSError) as exc:
            raise ValueError(str(exc)) from exc


def inventory(panel):
    if panel == "ut":
        for path in sorted(DATA.glob("ut/rgb/segmented_set*/*.avi")):
            action = UT_ACTIONS[int(re.search(r"_(\d)\.avi$", path.name).group(1))]
            yield path, action, action in VIOLENT
    elif panel == "sbu":
        for path in sorted(DATA.glob("sbu/rgb/s*/[0-9][0-9]/*")):
            if set(re.findall(r"s(\d{2})", path.parts[-3])) == SBU_TEST:
                action = SBU_ACTIONS[path.parts[-2]]
                yield path, action, action in VIOLENT
    elif panel == "cornell":
        for path in sorted(DATA.glob("cornell/raw/*/P*/Kinect_*/*.mp4"))[::4]:
            yield path, "handover", False
    elif panel == "cap":
        for path in sorted(DATA.glob("cap/*.mp4")):
            yield path, "ordinary", False


def clips(panel):
    """Yield (name, action, violent, [windows]); unreadable files are reported, not hidden."""
    CACHE.mkdir(parents=True, exist_ok=True)
    for path, action, violent in inventory(panel):
        name = path.relative_to(DATA).as_posix()
        cached = CACHE / f"{panel}-{hashlib.sha256(name.encode()).hexdigest()[:16]}.npy"
        if not cached.is_file():
            try:
                if path.is_dir():
                    value = frame_folder(path)[None]
                else:
                    value = as_served(path)
            except ValueError as exc:
                yield name, action, violent, str(exc)
                continue
            np.save(cached, value.astype(np.float16))
        yield name, action, violent, np.load(cached).astype(np.float32)


def score(network, panel):
    import torch

    rows, unreadable = [], []
    with torch.inference_mode():
        for name, action, violent, value in clips(panel):
            if isinstance(value, str):
                unreadable.append({"name": name, "reason": value})
                continue
            result = network(torch.from_numpy(value)).softmax(1)[:, 1]
            rows.append({"name": name, "action": action, "violent": violent, "score": round(float(result.max()), 6)})
    return rows, unreadable


def summary(rows, threshold):
    result = {}
    for violent in (True, False):
        part = [r for r in rows if r["violent"] is violent]
        if part:
            result["caught" if violent else "false_alarms"] = [sum(r["score"] >= threshold for r in part), len(part)]
    result["by_action"] = {
        a: [sum(r["score"] >= threshold for r in rows if r["action"] == a), sum(r["action"] == a for r in rows)]
        for a in sorted({r["action"] for r in rows})
    }
    return result


def main():
    from sentinel_ml.bundle import load_network

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True)
    parser.add_argument("--panel", required=True, choices=["ut", "sbu", "cornell", "cap"])
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    import torch

    torch.set_num_threads(2)
    network, manifest = load_network(args.model)
    rows, unreadable = score(network, args.panel)
    result = {
        "schema": 1,
        "panel": args.panel,
        "version": manifest["version"],
        "sha256": manifest["sha256"],
        "threshold": manifest["threshold"],
        "summary": summary(rows, manifest["threshold"]),
        "unreadable": unreadable,
        "rows": rows,
    }
    Path(args.output).write_text(json.dumps(result, indent=1), encoding="utf-8")
    print(args.panel, json.dumps(result["summary"]), "unreadable", len(unreadable), flush=True)


if __name__ == "__main__":
    main()
