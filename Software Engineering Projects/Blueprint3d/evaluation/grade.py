"""Grades analysis output against known geometry. Score out of 100 per drawing:

  rooms 35     overlap (IoU) of each true room with its best match, minus extras
  names 15     share of true rooms whose matched room carries the right name
  size 15      plot width and length error, zero marks at 10% error
  walls 20     F1 of wall length lying within 15 cm of the true wall line
  doors 10     F1 of openings within 45 cm of the true position
  windows 5    same as doors

Usage: python evaluation/grade.py DRAWINGS_DIR [--worker PATH] [--jobs 3] [--save DIR]
"""
import argparse
import concurrent.futures
import json
import math
import re
import statistics
import subprocess
import sys
import time
from pathlib import Path

from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

ROOT = Path(__file__).resolve().parents[1]
WORKER = ROOT / 'backend/src/services/blueprint-processing/worker/semantic_plan.py'
TIMEOUT = 90  # the API stops an analysis after this many seconds
MARKS = {'rooms': 35, 'names': 15, 'size': 15, 'walls': 20, 'doors': 10, 'windows': 5}


def key(name):
    name = re.sub(r'[^A-Z0-9]', '', name.upper())
    return re.sub(r'^BED(?=\d|$)', 'BEDROOM', name).replace('BATHROOM', 'BATH')


def shift(p, d):
    return p['x'] + d[0], p['y'] + d[1]


def polygon(room, d=(0, 0)):
    shape = Polygon([shift(p, d) for p in room['boundary']])
    return shape if shape.is_valid else shape.buffer(0)


def lines(plan, d=(0, 0)):
    return [LineString([shift(w['start'], d), shift(w['end'], d)]) for w in plan['walls']]


def centers(plan, kind):
    if plan[kind] and 'center' in plan[kind][0]:
        return [(o['center']['x'], o['center']['y']) for o in plan[kind]]
    walls = {w['id']: w for w in plan['walls']}
    result = []
    for o in plan[kind]:
        a, b = walls[o['wallId']]['start'], walls[o['wallId']]['end']
        length = math.hypot(b['x'] - a['x'], b['y'] - a['y']) or 1
        q = (o['offset'] + o['width'] / 2) / length
        result.append((a['x'] + (b['x'] - a['x']) * q, a['y'] + (b['y'] - a['y']) * q))
    return result


def f1(hits_found, found, hits_true, true):
    precision, recall = hits_found / found if found else 0, hits_true / true if true else 0
    return 2 * precision * recall / (precision + recall) if precision + recall else 0


def match(truth, guess, d, reach=.45):
    if not truth:
        return 1.0 if not guess else 0.0
    pairs = sorted((math.dist(t, (g[0] + d[0], g[1] + d[1])), i, j) for i, t in enumerate(truth) for j, g in enumerate(guess))
    used_t, used_g = set(), set()
    for distance, i, j in pairs:
        if distance <= reach and i not in used_t and j not in used_g:
            used_t.add(i)
            used_g.add(j)
    return f1(len(used_g), len(guess), len(used_t), len(truth))


def room_overlap(truth, plan, d):
    true, guess = [polygon(r) for r in truth['rooms']], [polygon(r, d) for r in plan['rooms']]
    pairs = sorted(((t.intersection(g).area / t.union(g).area, i, j) for i, t in enumerate(true) for j, g in enumerate(guess) if t.intersects(g)), reverse=True)
    found, used = {}, set()
    for iou, i, j in pairs:
        if i not in found and j not in used and iou > .1:
            found[i] = (iou, j)
            used.add(j)
    extra = len(guess) - len(used)
    return sum(v[0] for v in found.values()) / (len(true) + .5 * extra), found


def score(plan, truth):
    corner = lambda p: (min(min(w['start']['x'], w['end']['x']) for w in p['walls']), min(min(w['start']['y'], w['end']['y']) for w in p['walls']))
    a, b = corner(truth), corner(plan)
    # Origins differ by up to a wall thickness, so grade at the better alignment.
    shifts = [(0, 0), (a[0] - b[0], a[1] - b[1])]
    d = max(shifts, key=lambda s: room_overlap(truth, plan, s)[0])
    rooms, found = room_overlap(truth, plan, d)
    names = sum(key(truth['rooms'][i]['name']) == key(plan['rooms'][j]['name']) for i, (_, j) in found.items()) / len(truth['rooms'])
    error = max(abs(plan['plot'][k] - truth['plot'][k]) / truth['plot'][k] for k in ('width', 'length'))
    true_lines, guess_lines = lines(truth), [g for g in lines(plan, d) if g.length > 0]
    near_true, near_guess = unary_union([l.buffer(.15) for l in true_lines]), unary_union([l.buffer(.15) for l in guess_lines])
    walls = f1(sum(l.intersection(near_true).length for l in guess_lines), sum(l.length for l in guess_lines), sum(l.intersection(near_guess).length for l in true_lines), sum(l.length for l in true_lines))
    parts = {'rooms': rooms, 'names': names, 'size': max(0, 1 - error / .1), 'walls': walls,
             'doors': match(centers(truth, 'doors'), centers(plan, 'doors'), d), 'windows': match(centers(truth, 'windows'), centers(plan, 'windows'), d)}
    return {k: parts[k] * MARKS[k] for k in MARKS}


def run(path, worker, save):
    truth = json.loads((path.parent / (path.stem + '.truth.json')).read_text(encoding='utf-8'))
    command = [sys.executable, str(worker), str(path)]
    if truth.get('knownWidth'):
        command += ['--plot-width', str(truth['knownWidth'])]
    start = time.perf_counter()
    try:
        result = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        return path.stem, None, TIMEOUT, 'timed out, as it would in the app'
    seconds = time.perf_counter() - start
    if result.returncode:
        return path.stem, None, seconds, result.stderr.strip()[-160:]
    plan = json.loads(result.stdout)
    if save:
        Path(save).mkdir(parents=True, exist_ok=True)
        (Path(save) / (path.stem + '.json')).write_text(json.dumps(plan, indent=1), encoding='utf-8')
    return path.stem, score(plan, truth), seconds, ''


def report(rows):
    print(f'{"drawing":24}{"TOTAL":>7}' + ''.join(f'{k + "/" + str(v):>12}' for k, v in MARKS.items()) + f'{"seconds":>9}')
    totals = []
    for name, parts, seconds, error in rows:
        total = sum(parts.values()) if parts else 0
        totals.append(total)
        print(f'{name:24}{total:7.1f}' + (''.join(f'{parts[k]:12.1f}' for k in MARKS) if parts else '  FAILED: ' + error) + f'{seconds:9.1f}')
    print(f'{"MEAN":24}{statistics.mean(totals):7.1f}   lowest {min(totals):.1f}, failed {sum(1 for r in rows if not r[1])}/{len(rows)}')
    return statistics.mean(totals)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('drawings', type=Path)
    parser.add_argument('--worker', default=WORKER, type=Path)
    parser.add_argument('--jobs', default=3, type=int)
    parser.add_argument('--save')
    args = parser.parse_args()
    files = sorted(p for p in args.drawings.iterdir() if p.suffix in ('.png', '.jpg', '.pdf') and (p.parent / (p.stem + '.truth.json')).exists())
    with concurrent.futures.ThreadPoolExecutor(args.jobs) as pool:
        report(list(pool.map(lambda p: run(p, args.worker, args.save), files)))
