"""Compare CPU layouts for the installed R3D-18 using identical source tensors."""
import argparse
import json
import statistics
import time
from pathlib import Path

import torch

from sentinel_ml.bundle import load_network
from sentinel_ml.video import read_clip


@torch.inference_mode()
def benchmark(directory, sources, rounds, output):
    if rounds < 2 or output.exists():
        raise ValueError('Use at least two rounds and a fresh report path')
    torch.set_num_threads(2)
    model, manifest = load_network(directory)
    clips = [torch.from_numpy(read_clip(path)).unsqueeze(0) for path in sources]
    scores = {name: [] for name in ('contiguous', 'channels_last_3d')}
    times = {name: [] for name in scores}
    for idx in range(rounds):
        order = list(scores) if idx % 2 == 0 else list(reversed(scores))
        for name in order:
            layout = getattr(torch, name) if name != 'contiguous' else torch.contiguous_format
            model.to(memory_format=layout)
            model(clips[0].contiguous(memory_format=layout))
            for clip in clips:
                start = time.perf_counter()
                probability = model(clip.contiguous(memory_format=layout)).softmax(1)[0, 1].item()
                times[name].append(time.perf_counter()-start)
                scores[name].append(probability)
    errors = [abs(a-b) for a,b in zip(*scores.values(), strict=True)]
    threshold = manifest['threshold']
    result = {'version': manifest['version'], 'weights_sha256': manifest['sha256'], 'torch': str(torch.__version__),
              'threads': torch.get_num_threads(), 'rounds': rounds, 'sources': [p.name for p in sources],
              'scope': 'Same original first five seconds per source, alternating CPU layout order. Source repeats are timing samples.',
              'scores': scores, 'seconds': times, 'median_seconds': {k:statistics.median(v) for k,v in times.items()},
              'largest_score_difference': max(errors), 'threshold': threshold,
              'decision_changes': sum((a>=threshold)!=(b>=threshold) for a,b in zip(*scores.values(), strict=True))}
    output.parent.mkdir(exist_ok=True,parents=True)
    with output.open('x',encoding='utf-8') as handle:
        json.dump(result,handle,indent=2,allow_nan=False)
    print(result['median_seconds'], result['largest_score_difference'], result['decision_changes'])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    parser.add_argument('--rounds',type=int,default=3)
    parser.add_argument('sources',type=Path,nargs='+')
    args = parser.parse_args()
    benchmark(args.model,args.sources,args.rounds,args.output)
