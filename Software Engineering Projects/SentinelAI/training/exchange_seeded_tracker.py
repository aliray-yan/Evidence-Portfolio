"""Test a pretrained object tracker through contact with a verified first box."""
import json
from pathlib import Path

import cv2

from .exchange_result_file import publish
from .exchange_sources import digest
from .exchange_visible_item import DATA, LABELS, ROOT, overlap, validate_annotations


SOURCE = DATA/'nanotrack-source-20261203.json'
RESULT = DATA/'nanotrack-item-results-20261203.json'
MODELS = Path('.local/models/exchange-nanotrack-20261203')


def settings():
    receipt=json.loads(SOURCE.read_text())
    paths={}
    for r in receipt['files']:
        name=r['name']
        if name not in ('nanotrack_backbone_sim.onnx','nanotrack_head_sim.onnx'):
            raise ValueError('Unexpected model file')
        p=MODELS/name
        if digest(p)!=r['sha256']:
            raise ValueError('Tracker model checksum mismatch')
        paths[name]=str(p)
    params=cv2.TrackerNano_Params()
    params.backbone=paths['nanotrack_backbone_sim.onnx']
    params.neckhead=paths['nanotrack_head_sim.onnx']
    params.backend=cv2.dnn.DNN_BACKEND_OPENCV
    params.target=cv2.dnn.DNN_TARGET_CPU
    return params


def experiment():
    cv2.setNumThreads(2)
    manifest=json.loads((DATA/'camera-challenge-20261130.json').read_text())
    training={r['name'] for r in manifest['windows'] if r['split']=='train'}
    hashes=json.loads((DATA/'camera-challenge-rgb-20261130.json').read_text())
    records=[]
    for entry in json.loads(LABELS.read_text())['records']:
        name=entry['recording']
        if name not in training:
            raise ValueError('Expected a training recording')
        files=sorted((ROOT/name).glob('rgb_*.png'))
        if [digest(p) for p in files]!=hashes[name]:
            raise ValueError('Camera samples changed')
        frames={int(p.stem.split('_')[-1]):cv2.imread(str(p)) for p in files}
        h,w=next(iter(frames.values())).shape[:2]
        validate_annotations(entry,frames,w,h)
        labels={i:(s,b) for i,s,b in entry['frames']}
        seed=next(i for i,(state,b) in labels.items() if state=='A' and b is not None)
        x,y,r,b=labels[seed][1]
        tracker=cv2.TrackerNano_create(settings())
        tracker.init(frames[seed],(x,y,r-x,b-y))
        predictions=[]
        for i,image in frames.items():
            if i<=seed:
                continue
            ok,coords=tracker.update(image)
            box=None
            if ok:
                x,y,w,h=coords
                box=[x,y,x+w,y+h]
            holder,target=labels.get(i,('uncertain',None))
            predictions.append(dict(frame=i,box=box,holder=holder,
                                    iou=round(overlap(box,target),4) if box and target else 0. if target else None))
        records.append(dict(recording=name,seed=seed,frames=predictions))
    publish(RESULT,dict(scope='Single annotated starting box; training data only. No automatic handover detection.',
                        code_sha256=digest(Path(__file__)),annotations_sha256=digest(LABELS),
                        weights_receipt_sha256=digest(SOURCE),opencv=cv2.__version__,records=records),indent=2)
    for r in records:
        after=[p['iou'] for p in r['frames'] if p['holder']=='B' and p['iou'] is not None]
        print(r['recording'],sum(value>=.5 for value in after),'/',len(after),'receiver-side boxes at IoU 0.5')


if __name__=='__main__':
    experiment()
