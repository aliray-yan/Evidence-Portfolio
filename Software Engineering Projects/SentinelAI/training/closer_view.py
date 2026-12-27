"""Compare the handover model on the whole picture and on an automatic closer view.

The rule, options and pass marks are in evaluation/visual-training/closer-view-protocol-20261224.md.
Run each shard, then summarise:
    python -m training.closer_view score --stage development --shard 0/2
    python -m training.closer_view report --stage development
"""

import argparse
from collections import deque
import json
from pathlib import Path

import cv2
import numpy as np

from backend.closer_view import LOOK_AT, CloserExchange, closest_pair, crop_for
from sentinel_ml.exchange_bundle import ResearchExchange

ACTIVE = Path(".local/models/exchange-reviewed-9dcdef5530fa")
PERSON_MODEL = ".local/models/yolo26n-evaluation/yolo26n.pt"
WORK = Path(".local/closer-view")
RESULTS = Path("evaluation/visual-training")
PARTS = {"upper": (0.0, 0.75), "middle": (0.12, 0.90)}
CUTOFFS = (0.6, 0.7, 0.8, 0.9)
WHOLE_CUTOFF = 0.6
NEW_CAMERAS = {"emaro", "emaro_repeat", "meva", "challenge"}


def clips(stage):
    from . import exchange_action_study as study
    from .emaro_data import inventory as emaro

    rows = study.inventory()
    if stage == "development":
        return [r for r in rows if r["split"] == "dev" or r["split"] == "train" and r["dataset"] in ("emaro", "meva")]
    repeat = [{**r, "dataset": "emaro_repeat"} for r in emaro(study.ROOT, manifest=study.FRESH)]
    return [r for r in rows if r["split"] == "test"] + repeat


class Scorer:
    def __init__(self):
        import torch
        from backend.people import PeopleFinder

        torch.set_num_threads(2)
        cv2.setNumThreads(1)
        self.torch, self.model = torch, ResearchExchange(ACTIVE)
        self.people = PeopleFinder(PERSON_MODEL)

    def view(self, frames, crop=None):
        if crop:
            left, top, right, bottom = crop
            frames = [f[top:bottom, left:right] for f in frames]
        with self.torch.inference_mode():
            batch = self.torch.stack([self.model.spec.preprocess(np.ascontiguousarray(f)) for f in frames])
            return float(self.model.head(self.model.encoder(batch).unsqueeze(0)).softmax(1)[0, 1])

    def pair(self, rgb):
        height, width = rgb.shape[:2]
        found = self.people.find(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        return closest_pair([np.array(p["xyxy"]) * [width, height, width, height] for p in found])

    def window(self, frames):
        height, width = frames[0].shape[:2]
        pairs = [self.pair(frames[i]) for i in LOOK_AT]
        result = {"whole": self.view(frames)}
        for part in PARTS:
            crop = crop_for(pairs, width, height, PARTS[part])
            result[part] = self.view(frames, crop) if crop else None
            result[part + "_crop"] = crop
        return result


def rows_file(stage, shard):
    return WORK / f"{stage}-{shard.replace('/', 'of')}.jsonl"


def score(stage, shard):
    from .exchange_action_study import ROOT
    from .exchange_data import load_rgb

    if stage == "test" and not (RESULTS / "closer-view-development-20261224.json").exists():
        raise SystemExit("Choose the option on development clips first")
    index, total = map(int, shard.split("/"))
    WORK.mkdir(parents=True, exist_ok=True)
    output = rows_file(stage, shard)
    done = {json.loads(line)["id"] for line in output.read_text().splitlines()} if output.exists() else set()
    rows = [r for r in clips(stage)[index::total] if r["dataset"] + r["id"] not in done]
    scorer = Scorer()
    with output.open("a", encoding="utf-8") as file:
        for row in rows:
            result = scorer.window(load_rgb(ROOT, row))
            file.write(json.dumps({"id": row["dataset"] + row["id"], "source": row["dataset"], "label": row["label"], **result}) + "\n")
            file.flush()
    print(f"{stage} {shard}: {len(done) + len(rows)} windows scored")


def flagged(row, option):
    part, use, cutoff = option
    whole = row["whole"] >= WHOLE_CUTOFF
    if option == ("whole", "", 0) or row[part] is None:
        return whole
    closer = row[part] >= cutoff
    return closer or whole if use == "either" else closer


def counts(rows, option):
    result = {}
    for source in sorted({r["source"] for r in rows}):
        part = [r for r in rows if r["source"] == source]
        for label, name in ((1, "caught"), (0, "false_flags")):
            chosen = [r for r in part if r["label"] == label]
            if chosen:
                result.setdefault(source, {})[name] = [sum(flagged(r, option) for r in chosen), len(chosen)]
    return result


def total(table, name, sources=None):
    return [sum(v[name][i] for s, v in table.items() if name in v and (sources is None or s in sources)) for i in (0, 1)]


def report(stage):
    rows = [json.loads(line) for file in sorted(WORK.glob(f"{stage}-*.jsonl")) for line in file.read_text().splitlines()]
    expected = {r["dataset"] + r["id"] for r in clips(stage)}
    if {r["id"] for r in rows} != expected or len(rows) != len(expected):
        raise SystemExit(f"Scored {len(rows)} of {len(expected)} windows")
    base = ("whole", "", 0)
    result = {
        "stage": stage,
        "windows": len(rows),
        "with_closer_view": sum(r["upper"] is not None for r in rows),
        "whole": counts(rows, base),
    }
    if stage == "development":
        table = []
        for option in [(p, u, c) for p in PARTS for u in ("replace", "either") for c in CUTOFFS]:
            value = counts(rows, option)
            false, ordinary = total(value, "false_flags")
            recall = float(np.mean([v["caught"][0] / v["caught"][1] for v in value.values() if "caught" in v]))
            allowed = false / ordinary <= total(result["whole"], "false_flags")[0] / ordinary + 0.03
            table.append(
                {
                    "option": option,
                    "allowed": allowed,
                    "average_caught": round(recall, 4),
                    "false_flags": [false, ordinary],
                    "by_source": value,
                }
            )
        ranked = sorted((t for t in table if t["allowed"]), key=lambda t: (-t["average_caught"], t["false_flags"][0], -t["option"][2]))
        result |= {"chosen": ranked[0]["option"] if ranked else None, "options": table}
    else:
        option = tuple(json.loads((RESULTS / "closer-view-development-20261224.json").read_text())["chosen"])
        value = counts(rows, option)
        old = result["whole"]
        result |= {
            "option": option,
            "closer": value,
            "marks": {
                "new_camera_handovers_gained": total(value, "caught", NEW_CAMERAS)[0] - total(old, "caught", NEW_CAMERAS)[0],
                "familiar_handovers_lost": total(old, "caught", {"cornell", "sbu"})[0] - total(value, "caught", {"cornell", "sbu"})[0],
                "extra_false_flags": total(value, "false_flags")[0] - total(old, "false_flags")[0],
            },
        }
    result["scores"] = [{k: round(v, 4) if isinstance(v, float) else v for k, v in r.items()} for r in rows]
    output = RESULTS / f"closer-view-{stage}-20261224.json"
    if output.exists():
        raise SystemExit(f"{output} already exists")
    output.write_text(json.dumps(result, indent=1) + "\n", encoding="utf-8")
    for key, item in result.items():
        if key == "options":
            for t in item:
                print(
                    *t["option"],
                    "allowed" if t["allowed"] else "too many false",
                    t["average_caught"],
                    t["false_flags"],
                    {s: v.get("caught") for s, v in t["by_source"].items()},
                )
        elif key != "scores":
            print(key, item)


def videos(stage, shard):
    """Whole-picture and closer-view alerts on complete videos, through the application's own code."""
    from .exchange_action_study import ROOT

    index, total = map(int, shard.split("/"))
    files = sorted(ROOT.glob("cap/*.mp4")) if stage == "test" else sorted(ROOT.glob("emaro/pair[1-7]-*.m4v"))
    WORK.mkdir(parents=True, exist_ok=True)
    output = rows_file("videos-" + stage, shard)
    done = {json.loads(line)["video"] for line in output.read_text().splitlines()} if output.exists() else set()
    closer = CloserExchange(ACTIVE, ACTIVE / "runtime", PERSON_MODEL)
    plain = object.__new__(ResearchExchange)
    plain.__dict__ = {**closer.__dict__, "frames": deque(maxlen=closer.frames.maxlen)}
    with output.open("a", encoding="utf-8") as file:
        for path in files[index::total]:
            if path.name in done:
                continue
            row = {"video": path.name, "whole": None}
            predictions = closer.analyze(path)
            row["closer"] = [round(p["score"], 4) for p in predictions]
            row["closer_seconds"] = [round(p["inference_seconds"], 3) for p in predictions]
            if any(p["flagged"] for p in predictions):
                plain.reset()
                row["whole"] = [round(p["score"], 4) for p in plain.analyze(path)]
            file.write(json.dumps(row) + "\n")
            file.flush()
    print(f"videos {stage} {shard}: done")


def video_report(stage):
    rows = [json.loads(line) for f in sorted(WORK.glob(f"videos-{stage}-*.jsonl")) for line in f.read_text().splitlines()]
    flagged_by = {name: {r["video"] for r in rows if max(r[name] or [0]) >= WHOLE_CUTOFF} for name in ("whole", "closer")}
    result = {
        "stage": stage,
        "videos": len(rows),
        "windows": sum(len(r["closer"]) for r in rows),
        "closer_view_alerts": sorted(flagged_by["closer"]),
        "of_these_also_flagged_by_whole_picture": sorted(flagged_by["whole"]),
        "extra_videos_with_alert": len(flagged_by["closer"] - flagged_by["whole"]),
    }
    times = [s for r in rows for s in r["closer_seconds"]]
    result["closer_seconds_per_sample"] = {"median": float(np.median(times)), "p95": round(float(np.percentile(times, 95)), 3)}
    print(json.dumps(result, indent=1))
    result["scores"] = [{k: v for k, v in r.items() if k != "closer_seconds"} for r in rows]
    output = RESULTS / f"closer-view-videos-{stage}-20261224.json"
    if output.exists():
        raise SystemExit(f"{output} already exists")
    output.write_text(json.dumps(result) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["score", "report", "videos", "video-report"])
    parser.add_argument("--stage", choices=["development", "test"], required=True)
    parser.add_argument("--shard", default="0/1")
    args = parser.parse_args()
    if args.action in ("score", "videos"):
        {"score": score, "videos": videos}[args.action](args.stage, args.shard)
    else:
        {"report": report, "video-report": video_report}[args.action](args.stage)


if __name__ == "__main__":
    main()
