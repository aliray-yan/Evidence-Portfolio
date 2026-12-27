"""Video-action and local-motion features for the camera reliability experiment."""
from hashlib import sha256
import json
from pathlib import Path

import cv2
import numpy as np
import torch
from torchvision.models.video import r3d_18

from backend.visual_exchange import load_person_detector
from .diagnose_meva_exchange import detected_people, pair_region
from .exchange_data import load_rgb
from .exchange_motion import descriptor
from .exchange_sources import digest

WEIGHTS = Path('.local/models/exchange-action-pretrain/r3d_18-b3b3357e.pth')
PERSON = Path('.local/models/yolo26n-evaluation/yolo26n.pt')
CACHE = Path('.local/exchange-action-features')
ROOT = Path('.local/datasets/exchange')


def tensor(frames):
    if len(frames)!=8: raise ValueError('Expected eight ordered RGB frames')
    rgb=[]
    for frame in frames:
        if frame.dtype!=np.uint8 or frame.ndim!=3 or frame.shape[2]!=3 or not frame.size:
            raise ValueError('Invalid RGB frame')
        h,w=frame.shape[:2]
        scale=112/max(h,w)
        width,height=max(1,round(w*scale)),max(1,round(h*scale))
        canvas=np.full((112,112,3),105,np.uint8)
        x,y=(112-width)//2,(112-height)//2
        canvas[y:y+height,x:x+width]=cv2.resize(frame,(width,height),interpolation=cv2.INTER_LINEAR)
        rgb.append(canvas)
    values=np.stack(rgb).astype(np.float32)/255
    values-=np.array([.43216,.394666,.37645],np.float32)
    values/=np.array([.22803,.22145,.216989],np.float32)
    return torch.from_numpy(np.ascontiguousarray(values.transpose(3,0,1,2)))


def local_view(frames, detector):
    center=frames[4]
    h,w=center.shape[:2]
    boxes=detected_people(detector,cv2.cvtColor(center,cv2.COLOR_RGB2BGR))
    if len(boxes)!=2:return None
    x,y,x2,y2=pair_region(boxes,w,h)
    if min(x2-x,y2-y)<20 or (x2-x)*(y2-y)>.90*h*w:return None
    return [im[y:y2,x:x2] for im in frames]


class ActionFeatures:
    def __init__(self):
        torch.set_num_threads(2)
        cv2.setNumThreads(1)
        self.weight_hash=digest(WEIGHTS)
        if not self.weight_hash.startswith('b3b3357e'):
            raise ValueError('Official torchvision weights checksum prefix mismatch')
        self.encoder=r3d_18(weights=None)
        self.encoder.load_state_dict(torch.load(WEIGHTS,map_location='cpu',weights_only=True))
        self.encoder.fc=torch.nn.Identity()
        self.encoder.eval()
        self.person,_=load_person_detector(PERSON)
        self.contract=[self.weight_hash,digest(PERSON),digest(Path(__file__)),
                       digest(Path(__file__).with_name('exchange_motion.py')),
                       digest(Path(__file__).with_name('diagnose_meva_exchange.py'))]
        CACHE.mkdir(parents=True,exist_ok=True)

    @torch.inference_mode()
    def encode(self,frames):
        local=local_view(frames,self.person)
        views=[tensor(frames)]
        if local is not None:views.append(tensor(local))
        # Subtract the same encoder's static response to reduce background bias.
        batch=torch.stack([v for view in views for v in (view,view[:,4:5].expand_as(view))])
        reps=self.encoder(batch).numpy()
        whole=[reps[0],reps[0]-reps[1]]
        focused=[reps[2],reps[2]-reps[3]] if local is not None else whole
        motion=descriptor(local if local is not None else frames)
        out=np.concatenate([*whole,*focused,motion]).astype(np.float32)
        if out.shape!=(2108,) or not np.isfinite(out).all():raise ValueError('Invalid action descriptor')
        return out

    def cached(self,row):
        identity=json.dumps([self.contract,row],sort_keys=True).encode()
        file=CACHE/(sha256(identity).hexdigest()+'.npy')
        if file.exists():
            array=np.load(file,allow_pickle=False)
            if array.shape!=(2108,) or not np.isfinite(array).all():raise ValueError('Invalid cached descriptor')
            return array
        result=self.encode(load_rgb(ROOT,row))
        temp=file.with_suffix('.part')
        with temp.open('wb') as output:np.save(output,result,allow_pickle=False)
        temp.replace(file)
        return result
