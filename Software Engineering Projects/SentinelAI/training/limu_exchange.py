"""Restore the complete handover and handshake classes from Kyushu LIMU.

Only the central directory and the twenty selected video members are requested.
The research recordings stay local. Each file has a publisher ZIP CRC and a
locally pinned SHA-256. The classes are clip labels with no event timestamps.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import struct
import tempfile
import zipfile
import zlib

import requests

from .exchange_sources import HTTPRangeFile, digest


SOURCE = 'https://limu.ait.kyushu-u.ac.jp/~resource/dataset/en/interaction_dataset.html'
ARCHIVE = 'https://limu.ait.kyushu-u.ac.jp/~resource/dataset/interaction_dataset/video.zip'
MANIFEST = Path('evaluation/visual-training/limu-external-20261130.json')
DEST = Path('.local/datasets/exchange/limu')
NAMES = [f'{category}_{i}.avi' for category in ('handover', 'handshake') for i in range(1, 11)]


def retrieve(info, size, prior):
    name = info.filename.split('/')[-1]
    path = DEST / name
    if name not in NAMES or info.file_size > 64 * 1024**2 or info.compress_size > 64 * 1024**2:
        raise ValueError('Unexpected archive member')
    with requests.Session() as session:
        def ranged(first, last):
            reply = session.get(ARCHIVE, headers={'Range': f'bytes={first}-{last}', 'Accept-Encoding':'identity'},
                                timeout=(15, 60), stream=True)
            if reply.status_code != 206 or reply.headers.get('Content-Range') != f'bytes {first}-{last}/{size}':
                reply.close()
                raise ValueError('Publisher did not return the requested archive range')
            return reply

        if not path.is_file():
            with ranged(info.header_offset, info.header_offset + 29) as response:
                header = response.content
            if len(header) != 30 or header[:4] != b'PK\x03\x04':
                raise ValueError('Invalid local archive header')
            name_length, extra_length = struct.unpack_from('<HH', header, 26)
            start = info.header_offset + 30 + name_length + extra_length
            if info.compress_type not in (zipfile.ZIP_DEFLATED, zipfile.ZIP_STORED):
                raise ValueError('Unexpected compression')
            decoder = zlib.decompressobj(-15) if info.compress_type == zipfile.ZIP_DEFLATED else None
            count, crc = 0, 0
            with tempfile.NamedTemporaryFile(dir=DEST, suffix='.part', delete=False) as output:
                temporary = Path(output.name)
            try:
                with ranged(start, start + info.compress_size - 1) as response, temporary.open('wb') as output:
                    for block in response.iter_content(64*1024):
                        raw = decoder.decompress(block, info.file_size-count+1) if decoder else block
                        count += len(raw)
                        if count > info.file_size:
                            raise ValueError('Expanded data exceeds archive size')
                        output.write(raw)
                        crc = zlib.crc32(raw, crc)
                if (decoder and not decoder.eof) or count != info.file_size or crc != info.CRC:
                    raise ValueError('Incomplete dataset member')
                if prior and digest(temporary) != prior[name]['sha256']:
                    raise ValueError('Dataset checksum differs from frozen inventory')
                temporary.replace(path)
            finally:
                temporary.unlink(missing_ok=True)
    crc = 0
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024**2), b''):
            crc = zlib.crc32(block, crc)
    record = dict(file=name, category=name.split('_')[0], bytes=path.stat().st_size, crc32=f'{crc:08x}', sha256=digest(path))
    if path.stat().st_size != info.file_size or crc != info.CRC or (prior and record != prior[name]):
        raise ValueError(f'Cannot verify {name}')
    print('Verified', name, flush=True)
    return record


def restore():
    DEST.mkdir(parents=True, exist_ok=True)
    with requests.get(ARCHIVE, headers={'Range':'bytes=0-0'}, stream=True, timeout=(15, 45)) as response:
        if response.status_code != 206:
            raise ValueError('Archive range unavailable')
        size = int(response.headers['Content-Range'].split('/')[-1])
    if size != 1765174327:
        raise ValueError('Publisher archive changed')
    previous = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    prior = {r['file']:r for r in previous.get('files', [])}
    with zipfile.ZipFile(HTTPRangeFile(ARCHIVE, size)) as archive:
        selected = [archive.getinfo('video-interaction/' + name) for name in NAMES]
    with ThreadPoolExecutor(2) as pool:
        rows = list(pool.map(lambda member: retrieve(member, size, prior), selected))
    result = dict(source=SOURCE, archive=ARCHIVE, archive_bytes=size, files=rows,
                  use='External validation only. No training, development, or media redistribution.')
    if previous and previous != result:
        raise ValueError('Published manifest differs from retrieved data')
    if not previous:
        with MANIFEST.open('x', encoding='utf-8') as output:
            json.dump(result, output, indent=2)


if __name__ == '__main__':
    argparse.ArgumentParser(description=__doc__).parse_args()
    restore()
