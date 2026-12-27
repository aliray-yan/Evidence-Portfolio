"""Writes kaggle_detector.ipynb, with improve_detector.py embedded so it is
the only file to upload. Rerun after editing improve_detector.py."""

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent

INTRO = """# SkinVision AI: retrain the spot detector

Before running, in the panel on the right:

1. **Add input**: the same acne detection dataset the current model was trained on (YOLO format, with `images` and `labels` folders).
2. **Add input**: upload the current `backend/app/ml_models/detector/best.pt` as a private dataset, so the new models have something to beat.
3. **Accelerator**: a GPU. **Internet**: on.

Then choose *Save Version, Save & Run All*. It takes up to about 9 hours and keeps running with the tab closed. When it finishes, download `best.pt` and `detector_report.json` from the Output tab."""

RUN = """from pathlib import Path

inputs = Path("/kaggle/input")
label_dirs = [p for p in inputs.rglob("labels") if p.is_dir()]
assert label_dirs, "Add the detection dataset as an input first (step 1)."
# The folder that holds the dataset's .yaml, searching upwards from its labels.
dataset = next(
    (d for d in label_dirs[0].parents if d != inputs and inputs in d.parents and list(d.glob("*.yaml"))),
    label_dirs[0].parent,
)
current = next(iter(sorted(inputs.rglob("best.pt"))), None)
print("Dataset:", dataset)
print("Current model:", current or "not added, so the new models won't be compared with it")
extra = f'--current "{current}"' if current else ""
!python improve_detector.py --dataset "{dataset}" --output-dir /kaggle/working/detector {extra}"""

RESULT = """import shutil
print(open("/kaggle/working/detector/detector_report.json").read())
for name in ("best.pt", "detector_report.json"):
    source = Path("/kaggle/working/detector") / name
    if source.exists():
        shutil.copy(source, "/kaggle/working/")"""


def cell(kind: str, source: str) -> dict:
    base = {"cell_type": kind, "metadata": {}, "source": source.splitlines(keepends=True)}
    return base if kind == "markdown" else {**base, "execution_count": None, "outputs": []}


script = (HERE / "improve_detector.py").read_text(encoding="utf-8")
notebook = {
    "nbformat": 4,
    "nbformat_minor": 4,
    "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"}},
    "cells": [
        cell("markdown", INTRO),
        cell("code", "!pip install -q ultralytics"),
        cell("code", "%%writefile improve_detector.py\n" + script),
        cell("code", RUN),
        cell("code", RESULT),
    ],
}
(HERE / "kaggle_detector.ipynb").write_text(json.dumps(notebook, indent=1), encoding="utf-8")
