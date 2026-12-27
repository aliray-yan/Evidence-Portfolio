"""Offline test of object proposals and visual change of holder on camera footage."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re

import cv2
import numpy as np
from scipy.optimize import linear_sum_assignment

from backend.visual_exchange import load_person_detector
from .exchange_pose_localization import MODEL, POSE_SHA, get_poses, iou, source_rows
from .exchange_result_file import publish
from .exchange_sources import digest
from .exchange_visible_item import DATA, LABELS, ROOT, validate_annotations


WEIGHT = Path('.local/models/exchange-yoloe-20261208/yoloe-11s-seg-pf.pt')
RECEIPT = DATA/'yoloe-source-20261208.json'
PROTOCOL = DATA/'automatic-item-protocol-20261208.md'
OUTPUT = DATA/'automatic-item-development-20261208.json'
CACHE = Path('.local/exchange-research/automatic-items-20261208')
# Only object categories relevant to a visible portable handover. The open
# vocabulary label is used to filter boxes and is never reported as evidence.
PORTABLE = re.compile(r'\b(bottle|book|card|case|bill|cash|bag|box|envelope|paper|'
                      r'packet|wallet|purse|parcel|phone|cellphone|notebook|coupon|'
                      r'cup|mug|ticket|folder|pouch|package|pen|can|tube|magazine|'
                      r'pencil|coin|key|receipt|document|container|carton|wrapper|'
                      r'ball|marker|flask|leaflet|toy|remote|tablet|badge|pass)\b')


def wrists(person):
    points = np.asarray(person['points'])[9:11]
    return points[points[:,2] >= .30, :2]


def search_areas(people, shape):
    h,w = shape[:2]
    ranked = []
    for i,person in enumerate(people):
        hands = wrists(person)
        if not len(hands):
            continue
        height = person['box'][3]-person['box'][1]
        for hand in hands:
            dist = min((np.linalg.norm(hand-other)/max(height,1)
                        for j,p in enumerate(people) if i!=j for other in wrists(p)),default=3.)
            size = min(max(128,round(.85*height)),512,h,w)
            x = int(np.clip(round(hand[0]-size/2),0,w-size))
            y = int(np.clip(round(hand[1]-size/2),0,h-size))
            ranked.append((dist,-person['conf'],[x,y,x+size,y+size]))
    chosen=[]
    for _,__,area in sorted(ranked):
        if all(iou(area,old)<.55 for old in chosen):
            chosen.append(area)
        if len(chosen)==4:
            break
    return [[0,0,w,h],*chosen]


def extract(image, pose, detector):
    people = get_poses(pose,image)
    found = []
    for x,y,r,b in search_areas(people,image.shape):
        result=detector.predict(image[y:b,x:r],imgsz=416,device='cpu',conf=.12,
                                max_det=35,verbose=False,save=False)[0]
        for box,number,score in zip(result.boxes.xyxy.tolist(),result.boxes.cls.tolist(),
                                    result.boxes.conf.tolist(),strict=True):
            if not PORTABLE.search(result.names[int(number)].lower().replace('_',' ')):
                continue
            rect=np.rint(np.array(box)+[x,y,x,y]).astype(int)
            left,top,right,bottom=rect
            if min(right-left,bottom-top)<4:
                continue
            hsv=cv2.cvtColor(image[top:bottom,left:right],cv2.COLOR_BGR2HSV)
            hist=cv2.calcHist([hsv],[0,1],None,[8,4],[0,180,0,256]).ravel()
            hist/=max(hist.sum(),1)
            found.append(dict(box=rect.tolist(),score=score,appearance=hist.tolist()))
    kept=[]
    for obj in sorted(found,key=lambda v:-v['score']):
        if all(iou(obj['box'],other['box'])<.45 for other in kept):
            kept.append(obj)
    return dict(people=people,objects=kept)


def person_ids(people, previous, next_id):
    assigned={}
    if previous and people:
        matrix=np.array([[iou(p['box'],q['box']) for q in people] for _,p in previous])
        a,b=linear_sum_assignment(-matrix)
        assigned={int(j):previous[i][0] for i,j in zip(a,b) if matrix[i,j]>=.30}
    result=[]
    for j,person in enumerate(people):
        if j not in assigned:
            assigned[j]=next_id
            next_id+=1
        result.append((assigned[j],person))
    return result,next_id


def near_holder(box, people):
    rect=np.array(box)
    candidates=[]
    for pid,person in people:
        hand=wrists(person)
        height=person['box'][3]-person['box'][1]
        if not len(hand) or max(rect[2:]-rect[:2])>height*.70:
            continue
        dist=np.linalg.norm(hand-np.clip(hand,rect[:2],rect[2:]),axis=1).min()/max(height,1)
        candidates.append((dist,pid))
    candidates.sort()
    if not candidates or candidates[0][0]>.18:
        return None,False
    if len(candidates)>1 and candidates[1][0]-candidates[0][0]<.035:
        return None,True
    return candidates[0][1],True


def link_cost(old,new):
    a,b=np.array(old['box']),np.array(new['box'])
    sa,sb=a[2:]-a[:2],b[2:]-b[:2]
    size=np.linalg.norm(sa)+np.linalg.norm(sb)
    motion=np.linalg.norm((a[:2]+a[2:])-(b[:2]+b[2:]))/max(size,1)
    ratio=np.prod(sa)/max(1,np.prod(sb))
    similarity=np.minimum(old['appearance'],new['appearance']).sum()
    if not .28 <= ratio <= 3.6 or motion>1.9 or similarity<.36:
        return 100.
    return motion+.7*(1-similarity)+.2*(1-iou(a,b))


def exchanges(observations):
    previous=[]
    next_id=0
    tracks=[]
    seen_two=False
    for i,frame in enumerate(observations):
        previous,next_id=person_ids(frame['people'],previous,next_id)
        seen_two |= sum(bool(len(wrists(p))) for _,p in previous)>=2
        objects=[]
        for obj in frame['objects']:
            owner,near=near_holder(obj['box'],previous)
            if near:
                objects.append({**obj,'owner':owner,'frame':i,'present':{pid for pid,_ in previous}})
        active=[t for t in tracks if i-t[-1]['frame']<=2]
        used=set()
        if active and objects:
            costs=np.array([[link_cost(t[-1],v) for v in objects] for t in active])
            ri,ci=linear_sum_assignment(costs)
            for a,b in zip(ri,ci):
                if costs[a,b]<=1.65:
                    active[a].append(objects[b])
                    used.add(b)
        tracks.extend([v] for j,v in enumerate(objects) if j not in used)
    events=[]
    for track in tracks:
        reliable=[v for v in track if v['owner'] is not None]
        for a,b,c,d in zip(reliable,reliable[1:],reliable[2:],reliable[3:]):
            if (a['owner']!=b['owner'] or c['owner']!=d['owner'] or b['owner']==c['owner']
                    or any({a['owner'],d['owner']}-v['present'] for v in (a,b,c,d))):
                continue
            first,last=np.array(a['box']),np.array(d['box'])
            distance=np.linalg.norm((first[:2]+first[2:]-last[:2]-last[2:])/2)
            if distance<.5*np.linalg.norm(first[2:]-first[:2]):
                continue
            events.append([dict(frame=v['frame'],box=v['box']) for v in (a,b,c,d)])
            break
    return events,bool(seen_two)


def evaluate():
    from ultralytics import YOLOE
    if OUTPUT.exists():
        raise FileExistsError(OUTPUT)
    weight_sha=digest(WEIGHT)
    receipt=json.loads(RECEIPT.read_text())
    if weight_sha!=receipt['sha256'] or weight_sha!=receipt['publisher_sha256'] or digest(MODEL)!=POSE_SHA:
        raise ValueError('Publisher weights changed')
    pose,_=load_person_detector(MODEL)
    detector=YOLOE(str(WEIGHT))
    labeled={r['recording']:r for r in json.loads(LABELS.read_text())['records']}
    results=[]
    code_sha=digest(Path(__file__))
    for row,hashes,_ in source_rows():
        name=row['name']
        if row['split']=='train' and name not in labeled:
            continue
        files=sorted((ROOT/name).glob('rgb_*.png'))
        if [digest(p) for p in files]!=hashes:
            raise ValueError('Camera pixels changed')
        frames=[]
        indices=[]
        for file,sha in zip(files,hashes,strict=True):
            indices.append(int(file.stem.split('_')[-1]))
            key=hashlib.sha256((code_sha+weight_sha+POSE_SHA+sha).encode()).hexdigest()
            saved=CACHE/(key+'.json')
            if saved.exists():
                observation=json.loads(saved.read_text())
            else:
                observation=extract(cv2.imread(str(file)),pose,detector)
                publish(saved,observation)
            frames.append(observation)
        events,two=exchanges(frames)
        annotation_matches=[]
        if name in labeled:
            h,w=cv2.imread(str(files[0])).shape[:2]
            validate_annotations(labeled[name],indices,w,h)
            for index,state,box in labeled[name]['frames']:
                if box is None:
                    continue
                pos=indices.index(index)
                overlap=max((iou(v['box'],box) for v in frames[pos]['objects']),default=0.)
                annotation_matches.append(dict(index=index,holder=state,best_iou=round(overlap,4)))
        evidence=[[dict(index=indices[v['frame']],box=v['box']) for v in event] for event in events]
        results.append(dict(recording=name,split=row['split'],label=row['label'],indices=indices,
                            two_people=two,events=evidence,annotation_matches=annotation_matches))
        print('Evaluated',len(results),'of 17',flush=True)
    train=[r for r in results if r['split']=='train']
    dev=[r for r in results if r['split']=='dev']
    if len(train)!=3 or len(dev)!=14 or sum(r['label'] for r in dev)!=7:
        raise ValueError('Incomplete comparison')
    paired=sum(all(any(v['holder']==state and v['best_iou']>=.5 for v in r['annotation_matches'])
                   for state in ('A','B')) for r in train)
    hits=sum(bool(r['events']) for r in dev if r['label'])
    false=sum(bool(r['events']) for r in dev if not r['label'])
    metrics=dict(items_localized_both_sides=paired,development_transfers=hits,development_false_alerts=false,
                 windows_without_two_people=sum(not r['two_people'] for r in dev))
    publish(OUTPUT,dict(protocol_sha256=digest(PROTOCOL),code_sha256=code_sha,pose_sha256=POSE_SHA,
                        object_model_sha256=weight_sha,annotations_sha256=digest(LABELS),metrics=metrics,
                        eligible_for_fresh_test=paired>=2 and hits>=4 and false<=1,windows=results),indent=2)
    print(metrics,flush=True)


if __name__=='__main__':
    evaluate()
