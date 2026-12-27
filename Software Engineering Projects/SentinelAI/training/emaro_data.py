"""Reconstruct the RGB pilot from reviewed labels and fixed research-only sources."""
import argparse
import json
import math
from pathlib import Path

import cv2
from .exchange_sources import digest, download

MANIFEST = Path(__file__).resolve().parents[1] / 'evaluation/visual-training/emaro-pilot-20261119.json'


def inventory(root, acquire=False, manifest=MANIFEST):
    folder = Path(root).resolve() / 'emaro'
    folder.mkdir(exist_ok=True, parents=True)
    rows = []
    for file in json.loads(Path(manifest).read_text())['files']:
        pair, trial = file['pair'], file['trial']
        path = folder / f'pair{pair}-trial{trial}.m4v'
        if path.name != file['file'] or path.resolve().parent != folder:
            raise ValueError('Invalid research clip path')
        if acquire and not path.exists():
            download(file['url'], path, maximum=4 * 1024**2)
        if digest(path) != file['sha256']:
            raise ValueError(f'Research video checksum mismatch: {path.name}')
        cap = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG, [cv2.CAP_PROP_N_THREADS, 1])
        fps, count = cap.get(cv2.CAP_PROP_FPS), int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        cap.release()
        if not math.isfinite(fps) or fps < 4:
            raise ValueError('Source cannot support four distinct samples per second')
        split = 'train' if pair <= 5 else 'dev' if pair <= 7 else 'test'
        if split != file['split']:
            raise ValueError('Participant partition changed')
        for window in file['windows']:
            start = window['start']
            indices = [round((start + i / 4) * fps) for i in range(8)]
            if indices[-1] >= count or len(set(indices)) != 8:
                raise ValueError('Window exceeds the genuine source frames')
            rows.append(dict(id=f"emaro/{path.stem}/{window['category']}", dataset='emaro',
                group=f'pair{pair}', path='emaro/' + path.name, split=split, kind='video',
                sha256=file['sha256'], start=start, end=min(start+2, count/fps),
                frame_indices=indices, sampling='consecutive-4hz', **{k:window[k] for k in ('label','category')}))
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset', required=True, type=Path)
    args = parser.parse_args()
    print(f'Verified {len(inventory(args.dataset, acquire=True))} research windows')
