"""Restore the six published, timestamped CCTV windows used in the 2026-11-19 pilot."""
import argparse
import json
import math
from pathlib import Path
from urllib.parse import urlparse

import av
from PIL import Image
import requests
from .exchange_sources import HTTPRangeFile, digest

MANIFEST = Path(__file__).resolve().parents[1] / 'evaluation/visual-training/meva-windows-20261119.json'


def restore(root):
    root = Path(root).resolve()
    root.mkdir(parents=True, exist_ok=True)
    for scene in json.loads(MANIFEST.read_text()):
        name = scene['name']
        if Path(name).name != name or urlparse(scene['source']).hostname != 'mevadata-public-01.s3.amazonaws.com':
            raise ValueError('Invalid MEVA source record')
        folder = root / 'raw-windows' / name
        folder.mkdir(parents=True, exist_ok=True)
        expected = dict(zip(scene['frames'], scene['hashes'], strict=True))
        if all((folder / f'{i}.png').is_file() and digest(folder / f'{i}.png') == h for i,h in expected.items()):
            continue
        with requests.Session() as client:
            info = client.head(scene['source'], timeout=45)
            info.raise_for_status()
            stream = HTTPRangeFile(scene['source'], int(info.headers['Content-Length']), client)
            with av.open(stream, format='avi') as video:
                track = video.streams.video[0]
                track.codec_context.thread_count = 1
                rate, origin = float(track.average_rate), track.start_time or 0
                if rate != scene['rate']:
                    raise ValueError('Source frame timing changed')
                video.seek(origin + int(min(expected) / rate / track.time_base), stream=track)
                seen = set()
                for frame in video.decode(track):
                    i = round(float((frame.pts - origin) * track.time_base) * rate)
                    if i in expected:
                        temp = folder / f'{i}.partial'
                        Image.fromarray(frame.to_ndarray(format='rgb24')).save(temp, format='PNG')
                        if digest(temp) != expected[i]:
                            raise ValueError('Decoded frame differs from frozen evaluation')
                        temp.replace(folder / f'{i}.png')
                        seen.add(i)
                    if seen == set(expected) or i > max(expected)+math.ceil(rate*2):
                        break
                if seen != set(expected):
                    raise ValueError('Missing MEVA frames')
    (root / 'clean-windows.json').write_bytes(MANIFEST.read_bytes())


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--destination', type=Path, required=True)
    restore(parser.parse_args().destination)
