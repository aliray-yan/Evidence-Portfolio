"""Use training-only participant geometry to learn within-window crop preferences."""
from collections import Counter
import json
from pathlib import Path

import cv2
import numpy as np
import torch
from torchvision.models.video import r3d_18

from . import reviewer_exchange_regions as base
from .diagnose_reviewer_regions import contains_actors
from .exchange_camera_visibility import actor_boxes
from .exchange_result_file import publish
from .exchange_sources import digest


PROTOCOL = base.DATA / 'reviewer-pair-ranking-protocol-20261209.md'
RESULT = base.DATA / 'reviewer-pair-ranking-development-20261209.json'
HEAD = Path('.local/models/exchange-reviewer-pair-20261209/head.json')


def fit_preferences(examples):
    differences, labels, weights = [], [], []
    contributing = 0
    for example in examples:
        people = example['training_actors']
        if len(people) < 2:
            continue
        good, bad = [], []
        for box, features in example['options']:
            (good if contains_actors(box,people) else bad).append(np.asarray(features))
        count = len(good)*len(bad)
        if count:
            contributing += 1
            for a in good:
                for b in bad:
                    differences.extend([a-b,b-a])
                    labels.extend([1,0])
                    weights.extend([.5/count,.5/count])
    model=base.fit_linear(differences,labels,weights,regularization=1.)
    return model,dict(windows=contributing,preference_pairs=len(labels)//2)


def training_inputs(examples, encoder):
    features,labels,rows=[],[],[]
    for camera in sorted({e['row']['camera'] for e in examples}):
        selector,_=fit_preferences([e for e in examples if e['row']['camera']!=camera])
        for ex in examples:
            if ex['row']['camera']!=camera or ex['review']['outcome']=='indeterminate':
                continue
            box=base.choose(ex['options'],selector)
            rows.append(dict(recording=ex['row']['name'],camera=camera,region=box,outcome=ex['review']['outcome']))
            if box is not None:
                features.append(base.embedding(encoder,ex['files'],box))
                labels.append(int(ex['review']['outcome']=='transfer'))
    return features,labels,rows


def score_window(encoder, head, ex):
    box=base.choose(ex['options'],head['selector'])
    score=None if box is None else float(base.scores(head['classifier'],[base.embedding(encoder,ex['files'],box)])[0])
    return box,score


def run():
    if RESULT.exists():
        raise FileExistsError(RESULT)
    previous=json.loads(base.HEAD.read_text())
    for file,expected in [(base.REVIEW,previous['review_sha256']),(base.WEIGHTS,base.ENCODER_SHA),
                          (base.pose.MODEL,base.pose.POSE_SHA),(Path(base.__file__),previous['code_sha256'])]:
        if digest(file)!=expected:
            raise ValueError('Expected the original verified inputs and candidate proposal code')
    cv2.setNumThreads(1)
    torch.set_num_threads(2)
    encoder=r3d_18(weights=None)
    encoder.load_state_dict(torch.load(base.WEIGHTS,map_location='cpu',weights_only=True))
    encoder.fc=torch.nn.Identity()
    encoder.eval()
    reviewed={r['recording']:r for r in json.loads(base.REVIEW.read_text())['records']}
    rows=base.pose.source_rows()
    if set(reviewed)!={r['name'] for r,_,_ in rows if r['split']=='train'}:
        raise ValueError('The review must cover only the frozen training partition')
    examples=[]
    for row,hashes,geom in rows:
        if row['split']=='train':
            ex=base.source_example(row,hashes,reviewed[row['name']])
            ex['training_actors']=actor_boxes(row,ex['indices'][4],geom)
            examples.append(ex)
    selector,counts=fit_preferences(examples)
    x,y,train_rows=training_inputs(examples,encoder)
    head=dict(selector=selector,classifier=base.fit_linear(x,y,regularization=.01),cutoff=.5,
              protocol_sha256=digest(PROTOCOL),code_sha256=digest(Path(__file__)),
              base_code_sha256=previous['code_sha256'],review_sha256=digest(base.REVIEW),
              training_regions=train_rows,supervision=counts)
    if HEAD.exists():
        if json.loads(HEAD.read_text())!=json.loads(json.dumps(head)):
            raise ValueError('Existing frozen head differs')
    else:
        publish(HEAD,head)
    print('Frozen pair-ranking model:',counts,'classifier windows:',dict(Counter(y)),flush=True)
    predictions=[]
    for row,hashes,geom in rows:
        if row['split']!='dev':
            continue
        ex=base.source_example(row,hashes)
        box,score=score_window(encoder,head,ex)
        truth=actor_boxes(row,ex['indices'][4],geom)
        covered=None if len(truth)<2 else bool(box and contains_actors(box,truth))
        predictions.append(dict(recording=row['name'],camera=row['camera'],indices=ex['indices'],region=box,
                                score=score,flag=score is not None and score>=head['cutoff'],
                                publisher_transfer=bool(row['label']),actors_covered=covered))
    metrics=base.development_result(predictions)
    metrics['eligible_for_fresh_test'] &= metrics['detected_and_located']>=2
    publish(RESULT,dict(head_sha256=digest(HEAD),protocol_sha256=digest(PROTOCOL),
                        previous_result_sha256=digest(base.RESULT),training_geometry=counts,
                        metrics=metrics,windows=predictions),indent=2)
    print(json.dumps(metrics))


if __name__=='__main__':
    run()
