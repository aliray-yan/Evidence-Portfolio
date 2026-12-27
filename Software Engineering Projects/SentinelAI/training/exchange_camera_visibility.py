"""Post-evaluation crop diagnostic on the exposed camera panel.

Publisher actor boxes are a diagnostic input only. No model is fitted here.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import quote

import requests
import yaml

from .exchange_result_file import publish
from .exchange_sources import digest, download


DATA = Path('evaluation/visual-training')
CHALLENGE = DATA/'camera-challenge-20261130.json'
CAMERA_RESULT = DATA/'camera-action-results-20261130.json'
GEOMETRY = DATA/'camera-geometry-receipts-20261201.json'
REPORT = DATA/'camera-actor-diagnostic-20261201.json'
CACHE = Path('.local/exchange-research/meva/geometry')
REPO = 'https://gitlab.kitware.com/api/v4/projects/4078/repository/'


def acquire(split='test'):
    catalog = json.loads(CHALLENGE.read_text())
    CACHE.mkdir(parents=True, exist_ok=True)
    receipt_path = {'train': DATA/'training-camera-geometry-20261201.json',
                    'dev': DATA/'development-camera-geometry-20261203.json',
                    'test': GEOMETRY}[split]
    if split=='dev':
        catalog['windows'] = [
            row for filename in ('meva-cohort-20261121.json','meva-extension-20261123.json')
            for row in json.loads((DATA/filename).read_text())['windows']]
    prior = json.loads(receipt_path.read_text()) if receipt_path.exists() else {}

    def restore(row):
        name = row['name']
        path = row['annotation_path'].replace('.activities.yml', '.geom.yml')
        if name in prior:
            record = prior[name]
        else:
            url = REPO+'files/'+quote(path, safe='')
            response = requests.head(url, params={'ref':catalog['revision']}, timeout=(15, 45))
            response.raise_for_status()
            record = dict(path=path, revision=catalog['revision'],
                          blob=response.headers['X-Gitlab-Blob-Id'],
                          sha256=response.headers['X-Gitlab-Content-Sha256'])
        if record['path'] != path or record['revision'] != catalog['revision']:
            raise ValueError('Geometry source differs from the camera manifest')
        target = CACHE/(name+'.geom.yml')
        if not target.exists():
            download(REPO+'blobs/'+record['blob']+'/raw', target, maximum=64*1024**2)
        if digest(target) != record['sha256']:
            raise ValueError('Geometry checksum mismatch')
        act_blob = row['annotation'].split('/')[-2]
        activity = CACHE/(act_blob+'.yml')
        if not activity.exists():
            download(row['annotation'], activity, maximum=4*1024**2)
        raw = activity.read_bytes()
        if hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest() != act_blob:
            raise ValueError('Activity checksum mismatch')
        print('Verified geometry', name, flush=True)
        return name, record

    rows = [r for r in catalog['windows'] if r['split']==split]
    with ThreadPoolExecutor(3) as pool:
        result = dict(pool.map(restore, rows))
    if not prior:
        publish(receipt_path, result, indent=2)
    elif result != prior:
        raise ValueError('Geometry inventory differs from the pinned version')


def actor_boxes(row, index, record):
    activity = CACHE/(row['annotation'].split('/')[-2]+'.yml')
    matches = []
    for item in yaml.safe_load(activity.read_bytes()):
        act = item.get('act', {})
        if row['category'] in act.get('act2', {}) and any(
                t.get('tsr0') == row['interval'] for t in act.get('timespan', [])):
            matches.append(act)
    if len(matches) != 1:
        return []
    actor_ids = {entry['id1'] for entry in matches[0]['actors']}
    path = CACHE/(row['name']+'.geom.yml')
    if digest(path) != record['sha256']:
        raise ValueError('Geometry checksum mismatch at evaluation')
    wanted = re.compile(rf"""\bts0['"]?\s*:\s*{index}\s*[,}}]""")
    boxes = {}
    with path.open(encoding='utf-8') as source:
        for line in source:
            if wanted.search(line):
                geom = yaml.safe_load(line)[0]['geom']
                if geom['id1'] in actor_ids and geom['ts0'] == index:
                    values = geom['g0']
                    box = list(map(float, values.split() if isinstance(values,str) else values))
                    if len(box)==4 and box[2]>box[0] and box[3]>box[1]:
                        boxes[geom['id1']] = box
    return list(boxes.values()) if len(boxes)==len(actor_ids) and len(boxes)>=2 else []


def contained_fraction(box, region):
    x1,y1,x2,y2 = box
    left,top,right,bottom = region
    intersection = max(0, min(x2,right)-max(x1,left))*max(0, min(y2,bottom)-max(y1,top))
    return intersection/((x2-x1)*(y2-y1))


def diagnose():
    import cv2
    import numpy as np
    import torch
    from . import exchange_action_study as study
    from .diagnose_meva_exchange import detected_people, pair_region
    from .exchange_action_features import ActionFeatures, ROOT, tensor
    from .exchange_motion import descriptor

    if REPORT.exists():
        raise FileExistsError(REPORT)
    results = json.loads(CAMERA_RESULT.read_text())
    predictions = {r['id']:r for r in results['predictions'] if r['dataset']=='challenge'}
    head = json.loads((study.WORK/'head.json').read_text())
    encoder = ActionFeatures()
    if (head['variant'] != 'local' or head['route'] != 'all_views'
            or head['contract'] != encoder.contract or digest(study.WORK/'head.json') != results['head_sha256']):
        raise ValueError('This diagnostic requires the frozen local-view action head')
    sources = json.loads(GEOMETRY.read_text())
    entries = []
    for row in json.loads(CHALLENGE.read_text())['windows']:
        if row['split'] != 'test':
            continue
        name = row['name']
        folder = ROOT/'meva'/name
        files = sorted(folder.glob('rgb_*.png'))
        pixels = json.loads((DATA/'camera-challenge-rgb-20261130.json').read_text())[name]
        if [digest(p) for p in files] != pixels:
            raise ValueError('Camera samples changed')
        frames = [cv2.cvtColor(cv2.imread(str(f)),cv2.COLOR_BGR2RGB) for f in files]
        height,width = frames[4].shape[:2]
        expected = actor_boxes(row, int(files[4].stem.split('_')[-1]), sources[name])
        found = detected_people(encoder.person,cv2.cvtColor(frames[4],cv2.COLOR_RGB2BGR))
        region = pair_region(found,width,height) if len(found)==2 else None
        if region:
            left,top,right,bottom=region
            if min(right-left,bottom-top)<20 or (right-left)*(bottom-top)>.9*height*width:
                region=None
        pred=predictions['meva/'+name]
        if pred['pair_region_available'] != bool(region):
            raise ValueError('Deployed crop proposal could not be reproduced')
        entry=dict(name=name,label=row['label'],candidate_flag=pred['flagged'],source_size=[width,height],
                   automatic_region=region,annotated_actors=len(expected),oracle_score=None,oracle_flag=None)
        if expected:
            view = region or (0,0,width,height)
            scale=112/max(view[2]-view[0],view[3]-view[1])
            entry['actor_inclusion']=[round(contained_fraction(b,view),3) for b in expected]
            entry['actor_projected_height_before_clipping']=[round((b[3]-b[1])*scale,2) for b in expected]
            x1,y1,x2,y2=pair_region(expected,width,height)
            cropped=[frame[y1:y2,x1:x2] for frame in frames]
            v=tensor(cropped)
            with torch.inference_mode():
                reps=encoder.encoder(torch.stack((v,v[:,4:5].expand_as(v)))).numpy()
            # The frozen local head reads only the last two embedding blocks and flow.
            feature=np.concatenate((reps[0],reps[0]-reps[1],reps[0],reps[0]-reps[1],descriptor(cropped)))[None,:]
            entry['oracle_score']=float(study.score(feature,head)[0])
            entry['oracle_flag']=entry['oracle_score']>=head['threshold']
        entries.append(entry)
    publish(REPORT,dict(scope='Post-hoc diagnostic only. Annotation-assisted scores cannot be used as deployed performance.',
                        head_sha256=results['head_sha256'],geometry_sha256=digest(GEOMETRY),windows=entries),indent=2)
    print('Completed actor-crop diagnostic for',len(entries),'exposed windows',flush=True)


if __name__ == '__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('operation',choices=('acquire','diagnose'))
    cli.add_argument('--split',choices=('train','dev','test'),default='test',help='Acquisition partition')
    args=cli.parse_args()
    if args.operation=='acquire':
        acquire(args.split)
    elif args.split=='test':
        diagnose()
    else:
        cli.error('The post-evaluation diagnostic uses the test partition')
