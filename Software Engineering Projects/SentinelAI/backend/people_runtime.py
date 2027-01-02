"""A faster processor version of the person finder for the live handover check.

Same trained full-precision weights, converted once for 16:9 pictures held either
way and kept beside the model. Picture preparation and box selection stay the
library's own code. Loading verifies the weights, files, library versions, device
and a stored agreement check. Any other picture shape uses the original network,
and so does everything after a failure. The integrated GPU was rejected: it now
and then gave a different answer for the same picture.
Rule and results: evaluation/streaming/people-runtime-protocol-20261231.md
"""

import argparse
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path

import cv2
import numpy as np
import torch

from sentinel_ml.exchange_runtime import CPU_CONFIG, bounded_json, private_openvino, sha

log = logging.getLogger(__name__)

PROFILE = "openvino-cpu-fp32-yolo26n-v1"
SHAPES = {"sideways": (1, 3, 288, 480), "upright": (1, 3, 480, 288)}
OUTPUT = (1, 84, 2835)
FILES = {f"{name}.{kind}": limit for name in SHAPES for kind, limit in (("xml", 8 * 1024**2), ("bin", 32 * 1024**2))}
# Largest accepted change in a box edge (share of the picture) and in a score.
BOX_TOLERANCE, SCORE_TOLERANCE = 0.002, 0.005
MIN_PICTURES, REPEATS = 500, 1000


def runtime_directory(model):
    return Path(model).parent / "cpu-runtime"


def probe(shape):
    """Fixed input for detecting a changed library, device or graph at load."""
    return np.random.default_rng(42).random(shape, dtype=np.float32)


def compiled(core, graph, shape):
    if len(graph.inputs) != 1 or tuple(graph.input().shape) != shape or tuple(graph.output(0).shape) != OUTPUT:
        raise ValueError("Invalid person finder graph shape")
    return core.compile_model(graph, "CPU", CPU_CONFIG).create_infer_request()


def run(request, picture):
    values = request.infer({0: picture})[0].copy()
    if values.shape != OUTPUT or not np.isfinite(values).all():
        raise ValueError("Invalid person finder result")
    return values


def close_enough(values, expected):
    """Raw output: box centre and size in pixels, then one score per class."""
    gap = np.abs(values - expected)[0]
    return gap[:4].max() <= BOX_TOLERANCE * 480 and gap[4:].max() <= SCORE_TOLERANCE


def receipt(model):
    root = runtime_directory(model).resolve()
    record = bounded_json(root / "runtime.json")
    checked = record.get("agreement")
    if (
        record.get("schema") != 1
        or record.get("profile") != PROFILE
        or record.get("config") != CPU_CONFIG
        or record.get("source_sha256") != sha(model)
        or record.get("openvino") != version("openvino")
        or record.get("ultralytics") != version("ultralytics")
    ):
        raise ValueError("The converted runtime does not match the installed person finder")
    if (
        not isinstance(checked, dict)
        or checked.get("pictures", 0) < MIN_PICTURES
        or checked.get("different_number_of_people") != 0
        or checked.get("different_repeats") != 0
        or not 0 <= checked.get("largest_box_difference", -1) <= BOX_TOLERANCE
        or not 0 <= checked.get("largest_score_difference", -1) <= SCORE_TOLERANCE
    ):
        raise ValueError("The converted runtime requires measured agreement with the original")
    for name, limit in FILES.items():
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit or sha(path) != record.get("files", {}).get(name):
            raise ValueError("Runtime artifact checksum or size mismatch")
    return record


class ConvertedForward:
    """Takes the place of the network inside the library's predictor."""

    def __init__(self, original, requests):
        self.original, self.requests = original, requests

    def __call__(self, pictures, **options):
        request = self.requests.get(tuple(pictures.shape))
        if request is not None:
            try:
                return torch.from_numpy(run(request, pictures.detach().cpu().contiguous().numpy()))
            except Exception as exc:
                log.warning("Converted person finder failed, continuing with the original: %s", exc)
                self.requests = {}
        return self.original(pictures, **options)


def backend_of(finder):
    """The library builds its network on first use."""
    finder.find(np.zeros((360, 640, 3), np.uint8))
    return finder.detector.predictor.model.backend


def original_output(forward, picture):
    with torch.inference_mode():
        value = forward(torch.from_numpy(picture))
    return (value[0] if isinstance(value, (list, tuple)) else value).numpy()


def use_runtime(finder, model):
    """Use the verified conversion when one was prepared; otherwise leave it unchanged."""
    if os.environ.get("SENTINEL_PEOPLE_RUNTIME", "1") != "1" or not (runtime_directory(model) / "runtime.json").is_file():
        return False
    try:
        record, root = receipt(model), runtime_directory(model)
        core = private_openvino().Core()
        if core.get_property("CPU", "FULL_DEVICE_NAME") != record["device"]:
            raise ValueError("The conversion was checked on another processor")
        backend, requests = backend_of(finder), {}
        for name, shape in SHAPES.items():
            graph = core.read_model(str(root / f"{name}.xml"), str(root / f"{name}.bin"))
            requests[shape] = compiled(core, graph, shape)
            if not close_enough(run(requests[shape], probe(shape)), original_output(backend.forward, probe(shape))):
                raise ValueError("The conversion no longer reproduces the original")
        backend.forward = ConvertedForward(backend.forward, requests)
        return True
    except Exception as exc:
        log.warning("Converted person finder not used, continuing with the original: %s", exc)
        return False


def pictures(path, count=60):
    """Evenly spaced pictures of one video, as filmed and cut to the other 16:9 direction."""
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    total = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
    wanted = set(np.linspace(0, total - 1, min(count, total)).round().astype(int).tolist())
    try:
        for index in range(total):
            if not capture.grab():
                return
            if index in wanted:
                ok, bgr = capture.retrieve()
                if not ok:
                    return
                height, width = bgr.shape[:2]
                for wide, high in ((16, 9), (9, 16)):
                    scale = min(width / wide, height / high)
                    w, h = int(wide * scale), int(high * scale)
                    left, top = (width - w) // 2, (height - h) // 2
                    yield cv2.resize(bgr[top : top + h, left : left + w], (40 * wide, 40 * high), interpolation=cv2.INTER_AREA)
    finally:
        capture.release()


def prepare(model, sources):
    """Convert the installed weights and measure agreement on local videos."""
    from .people import PeopleFinder

    root = runtime_directory(model)
    if root.exists():
        raise ValueError("Keep the existing runtime; remove it deliberately before preparing another")
    ov = private_openvino()
    finder = PeopleFinder(model)
    backend = backend_of(finder)
    core = ov.Core()

    class Boxes(torch.nn.Module):
        def __init__(self):
            super().__init__()
            self.network = backend.model

        def forward(self, picture):
            return self.network(picture)[0]

    graphs = {}
    for name, shape in SHAPES.items():
        example, network = torch.from_numpy(probe(shape)), Boxes().eval()
        with torch.no_grad():
            network(example)  # The network stores its grid for this picture size before it is traced.
            traced = torch.jit.trace(network, example, check_trace=False)
        graphs[name] = ov.convert_model(traced, example_input=example, input=list(shape))
    root.mkdir()
    original = backend.forward
    converted = ConvertedForward(original, {shape: compiled(core, graphs[name], shape) for name, shape in SHAPES.items()})
    seen = people = changed = 0
    box = score = 0.0
    for path in sources:
        for bgr in pictures(path):
            backend.forward = original
            expected = finder.find(bgr)
            backend.forward = converted
            found = finder.find(bgr)
            seen, people = seen + 1, people + len(expected)
            if len(found) != len(expected):
                changed += 1
                continue
            for a, b in zip(expected, found, strict=True):
                box = max(box, *(abs(x - y) for x, y in zip(a["xyxy"], b["xyxy"], strict=True)))
                score = max(score, abs(a["score"] - b["score"]))
    examples = [probe(shape) for shape in SHAPES.values()]
    first = [run(converted.requests[x.shape], x) for x in examples]
    unlike = sum(not np.array_equal(run(converted.requests[examples[i % 2].shape], examples[i % 2]), first[i % 2]) for i in range(REPEATS))
    result = {
        "pictures": seen,
        "people": people,
        "different_number_of_people": changed,
        "different_repeats": unlike,
        "largest_box_difference": round(box, 4),
        "largest_score_difference": round(score, 4),
    }
    if len(converted.requests) != len(SHAPES) or seen < MIN_PICTURES or changed or unlike or box > BOX_TOLERANCE or score > SCORE_TOLERANCE:
        raise ValueError(f"Converted results differ from the original: {result}")
    for name, graph in graphs.items():
        ov.save_model(graph, str(root / f"{name}.xml"), compress_to_fp16=False)
    record = {
        "schema": 1,
        "profile": PROFILE,
        "config": CPU_CONFIG,
        "source_sha256": sha(model),
        "openvino": version("openvino"),
        "ultralytics": version("ultralytics"),
        "device": core.get_property("CPU", "FULL_DEVICE_NAME"),
        "files": {name: sha(root / name) for name in FILES},
        "agreement": result,
        "scope": "Same trained weights in full precision. Agreement with the original network, not detection accuracy.",
    }
    # Written last: an interrupted preparation has no receipt and stays unused.
    (root / "runtime.json").write_text(json.dumps(record, indent=2, allow_nan=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=prepare.__doc__)
    parser.add_argument("model", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(prepare(args.model, args.sources)))
