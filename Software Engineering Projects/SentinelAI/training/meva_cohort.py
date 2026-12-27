"""Select a small, day-separated CCTV cohort and restore its original RGB samples."""
import argparse
from concurrent.futures import as_completed, ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import random
import re

import av
from PIL import Image
import requests
import yaml

from .exchange_sources import HTTPRangeFile, digest
from .fetch_meva_windows import MANIFEST as EXPOSED

REVISION = '421841a75577b697c314e952e585aecbb1b99e17'
REPOSITORY = 'https://gitlab.kitware.com/api/v4/projects/4078/repository/'
VIDEO = 'https://mevadata-public-01.s3.amazonaws.com/drops-123-r13'
MANIFEST = EXPOSED.with_name('meva-cohort-20261121.json')
RGB_HASHES = EXPOSED.with_name('meva-cohort-rgb-20261121.json')
LABELS = {'person_transfers_object': 1, 'hand_interacts_with_person': 0}
DAYS = [('test','15',4), ('dev','12',3), ('train','05',4), ('train','09',8),
        ('train','07',8), ('train','11',8)]


def validate_partitions(entries, days=None):
    cameras, sources = {}, set()
    if days is None:
        days = {'2018-03-'+day: split for split,day,_ in DAYS}
    for row in entries:
        source = row['name']
        parsed = re.fullmatch(r'(2018-03-\d{2})\.(\d{2})-\d{2}-\d{2}\.\d{2}-\d{2}-\d{2}\.[\w-]+\.(G\d+)',source)
        if not parsed:
            raise ValueError('Unexpected camera filename')
        day,hour,camera = parsed.groups()
        split = days.get(day)
        if not split or row['split'] != split or row['day'] != day or row['camera'] != camera:
            raise ValueError('Camera metadata conflicts with its frozen partition')
        hours = {hour, source.split('.')[2][:2]}
        locations = {f'{VIDEO}/{day}/{h}/{source}.r13.avi' for h in hours}
        if row['source'] not in locations or row['label'] != LABELS[row['category']]:
            raise ValueError('Unexpected camera source or activity')
        if source in sources or cameras.setdefault(camera,split) != split:
            raise ValueError('Duplicate recording or camera shared between splits')
        sources.add(source)


def day_files(day, source):
    path = f'annotation/DIVA-phase-2/MEVA/{source}/2018-03-{day}'
    options = dict(path=path, ref=REVISION, recursive='true', per_page=100)
    files = []
    page = 1
    while page:
        response = requests.get(REPOSITORY+'tree', params={**options,'page':page}, timeout=45)
        response.raise_for_status()
        files.extend(row for row in response.json() if row['name'].endswith('.activities.yml'))
        page = int(response.headers.get('X-Next-Page') or 0)
    random.Random(int(day)).shuffle(files)
    return files


def resolve_hours(entries):
    for row in entries:
        start_hour, end_hour = [s[:2] for s in row['name'].split('.')[1:3]]
        if start_hour == end_hour:
            continue
        response = requests.head(row['source'],timeout=30)
        if response.status_code == 404:
            alternative = f"{VIDEO}/{row['day']}/{end_hour}/{row['name']}.r13.avi"
            requests.head(alternative,timeout=30).raise_for_status()
            row['source'] = alternative
        else:
            response.raise_for_status()


def read_activities(row, cache):
    target = cache / (row['id'] + '.yml')
    url = REPOSITORY+'blobs/'+row['id']+'/raw'
    if not target.exists():
        from .exchange_sources import download
        download(url, target, maximum=4*1024**2)
    data = target.read_bytes()
    if hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest() != row['id']:
        raise ValueError('Activity file differs from pinned Git object')
    if not any(key.encode() in data for key in LABELS):
        return []
    entries = []
    for item in yaml.safe_load(data):
        act = item.get('act', {})
        classes = set(act.get('act2', {})) & LABELS.keys()
        if len(classes) != 1 or act.get('src_status', 'good') != 'good':
            continue
        action, = classes
        for span in act['timespan']:
            first, last = span['tsr0']
            entries.append((action, first, last))
    return entries


def discover(cache, output):
    if output.exists():
        raise ValueError('Preserve the frozen split and choose a fresh path')
    cache.mkdir(parents=True, exist_ok=True)
    exposed = {s['name'] for s in json.loads(EXPOSED.read_text())}
    selected = []
    for split, day, quota in DAYS:
        source = 'kitware-meva-training' if split == 'train' else 'kitware'
        counts = [sum(r['split']==split and r['label']==label for r in selected) for label in (0,1)]
        if counts == [quota,quota]:
            continue
        cameras = set()
        other_cameras = {r['camera'] for r in selected if r['split'] != split}
        if split == 'test':
            other_cameras |= {s.split('.')[-1] for s in exposed}
        files = day_files(day, source)
        with ThreadPoolExecutor(5) as pool:
            for offset in range(0,len(files),10):
                batch = files[offset:offset+10]
                unique = {row['id']: row for row in batch}
                activities = dict(zip(unique, pool.map(lambda r: read_activities(r,cache),unique.values())))
                for row in batch:
                    entries = activities[row['id']]
                    name = row['name'].removesuffix('.activities.yml')
                    date, clock, _, _, camera = name.split('.')
                    if name in exposed or camera in other_cameras:
                        continue
                    ordered = sorted(entries, key=lambda e: (counts[LABELS[e[0]]], e[1]))
                    for action, first, last in ordered:
                        label = LABELS[action]
                        if counts[label] >= quota or last-first < 15 or first+last < 54:
                            continue
                        # Ambiguous simultaneous transfer/negative annotations are excluded.
                        middle = (first+last)/2
                        if any(a != action and max(min(first,middle-26.25),b) <= min(max(last,middle+26.25),e)
                               for a,b,e in entries):
                            continue
                        selected.append(dict(name=name, camera=camera, split=split, label=label,
                            category=action, interval=[first,last], day=date,
                            source=f'{VIDEO}/{date}/{clock[:2]}/{name}.r13.avi',
                            annotation=REPOSITORY+'blobs/'+row['id']+'/raw', annotation_path=row['path']))
                        cameras.add(camera)
                        counts[label] += 1
                        break
                if counts == [quota,quota]:
                    break
        print(day,split,counts,len(cameras),'cameras',flush=True)
        if split != 'train' and counts != [quota,quota]:
            raise ValueError(f'Insufficient disjoint windows on day {day}: {counts}')
    if [sum(r['split']=='train' and r['label']==label for r in selected) for label in (0,1)] != [8,8]:
        raise ValueError('Insufficient training camera windows')
    resolve_hours(selected)
    validate_partitions(selected)
    output.write_text(json.dumps({'revision':REVISION,'rate':30,'windows':selected},indent=2),encoding='utf-8')


def restore_scene(row, root, hashes_file=RGB_HASHES):
    target = root / 'meva' / row['name']
    target.mkdir(parents=True,exist_ok=True)
    receipt = target / 'frames.json'
    center = sum(row['interval'])/2
    start = round(center - .875*30)
    indices = [start+round(i*30/4) for i in range(8)]
    files = [target / f'rgb_{i:06d}.png' for i in indices]
    expected = json.loads(hashes_file.read_text())[row['name']] if hashes_file.exists() else None
    if receipt.exists():
        saved = json.loads(receipt.read_text())
        hashes_match = expected is None or saved['hashes'] == expected
        if hashes_match and saved['source'] == row['source'] and saved['indices'] == indices and all(
                file.is_file() and digest(file) == checksum for file,checksum in zip(files,saved['hashes'],strict=True)):
            return
    with requests.Session() as client:
        response = client.head(row['source'],timeout=45)
        response.raise_for_status()
        remote = HTTPRangeFile(row['source'],int(response.headers['Content-Length']),client)
        with av.open(remote,format='avi') as container:
            track = container.streams.video[0]
            track.codec_context.thread_count = 1
            if float(track.average_rate) != 30:
                raise ValueError('Cohort expects a 30 Hz original camera source')
            origin = track.start_time or 0
            # AVI indexes can seek to the next decodable timestamp at a keyframe.
            # Start two seconds earlier, but save only the eight exact original indices.
            container.seek(origin+int(max(0,start-60)/30/track.time_base),stream=track)
            found = set()
            for frame in container.decode(track):
                index = round(float((frame.pts-origin)*track.time_base)*30)
                if remote.downloaded > 48*1024**2:
                    raise ValueError('Camera extraction exceeded per-source network bound')
                if index in indices:
                    position = indices.index(index)
                    path = files[position]
                    temp = path.with_suffix('.part')
                    Image.fromarray(frame.to_ndarray(format='rgb24')).save(temp, format='PNG')
                    if expected is not None and digest(temp) != expected[position]:
                        raise ValueError('Decoded camera pixels differ from frozen experiment')
                    temp.replace(path)
                    found.add(index)
                # Some AVI indexes present a later timestamp before the last requested frame.
                if len(found) == len(indices) or index > indices[-1]+60:
                    break
        if found != set(indices):
            raise ValueError(f'Missing original frame indices {sorted(set(indices)-found)}')
    receipt.write_text(json.dumps(dict(source=row['source'],indices=indices,hashes=[digest(p) for p in files])),encoding='utf-8')
    print('Verified',row['name'],flush=True)


def inventory(root, manifest=MANIFEST, hashes_file=RGB_HASHES, days=None):
    rows = []
    entries = json.loads(manifest.read_text())['windows']
    validate_partitions(entries, days)
    frozen = json.loads(hashes_file.read_text()) if hashes_file.exists() else None
    for entry in entries:
        folder = Path(root)/'meva'/entry['name']
        receipt = json.loads((folder/'frames.json').read_text())
        files = sorted(folder.glob('rgb_*.png'))
        hashes = [digest(p) for p in files]
        if len(files) != 8 or hashes != receipt['hashes'] or receipt['source'] != entry['source']:
            raise ValueError('Camera training sample differs from acquisition receipt')
        if frozen is not None and hashes != frozen[entry['name']]:
            raise ValueError('Camera pixels differ from the frozen research dataset')
        ids = [int(p.stem.split('_')[-1]) for p in files]
        start = round(sum(entry['interval'])/2 - .875*30)
        if ids != [start+round(i*30/4) for i in range(8)] or ids != receipt['indices']:
            raise ValueError('Changed camera selection or sampling cadence')
        rows.append(dict(id='meva/'+entry['name'],dataset='meva',group=entry['day'],split=entry['split'],
                         label=entry['label'],category=entry['category'],path='meva/'+entry['name'],
                         kind='frames',sha256=hashlib.sha256(''.join(hashes).encode()).hexdigest()))
    return rows


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['discover','restore'])
    parser.add_argument('--root',type=Path,required=True)
    args = parser.parse_args()
    if args.operation == 'discover':
        discover(args.root, MANIFEST)
    else:
        entries = json.loads(MANIFEST.read_text())['windows']
        validate_partitions(entries)
        with ThreadPoolExecutor(3) as pool:
            pending = {pool.submit(restore_scene, row, args.root): row['name'] for row in entries}
            failures = []
            for task in as_completed(pending):
                try:
                    task.result()
                except (OSError, ValueError, requests.RequestException) as error:
                    failures.append(f'{pending[task]}: {error}')
            if failures:
                raise RuntimeError('Incomplete camera acquisition. Completed windows can be reused.\n'+'\n'.join(failures))
        print(f'Checked {len(inventory(args.root))} camera windows')
