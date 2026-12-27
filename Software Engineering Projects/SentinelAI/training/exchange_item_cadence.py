"""Evaluate the same seeded object tracker using every original 30 Hz frame."""
import argparse
from io import BytesIO
import hashlib
import json
from pathlib import Path

import av
import cv2
import numpy as np
from PIL import Image
import requests

from .exchange_result_file import publish
from .exchange_seeded_tracker import settings, SOURCE
from .exchange_sources import HTTPRangeFile, digest
from .exchange_visible_item import DATA, LABELS, ROOT, overlap, validate_annotations


CACHE = Path('.local/datasets/exchange/meva-item-cadence')
RECEIPT = DATA/'visible-item-native-frames-20261203.json'
REPORT = DATA/'visible-item-native-tracker-20261203.json'


def restore():
    source = json.loads((DATA/'camera-challenge-20261130.json').read_text())
    training = {r['name']:r for r in source['windows'] if r['split']=='train'}
    known = json.loads((DATA/'camera-challenge-rgb-20261130.json').read_text())
    previous = json.loads(RECEIPT.read_text()) if RECEIPT.exists() else {}
    receipts = {}
    for entry in json.loads(LABELS.read_text())['records']:
        name=entry['recording']
        url=training[name]['source']
        frozen=json.loads((ROOT/name/'frames.json').read_text())
        if frozen['hashes']!=known[name] or url!=frozen['source']:
            raise ValueError('Source no longer matches the frozen 4 Hz sample')
        anchors=dict(zip(frozen['indices'],known[name],strict=True))
        first,last=min(anchors),max(anchors)
        folder=CACHE/name
        folder.mkdir(parents=True,exist_ok=True)
        expected=previous.get(name,{})
        if expected and all((folder/(key+'.png')).exists() and digest(folder/(key+'.png'))==value
                            for key,value in expected['frame_sha256'].items()):
            receipts[name]=expected
            continue
        images={}
        with requests.Session() as client:
            reply=client.head(url,timeout=30)
            reply.raise_for_status()
            remote=HTTPRangeFile(url,int(reply.headers['Content-Length']),client)
            with av.open(remote,format='avi') as container:
                stream=container.streams.video[0]
                stream.codec_context.thread_count=1
                if float(stream.average_rate)!=30:
                    raise ValueError('Expected publisher cadence of 30 Hz')
                origin=stream.start_time or 0
                container.seek(origin+int(max(0,first-60)/30/stream.time_base),stream=stream)
                for f in container.decode(stream):
                    index=round(float((f.pts-origin)*stream.time_base)*30)
                    if remote.downloaded>48*1024**2 or index>last+60:
                        break
                    if first<=index<=last:
                        image=Image.fromarray(f.to_ndarray(format='rgb24'))
                        output=BytesIO()
                        image.save(output,format='PNG')
                        data=output.getvalue()
                        checksum=hashlib.sha256(data).hexdigest()
                        if index in anchors and checksum!=anchors[index]:
                            raise ValueError('Anchor frame differs from previously frozen pixels')
                        temp=folder/f'{index}.part'
                        temp.write_bytes(data)
                        temp.replace(folder/f'{index}.png')
                        images[str(index)]=checksum
                    if len(images)==last-first+1:
                        break
        if set(map(int,images))!=set(range(first,last+1)):
            raise ValueError('Missing native source frames')
        record=dict(source=url,rate=30,first=first,last=last,frame_sha256=images)
        if expected and record!=expected:
            raise ValueError('Native frame checksums changed')
        receipts[name]=record
        print('Verified',len(images),'native frames for',name,flush=True)
    if not previous:
        publish(RECEIPT,receipts,indent=2)
    elif receipts!=previous:
        raise ValueError('Native camera inventory differs')


def evaluate():
    receipts=json.loads(RECEIPT.read_text())
    cv2.setNumThreads(2)
    results=[]
    for entry in json.loads(LABELS.read_text())['records']:
        name=entry['recording']
        source=receipts[name]
        indices=list(range(source['first'],source['last']+1))
        if set(indices)!=set(map(int,source['frame_sha256'])):
            raise ValueError('Incomplete saved native frame set')
        labels={i:(s,b) for i,s,b in entry['frames']}
        seed=next(i for i,(s,b) in labels.items() if s=='A' and b is not None)
        tracker=cv2.TrackerNano_create(settings())
        scores=[]
        for i in indices:
            file=CACHE/name/f'{i}.png'
            data=file.read_bytes()
            if hashlib.sha256(data).hexdigest()!=source['frame_sha256'][str(i)]:
                raise ValueError('Native source frame changed')
            if i<seed:
                continue
            image=cv2.imdecode(np.frombuffer(data,np.uint8),cv2.IMREAD_COLOR)
            if i==seed:
                height,width=image.shape[:2]
                validate_annotations(entry,indices,width,height)
                x,y,r,b=labels[i][1]
                tracker.init(image,(x,y,r-x,b-y))
                continue
            ok,coords=tracker.update(image)
            if i not in labels or labels[i][1] is None:
                continue
            state,target=labels[i]
            x,y,w,h=coords
            box=[x,y,x+w,y+h] if ok else None
            scores.append(dict(frame=i,holder=state,box=box,iou=round(overlap(box,target),4) if box else 0.))
        results.append(dict(recording=name,seed=seed,frames=scores))
    publish(REPORT,dict(scope='Training-only, annotated seed. No automatic proposals or deployment.',
                        source_sha256=digest(RECEIPT),annotations_sha256=digest(LABELS),
                        model_receipt_sha256=digest(SOURCE),code_sha256=digest(Path(__file__)),records=results),indent=2)
    for r in results:
        after=[v for v in r['frames'] if v['holder']=='B']
        print(r['recording'],sum(v['iou']>=.5 for v in after),'/',len(after),'receiver-side boxes')


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('operation',choices=('restore','evaluate'))
    command=cli.parse_args().operation
    (restore if command=='restore' else evaluate)()
