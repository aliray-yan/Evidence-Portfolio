"""Compare frozen temporal heads on identical EmaroLab and MEVA RGB windows."""
import argparse
import json
from pathlib import Path

import cv2
import torch

from sentinel_ml.exchange_bundle import ResearchExchange, validate_assets
from .emaro_data import inventory
from .exchange_data import load_rgb
from .exchange_sources import digest
from .fetch_meva_windows import MANIFEST as MEVA_MANIFEST
from .train_exchange import report


@torch.inference_mode()
def encode_window(model, frames):
    return torch.cat([model.encoder(model.spec.preprocess(frame).unsqueeze(0)) for frame in frames])


def compare(active, candidate, dataset, meva, output):
    if output.exists():
        raise ValueError('Choose a new comparison output')
    model = ResearchExchange(active)
    _, spec, manifest = validate_assets(candidate)
    if manifest['files']['encoder.pt'] != model.manifest['files']['encoder.pt'] or manifest['contract'] != model.manifest['contract']:
        raise ValueError('Shared feature evaluation requires identical frozen encoders and preprocessing')
    candidate_head = spec.TemporalHead().eval()
    candidate_head.load_state_dict(torch.load(candidate / 'head.pt', weights_only=True, map_location='cpu'))
    receipt = meva / 'clean-windows.json'
    if digest(receipt) != digest(MEVA_MANIFEST):
        raise ValueError('MEVA inputs differ from the frozen pilot manifest')
    scenes = json.loads(receipt.read_text())
    if len(scenes) != 6 or len({s['name'] for s in scenes}) != 6 or sorted(s['label'] for s in scenes) != [0,0,0,1,1,1]:
        raise ValueError('The camera evaluation requires three distinct recordings per class')
    rows = []
    encoded_windows = []
    for row in inventory(dataset):
        if row['split'] == 'test':
            rows.append(row)
            encoded_windows.append(encode_window(model, load_rgb(dataset, row)))
    for scene in scenes:
        if len(scene['frames']) != 8 or len(scene['hashes']) != 8 or sorted(set(scene['frames'])) != scene['frames']:
            raise ValueError('Invalid camera frame sequence')
        frames = []
        for index, checksum in zip(scene['frames'], scene['hashes'], strict=True):
            path = meva / 'raw-windows' / scene['name'] / f'{index}.png'
            if not path.resolve().is_relative_to(meva.resolve()) or digest(path) != checksum:
                raise ValueError('Camera sample differs from acquisition record')
            bgr = cv2.imread(str(path))
            if bgr is None:
                raise ValueError('Camera sample could not be decoded')
            frames.append(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        rows.append(dict(id=scene['name'],dataset='meva',category=scene['action'],label=scene['label']))
        encoded_windows.append(encode_window(model, frames))
    result = {'scope':'Research windows, eight measured RGB samples per example. Source views may be correlated.',
              'source_manifest_sha256':digest(meva / 'clean-windows.json'), 'models':{}}
    with torch.inference_mode():
        features = torch.stack(encoded_windows)
        for name, head, threshold, folder in [('installed', model.head, model.manifest['threshold'], active),
                                              ('candidate', candidate_head, manifest['threshold'], candidate)]:
            outputs = head(features).softmax(1)[:, 1]
            if not torch.isfinite(outputs).all():
                raise ValueError('Nonfinite model scores')
            scores = outputs.tolist()
            result['models'][name] = {'manifest_sha256':digest(folder/'manifest.json'), 'threshold':threshold,
                'metrics':report(rows, scores, threshold)['datasets'],
                'predictions':[dict(id=r['id'],dataset=r['dataset'],label=r['label'],score=s,flagged=s>=threshold)
                               for r,s in zip(rows,scores,strict=True)]}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, indent=2, allow_nan=False)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('active','candidate','dataset','meva','output'):
        parser.add_argument('--'+name, type=Path, required=True)
    args = parser.parse_args()
    result = compare(**vars(args))
    print(json.dumps({k:v['metrics'] for k,v in result['models'].items()}))
