"""Freeze camera-matched MEVA handovers and ordinary contact before model fitting."""
import argparse
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path

from . import meva_cohort as meva
from .extend_camera_cohort import DAY_SPLITS, MANIFEST as EXTENSION

MANIFEST = meva.MANIFEST.with_name('camera-challenge-20261130.json')
HASHES = MANIFEST.with_name('camera-challenge-rgb-20261130.json')
PLANS = {'test': (('13','15'),4,8), 'train': (('05','07','09','11'),4,11)}


def old_windows():
    return [r for file in (meva.MANIFEST,EXTENSION) for r in json.loads(file.read_text())['windows']]


def episode(name):
    day, start = name.split('.')[:2]
    hour, minute, _ = start.split('-')
    return (day, hour, int(minute)//5)


def rank(value):
    return hashlib.sha256(('sentinel-camera-20261130/'+value).encode()).digest()


def matched(candidates, count, pairs):
    """One class-balanced block per camera; never count two views of one time block."""
    cameras = defaultdict(lambda: defaultdict(list))
    for r in candidates:
        cameras[r['camera']][r['label']].append(r)
    # Try fixed seed orders without referring to pixels or classifier scores.
    for attempt in range(200):
        used, result, active = set(), [], []
        ordered=sorted(cameras,key=lambda c:rank(str(attempt)+c))
        groups={(cam,l):sorted(cameras[cam][l],key=lambda r:rank(str(attempt)+r['name']))
                for cam in ordered for l in (1,0)}
        while len(result)<2*pairs*count:
            before=len(result)
            for cam in (active.copy() if len(active)==count else ordered):
                if cam not in active and len(active)==count:continue
                for pos in groups[cam,1]:
                    block=episode(pos['name'])
                    if block in used:continue
                    neg=next((r for r in groups[cam,0] if episode(r['name']) not in used
                              and episode(r['name'])!=block),None)
                    if neg is None:continue
                    used.update((block,episode(neg['name'])));result.extend((pos,neg))
                    if cam not in active:active.append(cam)
                    break
                if len(result)==2*pairs*count:break
            if before==len(result):break
        if len(active)==count and len(result)==2*pairs*count:return result
    return []


def validate(rows):
    older=old_windows()
    meva.validate_partitions(older+rows,DAY_SPLITS)
    forbidden={r['name'] for r in json.loads(meva.EXPOSED.read_text())}
    for split,(_,count,quota) in PLANS.items():
        selected=[r for r in rows if r['split']==split]
        if len(selected)!=quota*2 or sorted(r['label'] for r in selected)!=[0]*quota+[1]*quota:
            raise ValueError('Incomplete class partition')
        if split=='test' and len({episode(r['name']) for r in selected})!=len(selected):
            raise ValueError('Repeated evaluation time block')
        by_cam=defaultdict(list)
        for r in selected:
            if r['name'] in forbidden: raise ValueError('Reused diagnostic recording')
            by_cam[r['camera']].append(r['label'])
        if len(by_cam)<count or split=='test' and (len(by_cam)!=count or any(labels.count(0)!=labels.count(1) for labels in by_cam.values())):
            raise ValueError('Camera matching failed')


def train_examples(candidates, quota):
    # Maximize different times/cameras in each class; paired camera balance is
    # an evaluation constraint. Two views of a training episode stay in training.
    for attempt in range(30):
        result, names, blocks=[],set(),set()
        for label in (0,1):
            available=[r for r in candidates if r['label']==label]
            for _ in range(quota):
                choices=[r for r in available if r['name'] not in names]
                if not choices:break
                row=min(choices,key=lambda r:(episode(r['name']) in blocks,
                        sum(x['camera']==r['camera'] and x['label']==label for x in result),rank(str(attempt)+r['name'])))
                result.append(row);names.add(row['name']);blocks.add(episode(row['name']))
        if len(result)==2*quota and len({r['camera'] for r in result})>=4:return result
    return []


def candidates(row, split, cache):
    acts = meva.read_activities(row,cache)
    name=row['name'].removesuffix('.activities.yml')
    date,clock,_,_,cam=name.split('.')
    usable=[]
    for action,first,last in acts:
        middle=(first+last)/2
        if last-first<15 or middle<27 or middle>8960:continue
        if any(other!=action and min(max(last,middle+27),end)>=max(min(first,middle-27),start)
               for other,start,end in acts):continue
        usable.append(dict(name=name,camera=cam,split=split,label=meva.LABELS[action],category=action,
                           interval=[first,last],day=date,source=f'{meva.VIDEO}/{date}/{clock[:2]}/{name}.r13.avi',
                           annotation=meva.REPOSITORY+'blobs/'+row['id']+'/raw',annotation_path=row['path']))
    return usable


def discover(cache):
    if MANIFEST.exists(): raise FileExistsError(MANIFEST)
    cache.mkdir(parents=True,exist_ok=True)
    old=old_windows()
    blocked={r['name'] for r in old}|{r['name'] for r in json.loads(meva.EXPOSED.read_text())}
    cameras={r['camera']:r['split'] for r in old}
    selected=[]
    for split,(days,count,quota) in PLANS.items():
        pool=[]
        for day in days:
            # The evaluation and training releases annotate different source clips.
            for release in ('kitware','kitware-meva-training'):
                catalog=cache/f'{meva.REVISION}-{release}-{day}.json'
                if not catalog.exists():
                    catalog.write_text(json.dumps(meva.day_files(day,release)),encoding='utf-8')
                pool.extend(json.loads(catalog.read_text()))
        eligible={}
        for r in pool:
            name=r['name'].removesuffix('.activities.yml')
            camera=name.split('.')[-1]
            if camera not in cameras and split=='train':continue
            if name not in blocked and cameras.get(camera,split)==split:
                eligible.setdefault(name,r)
        rows=sorted(eligible.values(),key=lambda r:rank(r['name']))
        choices=[]
        with ThreadPoolExecutor(6) as fetch:
            for i in range(0,len(rows),32):
                for group in fetch.map(lambda r:candidates(r,split,cache),rows[i:i+32]):
                    choices.extend(group)
                result=matched(choices,count,quota//count) if split=='test' else train_examples(choices,quota)
                print(split,'catalog',min(i+32,len(rows)),'windows',len(choices),'selected',len(result),flush=True)
                if result:break
        if not result:
            from collections import Counter
            counts=Counter((r['camera'],r['label'],episode(r['name'])) for r in choices)
            print('Available episodes by camera and class:',dict(Counter((c,l) for c,l,_ in counts)),flush=True)
            (cache/f'candidate-windows-{split}.json').write_text(json.dumps(choices),encoding='utf-8')
            raise ValueError(f'Could not find a camera-matched {split} panel from {len(rows)} source records')
        selected.extend(result)
        for r in result:cameras[r['camera']]=split
    validate(selected)
    meva.resolve_hours(selected)
    with MANIFEST.open('x',encoding='utf-8') as f:
        json.dump(dict(revision=meva.REVISION,rate=30,windows=selected),f,indent=2)


def restore(root):
    rows=json.loads(MANIFEST.read_text())['windows']
    validate(rows)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda r:meva.restore_scene(r,root,HASHES),rows))
    verified=meva.inventory(root,MANIFEST,HASHES,DAY_SPLITS)
    if not HASHES.exists():
        hashes={r['name']:json.loads((root/'meva'/r['name']/'frames.json').read_text())['hashes'] for r in rows}
        with HASHES.open('x',encoding='utf-8') as f:json.dump(hashes,f,indent=2)
    print('Verified',len(verified),'camera windows',flush=True)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('command',choices=('discover','restore'))
    cli.add_argument('path',type=Path)
    args=cli.parse_args()
    (discover if args.command=='discover' else restore)(args.path)
