"""Evaluate a frozen model against pre-labeled, hash-locked new video controls.

No training, threshold selection or application activation occurs here.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import time

from sentinel_ml.exchange_bundle import ResearchExchange
from .exchange_sources import digest


def evaluate(bundle, manifest_path, media, output, runtime=None):
    if output.exists():
        raise ValueError('Preserve previous results; choose a new output path')
    manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
    if manifest.get('schema') != 1 or manifest.get('labels_frozen_before_inference') is not True:
        raise ValueError('Freeze and inspect labels before inference')
    controls = manifest['controls']
    if not controls or len({row['id'] for row in controls}) != len(controls):
        raise ValueError('Controls must have distinct IDs')
    # Validate the entire set before loading weights or making predictions.
    paths = []
    for row in controls:
        name = row['file']
        if Path(name).name != name or not name.endswith('.mp4'):
            raise ValueError('Control filenames must be local MP4 basenames')
        path = media / name
        if path.is_symlink() or path.resolve().parent != media.resolve():
            raise ValueError('Control must remain within the supplied media directory')
        if type(row['expected_visible_transfer']) is not bool or digest(path) != row['sha256']:
            raise ValueError('Control label or content is invalid')
        paths.append(path)
    model = ResearchExchange(bundle, runtime=runtime)
    records = []
    for row, path in zip(controls, paths, strict=True):
        started = time.perf_counter()
        predictions = model.analyze(path)
        if not predictions:
            raise ValueError('Control has no complete temporal window')
        record = {'id': row['id'], 'expected_visible_transfer': row['expected_visible_transfer'],
                  'sha256': row['sha256'], 'detected': any(p['flagged'] for p in predictions),
                  'maximum_score': max(p['score'] for p in predictions),
                  'wall_seconds': time.perf_counter() - started, 'predictions': predictions}
        records.append(record)
        print(json.dumps({k: v for k, v in record.items() if k != 'predictions'}), flush=True)
    report = {'schema': 1, 'evaluated_at': datetime.now(timezone.utc).isoformat(),
              'model_manifest_sha256': digest(bundle / 'manifest.json'),
              'control_manifest_sha256': digest(manifest_path),
              'threshold': model.manifest['threshold'], 'controls': records,
              'limits': ['Small stock convenience sample; not field accuracy.',
                         'Any flagged window counts as a clip hit; no event-onset metric.',
                         'Document transfers are positives for object transfer, not bribery.',
                         'Labels were inspected by the coding agent, not independent human annotators.',
                         'No model or threshold tuning used these controls.']}
    if runtime:
        report['runtime_sha256'] = digest(runtime / 'runtime.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding='utf-8')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bundle', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--media', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--runtime', type=Path)
    args = parser.parse_args()
    evaluate(args.bundle, args.manifest, args.media, args.output, args.runtime)
