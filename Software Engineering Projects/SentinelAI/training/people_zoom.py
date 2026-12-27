"""Feasibility check: crop to the people before the fight model looks.

One fixed setting, described in evaluation/visual-training/people-zoom-protocol-20261223.md.
Run: python -m training.people_zoom --panel ut --output FILE MODEL_DIRECTORY [MODEL_DIRECTORY ...]
"""

import argparse
import json
from pathlib import Path
import tempfile
import time

import cv2
import numpy as np

from sentinel_ml.video import PREPROCESS, windows
from training.fight_panels import DATA, inventory, summary

LOOK_AT = (0, 4, 8, 12, 15)
MARGIN = 0.25
SMALLEST = 0.4
SHAPE = 171 / 128


def crop_for(boxes, width, height):
    """Pixel crop around every person box (0-1 coordinates), or the whole frame when there are none."""
    if not boxes:
        return 0, 0, width, height
    boxes = np.asarray(boxes, float) * [width, height, width, height]
    left, top, right, bottom = *boxes[:, :2].min(0), *boxes[:, 2:].max(0)
    x, y = (left + right) / 2, (top + bottom) / 2
    w = max((right - left) * (1 + 2 * MARGIN), SMALLEST * width)
    h = max((bottom - top) * (1 + 2 * MARGIN), SMALLEST * height)
    w, h = min(width, max(w, h * SHAPE)), min(height, max(h, w / SHAPE))
    left, top = min(max(0, x - w / 2), width - w), min(max(0, y - h / 2), height - h)
    return round(left), round(top), round(left + w), round(top + h)


def tensor(frames, crop=None):
    result = []
    for frame in frames:
        if crop:
            frame = frame[crop[1] : crop[3], crop[0] : crop[2]]
        rgb = cv2.resize(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB), (171, 128), interpolation=cv2.INTER_LINEAR)
        result.append(rgb[8:120, 29:141])
    value = (np.stack(result).astype(np.float32) / 255 - PREPROCESS["mean"]) / PREPROCESS["std"]
    return np.ascontiguousarray(value.transpose(3, 0, 1, 2)).astype(np.float32)


def sampled(path):
    """The 16 sampled frames of every five-second window, upright and at most 640 pixels wide."""
    if path.is_dir():
        files = sorted(path.glob("rgb_*.png"))
        yield [cv2.imread(str(files[i])) for i in np.linspace(0, len(files) - 1, 16).round().astype(int)]
        return
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    capture.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
    fps, count = capture.get(cv2.CAP_PROP_FPS), int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    wanted = [
        np.linspace(min(count - 1, int(a * fps)), min(count - 1, max(0, int(np.ceil(b * fps)) - 1)), 16).round().astype(int)
        for a, b in windows(count / fps)
    ]
    needed, kept, index = set(np.concatenate(wanted).tolist()), {}, 0
    while index < count and capture.grab():
        if index in needed:
            frame = capture.retrieve()[1]
            scale = min(1, 640 / max(frame.shape[:2]))
            kept[index] = cv2.resize(frame, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA) if scale < 1 else frame
        index += 1
    capture.release()
    for group in wanted:
        if all(i in kept for i in group):
            yield [kept[i] for i in group]


def main():
    from backend.pipeline import prepare_media
    from backend.visual_exchange import load_person_detector
    from sentinel_ml.bundle import load_network
    import torch

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("models", nargs="+")
    parser.add_argument("--panel", required=True, choices=["ut", "sbu", "cap"])
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    detector, _ = load_person_detector(".local/models/yolo26n-evaluation/yolo26n.pt")
    networks = [load_network(m) for m in args.models]
    torch.set_num_threads(4)
    rows, started = {(m["version"], z): [] for _, m in networks for z in ("whole", "zoom")}, time.time()
    without_people = total = 0
    with torch.inference_mode(), tempfile.TemporaryDirectory() as folder:
        for path, action, violent in inventory(args.panel):
            source = prepare_media(path, folder, 120) if args.panel == "ut" else path
            whole, zoom = [], []
            for frames in sampled(Path(source)):
                height, width = frames[0].shape[:2]
                found = detector.predict(
                    [frames[i] for i in LOOK_AT], imgsz=480, device="cpu", classes=[0], conf=0.35, max_det=12, verbose=False
                )
                boxes = [b for result in found for b in result.boxes.xyxyn.tolist()]
                total, without_people = total + 1, without_people + (not boxes)
                whole.append(tensor(frames))
                zoom.append(tensor(frames, crop_for(boxes, width, height)))
            for network, manifest in networks:
                for name, value in (("whole", whole), ("zoom", zoom)):
                    score = float(network(torch.from_numpy(np.stack(value))).softmax(1)[:, 1].max())
                    rows[manifest["version"], name].append(
                        {"name": path.relative_to(DATA).as_posix(), "action": action, "violent": violent, "score": round(score, 6)}
                    )
    result = {"panel": args.panel, "windows": total, "windows_without_people": without_people, "seconds": round(time.time() - started)}
    for _, manifest in networks:
        for name in ("whole", "zoom"):
            part = rows[manifest["version"], name]
            result[f"{manifest['version']} {name}"] = {"summary": summary(part, manifest["threshold"]), "rows": part}
            print(args.panel, manifest["version"], name, json.dumps(result[f"{manifest['version']} {name}"]["summary"]), flush=True)
    print("windows", total, "without people", without_people, "seconds", result["seconds"], flush=True)
    Path(args.output).write_text(json.dumps(result, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
