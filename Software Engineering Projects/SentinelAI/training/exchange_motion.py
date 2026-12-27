"""Research screen for a CPU motion descriptor on ordered handover windows."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path
import time

import cv2
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler

from .emaro_data import inventory as emaro_inventory
from .exchange_data import load_rgb, verify_inventory
from .exchange_sources import digest
from .data import metrics

FRESH = Path(__file__).resolve().parents[1] / 'evaluation/visual-training/emaro-motion-holdout-20261125.json'


def descriptor(frames):
    """Seven adjacent flow fields. Global translation is removed before pooling."""
    if len(frames) != 8:
        raise ValueError('Eight ordered RGB samples required')
    previous = None
    transitions = []
    for frame in frames:
        if frame.ndim != 3 or frame.shape[2] != 3 or frame.dtype != np.uint8 or not frame.size:
            raise ValueError('Expected uint8 RGB')
        gray = cv2.cvtColor(cv2.resize(frame, (144, 96), interpolation=cv2.INTER_AREA), cv2.COLOR_RGB2GRAY)
        if previous is not None:
            flow = cv2.calcOpticalFlowFarneback(previous, gray, None, .5, 3, 15, 2, 5, 1.1, 0)
            flow -= np.median(flow[::3, ::3], axis=(0, 1))
            speed = np.minimum(np.linalg.norm(flow, axis=2), 12)
            weight = np.maximum(speed - .4, 0)
            total = float(weight.sum())
            y, x = np.indices(speed.shape, dtype=np.float32)
            cx = float((weight*x).sum()/total) if total > 0 else 71.5
            cy = float((weight*y).sum()/total) if total > 0 else 47.5
            features = [np.mean(speed), np.mean(speed > 1), np.mean(speed > 3),
                        np.sqrt((weight*(x-cx)**2).sum()/max(total,1))/144,
                        np.sqrt((weight*(y-cy)**2).sum()/max(total,1))/96]
            # Look at the moving region's core and surround. Use magnitudes
            # and radial movement so a handover can go in either direction.
            for rx, ry in ((14, 10), (30, 22), (72, 48)):
                keep = (abs(x-cx) <= rx) & (abs(y-cy) <= ry)
                dx, dy = flow[keep].T
                radial = dx*(x[keep]-cx)/rx + dy*(y[keep]-cy)/ry
                features.extend([np.mean(abs(dx)), np.mean(abs(dy)), np.mean(radial),
                                 np.mean(abs(radial)), np.quantile(speed[keep], .90)])
            transitions.append(features)
        previous = gray
    phases = [np.mean(group, axis=0) for group in (transitions[:2], transitions[2:5], transitions[5:])]
    return np.concatenate(phases)


def subset(rows):
    buckets = defaultdict(list)
    for row in rows:
        buckets[row['split'], row['dataset'], row['label']].append(row)
    result = []
    for (split, _, _), group in sorted(buckets.items()):
        limit = {'train': 55, 'dev': 22, 'test': 25}[split]
        group.sort(key=lambda row: hashlib.sha256(row['id'].encode()).digest())
        result.extend(group[:limit])
    return result


def quality(rows, scores, threshold):
    rates = defaultdict(list)
    for row, score in zip(rows, scores, strict=True):
        rates[row['dataset'], row['label']].append((score >= threshold) == bool(row['label']))
    by_source = defaultdict(list)
    for (source, _), correct in rates.items():
        by_source[source].append(np.mean(correct))
    return float(np.mean([np.mean(rates) for rates in by_source.values()]))


def evaluate(rows, scores, threshold):
    groups = defaultdict(list)
    for i, row in enumerate(rows):
        groups[row['dataset']].append(i)
    return {name: metrics([rows[i]['label'] for i in ids], [float(scores[i]) for i in ids], threshold)
            for name, ids in groups.items()}


def run(dataset, inventory, output, installed):
    from torch import inference_mode
    from sentinel_ml.exchange_bundle import ResearchExchange
    from .compare_exchange_pilot import encode_window
    if output.exists():
        raise FileExistsError(output)
    cv2.setNumThreads(1)
    data = json.loads(inventory.read_text())
    verify_inventory(dataset, data)
    fresh = emaro_inventory(dataset, manifest=FRESH)
    if any(r['split'] != 'test' for r in fresh) or {r['sha256'] for r in fresh} & {r['sha256'] for r in data['rows']}:
        raise ValueError('Prospective examples must be unseen held-out recordings')
    rows = subset(data['rows'])
    features, durations = [], []
    for i, row in enumerate(rows + fresh):
        frames = load_rgb(dataset, row)
        start = time.perf_counter()
        features.append(descriptor(frames))
        durations.append(time.perf_counter() - start)
        if (i+1) % 100 == 0:
            print(f'{i+1} / {len(rows)+len(fresh)} windows', flush=True)
    features = np.stack(features)
    matrix = {}
    split_rows = {}
    for split in ('train', 'dev', 'test'):
        indices = [i for i,row in enumerate(rows) if row['split'] == split]
        matrix[split] = features[indices]
        split_rows[split] = [rows[i] for i in indices]
    train = split_rows['train']
    counts = Counter((r['dataset'],r['label']) for r in train)
    weights = np.array([1/counts[r['dataset'],r['label']] for r in train])
    weights /= weights.mean()
    scaler = StandardScaler().fit(matrix['train'], sample_weight=weights)
    model = LogisticRegression(C=.1, max_iter=1000, random_state=42).fit(
        scaler.transform(matrix['train']), [r['label'] for r in train], sample_weight=weights)
    def predict(x):
        return model.predict_proba(scaler.transform(x))[:, 1]
    dev = predict(matrix['dev'])
    grid = [n/100 for n in range(10, 91, 2)]
    threshold = max(grid, key=lambda t: (quality(split_rows['dev'], dev, t), t))
    test = predict(matrix['test'])
    fresh_scores = predict(features[len(rows):])
    active = ResearchExchange(installed)
    installed_scores = []
    with inference_mode():
        for row in fresh:
            encoded = encode_window(active, load_rgb(dataset, row))
            installed_scores.append(float(active.head(encoded.unsqueeze(0)).softmax(1)[0, 1]))
    result = dict(method='Seven optical-flow transitions, three temporal phases, dataset/class-weighted logistic regression',
                  inventory_sha256=digest(inventory), fresh_manifest_sha256=digest(FRESH),
                  model_manifest_sha256=digest(installed/'manifest.json'), threshold=threshold,
                  train_rows=len(train), development=evaluate(split_rows['dev'],dev,threshold),
                  test=evaluate(split_rows['test'],test,threshold),
                  full_window_cpu_ms=dict(median=float(np.median(durations)*1000),p95=float(np.percentile(durations,95)*1000)),
                  fresh_motion=evaluate(fresh,fresh_scores,threshold),
                  fresh_installed=evaluate(fresh,installed_scores,active.manifest['threshold']),
                  installed_threshold=active.manifest['threshold'],
                  fresh_predictions=[dict(id=r['id'],label=r['label'],motion=float(m),installed=s)
                                     for r,m,s in zip(fresh,fresh_scores,installed_scores,strict=True)],
                  reserved_predictions=[dict(id=r['id'],dataset=r['dataset'],category=r['category'],label=r['label'],score=float(s))
                                        for r,s in zip(split_rows['test'],test,strict=True)],
                  linear_model=dict(mean=scaler.mean_.tolist(),scale=scaler.scale_.tolist(),
                                    coefficients=model.coef_[0].tolist(),intercept=float(model.intercept_[0])),
                  limitations=['Timing excludes decoding and concurrent live work.', 'Motion describes any moving object.',
                               'New trials use two previously evaluated test pairs in one study.'])
    with output.open('x',encoding='utf-8') as handle:
        json.dump(result,handle,indent=2,allow_nan=False)
    print({k:result[k] for k in ('fresh_motion','fresh_installed','full_window_cpu_ms')},flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ('dataset','inventory','output','installed'):
        parser.add_argument('--'+key,type=Path,required=True)
    run(**vars(parser.parse_args()))
