"""CPU-only research screen using the human review as coarse spatial supervision."""
from collections import Counter
from itertools import combinations
import hashlib
import json
from pathlib import Path

import cv2
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
import torch
from torchvision.models.video import r3d_18

from . import exchange_pose_localization as pose
from .automatic_exchange_items import wrists
from .exchange_action_features import WEIGHTS, tensor
from .exchange_camera_visibility import actor_boxes
from .exchange_label_review import PACK
from .exchange_result_file import publish
from .exchange_sources import digest
from .exchange_visible_item import DATA, ROOT


EXPORT = '8dfba6ee9811d6f8bd8b92850f6c56f560fbf139f1a6d62debedde30585877b4'
REVIEW = PACK / 'completed' / (EXPORT + '.json')
PROTOCOL = DATA / 'reviewer-region-protocol-20261209.md'
RESULT = DATA / 'reviewer-region-development-20261209.json'
HEAD = Path('.local/models/exchange-reviewer-region-20261209/head.json')
ENCODER_SHA = 'b3b3357ead25631ec9c57362ff2128a92d0427e01e2cd184951a44380c3f2e9d'


def center(box):
    return (np.asarray(box[:2]) + box[2:]) / 2


def region(cx, cy, span, width, height):
    # Fix the crop across the sequence. Keep large scene-wide crops out.
    side = min(int(max(24, round(span))), width, height, int(np.sqrt(.20 * width * height)))
    x = int(np.clip(round(cx - side/2), 0, width - side))
    y = int(np.clip(round(cy - side/2), 0, height - side))
    return (x, y, x + side, y + side)


def movement(frames):
    h, w = frames[0].shape[:2]
    width = min(480, w)
    size = (width, max(1, round(h * width / w)))
    small = [cv2.resize(cv2.cvtColor(f, cv2.COLOR_RGB2GRAY), size, interpolation=cv2.INTER_AREA)
             for f in frames]
    return np.mean([cv2.absdiff(a, b) for a,b in zip(small, small[1:])], axis=0).astype(np.float32)


def proposals(frames, observations):
    h, w = frames[0].shape[:2]
    motion = movement(frames)
    mh, mw = motion.shape
    mask = (motion > max(6., np.percentile(motion, 92))).astype(np.uint8)
    mask = cv2.dilate(mask, np.ones((5, 5), np.uint8))
    n, _, stats, _ = cv2.connectedComponentsWithStats(mask)
    boxes = set()
    for i in sorted(range(1, n), key=lambda i: -int(stats[i, cv2.CC_STAT_AREA]))[:10]:
        x, y, dx, dy, area = stats[i]
        if area >= 8:
            boxes.add(region((x + dx/2)*w/mw, (y + dy/2)*h/mh, max(48, 1.6*max(dx*w/mw, dy*h/mh)), w, h))
    mid = observations[1]
    for p in mid:
        cx, cy = center(p['box'])
        height = p['box'][3] - p['box'][1]
        boxes.add(region(cx, cy, height*1.25, w, h))
        for hx, hy in wrists(p):
            boxes.add(region(hx, hy, height*.85, w, h))
    for a, b in combinations(mid, 2):
        ca, cb = center(a['box']), center(b['box'])
        height = max(a['box'][3]-a['box'][1], b['box'][3]-b['box'][1])
        separation = np.linalg.norm(ca-cb)
        if separation <= 1.7*height:
            boxes.add(region(*((ca+cb)/2), max(1.25*height, 1.6*separation), w, h))
    result = []
    for box in sorted(boxes):
        cx, cy = center(box)
        x,y,r,b = box
        local = motion[int(y*mh/h):max(int(y*mh/h)+1, int(np.ceil(b*mh/h))),
                       int(x*mw/w):max(int(x*mw/w)+1, int(np.ceil(r*mw/w)))]
        dist, count = [], []
        for people in observations:
            ds = sorted(np.linalg.norm(hand-[cx,cy])/(r-x) for p in people for hand in wrists(p))
            dist.append([min(2., val) for val in (ds+[2.,2.])[:2]])
            count.append(sum(x <= center(p['box'])[0] <= r and y <= center(p['box'])[1] <= b for p in people))
        features = [np.log((r-x)/max(h,w)), np.mean(local)/25, np.quantile(local,.9)/40,
                    np.mean(local > 10), np.mean(count), min(count), *np.mean(dist,axis=0),
                    *np.min(dist,axis=0)]
        result.append((box,features))
    return result


def label_fit(box, targets):
    """Use distance to reviewed centers and crop scale. Labels may span both people."""
    side = box[2]-box[0]
    middle = center(box)
    return float(np.mean([np.exp(-2*np.linalg.norm(center(t)-middle)/side) *
                          np.exp(-.4*abs(np.log(side/max(1, max(t[2]-t[0], t[3]-t[1])))))
                          for t in targets]))


def fit_linear(features, labels, weights=None, *, regularization):
    x = np.asarray(features)
    if set(labels) != {0,1} or not np.isfinite(x).all():
        raise ValueError('Both training classes and finite features required')
    scaler = StandardScaler().fit(x, sample_weight=weights)
    model = LogisticRegression(C=regularization, class_weight='balanced', max_iter=1200,
                               random_state=42).fit(scaler.transform(x), labels, sample_weight=weights)
    return dict(mean=scaler.mean_.tolist(),scale=scaler.scale_.tolist(),
                coef=model.coef_[0].tolist(),bias=float(model.intercept_[0]))


def scores(model, features):
    z=(np.asarray(features)-model['mean'])/model['scale']
    return 1/(1+np.exp(-np.clip(z@model['coef']+model['bias'], -50, 50)))


def selector(examples):
    xs, ys, ws = [], [], []
    for e in examples:
        if e['review']['outcome'] != 'transfer' or not e['options']:
            continue
        targets=[f['box'] for f in e['review']['frames'] if f['box']]
        ranked=sorted(((label_fit(box, targets), ix) for ix,(box, _) in enumerate(e['options'])), reverse=True)
        # Teach only plausible matches. Middle ranks can overlap the same interaction.
        for label, bucket in [(1, [r for r in ranked[:2] if r[0]>=.30]),
                              (0, [r for r in ranked if r[0]<.14][:16])]:
            for _,ix in bucket:
                xs.append(e['options'][ix][1]); ys.append(label); ws.append(1/len(bucket))
    return fit_linear(xs,ys,ws,regularization=.35)


def choose(options, model):
    if not options:
        return None
    idx = int(np.argmax(scores(model, [features for _,features in options])))
    return options[idx][0]


def read_frames(files):
    return [cv2.cvtColor(cv2.imread(str(p)),cv2.COLOR_BGR2RGB) for p in files]


def source_example(row, hashes, reviewed=None):
    files=sorted((ROOT/row['name']).glob('rgb_*.png'))
    if len(files)!=8 or [digest(p) for p in files]!=hashes:
        raise ValueError('Camera pixels changed')
    indices=[int(p.stem.split('_')[-1]) for p in files]
    if reviewed is not None and indices!=[f['index'] for f in reviewed['frames']]:
        raise ValueError('Review points to other frames')
    key=hashlib.sha256(json.dumps([hashes,pose.POSE_SHA,pose.code_hash()]).encode()).hexdigest()
    cache=pose.DIRECTORY/'pose-cache'/(key+'.json')
    if cache.exists():
        observations=json.loads(cache.read_text())
    else:
        from backend.visual_exchange import load_person_detector
        detector,_=load_person_detector(pose.MODEL)
        observations=[pose.get_poses(detector,cv2.imread(str(files[i]))) for i in (1,4,7)]
        publish(cache,observations)
    return dict(row=row,files=files,indices=indices,review=reviewed,
                options=proposals(read_frames(files),observations))


@torch.inference_mode()
def embedding(encoder, files, box):
    x,y,r,b = box
    clip=tensor([f[y:b,x:r] for f in read_frames(files)])
    pair=torch.stack([clip,clip[:,4:5].expand_as(clip)])
    moving,still=encoder(pair).numpy()
    return np.concatenate([v/max(1e-6,np.linalg.norm(v)) for v in (moving,moving-still)])


def cross_camera_inputs(examples, encoder):
    features, labels, rows = [], [], []
    for camera in sorted({e['row']['camera'] for e in examples}):
        model=selector([e for e in examples if e['row']['camera'] != camera])
        for e in examples:
            if e['row']['camera'] != camera or e['review']['outcome']=='indeterminate':
                continue
            box=choose(e['options'],model)
            rows.append(dict(recording=e['row']['name'],camera=camera,outcome=e['review']['outcome'],box=box))
            if box is not None:
                features.append(embedding(encoder,e['files'],box))
                labels.append(int(e['review']['outcome']=='transfer'))
    return features, labels, rows


def development_result(predictions):
    positive=[p for p in predictions if p['publisher_transfer']]
    negative=[p for p in predictions if not p['publisher_transfer']]
    known=[p for p in positive if p['actors_covered'] is not None]
    located=sum(p['actors_covered'] for p in known)
    hits=sum(p['flag'] for p in positive)
    false=sum(p['flag'] for p in negative)
    return dict(transfers=len(positive),ordinary_contacts=len(negative),detected=hits,false_alerts=false,
                transfer_windows_with_actor_reference=len(known),located_transfers=located,
                detected_and_located=sum(p['flag'] and p['actors_covered'] for p in known),
                missing_proposal=sum(p['region'] is None for p in predictions),
                eligible_for_fresh_test=bool(len(positive)==len(negative)==7 and hits>=4 and false<=1 and
                                             known and 2*located>=len(known)))


def run():
    if RESULT.exists():
        raise FileExistsError(RESULT)
    if (digest(REVIEW)!='1c0b33e7eca01ad0a6ef06821ccbafff541b41c41bf2ee8ce3998ebc8350be59' or
            digest(WEIGHTS)!=ENCODER_SHA or digest(pose.MODEL)!=pose.POSE_SHA):
        raise ValueError('The frozen review or a pretrained model has changed')
    doc=json.loads(REVIEW.read_text())
    reviewed={r['recording']:r for r in doc['records']}
    rows=pose.source_rows()
    if set(reviewed)!={r['name'] for r,_,_ in rows if r['split']=='train'} or doc['source_export_sha256']!=EXPORT:
        raise ValueError('Review differs from the training partition')
    cv2.setNumThreads(1)
    torch.set_num_threads(2)
    encoder=r3d_18(weights=None)
    encoder.load_state_dict(torch.load(WEIGHTS,map_location='cpu',weights_only=True))
    encoder.fc=torch.nn.Identity()
    encoder.eval()
    examples=[source_example(r,pixels,reviewed[r['name']]) for r,pixels,_ in rows if r['split']=='train']
    x,y,regions=cross_camera_inputs(examples,encoder)
    head=dict(selector=selector(examples),classifier=fit_linear(x,y,regularization=.01),cutoff=.5,
              encoder_sha256=ENCODER_SHA,pose_sha256=pose.POSE_SHA,review_sha256=digest(REVIEW),
              code_sha256=digest(Path(__file__)),protocol_sha256=digest(PROTOCOL),training_regions=regions)
    if HEAD.exists():
        if json.loads(HEAD.read_text())!=json.loads(json.dumps(head)):
            raise ValueError('Existing research head differs from the current fit')
    else:
        publish(HEAD,head)
    print('Frozen research head. Training clips:',dict(Counter(y)),flush=True)
    predictions=[]
    for row,pixels,geometry in rows:
        if row['split']!='dev':
            continue
        e=source_example(row,pixels)
        box=choose(e['options'],head['selector'])
        score=None if box is None else float(scores(head['classifier'],[embedding(encoder,e['files'],box)])[0])
        # Publisher positions are accessed only after prediction to score location.
        truth=actor_boxes(row,e['indices'][4],geometry)
        covered=None if len(truth)<2 else bool(box and all(
            box[0]<=center(p)[0]<=box[2] and box[1]<=center(p)[1]<=box[3] for p in truth))
        predictions.append(dict(recording=row['name'],camera=row['camera'],indices=e['indices'],region=box,
                                score=score,flag=score is not None and score>=head['cutoff'],
                                publisher_transfer=bool(row['label']),actors_covered=covered))
    metrics=development_result(predictions)
    result=dict(head_sha256=digest(HEAD),review_export_sha256=EXPORT,protocol_sha256=digest(PROTOCOL),
                reviewed_outcomes=dict(Counter(r['outcome'] for r in reviewed.values())),
                reviewed_states=dict(Counter(f['state'] for r in reviewed.values() for f in r['frames'])),
                training_windows_used=len(y),metrics=metrics,windows=predictions)
    publish(RESULT,result,indent=2)
    print(json.dumps(metrics),flush=True)


if __name__=='__main__':
    run()
