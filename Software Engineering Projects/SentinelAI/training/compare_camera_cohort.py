"""Measure frozen temporal models on the same previously reserved MEVA cameras."""
import argparse
import json
from pathlib import Path

import torch

from sentinel_ml.exchange_bundle import ResearchExchange, validate_assets
from .compare_exchange_pilot import encode_window
from .data import metrics
from .exchange_data import load_rgb
from .exchange_sources import digest
from .meva_cohort import MANIFEST, inventory


@torch.inference_mode()
def compare(root, folders, output, extension=False):
    if output.exists():
        raise ValueError('Choose a new report destination')
    camera = ResearchExchange(folders['camera'])
    split_manifest = MANIFEST
    camera_inventory = inventory
    if extension:
        from .extend_camera_cohort import MANIFEST as split_manifest, inventory as camera_inventory
    rows = [row for row in camera_inventory(root) if row['split'] == 'test']
    if {row['label'] for row in rows} != {0, 1}:
        raise ValueError('Camera holdout requires both classes')
    features = torch.stack([encode_window(camera, load_rgb(root,row)) for row in rows])
    result = {'split_manifest_sha256': digest(split_manifest), 'scope':'Day- and camera-separated windows from one facility.',
              'camera_training':camera.manifest['training'],
              'camera_reserved_source_metrics':camera.manifest['test']['datasets'], 'models':{}}
    labels = [row['label'] for row in rows]
    for name, path in folders.items():
        _, spec, settings = validate_assets(path)
        if settings['files']['encoder.pt'] != camera.manifest['files']['encoder.pt'] or settings['contract'] != camera.manifest['contract']:
            raise ValueError('Camera comparison requires identical frozen RGB features')
        head = spec.TemporalHead().eval()
        head.load_state_dict(torch.load(path/'head.pt', weights_only=True,map_location='cpu'))
        scores = head(features).softmax(1)[:,1]
        if not torch.isfinite(scores).all():
            raise ValueError('Nonfinite camera predictions')
        threshold = settings['threshold']
        scores = scores.tolist()
        result['models'][name] = {'manifest_sha256':digest(path/'manifest.json'),
            'metrics':metrics(labels,scores,threshold),
            'windows':[{'id':r['id'],'sha256':r['sha256'],'label':r['label'],'score':s,'flagged':s>=threshold}
                       for r,s in zip(rows,scores,strict=True)]}
    if extension:
        test_rows = json.loads((folders['camera']/'test_predictions.json').read_text())
        expected = {r['id']:r for r in test_rows}
        for r in result['models']['camera']['windows']:
            earlier = expected[r['id']]
            if r['label'] != earlier['label'] or r['flagged'] != (earlier['score'] >= camera.manifest['threshold']):
                raise ValueError('Direct RGB decisions differ from the frozen extension evaluation')
    elif result['models']['camera']['metrics']['confusion_matrix'] != result['camera_reserved_source_metrics']['meva']['confusion_matrix']:
        raise ValueError('Direct RGB camera decisions differ from the original held-out evaluation')
    output.parent.mkdir(exist_ok=True,parents=True)
    with output.open('x',encoding='utf-8') as handle:
        json.dump(result,handle,indent=2,allow_nan=False)
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for k in ('root','active','emaro','camera','output'):
        parser.add_argument('--'+k,required=True,type=Path)
    parser.add_argument('--extension',action='store_true',help='Score only the new held-out recordings')
    parser.add_argument('--previous-camera',type=Path,help='Additional previously frozen comparator')
    args = parser.parse_args()
    folders = {k:getattr(args,k) for k in ('active','emaro','camera')}
    if args.previous_camera:
        folders['previous_camera'] = args.previous_camera
    measured = compare(args.root, folders,args.output,args.extension)
    print(json.dumps({k:m['metrics'] for k,m in measured['models'].items()}))
