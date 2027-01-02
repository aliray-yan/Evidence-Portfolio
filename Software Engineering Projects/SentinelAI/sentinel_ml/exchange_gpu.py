"""Run the handover model's picture encoder on the laptop's integrated GPU.

Same trained full-precision weights, converted once and kept beside the bundle.
Several cameras share one encoder, and on the CPU it cannot keep up with two.
Loading verifies the source weights, runtime files, library version, device and
a stored CPU reference. The original CPU encoder stays loaded: it takes over
for good if the GPU is refused, fails, or returns an unusable result.
"""

import argparse
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path

import numpy as np
import torch

from .exchange_bundle import load, validate_assets
from .exchange_runtime import bounded_json, private_openvino, sha

log = logging.getLogger(__name__)

PROFILE = "openvino-gpu-fp32-dino-v1"
CONFIG = {"PERFORMANCE_HINT": "LATENCY", "INFERENCE_PRECISION_HINT": "f32"}
SHAPE = [1, 3, 224, 224]
FILES = {"encoder.xml": 8 * 1024**2, "encoder.bin": 96 * 1024**2}
# Largest accepted change in one feature value (they reach about 18) and in the handover score.
FEATURE_TOLERANCE, SCORE_TOLERANCE = 1e-3, 1e-3


def runtime_directory(bundle):
    return Path(bundle) / "gpu-runtime"


def probe():
    """Fixed input for detecting a changed driver, device or graph at load."""
    return np.random.default_rng(42).normal(0, 1, SHAPE).astype(np.float32)


def compiled(core, graph, cache):
    if len(graph.inputs) != 1 or list(graph.input().shape) != SHAPE or list(graph.output().shape) != [1, 768]:
        raise ValueError("Invalid handover encoder graph shape")
    # Compiling takes about half a minute; the cache makes later starts quick.
    return core.compile_model(graph, "GPU", {**CONFIG, "CACHE_DIR": str(cache)}).create_infer_request()


def run(request, frames):
    """One picture at a time: larger batches were slower on this device."""
    values = np.concatenate([request.infer({0: frame[None]})[0].copy() for frame in frames])
    if values.shape != (len(frames), 768) or not np.isfinite(values).all():
        raise ValueError("Invalid GPU encoder result")
    return values


def receipt(bundle):
    root = runtime_directory(bundle).resolve()
    record = bounded_json(root / "runtime.json", maximum=8 * 1024**2)
    checked = record.get("equivalence")
    if (
        record.get("schema") != 1
        or record.get("profile") != PROFILE
        or record.get("config") != CONFIG
        or record.get("source_manifest_sha256") != sha(Path(bundle) / "manifest.json")
        or record.get("openvino") != version("openvino")
    ):
        raise ValueError("The GPU runtime does not match the installed handover model")
    if (
        not isinstance(checked, dict)
        or checked.get("decision_changes") != 0
        or not 0 <= checked.get("largest_feature_difference", -1) <= FEATURE_TOLERANCE
        or not 0 <= checked.get("largest_score_difference", -1) <= SCORE_TOLERANCE
    ):
        raise ValueError("The GPU runtime requires measured agreement with the CPU model")
    for name, limit in FILES.items():
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > limit or sha(path) != record.get("files", {}).get(name):
            raise ValueError("GPU runtime artifact checksum or size mismatch")
    return record


class GPUEncoder:
    """Callable like the Torch encoder: normalized pictures in, one feature row per picture out."""

    def __init__(self, bundle, cpu):
        record, root = receipt(bundle), runtime_directory(bundle)
        core = private_openvino().Core()
        if "GPU" not in core.available_devices or core.get_property("GPU", "FULL_DEVICE_NAME") != record["device"]:
            raise ValueError("The verified GPU is unavailable")
        graph = core.read_model(str(root / "encoder.xml"), str(root / "encoder.bin"))
        self.cpu, self.request = cpu, compiled(core, graph, root / "cache")
        example = probe()
        if np.abs(run(self.request, example) - cpu(torch.from_numpy(example)).numpy()).max() > FEATURE_TOLERANCE:
            raise ValueError("The GPU no longer reproduces the CPU model")

    def __call__(self, frames):
        if self.request is not None:
            try:
                return torch.from_numpy(run(self.request, frames.detach().cpu().contiguous().numpy()))
            except Exception as exc:
                log.warning("GPU handover inference failed, continuing on the CPU: %s", exc)
                self.request = None
        return self.cpu(frames)


def with_gpu(bundle, encoder):
    """The verified GPU encoder when it was prepared for this bundle; otherwise the encoder given."""
    if os.environ.get("SENTINEL_EXCHANGE_GPU", "1") != "1" or not (runtime_directory(bundle) / "runtime.json").is_file():
        return encoder
    try:
        with torch.inference_mode():
            return GPUEncoder(bundle, encoder)
    except Exception as exc:
        log.warning("GPU handover runtime not used, continuing on the CPU: %s", exc)
        return encoder


def prepare(bundle, sources):
    """Convert the installed weights and measure agreement on local videos."""
    import cv2

    root = runtime_directory(bundle)
    if root.exists():
        raise ValueError("Keep the existing GPU runtime; remove it deliberately before preparing another")
    ov = private_openvino()
    torch.set_num_threads(2)
    validate_assets(bundle)
    encoder, head, manifest = load(bundle, research=True)
    from .exchange_profiles import profile

    preprocess, frames, hz = profile(manifest["contract"]["architecture"]).preprocess, manifest["contract"]["frames"], 4
    graph = ov.convert_model(encoder, example_input=torch.zeros(SHAPE), input=SHAPE)
    core = ov.Core()
    if "GPU" not in core.available_devices:
        raise ValueError("OpenVINO found no GPU")
    root.mkdir()
    request = compiled(core, graph, root / "cache")
    rows, largest = [], float(np.abs(run(request, probe()) - encoder(torch.from_numpy(probe())).detach().numpy()).max())
    with torch.inference_mode():
        for path in sources:
            cap, cpu, gpu, at = cv2.VideoCapture(str(path)), [], [], 0
            step = cap.get(cv2.CAP_PROP_FPS) / hz
            while cap.grab():
                if at >= len(cpu) * step:
                    picture = preprocess(cv2.cvtColor(cap.retrieve()[1], cv2.COLOR_BGR2RGB)).unsqueeze(0)
                    cpu.append(encoder(picture)[0])
                    gpu.append(torch.from_numpy(run(request, picture.numpy()))[0])
                    largest = max(largest, float((cpu[-1] - gpu[-1]).abs().max()))
                at += 1
            cap.release()
            for i in range(len(cpu) - frames + 1):
                scores = [float(head(torch.stack(f[i : i + frames]).unsqueeze(0)).softmax(1)[0, 1]) for f in (cpu, gpu)]
                rows.append({"source": Path(path).name, "sample": i, "cpu": scores[0], "gpu": scores[1]})
    difference = max(abs(r["cpu"] - r["gpu"]) for r in rows)
    changes = sum((r["cpu"] >= manifest["threshold"]) != (r["gpu"] >= manifest["threshold"]) for r in rows)
    result = {
        "windows": len(rows),
        "above_threshold": sum(r["cpu"] >= manifest["threshold"] for r in rows),
        "largest_feature_difference": largest,
        "largest_score_difference": difference,
        "decision_changes": changes,
    }
    if largest > FEATURE_TOLERANCE or difference > SCORE_TOLERANCE or changes:
        raise ValueError(f"GPU results differ from the CPU model: {result}")
    ov.save_model(graph, str(root / "encoder.xml"), compress_to_fp16=False)
    record = {
        "schema": 1,
        "profile": PROFILE,
        "config": CONFIG,
        "source_manifest_sha256": sha(Path(bundle) / "manifest.json"),
        "openvino": version("openvino"),
        "device": core.get_property("GPU", "FULL_DEVICE_NAME"),
        "files": {name: sha(root / name) for name in FILES},
        "equivalence": {**result, "rows": rows},
        "scope": "Same trained weights in full precision. Agreement with the CPU model, not detection accuracy.",
    }
    # Written last: an interrupted preparation has no receipt and stays unused.
    (root / "runtime.json").write_text(json.dumps(record, indent=2, allow_nan=False), encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=prepare.__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("sources", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps(prepare(args.bundle, args.sources)))
