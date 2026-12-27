"""Exploratory comparison on six already evaluated CCTV windows, using two crop sources."""
import argparse
import itertools
import json
import re
from pathlib import Path

import cv2
import numpy as np
import torch

from backend.visual_exchange import load_person_detector
from sentinel_ml.exchange_bundle import ResearchExchange, validate_assets
from .exchange_sources import digest, download
from .fetch_meva_windows import MANIFEST


def pair_region(boxes, width, height):
    """Tight rectangle covering both people, with 15% margin on each side."""
    x1, y1, x2, y2 = np.asarray(boxes, dtype=float).T
    left, top, right, bottom = min(x1), min(y1), max(x2), max(y2)
    dx, dy = (right-left)*.15, (bottom-top)*.15
    return (max(0, int(left-dx)), max(0, int(top-dy)),
            min(width, int(np.ceil(right+dx))), min(height, int(np.ceil(bottom+dy))))


def annotated_people(scene, root):
    """Look up the published actor boxes on the middle sample for diagnosis only."""
    local = {}
    hashes = {}
    for key in ('activities', 'geom'):
        url = scene['annotation_url'].replace('.activities.yml', f'.{key}.yml')
        target = root / url.rsplit('/', 1)[-1]
        if not target.exists():
            download(url, target, maximum=6*1024**2)
        local[key] = target
        hashes[key] = digest(target)
    if hashes['activities'] != scene['annotation_sha256']:
        raise ValueError('Activity annotation changed')
    start, end = scene['interval']
    rows = [row for row in local['activities'].read_text().splitlines()
            if 'act3:' in row and scene['action'] in row and f'[{start}, {end}]' in row]
    if len(rows) != 1:
        raise ValueError('Ambiguous activity interval')
    ids = set(re.findall(r'id1: (\d+)', rows[0]))
    target = scene['frames'][4]
    boxes = {}
    for row in local['geom'].read_text().splitlines():
        if f'ts0: {target},' in row:
            actor = re.search(r'id1: (\d+)', row).group(1)
            if actor in ids:
                boxes[actor] = list(map(int, re.search(r'g0: ([\d -]+)', row).group(1).split()))
    return list(boxes.values()) if len(boxes) == len(ids) and len(ids) >= 2 else [], hashes


def detected_people(detector, bgr):
    # Fixed policy for every scene. Uses no annotated actor positions or action labels.
    detections = detector.predict(bgr, imgsz=640, device='cpu', classes=[0], conf=.5,
                                  max_det=8, verbose=False, save=False)[0].boxes.xyxy.cpu().numpy()
    if len(detections) < 2:
        return []
    def separation(pair):
        a, b = pair
        centers = (a[:2] + a[2:] - b[:2] - b[2:]) / 2
        return np.linalg.norm(centers) / max(1, min(a[3]-a[1], b[3]-b[1]))
    return list(min(itertools.combinations(detections, 2), key=separation))


@torch.inference_mode()
def diagnose(args):
    if args.output.exists():
        raise ValueError('Choose a new report path')
    active = ResearchExchange(args.active)
    _, spec, manifest = validate_assets(args.candidate)
    if manifest['contract'] != active.manifest['contract'] or manifest['files']['encoder.pt'] != active.manifest['files']['encoder.pt']:
        raise ValueError('The heads must share identical RGB features')
    head = spec.TemporalHead().eval()
    head.load_state_dict(torch.load(args.candidate/'head.pt', weights_only=True, map_location='cpu'))
    person, identity = load_person_detector(args.person)
    report = {'scope': 'Post-hoc research diagnosis on exposed windows. Manual boxes use ground truth. Neither crop is deployed.',
              'meva_manifest': digest(MANIFEST), 'person_model': identity['sha256'],
              'models': {k: digest(path/'manifest.json') for k,path in [('installed',args.active), ('candidate',args.candidate)]},
              'windows': []}
    for scene in json.loads(MANIFEST.read_text()):
        images = []
        for frame, sha in zip(scene['frames'], scene['hashes'], strict=True):
            path = args.meva/'raw-windows'/scene['name']/f'{frame}.png'
            if digest(path) != sha:
                raise ValueError('Camera frame changed')
            images.append(cv2.imread(str(path)))
        height, width = images[4].shape[:2]
        annotated, hashes = annotated_people(scene, args.meva)
        automatic = detected_people(person, images[4])
        window = {'scene': scene['name'], 'label': scene['label'], 'frame_size': [width,height],
                  'annotation_sha256':hashes, 'actor_heights_at_224px_input':
                      [round((b[3]-b[1])*224/max(width,height),1) for b in annotated],
                  'crops': {}}
        for name, boxes in [('annotated',annotated), ('automatic',automatic)]:
            if len(boxes) < 2:
                window['crops'][name] = {'status':'no pair'}
                continue
            x1,y1,x2,y2 = pair_region(boxes,width,height)
            features = []
            for image in images:
                crop = cv2.cvtColor(image[y1:y2,x1:x2],cv2.COLOR_BGR2RGB)
                features.append(active.encoder(spec.preprocess(crop).unsqueeze(0)))
            sequence = torch.cat(features).unsqueeze(0)
            crop = {'status':'scored', 'region_xyxy':[x1,y1,x2,y2]}
            for model_name, classifier, threshold in [('installed',active.head,active.manifest['threshold']),
                                                      ('candidate',head,manifest['threshold'])]:
                score = classifier(sequence).softmax(1)[0,1].item()
                if not np.isfinite(score):
                    raise ValueError('Nonfinite crop score')
                crop[model_name] = {'score':score, 'flagged':score >= threshold}
            window['crops'][name] = crop
        report['windows'].append(window)
    with args.output.open('x',encoding='utf-8') as handle:
        json.dump(report,handle,indent=2,allow_nan=False)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ('active','candidate','person','meva','output'):
        parser.add_argument('--'+option, type=Path, required=True)
    results = diagnose(parser.parse_args())
    print(f"Compared regions in {len(results['windows'])} exposed research windows.")
