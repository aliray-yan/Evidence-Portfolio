"""Fit on training, select on development, and evaluate the frozen candidate once."""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path

import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.metrics.pairwise import rbf_kernel
from sklearn.preprocessing import StandardScaler

from . import exchange_camera_challenge as challenge
from . import meva_cohort as meva
from .emaro_data import inventory as emaro
from .exchange_action_features import ActionFeatures, ROOT
from .exchange_data import verify_inventory
from .exchange_motion import FRESH
from .exchange_sources import digest
from .exchange_result_file import publish

BASE=Path('.local/models/exchange-meva-extended-20261124/inventory.json')
ACTIVE=Path('.local/models/exchange-reviewed-9dcdef5530fa')
WORK=Path('.local/models/exchange-action-20261130')
REPORT=Path('evaluation/visual-training/camera-action-results-20261130.json')
PROTOCOL=challenge.MANIFEST.with_name('camera-reliability-protocol-20261130.md')
LAB=challenge.MANIFEST.with_name('action-lab-20261130.json')
VIDEO=Path('.local/visual-exchange-evaluation')
CONTROLS=Path('.local/exchange-research/external-v4-native-decoder1-round1-20261113.json')


def subset(rows):
    groups=defaultdict(list)
    for row in rows:groups[row['dataset'],row['split'],row['label']].append(row)
    selected=[]
    for (source,split,_),values in sorted(groups.items()):
        limit={'train':90,'dev':35,'test':35}[split]
        ranked=sorted(values,key=lambda r:hashlib.sha256(r['id'].encode()).digest())
        selected.extend(ranked[:limit])
    return selected


def inventory(extended=True):
    old=json.loads(BASE.read_text())
    verify_inventory(ROOT,old)
    rows=subset(old['rows'])
    if extended:
        lab=emaro(ROOT,manifest=LAB)
        excluded={r['sha256'] for r in rows}|{r['sha256'] for r in emaro(ROOT,manifest=FRESH)}
        if any(r['split']=='test' or r['sha256'] in excluded for r in lab):
            raise ValueError('Lab extension reuses earlier footage')
        rows+=lab
        challenge.validate(json.loads(challenge.MANIFEST.read_text())['windows'])
        if not challenge.HASHES.exists():raise ValueError('Challenge pixels have not been frozen')
        extra=meva.inventory(ROOT,challenge.MANIFEST,challenge.HASHES,challenge.DAY_SPLITS)
        for r in extra:
            if r['split']=='test':r['dataset']='challenge'
        rows+=extra
    return rows


def matrix(encoder,rows):
    x=[]
    for i,r in enumerate(rows):
        x.append(encoder.cached(r))
        if (i+1)%50==0:print(f'Encoded {i+1}/{len(rows)}',flush=True)
    return np.stack(x)


def design(x,variant):
    # Unit-normalize action blocks before fitting. Motion has distinct units.
    blocks=[x[:,i:i+512] for i in range(0,2048,512)]
    indices={'local':[2,3],'change':[1,3],'both':[0,1,2,3]}[variant]
    return np.column_stack([*(blocks[i]/np.maximum(1e-6,np.linalg.norm(blocks[i],axis=1,keepdims=True))
                              for i in indices),x[:,2048:]])


def confusion(rows,scores,t):
    out=defaultdict(lambda:[0,0,0,0])
    for r,s in zip(rows,scores,strict=True):
        out[r['dataset']][2*r['label']+int(s>=t)]+=1
    return {source:dict(zip(('tn','fp','fn','tp'),counts,strict=True)) for source,counts in out.items()}


def selection_key(metrics,threshold):
    fp_rates=[v['fp']/(v['tn']+v['fp']) for v in metrics.values() if v['tn']+v['fp']]
    recalls=[v['tp']/(v['tp']+v['fn']) for s,v in metrics.items() if s in ('meva','sbu','emaro','cornell')]
    # Hard negative limits on each development source. Among eligible heads,
    # favor recall on cameras and across sources, with false-positive tie-breaks.
    return (max(fp_rates)<=.25 and np.mean(fp_rates)<=.12,
            .5*metrics['meva']['tp']/max(1,metrics['meva']['tp']+metrics['meva']['fn'])+.5*np.mean(recalls),
            -np.mean(fp_rates),threshold)


def installed_scores(rows):
    import torch
    from sentinel_ml.exchange_bundle import ResearchExchange
    from .compare_exchange_pilot import encode_window
    from .exchange_data import load_rgb
    active=ResearchExchange(ACTIVE)
    values=[]
    # Original DINO features are keyed by the source row, model and preprocessing.
    # Uncached windows are decoded from verified RGB samples.
    with torch.inference_mode():
        for row in rows:
            native={**row,'dataset':'meva' if row['dataset']=='challenge' else
                    'emaro' if row['dataset']=='emaro_repeat' else row['dataset']}
            identity=dict(row=native,encoder=active.manifest['files']['encoder.pt'],contract=active.manifest['contract'])
            key=hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
            file=Path('.local/exchange-dino-features')/(key+'.npz')
            if file.is_file():
                with np.load(file,allow_pickle=False) as data:
                    feats=torch.from_numpy(data['features'][0])
            else:
                feats=encode_window(active,load_rgb(ROOT,row))
            value=float(active.head(feats.unsqueeze(0)).softmax(1)[0,1])
            if not np.isfinite(value):raise ValueError('Nonfinite reference score')
            values.append(value)
    return np.array(values),active.manifest['threshold']


def verify_reference(rows,scores,threshold):
    installation=json.loads((ACTIVE/'installation.json').read_text())
    path=ACTIVE/'heldout.json'
    if digest(path)!=installation['files']['heldout.json']:
        raise ValueError('Installed reference receipt differs from installation')
    receipt=json.loads(path.read_text())
    if receipt['model_manifest_sha256']!=digest(ACTIVE/'manifest.json') or receipt['threshold']!=threshold:
        raise ValueError('Reference belongs to another model or threshold')
    archived={r['id']:r for r in receipt['predictions']}
    discrepancies=[]
    for row,score_value in zip(rows,scores,strict=True):
        old=archived.get(row['id'])
        if old:
            if old['label']!=row['label'] or (old['score']>=threshold)!=(score_value>=threshold):
                raise ValueError(f'Installed reference disagrees on {row["id"]}')
            discrepancies.append(abs(float(score_value)-old['score']))
    if not discrepancies or max(discrepancies)>.001:
        raise ValueError('Cannot reproduce installed model scores on shared reserved recordings')
    return dict(matched_windows=len(discrepancies),max_absolute_difference=max(discrepancies))


def uses_original(x,route):
    return np.all(x[:,:512]==x[:,1024:1536],axis=1) if route=='pair_only' else np.zeros(len(x),dtype=bool)


def landmark_indices(rows):
    """Balance the fixed radial-basis examples by training source and class."""
    groups=defaultdict(list)
    for index,row in enumerate(rows):
        groups[row['dataset'],row['label']].append(index)
    return [i for key in sorted(groups) for i in sorted(
        groups[key],key=lambda idx:hashlib.sha256(rows[idx]['id'].encode()).digest())[:10]]


def fitting_views(a,b,train):
    yield 'linear',a,b,None,(.001,.01,.1)
    centers=a[landmark_indices(train)]
    gamma=1/max(1,a.shape[1])
    yield 'rbf',rbf_kernel(a,centers,gamma=gamma),rbf_kernel(b,centers,gamma=gamma),centers,(.5,5,50)


def fit():
    rows=inventory()
    train=[r for r in rows if r['split']=='train']
    dev=[r for r in rows if r['split']=='dev']
    encoder=ActionFeatures()
    x,z=matrix(encoder,train),matrix(encoder,dev)
    existing,existing_threshold=installed_scores(dev)
    labels=[r['label'] for r in train]
    groups=Counter((r['dataset'],r['label']) for r in train)
    weights=np.array([(2 if r['dataset']=='meva' else 1)/groups[r['dataset'],r['label']] for r in train])
    weights/=weights.mean()
    best=None
    for variant in ('local','change','both'):
        a,b=design(x,variant),design(z,variant)
        scaler=StandardScaler().fit(a,sample_weight=weights)
        for family,training,development,centers,penalties in fitting_views(scaler.transform(a),scaler.transform(b),train):
          for c in penalties:
            model=LogisticRegression(C=c,max_iter=1500,random_state=42).fit(training,labels,sample_weight=weights)
            scores=model.predict_proba(development)[:,1]
            for route in ('pair_only','all_views'):
              fallback=uses_original(z,route)
              for t in np.arange(.1,.991,.01):
                flagged=np.where(fallback,existing>=existing_threshold,scores>=t)
                m=confusion(dev,flagged,.5)
                key=selection_key(m,float(t))
                if best is None or key>best[0]:
                    best=(key,dict(variant=variant,family=family,c=c,route=route,threshold=float(t),dev=m,train_count=len(train),
                            dev_count=len(dev),mean=scaler.mean_.tolist(),scale=scaler.scale_.tolist(),
                            centers=centers,coef=model.coef_[0].tolist(),bias=float(model.intercept_[0]),contract=encoder.contract,
                            protocol_sha256=digest(PROTOCOL),challenge_sha256=digest(challenge.MANIFEST),
                            lab_sha256=digest(LAB),pixels_sha256=digest(challenge.HASHES),base_sha256=digest(BASE)))
    WORK.mkdir(parents=True,exist_ok=True)
    if best[1]['centers'] is not None:best[1]['centers']=best[1]['centers'].tolist()
    publish(WORK/'head.json',best[1])
    print('Frozen development result:',{k:best[1][k] for k in ('variant','c','threshold','dev')},flush=True)


def score(x,head):
    scaled=(design(x,head['variant'])-np.asarray(head['mean']))/head['scale']
    if head.get('family')=='rbf':
        scaled=rbf_kernel(scaled,np.asarray(head['centers']),gamma=1/scaled.shape[1])
    return 1/(1+np.exp(-np.clip(scaled@head['coef']+head['bias'],-700,700)))


def control_scores(encoder,head):
    import cv2
    baseline=json.loads(CONTROLS.read_text())
    if baseline['model_manifest_sha256']!=digest(ACTIVE/'manifest.json'):raise ValueError('Stale comparator')
    installation=json.loads((ACTIVE/'installation.json').read_text())
    expected={'cash':True,'document':True,'handshake':False,'normal':False}
    if digest(CONTROLS) != installation['files']['control-1.json']:
        raise ValueError('Control comparison differs from the installed receipt')
    if len(baseline['controls']) != 4 or {r['control']:r['expected_visible_transfer']
            for r in baseline['controls']} != expected:
        raise ValueError('The release comparison requires both transfer and both routine controls')
    result=[]
    for control in baseline['controls']:
        name=control['control']
        path=VIDEO/(name+'.mp4')
        if digest(path)!=control['sha256']:raise ValueError('Control file changed')
        cap=cv2.VideoCapture(str(path),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,1])
        # Rolling eight actual RGB frames. All window times are checked against
        # the installed model's independently saved source samples.
        try:
            fps=cap.get(cv2.CAP_PROP_FPS)
            lookup={tuple(round(t*fps) for t in w['sampled_seconds']):w for w in control['predictions']}
            needed={i for window in lookup for i in window}
            from collections import deque
            ring=deque(maxlen=8);values=[]
            for i in range(max(needed)+1):
                if not cap.grab():raise ValueError('Missing control sample')
                if i not in needed:continue
                ok,bgr=cap.retrieve()
                if not ok:raise ValueError('Control frame unreadable')
                ring.append((i,cv2.cvtColor(bgr,cv2.COLOR_BGR2RGB)))
                if tuple(row[0] for row in ring) in lookup:
                    feat=encoder.encode([row[1] for row in ring])[None,:]
                    baseline_window=lookup[tuple(row[0] for row in ring)]
                    fallback=uses_original(feat,head['route'])[0]
                    values.append(bool(baseline_window['flagged']) if fallback else bool(score(feat,head)[0]>=head['threshold']))
            if len(values)!=len(lookup):raise ValueError('Control timing mismatch')
        finally:cap.release()
        result.append(dict(control=name,expected=control['expected_visible_transfer'],sha256=control['sha256'],
                           installed=control['detected'],candidate=any(values),flagged_windows=sum(values),windows=len(values)))
        print(f'Compared {len(values)} matching windows in {name}',flush=True)
    return result


def evaluate():
    if REPORT.exists():raise FileExistsError(REPORT)
    head=json.loads((WORK/'head.json').read_text())
    encoder=ActionFeatures()
    if (encoder.contract!=head['contract'] or head['challenge_sha256']!=digest(challenge.MANIFEST)
            or head['pixels_sha256']!=digest(challenge.HASHES) or head['protocol_sha256']!=digest(PROTOCOL)
            or head['base_sha256']!=digest(BASE) or head['lab_sha256']!=digest(LAB)):raise ValueError('Frozen experiment has changed')
    rows=[r for r in inventory() if r['split']=='test']
    for row in emaro(ROOT,manifest=FRESH):rows.append({**row,'dataset':'emaro_repeat'})
    x=matrix(encoder,rows)
    original,original_threshold=installed_scores(rows)
    fallback=uses_original(x,head['route'])
    trained=np.where(fallback,original,score(x,head))
    flags=trained>=np.where(fallback,original_threshold,head['threshold'])
    baseline=confusion(rows,original,original_threshold)
    candidate=confusion(rows,flags,.5)
    reference_check=verify_reference(rows,original,original_threshold)
    print('Reproduced installed reference on',reference_check['matched_windows'],'reserved windows',flush=True)
    controls=control_scores(encoder,head)
    new=candidate['challenge']
    if new['tp']+new['fn']!=8 or new['fp']+new['tn']!=8:
        raise ValueError('Missing camera observations')
    if candidate['emaro_repeat']['tp']+candidate['emaro_repeat']['fn']!=6:
        raise ValueError('Missing prior lab transfer regression examples')
    cameras={r['id']:'G'+r['id'].rsplit('.G',1)[-1] for r in rows if r['dataset']=='challenge'}
    hit_cameras={cameras[r['id']] for r,f in zip(rows,flags) if r['dataset']=='challenge' and r['label'] and f}
    gates=dict(gain_two=new['tp']>=baseline['challenge']['tp']+2,detect_four=new['tp']>=4,
               three_cameras=len(hit_cameras)>=3,max_one_false=new['fp']<=1,
               known_controls=all(r['candidate']==r['expected'] for r in controls),
               cap_negatives=candidate['cap']['fp']<=baseline['cap']['fp'],lab_transfers=candidate['emaro_repeat']['tp']>=2)
    has_region=~uses_original(x,'pair_only')
    predictions=[dict(id=r['id'],dataset=r['dataset'],label=r['label'],installed=float(o),candidate=float(s),
                      route='installed' if b else 'action',pair_region_available=bool(region),flagged=bool(f))
                 for r,o,s,b,f,region in zip(rows,original,trained,fallback,flags,has_region,strict=True)]
    result=dict(protocol_sha256=digest(PROTOCOL),head_sha256=digest(WORK/'head.json'),installed_manifest_sha256=digest(ACTIVE/'manifest.json'),
                dataset_manifest_sha256=digest(challenge.MANIFEST),verified_pixels_sha256=digest(challenge.HASHES),
                threshold=head['threshold'],installed_threshold=original_threshold,variant=head['variant'],family=head['family'],c=head['c'],route=head['route'],
                train_count=head['train_count'],development_count=head['dev_count'],development=head['dev'],
                installed=baseline,candidate=candidate,staged_controls=controls,covered_positive_cameras=sorted(hit_cameras),
                installed_reference_check=reference_check,gates=gates,eligible=all(gates.values()),predictions=predictions)
    publish(REPORT,result,indent=2)
    print('Challenge:',baseline['challenge'],new,'Gates:',gates,flush=True)


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('operation',choices=('prepare','fit','evaluate'))
    op=cli.parse_args().operation
    if op=='prepare':matrix(ActionFeatures(),[r for r in inventory(False) if r['split']!='test'])
    elif op=='fit':fit()
    else:evaluate()
