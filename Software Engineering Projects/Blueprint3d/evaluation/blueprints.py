"""Draws test blueprints whose exact geometry is known, for grading the analyser.

`designed()` are hand-planned houses, one per drawing style. `generated(seed)`
builds a random house in a random style; use seeds that were not looked at
during development as a held-out set.

Usage: python evaluation/blueprints.py OUTPUT_DIR [--seeds 100-105]
"""
import argparse
import json
import math
import random
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

FT = .3048
FONTS = {'sans': ('arial.ttf', 'DejaVuSans.ttf'), 'serif': ('times.ttf', 'DejaVuSerif.ttf'), 'mono': ('consola.ttf', 'DejaVuSansMono.ttf')}


def font(kind, size):
    for name in FONTS[kind]:
        try:
            return ImageFont.truetype(name, max(8, round(size)))
        except OSError:
            continue
    raise SystemExit('No usable font found for ' + kind)


def rect(x, y, x2, y2):
    return [(x, y), (x2, y), (x2, y2), (x, y2)]


def bbox(poly):
    xs, ys = zip(*poly)
    return min(xs), min(ys), max(xs), max(ys)


def feet(v):
    half = round(v / FT * 24)
    return f"{half // 24}'-{half % 24 // 2}{'½' if half % 2 else ''}\""


def size_text(w, l, style):
    if style == 'imperial':
        return f'{feet(w)} x {feet(l)}'
    if style == 'metric':
        return f'{w:.2f} x {l:.2f} m'
    if style == 'plain':
        return f'{w:.2f} x {l:.2f}'
    if style == 'mm':
        return f'{w * 1000:.0f} x {l * 1000:.0f}'
    return ''


def build(spec):
    """Room outlines on wall centre lines -> walls, openings and clear rooms."""
    outer, inner = spec.get('outer', .23), spec.get('inner', .12)
    edges = {}
    diagonals = []
    for index, (name, poly) in enumerate(spec['rooms']):
        for a, b in zip(poly, poly[1:] + poly[:1]):
            if abs(a[1] - b[1]) < 1e-6:
                edges.setdefault(('h', round(a[1], 4)), []).append((min(a[0], b[0]), max(a[0], b[0]), index))
            elif abs(a[0] - b[0]) < 1e-6:
                edges.setdefault(('v', round(a[0], 4)), []).append((min(a[1], b[1]), max(a[1], b[1]), index))
            else:
                diagonals.append((a, b, index))
    walls = []
    openplan = {frozenset(pair) for pair in spec.get('open', [])}
    for (direction, axis), spans in edges.items():
        cuts = sorted({v for a, b, _ in spans for v in (a, b)})
        for a, b in zip(cuts, cuts[1:]):
            owners = sorted({i for lo, hi, i in spans if lo <= a + 1e-6 and hi >= b - 1e-6})
            if not owners or frozenset(spec['rooms'][i][0] for i in owners) in openplan:
                continue
            thickness = outer if len(owners) == 1 else inner
            start, end = ((a, axis), (b, axis)) if direction == 'h' else ((axis, a), (axis, b))
            walls.append({'a': start, 'b': end, 'owners': owners, 't': thickness})
    for a, b, index in diagonals:
        walls.append({'a': a, 'b': b, 'owners': [index], 't': outer})
    names = [name for name, _ in spec['rooms']]
    openings = {'doors': [], 'windows': []}
    for kind, key in (('doors', 'doors'), ('windows', 'windows')):
        for first, second, position, width in spec[key]:
            if second in names:
                owners = sorted((names.index(first), names.index(second)))
                options = [w for w in walls if w['owners'] == owners]
            else:  # second is a side: n, s, e or w on the outer wall
                index = names.index(first)
                x, y, x2, y2 = bbox(spec['rooms'][index][1])
                side = {'n': ('y', y), 's': ('y', y2), 'w': ('x', x), 'e': ('x', x2)}[second]
                k = 1 if side[0] == 'y' else 0
                options = [w for w in walls if w['owners'] == [index] and abs(w['a'][k] - side[1]) < 1e-6 and abs(w['b'][k] - side[1]) < 1e-6]
            if not options:
                raise ValueError(f'{spec["id"]}: no wall for {first}/{second}')
            wall = max(options, key=lambda w: math.dist(w['a'], w['b']))
            length = math.dist(wall['a'], wall['b'])
            if width > length - .3:
                raise ValueError(f'{spec["id"]}: opening does not fit {first}/{second}')
            offset = max(.15, min(length - width - .15, position * length - width / 2))
            openings[key].append({'wall': wall, 'offset': offset, 'width': width})
    rooms = []
    for index, (name, poly) in enumerate(spec['rooms']):
        area = sum(a[0] * b[1] - b[0] * a[1] for a, b in zip(poly, poly[1:] + poly[:1]))
        if area < 0:
            poly = poly[::-1]
        lines = []
        for a, b in zip(poly, poly[1:] + poly[:1]):
            thick = [w['t'] for w in walls if index in w['owners'] and on_line(w, a, b)]
            half = max(thick) / 2 if thick else 0
            length = math.dist(a, b)
            nx, ny = -(b[1] - a[1]) / length, (b[0] - a[0]) / length
            lines.append(((a[0] + nx * half, a[1] + ny * half), (b[0] + nx * half, b[1] + ny * half)))
        clear = [cross(lines[k - 1], lines[k]) for k in range(len(lines))]
        rooms.append({'name': name, 'boundary': clear})
    return walls, openings, rooms


def on_line(wall, a, b):
    length = math.dist(a, b)
    far = lambda p: abs((b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])) / length
    if far(wall['a']) > 1e-6 or far(wall['b']) > 1e-6:
        return False
    along = lambda p: ((p[0] - a[0]) * (b[0] - a[0]) + (p[1] - a[1]) * (b[1] - a[1])) / length
    lo, hi = sorted((along(wall['a']), along(wall['b'])))
    return min(hi, length) - max(lo, 0) > 1e-6


def cross(l1, l2):
    (x1, y1), (x2, y2) = l1
    (x3, y3), (x4, y4) = l2
    d = (x1 - x2) * (y3 - y4) - (y1 - y2) * (x3 - x4)
    if abs(d) < 1e-9:
        return x2, y2
    a, b = x1 * y2 - y1 * x2, x3 * y4 - y3 * x4
    return (a * (x3 - x4) - (x1 - x2) * b) / d, (a * (y3 - y4) - (y1 - y2) * b) / d


def draw(spec, walls, openings, rooms):
    ppm = spec.get('ppm', 110)
    s = 2  # supersampling
    k = ppm * s
    x0, y0, x1, y1 = bbox([p for _, poly in spec['rooms'] for p in poly])
    half = spec.get('outer', .23) / 2
    margin = spec.get('margin', 1.7)
    ox, oy = margin + half - x0, margin + half - y0
    width, height = round((x1 - x0 + 2 * (half + margin)) * k), round((y1 - y0 + 2 * (half + margin)) * k)
    dark = spec.get('palette') == 'blueprint'
    paper, ink, faint = ((24, 58, 122), (238, 244, 255), (170, 190, 226)) if dark else ((255, 255, 255), (25, 25, 25), (110, 110, 110))
    image = Image.new('RGB', (width, height), paper)
    d = ImageDraw.Draw(image)
    P = lambda x, y: ((x + ox) * k, (y + oy) * k)
    pen = lambda w: max(1, round(w * s))
    style = spec.get('walls', 'solid')

    def quad(a, b, t, extend=0.0):
        length = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        a = (a[0] - ux * extend, a[1] - uy * extend)
        b = (b[0] + ux * extend, b[1] + uy * extend)
        nx, ny = -uy * t / 2, ux * t / 2
        return [P(a[0] + nx, a[1] + ny), P(b[0] + nx, b[1] + ny), P(b[0] - nx, b[1] - ny), P(a[0] - nx, a[1] - ny)]

    # Walls: a mask, then filled, outlined, or both, so junctions stay clean.
    mask = Image.new('L', image.size, 0)
    md = ImageDraw.Draw(mask)
    corner = {}
    for w in walls:
        for p in (w['a'], w['b']):
            corner[p] = max(corner.get(p, 0), w['t'])
    for w in walls:
        md.polygon(quad(w['a'], w['b'], w['t']), fill=255)
    for (x, y), t in corner.items():
        cx, cy = P(x, y)
        r = t / 2 * k
        md.rectangle([cx - r, cy - r, cx + r, cy + r], fill=255)

    def span(o):
        a, b = o['wall']['a'], o['wall']['b']
        length = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        start = (a[0] + ux * o['offset'], a[1] + uy * o['offset'])
        return start, (start[0] + ux * o['width'], start[1] + uy * o['width']), ux, uy

    for o in openings['doors'] + openings['windows']:
        start, end, _, _ = span(o)
        md.polygon(quad(start, end, o['wall']['t'] + .03), fill=0)
    m = np.array(mask) > 127
    pixels = np.array(image)
    if style == 'solid':
        pixels[m] = ink
    else:
        thickness = pen(spec.get('stroke', 1.6))
        inner = cv2.erode(m.astype(np.uint8), np.ones((2 * thickness + 1,) * 2, np.uint8)) > 0
        if style == 'grey':
            pixels[inner] = (190, 190, 190)
        if style == 'hatch':
            yy, xx = np.mgrid[:height, :width]
            pixels[inner & ((xx + yy) % (9 * s) < 1.2 * s)] = faint
        pixels[m & ~inner] = ink
    image = Image.fromarray(pixels)
    d = ImageDraw.Draw(image)

    for o in openings['windows']:
        start, end, ux, uy = span(o)
        t = o['wall']['t']
        for q in (-.5, 0, .5):
            d.line([P(start[0] - uy * t * q, start[1] + ux * t * q), P(end[0] - uy * t * q, end[1] + ux * t * q)], fill=ink, width=pen(1.2))
        for p in (start, end):
            d.line([P(p[0] - uy * t / 2, p[1] + ux * t / 2), P(p[0] + uy * t / 2, p[1] - ux * t / 2)], fill=ink, width=pen(1.2))
    for n, o in enumerate(openings['doors']):
        start, end, ux, uy = span(o)
        w = o['width']
        side = 1 if n % 2 else -1
        if len(o['wall']['owners']) == 1:  # front doors swing inwards
            poly = spec['rooms'][o['wall']['owners'][0]][1]
            bx, by, bx2, by2 = bbox(poly)
            side = 1 if ((bx + bx2) / 2 - start[0]) * -uy + ((by + by2) / 2 - start[1]) * ux > 0 else -1
        if o.get('double') or w > 1.4:
            leaves = [(start, 1, w / 2), (end, -1, w / 2)]
        else:
            leaves = [(start, 1, w)] if n % 3 else [(end, -1, w)]
        o['hinge'] = 'left' if leaves[0][1] == 1 else 'right'
        for hinge, sign, r in leaves:
            tip = (hinge[0] - uy * side * r, hinge[1] + ux * side * r)
            d.line([P(*hinge), P(*tip)], fill=ink, width=pen(1.4))
            pts = [P(hinge[0] + r * (ux * sign * math.cos(q) - uy * side * math.sin(q)), hinge[1] + r * (uy * sign * math.cos(q) + ux * side * math.sin(q))) for q in np.linspace(0, math.pi / 2, 40)]
            d.line(pts, fill=faint, width=pen(1))

    text_px = spec.get('text', .2) * k
    kind = spec.get('font', 'sans')
    for (name, _), room in zip(spec['rooms'], rooms):
        x, y, x2, y2 = bbox(room['boundary'])
        cx, cy = spec.get('labels', {}).get(name, ((x + x2) / 2, (y + y2) / 2))
        label = size_text(x2 - x, y2 - y, spec.get('sizes', 'metric'))
        # Draughting offices rotate or shrink labels in narrow rooms.
        vertical = (x2 - x) < 1.7 and (y2 - y) > (x2 - x) * 1.5
        room_px = ((y2 - y) if vertical else (x2 - x)) * k * .9
        fs = text_px
        while fs > 9 * s and max(font(kind, fs).getlength(name), font(kind, fs * .85).getlength(label)) > room_px:
            fs *= .94
        rows = [(name, font(kind, fs))] + ([(label, font(kind, fs * .85))] if label else [])
        tw = max(f.getlength(t) for t, f in rows) + 6
        patch = Image.new('RGBA', (round(tw), round(fs * 1.35 * len(rows)) + 4), (0, 0, 0, 0))
        pd = ImageDraw.Draw(patch)
        for i, (t, f) in enumerate(rows):
            pd.text((tw / 2, (i + .5) * fs * 1.35), t, font=f, fill=ink + (255,), anchor='mm')
        if vertical:
            patch = patch.rotate(90, expand=True)
        px, py = P(cx, cy)
        image.paste(patch, (round(px - patch.width / 2), round(py - patch.height / 2)), patch)
    if spec.get('furniture'):
        for name, x, y, x2, y2 in spec['furniture']:
            if name == 'stairs':
                n = max(6, round(max(x2 - x, y2 - y) / .28))
                for i in range(n + 1):
                    if y2 - y > x2 - x:
                        yy = y + (y2 - y) * i / n
                        d.line([P(x, yy), P(x2, yy)], fill=ink, width=pen(1))
                    else:
                        xx = x + (x2 - x) * i / n
                        d.line([P(xx, y), P(xx, y2)], fill=ink, width=pen(1))
                d.rectangle([P(x, y), P(x2, y2)], outline=ink, width=pen(1))
            else:
                d.rectangle([P(x, y), P(x2, y2)], outline=faint, width=pen(1))
                if name == 'bed':
                    d.rectangle([P(x + .1, y + .08), P(x2 - .1, y + .45)], outline=faint, width=pen(1))
    if spec.get('chain', True):
        f = font(kind, text_px * .85)
        total = {'metric': lambda v: f'{v:.2f} m', 'plain': lambda v: f'{v:.2f}', 'mm': lambda v: f'{v * 1000:.0f}', 'imperial': feet, 'none': lambda v: f'{v:.2f} m'}[spec.get('sizes', 'metric')]
        top, left = y0 - half - .8, x0 - half - .8
        a, b = P(x0 - half, top), P(x1 + half, top)
        d.line([a, b], fill=ink, width=pen(1))
        for q in (a, b):
            d.line([(q[0], q[1] - 6 * s), (q[0], q[1] + 6 * s)], fill=ink, width=pen(1))
        d.text(((a[0] + b[0]) / 2, a[1] - 5 * s), total(x1 - x0 + 2 * half), font=f, fill=ink, anchor='mb')
        a, b = P(left, y0 - half), P(left, y1 + half)
        d.line([a, b], fill=ink, width=pen(1))
        for q in (a, b):
            d.line([(q[0] - 6 * s, q[1]), (q[0] + 6 * s, q[1])], fill=ink, width=pen(1))
        t = total(y1 - y0 + 2 * half)
        patch = Image.new('RGBA', (round(f.getlength(t)) + 6, round(text_px * 1.3)), (0, 0, 0, 0))
        ImageDraw.Draw(patch).text((patch.width / 2, patch.height / 2), t, font=f, fill=ink + (255,), anchor='mm')
        patch = patch.rotate(90, expand=True)
        image.paste(patch, (round(a[0] - patch.width - 5 * s), round((a[1] + b[1]) / 2 - patch.height / 2)), patch)
    if spec.get('title'):
        d.text((margin * k * .5, height - margin * k * .45), spec['title'], font=font(kind, text_px * 1.3), fill=ink, anchor='lm')
        d.rectangle([8 * s, 8 * s, width - 8 * s, height - 8 * s], outline=ink, width=pen(1.4))
    image = image.resize((width // s, height // s), Image.LANCZOS)
    pixels = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
    if spec.get('photo'):
        rng = np.random.default_rng(7)
        h, w = pixels.shape[:2]
        turn = cv2.getRotationMatrix2D((w / 2, h / 2), spec['photo'], 1)
        pixels = cv2.warpAffine(pixels, turn, (w, h), borderValue=paper[::-1], flags=cv2.INTER_CUBIC)
        yy, xx = np.mgrid[:h, :w]
        shade = .72 + .26 * (xx / w * .6 + yy / h * .4)
        pixels = pixels * shade[..., None] + rng.normal(0, 7, pixels.shape)
        pixels = cv2.GaussianBlur(np.clip(pixels, 0, 255).astype(np.uint8), (3, 3), 0)
    return pixels


def truth(spec, walls, openings, rooms):
    x0, y0, x1, y1 = bbox([p for _, poly in spec['rooms'] for p in poly])
    half = spec.get('outer', .23) / 2
    q = lambda p: {'x': round(p[0] - x0 + half, 4), 'y': round(p[1] - y0 + half, 4)}

    def opening(o, height):
        a, b = o['wall']['a'], o['wall']['b']
        length = math.dist(a, b)
        c = (o['offset'] + o['width'] / 2) / length
        return {'center': q((a[0] + (b[0] - a[0]) * c, a[1] + (b[1] - a[1]) * c)), 'width': o['width']}
    return {'plot': {'width': x1 - x0 + 2 * half, 'length': y1 - y0 + 2 * half},
            'walls': [{'start': q(w['a']), 'end': q(w['b']), 'thickness': w['t']} for w in walls],
            'rooms': [{'name': r['name'], 'boundary': [q(p) for p in r['boundary']]} for r in rooms],
            'doors': [opening(o, 2.1) for o in openings['doors']], 'windows': [opening(o, 1.2) for o in openings['windows']],
            'knownWidth': x1 - x0 + 2 * half if spec.get('needsWidth') else None}


HOUSE = [('LIVING ROOM', rect(0, 0, 5, 4.5)), ('KITCHEN', rect(5, 0, 8.6, 3)), ('BATH', rect(8.6, 0, 11, 3)), ('HALL', [(5, 3), (11, 3), (11, 4.5), (5, 4.5)]),
         ('BEDROOM 1', rect(0, 4.5, 4, 8.5)), ('BEDROOM 2', rect(4, 4.5, 7.6, 8.5)), ('STUDY', rect(7.6, 4.5, 11, 8.5))]
HOUSE_DOORS = [('LIVING ROOM', 'HALL', .5, .9), ('KITCHEN', 'HALL', .3, .9), ('BATH', 'HALL', .5, .8), ('LIVING ROOM', 'BEDROOM 1', .7, .9), ('HALL', 'BEDROOM 2', .5, .9), ('HALL', 'STUDY', .4, .9), ('LIVING ROOM', 'w', .3, 1.0)]
HOUSE_WINDOWS = [('LIVING ROOM', 'n', .5, 1.8), ('KITCHEN', 'n', .5, 1.2), ('BATH', 'n', .5, .6), ('BEDROOM 1', 's', .5, 1.5), ('BEDROOM 2', 's', .5, 1.5), ('STUDY', 'e', .5, 1.2)]
LHOUSE = [('LOUNGE', [(0, 0), (6, 0), (6, 3), (4, 3), (4, 5), (0, 5)]), ('KITCHEN', rect(6, 0, 9.5, 3)), ('CORRIDOR', rect(4, 3, 9.5, 5)), ('MASTER BEDROOM', rect(0, 5, 4.6, 9.4)),
          ('ENSUITE', rect(4.6, 5, 6.6, 9.4)), ('NURSERY', rect(6.6, 5, 9.5, 9.4)), ('STORE', rect(9.5, 3, 11.5, 5)), ('GARAGE', rect(9.5, 5, 13, 11))]
LDOORS = [('LOUNGE', 'CORRIDOR', .5, .9), ('KITCHEN', 'CORRIDOR', .5, .9), ('LOUNGE', 'MASTER BEDROOM', .6, .9), ('MASTER BEDROOM', 'ENSUITE', .5, .75), ('CORRIDOR', 'NURSERY', .6, .8), ('CORRIDOR', 'STORE', .5, .75), ('STORE', 'GARAGE', .5, .8), ('GARAGE', 's', .5, 2.6), ('LOUNGE', 'w', .5, 1.0)]
LWINDOWS = [('LOUNGE', 'n', .5, 2.0), ('KITCHEN', 'n', .5, 1.4), ('MASTER BEDROOM', 'w', .5, 1.6), ('NURSERY', 's', .5, 1.2)]
APARTMENT = [('LIVING', rect(0, 0, 4.4, 5)), ('DINING', rect(4.4, 0, 7.6, 5)), ('KITCHEN', rect(7.6, 0, 10.4, 5)), ('PASSAGE', rect(0, 5, 10.4, 6.2)), ('BEDROOM 1', rect(0, 6.2, 3.8, 10)),
             ('TOILET', rect(3.8, 6.2, 5.4, 10)), ('BEDROOM 2', rect(5.4, 6.2, 10.4, 10))]
ADOORS = [('LIVING', 'PASSAGE', .5, .9), ('KITCHEN', 'PASSAGE', .5, .9), ('PASSAGE', 'BEDROOM 1', .6, .9), ('PASSAGE', 'TOILET', .5, .75), ('PASSAGE', 'BEDROOM 2', .4, .9), ('PASSAGE', 'w', .5, .85)]
AWINDOWS = [('LIVING', 'n', .5, 2), ('DINING', 'n', .5, 1.6), ('KITCHEN', 'n', .5, 1.2), ('BEDROOM 1', 's', .5, 1.4), ('BEDROOM 2', 's', .5, 1.8)]
OFFICE = [('RECEPTION', rect(0, 0, 5, 4)), ('MEETING ROOM', rect(5, 0, 10, 4)), ('OPEN OFFICE', rect(0, 4, 7, 10)), ('SERVER ROOM', rect(7, 4, 10, 6.4)), ('PANTRY', rect(7, 6.4, 10, 10))]
ODOORS = [('RECEPTION', 'MEETING ROOM', .5, .9), ('RECEPTION', 'OPEN OFFICE', .5, 1.6), ('OPEN OFFICE', 'SERVER ROOM', .5, .9), ('OPEN OFFICE', 'PANTRY', .5, .9), ('RECEPTION', 'n', .4, 1.8)]
OWINDOWS = [('MEETING ROOM', 'n', .5, 2.4), ('OPEN OFFICE', 'w', .5, 3), ('OPEN OFFICE', 's', .5, 3), ('PANTRY', 'e', .5, 1.2)]
CUTCORNER = [('SITTING ROOM', [(0, 2), (2, 0), (6, 0), (6, 5), (0, 5)]), ('KITCHEN', rect(6, 0, 9.5, 5)), ('BEDROOM', rect(0, 5, 5, 9)), ('BATHROOM', rect(5, 5, 9.5, 9))]


def designed():
    base = lambda **v: {**v}
    return [
        base(id='01-solid-metric', rooms=HOUSE, doors=HOUSE_DOORS, windows=HOUSE_WINDOWS, walls='solid', sizes='metric'),
        base(id='02-hollow-imperial', rooms=LHOUSE, doors=LDOORS, windows=LWINDOWS, walls='hollow', sizes='imperial', font='serif', title='GROUND FLOOR PLAN', margin=2, ppm=120,
             furniture=[('bed', 1.3, 6.2, 3.1, 8.2), ('stairs', 7.2, 3.12, 9.3, 3.95)], labels={'CORRIDOR': (6.4, 4.45), 'MASTER BEDROOM': (2.3, 5.75)}),
        base(id='03-blueprint-blue', rooms=APARTMENT, doors=ADOORS + [('LIVING', 'DINING', .5, 1.2), ('DINING', 'KITCHEN', .5, 1.2)], windows=AWINDOWS, walls='hollow', palette='blueprint', sizes='metric', title='UNIT B  APARTMENT', margin=2),
        base(id='04-phone-photo', rooms=HOUSE, doors=HOUSE_DOORS, windows=HOUSE_WINDOWS, walls='solid', sizes='imperial', photo=1.6),
        base(id='05-open-plan', rooms=APARTMENT, doors=ADOORS, windows=AWINDOWS, walls='grey', sizes='metric', open=[('LIVING', 'DINING'), ('DINING', 'KITCHEN')]),
        base(id='06-office-names-only', rooms=OFFICE, doors=ODOORS, windows=OWINDOWS, walls='hatch', sizes='none', chain=False, needsWidth=True, ppm=130),
        base(id='07-millimetres', rooms=OFFICE, doors=ODOORS, windows=OWINDOWS, walls='solid', sizes='mm', outer=.3, inner=.15),
        base(id='08-low-resolution', rooms=HOUSE, doors=HOUSE_DOORS, windows=HOUSE_WINDOWS, walls='solid', sizes='metric', ppm=52, text=.26),
        base(id='09-diagonal-wall', rooms=CUTCORNER, doors=[('SITTING ROOM', 'KITCHEN', .5, .9), ('SITTING ROOM', 'BEDROOM', .5, .9), ('KITCHEN', 'BATHROOM', .5, .8), ('KITCHEN', 'e', .5, 1)],
             windows=[('SITTING ROOM', 'w', .5, 1.5), ('BEDROOM', 's', .5, 1.5), ('BATHROOM', 's', .5, .6)], walls='solid', sizes='plain'),
        base(id='10-plain-numbers', rooms=LHOUSE, doors=LDOORS, windows=LWINDOWS, walls='grey', sizes='plain', font='mono', text=.18),
    ]


NAMES = ['LIVING ROOM', 'KITCHEN', 'BEDROOM 1', 'BATH', 'DINING ROOM', 'BEDROOM 2', 'STUDY', 'LAUNDRY', 'BEDROOM 3', 'STORE', 'GUEST ROOM', 'FAMILY ROOM', 'PRAYER ROOM', 'GYM']


def generated(seed):
    """A random house from recursive splits, connected by a random door tree."""
    rng = random.Random(seed)
    w, h = round(rng.uniform(8, 15), 1), round(rng.uniform(8, 15), 1)
    cells = [(0, 0, w, h)]
    target = rng.randint(5, 9)
    while len(cells) < target:
        x, y, x2, y2 = cells.pop(max(range(len(cells)), key=lambda i: (cells[i][2] - cells[i][0]) * (cells[i][3] - cells[i][1])))
        q = rng.uniform(.36, .64)
        if x2 - x > y2 - y:
            c = round(x + (x2 - x) * q, 1)
            cells += [(x, y, c, y2), (c, y, x2, y2)]
        else:
            c = round(y + (y2 - y) * q, 1)
            cells += [(x, y, x2, c), (x, c, x2, y2)]
    names = rng.sample(NAMES, len(cells))
    rooms = [(n, rect(*c)) for n, c in zip(names, cells)]
    shared = []
    for i, a in enumerate(cells):
        for j, b in enumerate(cells[:i]):
            over_y, over_x = min(a[3], b[3]) - max(a[1], b[1]), min(a[2], b[2]) - max(a[0], b[0])
            if abs(over_x) < 1e-6 and over_y > 1.5 or abs(over_y) < 1e-6 and over_x > 1.5:
                shared.append((i, j))
    rng.shuffle(shared)
    group, doors = list(range(len(cells))), []
    for i, j in shared:
        if group[i] != group[j]:
            old = group[i]
            group = [group[j] if g == old else g for g in group]
            doors.append((names[i], names[j], rng.uniform(.25, .75), rng.choice([.75, .8, .9])))
    windows = []
    front = True
    for n, (x, y, x2, y2) in zip(names, cells):
        for side, outside, length in (('n', y == 0, x2 - x), ('w', x == 0, y2 - y), ('s', y2 == h, x2 - x), ('e', x2 == w, y2 - y)):
            if outside and length > 1.8:
                if front:
                    doors.append((n, side, .5, 1.0))
                    front = False
                    continue
                windows.append((n, side, .5, rng.choice([.9, 1.2, min(1.8, length - .6)])))
                break
    walls = rng.choice(['solid', 'hollow', 'grey', 'hatch'])
    return {'id': f'random-{seed}', 'rooms': rooms, 'doors': doors, 'windows': windows, 'walls': walls, 'sizes': rng.choice(['metric', 'imperial', 'mm', 'plain']),
            'font': rng.choice(['sans', 'serif']), 'palette': rng.choice(['plain', 'plain', 'blueprint']) if walls != 'grey' else 'plain', 'ppm': rng.choice([70, 90, 110, 140]),
            'text': rng.choice([.18, .2, .24]), 'photo': rng.choice([0, 0, 0, -1.2, .8]), 'outer': rng.choice([.2, .23, .3]), 'inner': rng.choice([.1, .12, .15])}


def write(spec, directory):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    walls, openings, rooms = build(spec)
    pixels = draw(spec, walls, openings, rooms)
    path = directory / f'{spec["id"]}.{"jpg" if spec.get("photo") else "png"}'
    cv2.imwrite(str(path), pixels, [cv2.IMWRITE_JPEG_QUALITY, 78] if str(path).endswith(".jpg") else [])
    (directory / f'{spec["id"]}.truth.json').write_text(json.dumps(truth(spec, walls, openings, rooms), indent=1), encoding='utf-8')
    return path


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output')
    parser.add_argument('--seeds', help='inclusive range of random houses, e.g. 100-105')
    args = parser.parse_args()
    specs = designed()
    if args.seeds:
        a, b = map(int, args.seeds.split('-'))
        specs = [generated(seed) for seed in range(a, b + 1)]
    for spec in specs:
        print(write(spec, args.output))
