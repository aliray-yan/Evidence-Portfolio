"""Fit a within-window participant selector and evaluate the frozen transfer head."""
from collections import Counter
from functools import lru_cache
import hashlib
import itertools
import json
from pathlib import Path

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
import torch

from backend.visual_exchange import load_person_detector
from . import exchange_action_study as action
from .diagnose_meva_exchange import detected_people, pair_region
from .exchange_action_features import ActionFeatures, ROOT, tensor
from .exchange_camera_visibility import actor_boxes, DATA
from .exchange_motion import descriptor
from .exchange_result_file import publish
from .exchange_sources import digest


MODEL = Path('.local/models/exchange-pose-20261203/yolo26n-pose.pt')
POSE_SHA = 'eb3bb8268828aeaf515cec23a4bfafd793944a86fe9af94ba7823609c14522a9'
DIRECTORY = Path('.local/models/exchange-pose-20261203')
REPORT = DATA/'pose-localization-development-20261203.json'
PROTOCOL = DATA/'pose-localization-protocol-20261203.md'
SOURCES = (('camera-challenge-20261130.json','camera-challenge-rgb-20261130.json','train',
            'training-camera-geometry-20261201.json'),
           ('meva-cohort-20261121.json','meva-cohort-rgb-20261121.json','dev',
            'development-camera-geometry-20261203.json'),
           ('meva-extension-20261123.json','meva-extension-rgb-20261123.json','dev',
            'development-camera-geometry-20261203.json'))


def iou(box, other):
    low=np.maximum(box[:2],other[:2])
    high=np.minimum(box[2:],other[2:])
    common=float(np.prod(np.maximum(0,high-low)))
    area=lambda b: float((b[2]-b[0])*(b[3]-b[1]))
    return common/max(1,area(box)+area(other)-common)


def match_quality(pair, truth):
    if pair is None or len(truth)<2:
        return 0.
    return max(min(iou(pair[0],a),iou(pair[1],b)) for a,b in itertools.permutations(truth,2))


def get_poses(detector, image):
    height,width=image.shape[:2]
    tiles=[(0,0,width,height)]
    if max(height,width)>900:
        w,h=round(width*.58),round(height*.58)
        tiles.extend((x,y,x+w,y+h) for x in (0,width-w) for y in (0,height-h))
    detections=[]
    for x,y,right,bottom in tiles:
        result=detector.predict(image[y:bottom,x:right],imgsz=640,device='cpu',conf=.2,
                                max_det=24,verbose=False,save=False)[0]
        if result.keypoints is None:
            continue
        for box,conf,points in zip(result.boxes.xyxy.cpu().numpy(),result.boxes.conf.cpu().numpy(),
                                   result.keypoints.data.cpu().numpy(),strict=True):
            box=box+np.array([x,y,x,y])
            # Suppress cut-off detections at interior tile boundaries.
            if ((x and box[0]<x+3) or (y and box[1]<y+3)
                    or (right<width and box[2]>right-3) or (bottom<height and box[3]>bottom-3)):
                continue
            points=points.copy()
            points[:,:2]+=[x,y]
            detections.append(dict(box=box.tolist(),conf=float(conf),points=points.tolist()))
    kept=[]
    for person in sorted(detections,key=lambda p:p['conf'],reverse=True):
        if all(iou(person['box'],other['box'])<.45 for other in kept):
            kept.append(person)
        if len(kept)==16:
            break
    return kept


def associate(middle,other):
    if not middle or not other:
        return {}
    overlap=np.array([[iou(a['box'],b['box']) for b in other] for a in middle])
    rows,cols=linear_sum_assignment(-overlap)
    return {int(i):other[j] for i,j in zip(rows,cols) if overlap[i,j]>=.20}


def relative(person):
    box=np.asarray(person['box'])
    center=(box[:2]+box[2:])/2
    height=max(1,box[3]-box[1])
    points=np.asarray(person['points'])[9:11]
    return center,height,points


def pair_features(tracks,a,b):
    spans=[]
    offsets=[]
    for frame in tracks:
        if a not in frame or b not in frame:
            continue
        ca,ha,wa=relative(frame[a])
        cb,hb,wb=relative(frame[b])
        scale=(ha+hb)/2
        da,db=wa[wa[:,2]>=.30,:2],wb[wb[:,2]>=.30,:2]
        hands=min((np.linalg.norm(x-y)/scale for x in da for y in db),default=2.)
        reach=min([np.linalg.norm(x-cb)/scale for x in da]+[np.linalg.norm(y-ca)/scale for y in db]+[2.])
        spans.append([np.linalg.norm(ca-cb)/scale,abs(ha-hb)/scale,iou(frame[a]['box'],frame[b]['box']),
                      min(2.,hands),reach,float(bool(len(da) and len(db))), (frame[a]['conf']+frame[b]['conf'])/2])
        offsets.append(np.concatenate(((wa[:,:2]-ca)/ha,(wb[:,:2]-cb)/hb)))
    values=np.asarray(spans)
    # Only confidently visible wrists in both frames contribute to wrist travel.
    travel=[]
    for i in range(len(offsets)-1):
        for ix,person in enumerate((a,b)):
            present=[t for t in tracks if a in t and b in t]
            u=np.asarray(present[i][person]['points'])[9:11,2]
            v=np.asarray(present[i+1][person]['points'])[9:11,2]
            visible=(u>=.3)&(v>=.3)
            movement=offsets[i+1][2*ix:2*ix+2]-offsets[i][2*ix:2*ix+2]
            travel.extend(np.linalg.norm(movement[visible],axis=1))
    return np.concatenate((values.mean(axis=0),values.min(axis=0),np.ptp(values,axis=0),
                           [len(values)/len(tracks),max(travel,default=0.)]))


@lru_cache(maxsize=1)
def code_hash():
    return digest(Path(__file__))


def source_rows():
    rows=[]
    for names,hashes,split,annotations in SOURCES:
        geometry=json.loads((DATA/annotations).read_text())
        pixels=json.loads((DATA/hashes).read_text())
        for r in json.loads((DATA/names).read_text())['windows']:
            if r['split']==split:
                rows.append((r,pixels[r['name']],geometry[r['name']]))
    if Counter(r['split'] for r,_,_ in rows)!={'train':22,'dev':14}:
        raise ValueError('Unexpected number of camera windows')
    for key in ('camera','day','name'):
        if {r[key] for r,_,_ in rows if r['split']=='train'} & {r[key] for r,_,_ in rows if r['split']=='dev'}:
            raise ValueError(f'{key} is shared between training and development')
    return rows


def prepare(detector, row, hashes, geom):
    files=sorted((ROOT/'meva'/row['name']).glob('rgb_*.png'))
    if len(files)!=8 or [digest(f) for f in files]!=hashes:
        raise ValueError('The source frames differ from the frozen inventory')
    key=hashlib.sha256(json.dumps([hashes,POSE_SHA,code_hash()]).encode()).hexdigest()
    cache=DIRECTORY/'pose-cache'/(key+'.json')
    if cache.exists():
        people=json.loads(cache.read_text())
    else:
        people=[get_poses(detector,cv2.imread(str(files[ix]))) for ix in (1,4,7)]
        publish(cache,people)
    mid=people[1]
    tracks=[associate(mid,people[0]),dict(enumerate(mid)),associate(mid,people[2])]
    proposals=[]
    for a,b in itertools.combinations(range(len(mid)),2):
        ca,ha,_=relative(mid[a])
        cb,hb,_=relative(mid[b])
        if np.linalg.norm(ca-cb) <= 2.5*(ha+hb)/2:
            boxes=[mid[a]['box'],mid[b]['box']]
            proposals.append((boxes,pair_features(tracks,a,b)))
    truth=actor_boxes(row,int(files[4].stem.split('_')[-1]),geom)
    return dict(row=row,files=files,truth=truth,proposals=proposals)


def fit(examples):
    features,labels,weights=[],[],[]
    for e in examples:
        if not e['truth']:
            continue
        pairs=[(x,match_quality(boxes,e['truth'])) for boxes,x in e['proposals']]
        for condition,label in ((lambda q:q>=.35,1),(lambda q:q<.15,0)):
            bucket=[x for x,q in pairs if condition(q)]
            for x in bucket:
                features.append(x)
                labels.append(label)
                weights.append(1/len(bucket))
    if len(set(labels))!=2:
        raise ValueError('Both matching pairs and bystanders are needed for training')
    scaler=StandardScaler().fit(features,sample_weight=weights)
    model=LogisticRegression(C=.25,max_iter=1000,random_state=42)
    model.fit(scaler.transform(features),labels,sample_weight=weights)
    return scaler,model,dict(positive=labels.count(1),negative=labels.count(0))


def local_score(encoder,head,frames,pair):
    h,w=frames[4].shape[:2]
    cropped=frames
    if pair is not None:
        x,y,r,b=pair_region(pair,w,h)
        if min(r-x,b-y)>=20 and (r-x)*(b-y)<=.9*h*w:
            cropped=[img[y:b,x:r] for img in frames]
    view=tensor(cropped)
    with torch.inference_mode():
        reps=encoder.encoder(torch.stack([view,view[:,4:5].expand_as(view)])).numpy()
    motion=reps[0]-reps[1]
    features=np.concatenate([reps[0],motion,reps[0],motion,descriptor(cropped)])[None,:]
    return float(action.score(features,head)[0])


def experiment():
    if REPORT.exists():
        raise FileExistsError(REPORT)
    if digest(MODEL)!=POSE_SHA:
        raise ValueError('Pose model differs from the published asset')
    pose,_=load_person_detector(MODEL)
    if pose.task!='pose':
        raise ValueError('Expected 17-keypoint pose inference')
    examples=[]
    for row,pixels,geom in source_rows():
        examples.append(prepare(pose,row,pixels,geom))
        print('Prepared pose',len(examples),'/ 36',flush=True)
    scaler,model,counts=fit([e for e in examples if e['row']['split']=='train'])
    encoder=ActionFeatures()
    head=json.loads((action.WORK/'head.json').read_text())
    if head['variant']!='local' or head['route']!='all_views' or head['contract']!=encoder.contract:
        raise ValueError('A different action classifier is installed for this experiment')
    decisions=[]
    for e in examples:
        row=e['row']
        if row['split']!='dev':
            continue
        frames=[cv2.cvtColor(cv2.imread(str(f)),cv2.COLOR_BGR2RGB) for f in e['files']]
        original=detected_people(encoder.person,cv2.cvtColor(frames[4],cv2.COLOR_RGB2BGR))
        old_pair=original if len(original)==2 else None
        selected=None
        if e['proposals']:
            ranking=model.decision_function(scaler.transform([x for _,x in e['proposals']]))
            selected=e['proposals'][int(np.argmax(ranking))][0]
        old=local_score(encoder,head,frames,old_pair)
        new=local_score(encoder,head,frames,selected) if selected is not None else old
        decisions.append(dict(name=row['name'],label=row['label'],annotated_actors=len(e['truth']),
                              proposals=len(e['proposals']),used_fallback=selected is None,
                              old_located=match_quality(old_pair,e['truth'])>=.35,
                              pose_located=match_quality(selected,e['truth'])>=.35,
                              old_score=old,pose_score=new,old_flag=old>=head['threshold'],pose_flag=new>=head['threshold']))
    metrics={}
    for method in ('old','pose'):
        metrics[method]=dict(located=sum(r[method+'_located'] for r in decisions),
                             transfers=sum(r[method+'_flag'] for r in decisions if r['label']),
                             false_alerts=sum(r[method+'_flag'] for r in decisions if not r['label']))
    old,new=metrics['old'],metrics['pose']
    if (old['transfers'],old['false_alerts'])!=(5,1):
        raise ValueError('The original fourteen development decisions could not be reproduced in aggregate')
    result=dict(scope='Previously used development cameras. No release decision or field accuracy claim.',
                eligible_for_fresh_test=(new['located']>=old['located']+3 and new['transfers']>=4 and new['false_alerts']<=1),
                protocol_sha256=digest(PROTOCOL),pose_sha256=POSE_SHA,code_sha256=code_hash(),
                action_head_sha256=digest(action.WORK/'head.json'),training_pairs=counts,
                mean=scaler.mean_.tolist(),scale=scaler.scale_.tolist(),coef=model.coef_[0].tolist(),
                bias=float(model.intercept_[0]),metrics=metrics,windows=decisions)
    publish(REPORT,result,indent=2)
    print(metrics,'Advance:',result['eligible_for_fresh_test'],flush=True)


if __name__=='__main__':
    experiment()
