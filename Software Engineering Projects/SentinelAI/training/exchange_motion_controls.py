"""Replay the four staged controls at the installed classifier's exact sample times."""
import argparse
import json
from pathlib import Path

import cv2
import numpy as np

from .exchange_motion import descriptor
from .exchange_sources import digest


def compare(candidate, reference, videos, output):
    experiment = json.loads(candidate.read_text())
    baseline = json.loads(reference.read_text())
    if experiment['model_manifest_sha256'] != baseline['model_manifest_sha256']:
        raise ValueError('Reference model differs from the matched experiment')
    linear = experiment['linear_model']
    mean, scale, coef = [np.asarray(linear[k]) for k in ('mean','scale','coefficients')]
    results = []
    cv2.setNumThreads(1)
    for record in baseline['controls']:
        name = record['control']
        if name not in {'cash','document','normal','handshake'}:
            raise ValueError('Unexpected control')
        path = videos / (name+'.mp4')
        if digest(path) != record['sha256']:
            raise ValueError('The source file differs from the original evaluation')
        cap = cv2.VideoCapture(str(path),cv2.CAP_FFMPEG,[cv2.CAP_PROP_N_THREADS,1])
        try:
            fps = cap.get(cv2.CAP_PROP_FPS)
            windows = [[round(t*fps) for t in p['sampled_seconds']] for p in record['predictions']]
            wanted = {i for window in windows for i in window}
            frames = {}
            for i in range(max(wanted)+1):
                if not cap.grab():
                    raise ValueError('Missing original frame')
                if i in wanted:
                    ok, bgr = cap.retrieve()
                    if not ok:
                        raise ValueError('Unreadable original frame')
                    small = cv2.resize(bgr,(144,96),interpolation=cv2.INTER_AREA)
                    frames[i] = cv2.cvtColor(small,cv2.COLOR_BGR2RGB)
        finally:
            cap.release()
        scores = []
        for window in windows:
            x = descriptor([frames[i] for i in window])
            logit = linear['intercept'] + ((x-mean)/scale) @ coef
            scores.append(float(1/(1+np.exp(-np.clip(logit,-700,700)))))
        positive = sum(s >= experiment['threshold'] for s in scores)
        results.append(dict(control=name,sha256=record['sha256'],expected_visible_transfer=record['expected_visible_transfer'],
                            windows=len(scores),motion_positive_windows=positive,motion_detected=positive>0,
                            motion_maximum=max(scores),installed_detected=record['detected'],
                            source=json.loads((videos/(name+'.source.json')).read_text())['page']))
    if sorted(r['control'] for r in results) != ['cash','document','handshake','normal']:
        raise ValueError('Four distinct staged controls required')
    with output.open('x',encoding='utf-8') as f:
        json.dump(dict(candidate=digest(candidate),frozen_reference=digest(reference),
                       threshold=experiment['threshold'],controls=results),f,indent=2,allow_nan=False)
    print([(r['control'],r['motion_detected']) for r in results])


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ('candidate','reference','videos','output'):
        parser.add_argument('--'+key,type=Path,required=True)
    compare(**vars(parser.parse_args()))
