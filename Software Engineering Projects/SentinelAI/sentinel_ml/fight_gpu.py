"""Run the installed fight classifier on the laptop's integrated GPU.

The graph is the same trained full-precision network, converted once and kept
beside its bundle. It frees the CPU for the exchange classifier during live
analysis. Nothing is downloaded. Loading verifies the source weights, runtime
files, library version, device and a stored CPU reference; the caller falls
back to the original CPU network when any of these differ.
"""

import argparse
import json
from importlib.metadata import version
from pathlib import Path

import numpy as np

from .bundle import load_network, manifest_at
from .exchange_runtime import bounded_json, private_openvino, sha

PROFILE = "openvino-gpu-fp32-r3d18-v1"
CONFIG = {"PERFORMANCE_HINT": "LATENCY", "INFERENCE_PRECISION_HINT": "f32"}
SHAPE = [1, 3, 16, 112, 112]
FILES = {"fight.xml": 8 * 1024**2, "fight.bin": 160 * 1024**2}
# Largest accepted change in the fight score between the two runtimes.
TOLERANCE = 1e-3


def runtime_directory(bundle):
    return Path(bundle) / "gpu-runtime"


def probe():
    """Fixed input for detecting a changed driver, device or graph at load."""
    return np.random.default_rng(42).normal(0, 1, SHAPE).astype(np.float32)


def probability(logits):
    values = np.asarray(logits, dtype=np.float64)[0]
    values = np.exp(values - values.max())
    return float(values[1] / values.sum())


def receipt(bundle):
    root = runtime_directory(bundle).resolve()
    record = bounded_json(root / "runtime.json")
    source = manifest_at(bundle)
    if (
        record.get("schema") != 1
        or record.get("profile") != PROFILE
        or record.get("config") != CONFIG
        or record.get("source_sha256") != source["sha256"]
        or record.get("openvino") != version("openvino")
    ):
        raise ValueError("The GPU runtime does not match the installed fight model")
    checked = record.get("equivalence")
    if (
        not isinstance(checked, dict)
        or checked.get("decision_changes") != 0
        or not isinstance(checked.get("largest_score_difference"), float)
        or not 0 <= checked["largest_score_difference"] <= TOLERANCE
    ):
        raise ValueError("The GPU runtime requires measured agreement with the CPU model")
    for name, limit in FILES.items():
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit or sha(path) != record.get("files", {}).get(name):
            raise ValueError("GPU runtime artifact checksum or size mismatch")
    return record, source


class GPUFight:
    """Callable like the Torch network: normalized clip tensor in, logits out."""

    def __init__(self, bundle):
        record, self.manifest = receipt(bundle)
        root = runtime_directory(bundle)
        core = private_openvino().Core()
        if "GPU" not in core.available_devices or core.get_property("GPU", "FULL_DEVICE_NAME") != record["device"]:
            raise ValueError("The verified GPU is unavailable")
        graph = core.read_model(str(root / "fight.xml"), str(root / "fight.bin"))
        self._compile(core, graph)
        if abs(probability(self.logits(probe())) - record["probe_score"]) > TOLERANCE:
            raise ValueError("The GPU no longer reproduces the CPU reference")

    def _compile(self, core, graph):
        if len(graph.inputs) != 1 or list(graph.input().shape) != SHAPE or list(graph.output().shape) != [1, 2]:
            raise ValueError("Invalid fight graph shape")
        self.request = core.compile_model(graph, "GPU", CONFIG).create_infer_request()

    def logits(self, clip):
        if list(clip.shape) != SHAPE or clip.dtype != np.float32:
            raise ValueError("Expected one normalized 16-frame clip")
        value = self.request.infer({0: clip})[0].copy()
        if value.shape != (1, 2) or not np.isfinite(value).all():
            raise ValueError("Invalid GPU fight result")
        return value

    def __call__(self, clip):
        import torch

        return torch.from_numpy(self.logits(clip.detach().cpu().contiguous().numpy()))


def prepare(bundle, sources):
    """Convert the installed weights and measure agreement on local videos."""
    from .video import read_clip, video_info, windows

    root = runtime_directory(bundle)
    if root.exists():
        raise ValueError("Keep the existing GPU runtime; remove it deliberately before preparing another")
    ov = private_openvino()
    import torch

    torch.set_num_threads(2)
    network, manifest = load_network(bundle)
    graph = ov.convert_model(network, example_input=torch.zeros(SHAPE), input=SHAPE)
    core = ov.Core()
    if "GPU" not in core.available_devices:
        raise ValueError("OpenVINO found no GPU")
    gpu = object.__new__(GPUFight)
    gpu._compile(core, graph)
    rows, threshold = [], manifest["threshold"]
    with torch.inference_mode():

        def pair(clip):
            return probability(network(torch.from_numpy(clip)).numpy()), probability(gpu.logits(clip))

        for path in sources:
            fps, count = video_info(path)
            for start, end in windows(count / fps):
                cpu, other = pair(read_clip(path, start, end)[None])
                rows.append({"source": Path(path).name, "start": start, "cpu": cpu, "gpu": other})
        reference, observed = pair(probe())
    largest = max(abs(r["cpu"] - r["gpu"]) for r in rows)
    changes = sum((r["cpu"] >= threshold) != (r["gpu"] >= threshold) for r in rows)
    if largest > TOLERANCE or changes or abs(reference - observed) > TOLERANCE:
        raise ValueError(f"GPU scores differ from the CPU model: {largest}, {changes} decision changes")
    root.mkdir()
    ov.save_model(graph, str(root / "fight.xml"), compress_to_fp16=False)
    record = {
        "schema": 1,
        "profile": PROFILE,
        "config": CONFIG,
        "source_sha256": manifest["sha256"],
        "openvino": version("openvino"),
        "device": core.get_property("GPU", "FULL_DEVICE_NAME"),
        "driver": core.get_property("GPU", "GPU_DRIVER_VERSION")
        if "GPU_DRIVER_VERSION" in core.get_property("GPU", "SUPPORTED_PROPERTIES")
        else None,
        "files": {name: sha(root / name) for name in FILES},
        "probe_score": reference,
        "equivalence": {
            "windows": len(rows),
            "above_threshold": sum(r["cpu"] >= threshold for r in rows),
            "largest_score_difference": float(largest),
            "decision_changes": changes,
            "rows": rows,
        },
        "scope": "Same trained weights in full precision. Agreement with the CPU runtime, not detection accuracy.",
    }
    # Written last: an interrupted preparation has no receipt and stays unused.
    (root / "runtime.json").write_text(json.dumps(record, indent=2, allow_nan=False), encoding="utf-8")
    return record


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=prepare.__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    result = prepare(args.bundle, args.sources)
    print(json.dumps({k: v for k, v in result["equivalence"].items() if k != "rows"}), result["device"])
