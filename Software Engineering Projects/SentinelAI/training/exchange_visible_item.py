"""Check whether a known object can be followed through contact in training video."""
import json
from pathlib import Path

import cv2
import numpy as np

from .exchange_result_file import publish
from .exchange_sources import digest


ROOT = Path('.local/datasets/exchange/meva')
DATA = Path('evaluation/visual-training')
LABELS = DATA/'visible-item-training-20261203.json'
RESULT = DATA/'visible-item-tracking-20261203.json'


def validate_annotations(record, frames, width, height):
    last = -1
    states = []
    for index, state, box in record['frames']:
        if index not in frames or index <= last or state not in ('A', 'B', 'uncertain'):
            raise ValueError('Invalid annotation index or holder state')
        if box is None:
            if state != 'uncertain':
                raise ValueError('An obscured item requires an uncertain state')
        else:
            if len(box) != 4 or any(type(n) is not int for n in box):
                raise ValueError('Invalid native pixel coordinates')
            x,y,r,b = box
            if not 0 <= x < r <= width or not 0 <= y < b <= height:
                raise ValueError('Box outside source')
        last = index
        states.append(state)
    if 'A' not in states or 'B' not in states or states.index('A') >= states.index('B'):
        raise ValueError('The record lacks a visible change of holder')


def overlap(a,b):
    width=max(0,min(a[2],b[2])-max(a[0],b[0]))
    height=max(0,min(a[3],b[3])-max(a[1],b[1]))
    common=width*height
    area=lambda r:(r[2]-r[0])*(r[3]-r[1])
    return common / max(1,area(a)+area(b)-common)


def track(frames, initial):
    """Bounded appearance search. An uncertain match leaves the next frame unscored."""
    x,y,r,b=initial
    template=frames[0][y:b,x:r].copy()
    last=np.array(initial)
    results=[list(initial)]
    for image in frames[1:]:
        height,width=image.shape[:2]
        pad=max(32,2*max(r-x,b-y))
        left,top=max(0,last[0]-pad),max(0,last[1]-pad)
        right,bottom=min(width,last[2]+pad),min(height,last[3]+pad)
        region=image[top:bottom,left:right]
        if region.shape[0]<template.shape[0] or region.shape[1]<template.shape[1] or np.std(template)<2:
            results.append(None)
            continue
        match=cv2.matchTemplate(region,template,cv2.TM_CCOEFF_NORMED)
        _,confidence,_,(dx,dy)=cv2.minMaxLoc(match)
        if not np.isfinite(confidence) or confidence<.65:
            results.append(None)
            continue
        nx,ny=left+dx,top+dy
        last=np.array([nx,ny,nx+r-x,ny+b-y])
        results.append(last.tolist())
    return results


def main():
    samples=json.loads(LABELS.read_text())
    manifest=json.loads((DATA/'camera-challenge-20261130.json').read_text())
    if samples['revision'] != manifest['revision']:
        raise ValueError('Labels refer to a different source release')
    training={r['name'] for r in manifest['windows'] if r['split']=='train'}
    hashes=json.loads((DATA/'camera-challenge-rgb-20261130.json').read_text())
    rows=[]
    for entry in samples['records']:
        name=entry['recording']
        if name not in training or any(r['recording']==name for r in rows):
            raise ValueError('Expected a distinct training recording')
        paths=sorted((ROOT/name).glob('rgb_*.png'))
        if [digest(p) for p in paths] != hashes[name]:
            raise ValueError('Original training pixels have changed')
        frames={int(p.stem.split('_')[-1]):cv2.imread(str(p)) for p in paths}
        height,width=next(iter(frames.values())).shape[:2]
        validate_annotations(entry,frames,width,height)
        seed=next(i for i,s,b in entry['frames'] if s=='A' and b is not None)
        boxes={i:b for i,s,b in entry['frames']}
        states={i:s for i,s,b in entry['frames']}
        indices=[i for i in frames if i>=seed]
        predicted=track([frames[i] for i in indices],boxes[seed])
        scores=[]
        for i,box in zip(indices,predicted,strict=True):
            if i==seed or boxes.get(i) is None:
                continue
            scores.append(dict(frame=i,holder=states[i],predicted=box,
                               iou=round(overlap(box,boxes[i]),4) if box else 0.))
        rows.append(dict(recording=name,seed_frame=seed,seed_box=boxes[seed],results=scores))
    result=dict(scope='Training-only feasibility check. Initial box supplied. No participant or intent inference.',
                annotations_sha256=digest(LABELS),code_sha256=digest(Path(__file__)),records=rows)
    publish(RESULT,result,indent=2)
    print('Checked',len(rows),'verified item tracks')


if __name__=='__main__':
    main()
