"""Whole-clip external comparison on previously unseen staged interactions.

The odd-numbered recordings form the first panel. Even-numbered recordings
are left untouched. Class labels apply to whole clips, with no action-onset
annotation. Thresholds and the application sampling cadence remain fixed.
"""
from collections import deque
import hashlib
import json
import math
from pathlib import Path

import cv2
import numpy as np

from sentinel_ml.exchange_bundle import ResearchExchange
from . import exchange_action_study as study
from . import limu_exchange as limu
from .exchange_action_features import ActionFeatures
from .exchange_sources import digest
from .exchange_result_file import publish


OUTPUT = Path('evaluation/visual-training/limu-action-first-panel.json')


def first_panel(rows):
    by_name = {row['file']: row for row in rows}
    if len(rows) != len(by_name) or set(by_name) != set(limu.NAMES):
        raise ValueError('Expected every published handover and handshake exactly once')
    return [by_name[f'{name}_{number}.avi'] for number in (1, 3, 5, 7, 9)
            for name in ('handover', 'handshake')]


def compare(path, reference, encoder, head):
    reference.reset()
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])
    frames = deque(maxlen=8)
    scores = []
    try:
        fps = capture.get(cv2.CAP_PROP_FPS)
        count = int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
        if not math.isfinite(fps) or fps < 4 or count < 1:
            raise ValueError(f'Invalid source timing in {path.name}')
        selected = set(np.arange(0, count, fps/4).round().astype(int))
        for index in range(count):
            if not capture.grab():
                raise ValueError(f'Cannot read frame {index} in {path.name}')
            if index not in selected:
                continue
            ok, bgr = capture.retrieve()
            if not ok:
                raise ValueError(f'Cannot decode frame {index} in {path.name}')
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            frames.append((index, rgb))
            original = reference.observe(rgb, index/fps)
            if original is None:
                continue
            times = [pos/fps for pos, _ in frames]
            if original['sampled_seconds'] != times or len(times) != 8:
                raise ValueError('The two classifiers received different source windows')
            vector = encoder.encode([im for _, im in frames])[None, :]
            fallback = bool(study.uses_original(vector, head['route'])[0])
            value = original['score'] if fallback else float(study.score(vector, head)[0])
            scores.append(dict(start=times[0], end=times[-1], indices=[p for p,_ in frames],
                               installed_score=original['score'], installed_flag=original['flagged'],
                               candidate_score=value, candidate_flag=original['flagged'] if fallback
                               else value >= head['threshold'], used_installed=fallback))
    finally:
        capture.release()
    return dict(fps=fps, frames=count, windows=scores,
                installed=any(s['installed_flag'] for s in scores) if scores else None,
                candidate=any(s['candidate_flag'] for s in scores) if scores else None)


def evaluate():
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    head_path = study.WORK/'head.json'
    head = json.loads(head_path.read_text())
    if not study.REPORT.exists() or json.loads(study.REPORT.read_text())['head_sha256'] != digest(head_path):
        raise ValueError('Finish the preregistered camera comparison with this head first')
    encoder = ActionFeatures()
    if encoder.contract != head['contract']:
        raise ValueError('The feature extractor differs from the frozen model')
    reference = ResearchExchange(study.ACTIVE)
    manifest = json.loads(limu.MANIFEST.read_text())
    identity = dict(head_sha256=digest(head_path), dataset_sha256=digest(limu.MANIFEST),
                    installed_manifest_sha256=digest(study.ACTIVE/'manifest.json'),
                    evaluator_sha256=digest(Path(__file__)), scoring_sha256=digest(Path(study.__file__)))
    run_key = hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()
    cache = study.WORK / 'limu-evaluation' / run_key
    records = []
    for row in first_panel(manifest['files']):
        path = limu.DEST/row['file']
        if digest(path) != row['sha256']:
            raise ValueError(f'Source checksum mismatch for {path.name}')
        checkpoint = cache/(path.stem+'.json')
        if checkpoint.exists():
            saved = json.loads(checkpoint.read_text())
            if saved['identity'] != identity or saved['source_sha256'] != row['sha256']:
                raise ValueError(f'Invalid external evaluation checkpoint for {path.name}')
            result = saved['result']
        else:
            result = compare(path, reference, encoder, head)
            publish(checkpoint, dict(identity=identity, source_sha256=row['sha256'], result=result))
        records.append(dict(file=path.name, sha256=row['sha256'], label=row['category'], **result))
        print('Compared', path.name, len(result['windows']), 'windows', flush=True)
    report = dict(**identity,
                  installed_threshold=reference.manifest['threshold'], candidate_threshold=head['threshold'],
                  aggregation='Any complete window flagged. Null means no complete window.', records=records)
    publish(OUTPUT, report, indent=2)


if __name__ == '__main__':
    evaluate()
