"""Make local actor-centered strips to assess object-label feasibility on training video."""
import hashlib
import json
from pathlib import Path

from PIL import Image, ImageDraw

from .exchange_camera_visibility import CHALLENGE, DATA, actor_boxes
from .exchange_sources import digest


def prepare():
    manifest = json.loads(CHALLENGE.read_text())
    geometry = json.loads((DATA/'training-camera-geometry-20261201.json').read_text())
    pixels = json.loads((DATA/'camera-challenge-rgb-20261130.json').read_text())
    root = Path('.local/datasets/exchange/meva')
    output = Path('.local/exchange-research/object-visibility-training')
    output.mkdir(parents=True, exist_ok=True)
    rows = sorted((r for r in manifest['windows'] if r['split']=='train'),
                  key=lambda r:hashlib.sha256(r['name'].encode()).digest())
    index = {}
    for i,row in enumerate(rows):
        name = row['name']
        files = sorted((root/name).glob('rgb_*.png'))
        if [digest(p) for p in files] != pixels[name]:
            raise ValueError('Training pixels changed')
        boxes = actor_boxes(row,int(files[4].stem.split('_')[-1]),geometry[name])
        with Image.open(files[4]) as frame:
            width,height=frame.size
        if boxes:
            x=min(b[0] for b in boxes); y=min(b[1] for b in boxes)
            right=max(b[2] for b in boxes); bottom=max(b[3] for b in boxes)
            dx=(right-x)*.20; dy=(bottom-y)*.2
            crop=(max(0,int(x-dx)),max(0,int(y-dy)),min(width,int(right+dx+1)),min(height,int(bottom+dy+1)))
        else:
            crop=(0,0,width,height)
        key=f'view-{i+1:02d}'
        strip=Image.new('RGB',(1400,200),'white')
        draw=ImageDraw.Draw(strip)
        draw.text((2,0),key,fill='black')
        for pos,path in enumerate(files):
            with Image.open(path) as frame:
                thumb=frame.crop(crop)
            thumb.thumbnail((174,179))
            strip.paste(thumb,(pos*175+(175-thumb.width)//2,19))
        strip.save(output/(key+'.jpg'),quality=94)
        index[key]=dict(source=name,actor_count=len(boxes),crop=crop,
                        frames=[int(f.stem.split('_')[-1]) for f in files])
        if i%4==0:
            page=Image.new('RGB',(1400,800),'white')
        page.paste(strip,(0,(i%4)*200))
        if i%4==3 or i==len(rows)-1:
            page.save(output/f'panel-{i//4+1}.jpg',quality=92)
    (output/'index.json').write_text(json.dumps(index,indent=2),encoding='utf-8')
    print('Prepared',len(index),'training views. Clip labels are hidden on the strips.')


if __name__ == '__main__':
    prepare()
