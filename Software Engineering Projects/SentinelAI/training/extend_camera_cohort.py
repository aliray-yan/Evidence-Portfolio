"""Acquire additional MEVA examples on fixed camera partitions before training."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from . import meva_cohort as meva

MANIFEST = meva.MANIFEST.with_name('meva-extension-20261123.json')
HASHES = meva.MANIFEST.with_name('meva-extension-rgb-20261123.json')
DAY_SPLITS = {'2018-03-'+day: split for split, day, _ in meva.DAYS} | {'2018-03-13': 'test'}
PLAN = [('test', ('13','15'), 6), ('dev', ('12',), 4), ('train', ('11','05','09','07'), 10)]


def check(rows):
    original = json.loads(meva.MANIFEST.read_text())['windows']
    meva.validate_partitions(original + rows, DAY_SPLITS)
    earlier = {row['name'] for row in json.loads(meva.EXPOSED.read_text())}
    if any(r['name'] in earlier for r in rows):
        raise ValueError('An earlier diagnostic recording occurs in the extension')
    for split, _, quota in PLAN:
        group = [r for r in rows if r['split'] == split]
        if Counter(r['label'] for r in group) != {0: quota, 1: quota} or len({r['camera'] for r in group}) < 2:
            raise ValueError(f'Incomplete or single-camera {split} extension')


def select(entries, rows, split, quota, counts, by_camera):
    for row, activities in entries:
        name = row['name'].removesuffix('.activities.yml')
        date, clock, _, _, camera = name.split('.')
        for action, first, last in sorted(activities, key=lambda a: (counts[meva.LABELS[a[0]]],a[1])):
            label = meva.LABELS[action]
            middle = (first + last) / 2
            if counts[label] >= quota or by_camera[camera,label] >= max(2,quota-1) or last-first < 15 or middle < 27:
                continue
            if any(a != action and max(min(first,middle-26.25),b) <= min(max(last,middle+26.25),e)
                   for a,b,e in activities):
                continue
            rows.append(dict(name=name,camera=camera,split=split,label=label,category=action,
                             interval=[first,last],day=date,source=f'{meva.VIDEO}/{date}/{clock[:2]}/{name}.r13.avi',
                             annotation=meva.REPOSITORY+'blobs/'+row['id']+'/raw',annotation_path=row['path']))
            counts[label] += 1
            by_camera[camera,label] += 1
            break


def discover(cache):
    if MANIFEST.exists():
        raise ValueError('The extension manifest already exists')
    cache.mkdir(parents=True,exist_ok=True)
    original = json.loads(meva.MANIFEST.read_text())['windows']
    used = {r['name'] for r in original} | {r['name'] for r in json.loads(meva.EXPOSED.read_text())}
    seen_cameras = {r['camera']:r['split'] for r in original}
    rows = []
    for split, days, quota in PLAN:
        counts, by_camera = Counter(), Counter()
        for day in days:
            source = 'kitware-meva-training' if split == 'train' else 'kitware'
            candidates = []
            for row in meva.day_files(day,source):
                name = row['name'].removesuffix('.activities.yml')
                camera = name.split('.')[-1]
                eligible = seen_cameras.get(camera) == split or (split == 'test' and camera not in seen_cameras)
                if name not in used and eligible:
                    candidates.append(row)
            with ThreadPoolExecutor(5) as pool:
                for offset in range(0,len(candidates),16):
                    batch = candidates[offset:offset+16]
                    blobs = {r['id']:r for r in batch}
                    activities = dict(zip(blobs,pool.map(lambda r: meva.read_activities(r,cache),blobs.values())))
                    select(((r,activities[r['id']]) for r in batch),rows,split,quota,counts,by_camera)
                    if min(counts[0],counts[1]) == quota:
                        break
            print(split,day,dict(counts),flush=True)
            if min(counts[0],counts[1]) == quota:
                break
    check(rows)
    meva.resolve_hours(rows)
    with MANIFEST.open('x',encoding='utf-8') as output:
        json.dump(dict(revision=meva.REVISION,rate=30,windows=rows),output,indent=2)


def restore(root):
    rows = json.loads(MANIFEST.read_text())['windows']
    check(rows)
    with ThreadPoolExecutor(3) as pool:
        list(pool.map(lambda r: meva.restore_scene(r,root,HASHES), rows))
    verified = meva.inventory(root,MANIFEST,HASHES,DAY_SPLITS)
    if not HASHES.exists():
        checksums = {r['name']:json.loads((root/'meva'/r['name']/'frames.json').read_text())['hashes'] for r in rows}
        with HASHES.open('x',encoding='utf-8') as output:
            json.dump(checksums,output,indent=2)
    print('Verified additional camera sequences:', len(verified),flush=True)


def inventory(root):
    if not HASHES.is_file():
        raise ValueError('Restore the extension and verify the RGB receipts before training')
    check(json.loads(MANIFEST.read_text())['windows'])
    return meva.inventory(root,MANIFEST,HASHES,DAY_SPLITS)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('action',choices=['discover','restore'])
    cli.add_argument('path',type=Path)
    args = cli.parse_args()
    if args.action == 'discover':
        discover(args.path)
    else:
        restore(args.path)
