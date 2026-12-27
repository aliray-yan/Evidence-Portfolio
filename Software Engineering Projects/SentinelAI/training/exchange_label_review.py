"""Build and validate a private, label-blind offline review of training footage."""
import argparse
import hashlib
import json
from pathlib import Path

from PIL import Image

from .exchange_result_file import publish
from .exchange_sources import digest
from .exchange_visible_item import DATA, ROOT


PACK = Path('.local/exchange-research/item-label-review')
INDEX = Path('.local/exchange-research/object-visibility-training/index.json')
TEMPLATE = Path(__file__).with_name('exchange_label_review.html')
STATES = {'holder_A','holder_B','both','holder_unclear','item_unseen'}
OUTCOMES = {'transfer','no_visible_transfer','indeterminate'}


def package_id(records, mapping_sha256):
    identity = {'clips': records, 'mapping_sha256': mapping_sha256}
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def prepare():
    mapping=json.loads(INDEX.read_text())
    camera=json.loads((DATA/'camera-challenge-20261130.json').read_text())
    train={r['name'] for r in camera['windows'] if r['split']=='train'}
    if {v['source'] for v in mapping.values()}!=train or len(mapping)!=len(train):
        raise ValueError('Review inventory must contain the complete training partition')
    hashes=json.loads((DATA/'camera-challenge-rgb-20261130.json').read_text())
    PACK.mkdir(parents=True,exist_ok=True)
    records=[]
    for key,raw in sorted(mapping.items()):
        files=sorted((ROOT/raw['source']).glob('rgb_*.png'))
        if [digest(p) for p in files]!=hashes[raw['source']]:
            raise ValueError('A review source changed')
        records_frames=[]
        rect=raw['crop']
        for file,frame in zip(files,raw['frames'],strict=True):
            if int(file.stem.split('_')[-1])!=frame:
                raise ValueError('Frame/source index mismatch')
            with Image.open(file) as image:
                width,height=image.size
                x,y,r,b=rect
                if not 0<=x<r<=width or not 0<=y<b<=height:
                    raise ValueError('Invalid human-review crop')
                target=f'{key}-{frame}.png'
                image.crop(rect).save(PACK/target)
            records_frames.append(dict(index=frame,image=target,sha256=digest(PACK/target)))
        records.append(dict(id=key,width=r-x,height=b-y,frames=records_frames))
    mapping_sha256 = digest(INDEX)
    manifest = dict(package=package_id(records, mapping_sha256), clips=records,
                    mapping_sha256=mapping_sha256)
    (PACK/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    # Local file URLs can open static assets without granting browser network access.
    (PACK/'review.html').write_text(TEMPLATE.read_text(encoding='utf-8').replace(
        '/*REVIEW_MANIFEST*/null',json.dumps(manifest,separators=(',',':'))),encoding='utf-8')
    print('Ready:',(PACK/'review.html').resolve(),len(records),'windows')


def validate(document, manifest, *, complete=True):
    if not isinstance(document, dict) or type(document.get('format')) is not int or document['format'] != 1 or document.get('package')!=manifest['package']:
        raise ValueError('The review belongs to another export or package version')
    clips={row['id']:row for row in manifest['clips']}
    decisions=document.get('reviews')
    if not isinstance(decisions,dict) or set(decisions)-set(clips) or (complete and set(decisions)!=set(clips)):
        raise ValueError('Incomplete or unexpected review windows')
    for key,review in decisions.items():
        clip=clips[key]
        if not isinstance(review,dict) or not isinstance(review.get('outcome'),str) or review['outcome'] not in OUTCOMES:
            raise ValueError(f'{key} needs an interaction outcome')
        rows=review.get('frames')
        expected={str(f['index']) for f in clip['frames']}
        if not isinstance(rows,dict) or set(rows)!=expected:
            raise ValueError(f'{key} needs all eight frames reviewed')
        for index,r in rows.items():
            if not isinstance(r,dict) or not isinstance(r.get('state'),str) or r['state'] not in STATES or 'box' not in r:
                raise ValueError(f'{key}/{index} needs a visibility or holder label')
            box=r.get('box')
            if r['state']=='item_unseen':
                if box is not None:
                    raise ValueError('An unseen item cannot have a visible box')
            elif not (isinstance(box,list) and len(box)==4 and all(type(n) is int for n in box)
                      and 0<=box[0]<box[2]<=clip['width'] and 0<=box[1]<box[3]<=clip['height']):
                raise ValueError(f'{key}/{index} needs an in-bounds box for the visible item')
        if review['outcome']=='transfer':
            states=[rows[str(f['index'])]['state'] for f in clip['frames']]
            if 'holder_A' not in states or 'holder_B' not in states or states.index('holder_A')>=max(
                    i for i,state in enumerate(states) if state=='holder_B'):
                raise ValueError(f'{key} needs visible evidence with each holder to label a transfer')


def accept(path):
    if path.stat().st_size > 1024 * 1024:
        raise ValueError('Review exceeds the maximum file size')
    doc=json.loads(path.read_text(encoding='utf-8-sig'))
    manifest=json.loads((PACK/'manifest.json').read_text())
    mapping_sha256 = digest(INDEX)
    if (manifest.get('mapping_sha256') != mapping_sha256 or
            manifest['package'] != package_id(manifest['clips'], mapping_sha256)):
        raise ValueError('The source mapping or package changed. Rebuild and use the matching review.')
    validate(doc,manifest)
    original=json.loads(INDEX.read_text())
    native=[]
    for clip in manifest['clips']:
        key=clip['id']
        x,y,_,_=original[key]['crop']
        decision=doc['reviews'][key]
        frames=[]
        for frame in clip['frames']:
            index=frame['index']
            image = PACK / f'{key}-{index}.png'
            if frame['image'] != image.name or digest(image) != frame['sha256']:
                raise ValueError(f'{key}/{index} source image changed. Rebuild the review package.')
            mark=decision['frames'][str(index)]
            box=mark['box']
            native_box=[box[0]+x,box[1]+y,box[2]+x,box[3]+y] if box else None
            frames.append(dict(index=index,state=mark['state'],box=native_box))
        native.append(dict(recording=original[key]['source'],outcome=decision['outcome'],frames=frames))
    out=PACK/'completed'/f'{digest(path)}.json'
    record=dict(package=manifest['package'],source_export_sha256=digest(path),records=native)
    if out.exists():
        if json.loads(out.read_text())!=record:
            raise ValueError('Existing imported annotations differ')
    else:
        publish(out,record,indent=2)
    print('Validated',len(native),'training windows. Saved',out)
    return out


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--accept',type=Path,help='Validate a completed reviewer export and map boxes to source pixels')
    args=parser.parse_args()
    if args.accept:accept(args.accept)
    else:prepare()
