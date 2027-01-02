"""Turns a raster or PDF floor plan into an editable draft.

1. Clean the sheet: flatten lighting, invert white-on-blue prints, straighten.
2. Find walls as bands: filled, or two parallel faces a wall thickness apart.
3. Read text, then let every printed size vote on one scale.
4. Find door gaps (with swing arcs) and windows along each wall.
5. Rooms are the spaces the walls enclose, named by the text inside them.

Geometry is measured from the drawing. Printed sizes calibrate and check it.
No filename, image hash or prebuilt plan is used by the detector.
"""
import argparse
import json
import math
import re
import statistics
import sys
import uuid

import cv2
import numpy as np

OCR_SIDE = 2400
WORK_SIDE = 1900


class PlanError(ValueError):
    """A problem worth explaining to the person who uploaded the drawing."""


def uid(prefix):
    return prefix + '-' + uuid.uuid4().hex[:12]


# ---------------------------------------------------------------- dimensions

UNITS = {'m': 1, 'cm': .01, 'mm': .001, 'ft': .3048, 'in': .0254}
QUOTES = str.maketrans({'′': "'", '’': "'", '‘': "'", '`': "'", '´': "'", '″': '"', '“': '"', '”': '"', '−': '-', '–': '-', '—': '-', '×': 'x', 'X': 'x', 'Ⅹ': 'x', '*': 'x', '，': '.', ',': '.', '（': '(', '）': ')'})
# OCR has no glyph for a half, and returns one of these in its place.
HALF = r'(?:½|1/2|%2?|/2?|V|l/2|\.5)'
FEET = re.compile(rf"^(\d{{1,3}})\s*(?:'\s*-?|-)\s*(?:(\d{{1,3}}?)\s*({HALF})?)?\s*[\"']*$")
METRIC = re.compile(r'^(\d+(?:\.\d+)?)\s*(mm|cm|m|ft|in)?\.?$', re.I)


def clean_dimension(text):
    text = text.translate(QUOTES).replace("''", '"')
    for symbol, value in (('¼', '.25'), ('¾', '.75')):
        text = text.replace(symbol, value)
    return text.strip()


def parse_measure(text):
    """One printed length as (value, unit). Unit is None when none is printed."""
    text = clean_dimension(text)
    fraction = re.fullmatch(r"(\d{1,3})\s*'\s*-?\s*(\d{1,2}\.\d+)\s*\"?", text)
    if fraction and float(fraction[2]) < 12:
        return (float(fraction[1]) + float(fraction[2]) / 12) * .3048, 'm'
    match = FEET.fullmatch(text)
    if match and ("'" in text or '"' in text or match[3]):
        inches = float(match[2] or 0)
        half = bool(match[3])
        if 12 <= inches < 100 and inches % 10 == 1:  # 6½ is sometimes read as 61
            inches, half = inches // 10, True
        if inches >= 12:
            return None
        return (float(match[1]) + (inches + .5 * half) / 12) * .3048, 'm'
    match = METRIC.fullmatch(text)
    if not match:
        return None
    value = float(match[1])
    if match[2]:
        return value * UNITS[match[2].lower()], 'm'
    return (value * .001, 'm') if value >= 500 else (value, None)


def parse_length(text):
    """Metres, or None unless the text is a length with a known unit."""
    parsed = parse_measure(text)
    return parsed[0] if parsed and parsed[1] else None


def parse_pair(text):
    """'12'-0" x 9'-6"' or '3.5 x 4.2 m' -> (width, length, unit or None)."""
    text = re.sub(r'\bmax(imum)?\b\.?|\(|\)', '', clean_dimension(text), flags=re.I).strip()
    parts = [p.strip() for p in re.split(r'x', text)]
    if len(parts) != 2 or not all(parts):
        return None
    a, b = parse_measure(parts[0]), parse_measure(parts[1])
    if not a or not b:
        return None
    if a[1] is None and b[1]:  # "3.5 x 4.2 m" shares the unit
        shared = re.search(r'(mm|cm|m|ft|in)\.?$', parts[1], re.I)
        a = (a[0] * (UNITS[shared[1].lower()] if shared else .3048), 'm')
    elif b[1] is None and a[1]:
        b = (b[0] * .3048 if "'" in parts[0] else b[0], 'm')
    if (a[1] is None) != (b[1] is None):
        return None
    return a[0], b[0], a[1]


def parse_room_dimensions(text):
    for line in text.splitlines():
        pair = parse_pair(line)
        if pair and .6 <= pair[0] <= 40 and .6 <= pair[1] <= 40:
            return {'width': pair[0], 'length': pair[1], 'text': line.strip(), 'confidence': .75}
    return None


# ----------------------------------------------------------------- the sheet

def load_gray(path):
    with open(path, 'rb') as file:
        data = file.read()
    if data[:5] == b'%PDF-':
        import pypdfium2
        document = pypdfium2.PdfDocument(data)
        page = document[0]
        width, height = page.get_size()
        scale = min(200 / 72, 3400 / max(width, height))
        scale = max(scale, 1400 / max(width, height))
        return cv2.cvtColor(page.render(scale=scale).to_numpy()[:, :, :3], cv2.COLOR_BGR2GRAY)
    # Reading a JPEG in colour also applies the camera's rotation, as browsers do.
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR if data[:2] == b'\xff\xd8' else cv2.IMREAD_UNCHANGED)
    if image is None:
        raise PlanError('Could not decode the blueprint image.')
    if image.dtype != np.uint8:
        image = (image / 257).astype(np.uint8)
    if image.ndim == 2:
        return image
    if image.shape[2] == 4:  # transparent exports are drawn for white paper
        alpha = image[:, :, 3:] / 255
        image = (image[:, :, :3] * alpha + 255 * (1 - alpha)).astype(np.uint8)
    return cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)


def flatten(gray):
    """Dark strokes on even white paper, whatever the print or lighting."""
    if np.median(gray) < 115:
        gray = 255 - gray
    factor = 400 / max(gray.shape)
    small = cv2.resize(gray, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA) if factor < 1 else gray
    paper = cv2.GaussianBlur(cv2.dilate(cv2.medianBlur(small, 3), np.ones((31, 31), np.uint8)), (31, 31), 0)
    paper = cv2.resize(paper, gray.shape[::-1], interpolation=cv2.INTER_LINEAR).astype(np.float32)
    return np.clip(gray / np.maximum(paper, 1) * 255, 0, 255).astype(np.uint8)


def skew_angle(gray):
    factor = min(1, 1100 / max(gray.shape))
    small = cv2.resize(gray, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA)
    lines = cv2.createLineSegmentDetector().detect(small)[0]
    if lines is None:
        return 0.0
    dx, dy = lines[:, 0, 2] - lines[:, 0, 0], lines[:, 0, 3] - lines[:, 0, 1]
    length = np.hypot(dx, dy)
    angle = (np.degrees(np.arctan2(dy, dx)) + 45) % 90 - 45
    keep = (length > max(small.shape) * .05) & (np.abs(angle) < 8)
    if not keep.any():
        return 0.0
    order = np.argsort(angle[keep])
    weight = np.cumsum(length[keep][order])
    middle = float(angle[keep][order][np.searchsorted(weight, weight[-1] / 2)])
    return middle if abs(middle) > .12 else 0.0


def rotate(gray, angle):
    height, width = gray.shape
    matrix = cv2.getRotationMatrix2D((width / 2, height / 2), angle, 1)
    return cv2.warpAffine(gray, matrix, (width, height), flags=cv2.INTER_CUBIC, borderValue=255)


def resized(gray, side):
    factor = side / max(gray.shape)
    if abs(factor - 1) < .02:
        return gray
    return cv2.resize(gray, None, fx=factor, fy=factor, interpolation=cv2.INTER_AREA if factor < 1 else cv2.INTER_CUBIC)


# ---------------------------------------------------------------------- text

class Reader:
    """RapidOCR, run on this computer. Only text near the plan is recognised."""

    def __init__(self):
        from rapidocr_onnxruntime import RapidOCR
        self.engine = RapidOCR(intra_op_num_threads=4)

    def boxes(self, gray):
        found, _ = self.engine.text_det(cv2.cvtColor(gray, cv2.COLOR_GRAY2BGR))
        return [] if found is None else [np.asarray(b, np.float32) for b in found]

    def read(self, gray, boxes):
        crops = []
        for box in boxes:
            x, y, w, h = cv2.boundingRect(box)
            pad = max(1, round(min(w, h) * .06))
            crop = gray[max(0, y - pad):y + h + pad, max(0, x - pad):x + w + pad]
            # Drawings turn labels to read from the bottom up.
            crops.append(cv2.cvtColor(cv2.rotate(crop, cv2.ROTATE_90_CLOCKWISE) if h > w * 1.6 else crop, cv2.COLOR_GRAY2BGR))
        if not crops:
            return []
        read, _ = self.engine.text_rec(crops)
        return [(text.strip(), float(confidence)) for text, confidence in read]


def read_text(reader, gray, boxes, factor):
    """Text items with centres and sizes in working-image pixels."""
    items = []
    for box, (text, confidence) in zip(boxes, reader.read(gray, boxes)):
        if not text or confidence < .45:
            continue
        x, y, w, h = (v / factor for v in cv2.boundingRect(box))
        items.append({'text': text, 'confidence': confidence, 'x': x, 'y': y, 'w': w, 'h': h, 'cx': x + w / 2, 'cy': y + h / 2, 'vertical': h > w * 1.6})
    return items


WORDS = ('MASTER GUEST FAMILY LIVING DINING DRAWING SITTING MEETING SERVER PRAYER POWDER STORE STORAGE UTILITY LAUNDRY WASH KITCHEN KITCHENETTE BEDROOM BATHROOM BATH BED ROOM TOILET '
         'WASHROOM RESTROOM ENSUITE WC LOBBY ENTRANCE ENTRY LOUNGE HALLWAY HALL CORRIDOR PASSAGE GALLERY FOYER STUDY OFFICE OPEN PANTRY CLOSET WARDROBE DRESSING GARAGE CAR PORCH DRIVEWAY '
         'BALCONY TERRACE PATIO VERANDA GARDEN LAWN COURTYARD COURT LIGHT WELL SIDE REAR FRONT WEST EAST NORTH SOUTH PRIVATE APPROACH STAIRS STAIRCASE STAIR NURSERY LIBRARY GYM RECEPTION '
         'WAITING CONFERENCE SERVANT SERVICE BREAKFAST GREAT MEDIA MUD PLAY SUN ATTIC BASEMENT LANDING SIT OUT TV AREA CARS UNIT SUITE DECK SHOP SALON CLINIC LAB ELEVATOR LIFT SHAFT DUCT '
         'RECREATION WORKSHOP CLOAK CLOAKROOM VESTIBULE AND').split()
ROOM_WORDS = set(WORDS) - {'AND', 'OPEN', 'SIDE', 'REAR', 'FRONT', 'WEST', 'EAST', 'NORTH', 'SOUTH', 'PRIVATE', 'UNIT', 'LIGHT', 'CARS', 'CAR', 'OUT', 'SIT', 'AREA', 'ENTRY'}
NOTE = re.compile(r'SKY|EXTENT|COUNTER|SINK|HOB|RISER|TREAD|FLOOR|LEVEL|BEAM|PIPE|HUD|HOOD|CHEM|CHIM|NICHE|COLUMN|PILLAR|HEIGHT|DOUBLE|PROJECTION|GATE|SCALE|NOTE|DRAWING ?(NO|GF)|SHEET|DOWN|DOOT|R\.C\.C|SQ|ROAD|STREET|WIDE$', re.I)
OUTDOOR = re.compile(r'PORCH|LAWN|GARDEN|COURT|TERRACE|BALCONY|DRIVEWAY|PATIO|VERANDA|LIGHT WELL|APPROACH|SIDE PASSAGE|SIT OUT|DECK', re.I)
WET = re.compile(r'BATH|KITCHEN|LAUNDRY|WASH|TOILET|WC|POWDER|ENSUITE|UTILITY|PANTRY', re.I)


def split_words(text):
    """OCR drops spaces: MASTERBEDROOM -> MASTER BEDROOM."""
    result = []
    for token in re.findall(r'[A-Z]+|\d+|[/&]', text.upper()):
        if not token.isalpha():
            result.append(token)
            continue
        best = {0: (0, [])}  # fewest letters left outside known words
        for end in range(1, len(token) + 1):
            options = [(best[end - 1][0] + 1.01, best[end - 1][1] + [token[end - 1]])]
            for word in WORDS:
                if token.endswith(word, 0, end) and end - len(word) in best:
                    cost, parts = best[end - len(word)]
                    options.append((cost + .1, parts + [word]))
            best[end] = min(options, key=lambda o: o[0])
        cost, parts = best[len(token)]
        result += parts if cost < 1 else [token]
    return result


def room_name(text):
    parts = split_words(text)
    return ' '.join(p if p in ('TV', 'WC', '/', '&') else p.capitalize() for p in parts)


def looks_like_room(text):
    if NOTE.search(text) or len(re.sub('[^A-Za-z]', '', text)) < 2:
        return False
    return any(word in ROOM_WORDS for word in split_words(text))


def looks_like_name(text):
    letters = re.sub('[^A-Za-z]', '', text)
    return len(letters) >= 3 and len(letters) >= .6 * len(text.replace(' ', '')) and not NOTE.search(text)


def find_labels(items):
    """Room names and printed sizes, joined when a size sits under its name."""
    names = []
    for item in items:
        pair = parse_pair(item['text'])
        item['pair'] = pair if pair and pair[0] > 0 and pair[1] > 0 else None
        if not item['pair'] and looks_like_name(item['text']):
            names.append(item)
    size = lambda i: i['w'] if i['vertical'] else i['h']
    # Offsets along and across the reading direction; positive means below.
    below = lambda a, b: (b['cx'] - a['cx']) if a['vertical'] else (b['cy'] - a['cy'])
    beside = lambda a, b: abs(b['cy'] - a['cy']) if a['vertical'] else abs(b['cx'] - a['cx'])
    labels, used = [], set()

    def stacked(item):
        """The name ending just above `item`, over at most two lines."""
        lines, current = [], item
        while len(lines) < 2:
            above = [n for n in names if id(n) not in used and n is not current and n not in lines and n['vertical'] == item['vertical']
                     and 0 < below(n, current) < 2.4 * max(size(n), size(current)) and beside(n, current) < 2.2 * size(n) + .1 * max(n['w'], n['h'])]
            if not above:
                break
            current = min(above, key=lambda n: below(n, current))
            lines.insert(0, current)
        if len(lines) == 2 and (looks_like_room(lines[1]['text']) and looks_like_room(lines[0]['text']) and len(split_words(lines[1]['text'])) > 1 or not looks_like_room(lines[0]['text']) and looks_like_room(lines[1]['text'])):
            lines = lines[1:]
        return lines

    for item in items:
        if not item['pair']:
            continue
        lines = stacked(item)
        used.update(id(n) for n in lines)
        labels.append({'name': room_name(' '.join(n['text'] for n in lines)) if lines else None, 'pair': item['pair'], 'sizeText': item['text'], 'confidence': item['confidence'],
                       'x': item['cx'], 'y': item['cy'], 'known': any(looks_like_room(n['text']) for n in lines), 'size': size(item)})
    for item in sorted(names, key=lambda n: (n['cy'], n['cx'])):
        if id(item) in used:
            continue
        used.add(id(item))
        lines = [item]
        under = [n for n in names if id(n) not in used and n['vertical'] == item['vertical'] and 0 < below(item, n) < 1.7 * max(size(n), size(item)) and beside(item, n) < 2 * size(n) and abs(size(n) - size(item)) < .35 * size(item)]
        if under and re.fullmatch(r'ROOM|BATH|LOBBY|AREA|HALL|LOUNGE|PORCH|KITCHEN|PASSAGE', under[0]['text'].strip(), re.I):
            lines.append(under[0])
            used.add(id(under[0]))
        text = ' '.join(n['text'] for n in lines)
        labels.append({'name': room_name(text), 'pair': None, 'sizeText': '', 'confidence': item['confidence'], 'x': item['cx'], 'y': item['cy'], 'known': looks_like_room(text), 'size': size(item)})
    return labels


# --------------------------------------------------------------------- walls

def kernel(width, height):
    return np.ones((max(1, round(height)), max(1, round(width))), np.uint8)


def band_mask(ink, seg, thinnest, thickest):
    """Horizontal strips `thinnest`..`thickest` tall that are filled, or edged by two lines."""
    lines = cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel(seg, 1))
    pad = round(thickest) + 2
    padded = cv2.copyMakeBorder(lines, pad, pad, 0, 0, cv2.BORDER_CONSTANT, value=0)
    closed = cv2.morphologyEx(padded, cv2.MORPH_CLOSE, kernel(1, thickest))
    tall = cv2.morphologyEx(closed, cv2.MORPH_OPEN, kernel(1, thickest * 1.3))
    band = cv2.morphologyEx(closed & (1 - tall), cv2.MORPH_OPEN, kernel(1, thinnest))[pad:-pad]
    return cv2.morphologyEx(band, cv2.MORPH_OPEN, kernel(seg * .6, 1)), lines


def smooth(values, size=7):
    padded = np.pad(values.astype(np.float32), size // 2, mode='edge')
    return np.median(np.lib.stride_tricks.sliding_window_view(padded, size), axis=1)


def runs(mask):
    edges = np.diff(np.r_[0, mask.astype(np.int8), 0])
    return list(zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1) - 1))


def band_segments(band, seg):
    """Straight strips from a band mask: axis, start, end, thickness."""
    count, labels, stats, _ = cv2.connectedComponentsWithStats(band, connectivity=8)
    segments = []
    for index in range(1, count):
        x, y, w, h, area = stats[index]
        part = labels[y:y + h, x:x + w] == index
        thickness = part.sum(0)
        middle = (part * np.arange(h)[:, None]).sum(0) / np.maximum(thickness, 1)
        # Cut where a thick wall continues as a thin one, or where the axis steps.
        cuts, slanted = [0, w], []
        if w > 16:
            wide, mid = smooth(thickness), smooth(middle)
            shift = np.abs(mid[8:] - mid[:-8])
            slanted = [(a + 4, b + 5) for a, b in runs(shift > 3.5) if b - a > 14]  # part of a diagonal wall
            step = (np.abs(wide[8:] - wide[:-8]) > np.maximum(2, .28 * np.maximum(wide[8:], wide[:-8]))) | (shift > np.maximum(2, .4 * wide[:-8]))
            cuts = sorted({0, w, *((a + b) // 2 + 4 for a, b in runs(step)), *(c for pair in slanted for c in pair)})
        for start, stop in zip(cuts, cuts[1:]):
            if any(a <= start and stop <= b for a, b in slanted):
                continue
            if stop - start >= seg * .5:
                t = float(np.median(thickness[start:stop]))
                segments.append({'axis': y + float(np.median(middle[start:stop])), 'start': float(x + start), 'end': float(x + stop - 1), 't': t})
    return segments


def find_walls(ink, seg, thinnest, thickest):
    walls, strokes = [], {}
    for direction in 'hv':
        source = ink if direction == 'h' else cv2.transpose(ink)
        band, lines = band_mask(source, seg, thinnest, thickest)
        strokes[direction] = lines
        walls += [{**s, 'dir': direction} for s in band_segments(band, seg)]
    return walls, strokes


def wall_rect(w, extra=0):
    lo, hi, a, b = w['start'], w['end'], w['axis'] - w['t'] / 2 - extra, w['axis'] + w['t'] / 2 + extra
    return (lo, a, hi, b) if w['dir'] == 'h' else (a, lo, b, hi)


def paint(mask, w, extra=0, value=1):
    x1, y1, x2, y2 = wall_rect(w, extra)
    cv2.rectangle(mask, (round(x1), round(y1)), (round(x2), round(y2)), value, -1)


def connected_structure(walls, shape, reach):
    """Keep the building: the largest group of walls lying within reach of each other."""
    if not walls:
        return []
    mask = np.zeros(shape, np.uint8)
    for w in walls:
        paint(mask, w)
        grown = {**w, 'start': w['start'] - reach, 'end': w['end'] + reach}
        paint(mask, grown)
    count, labels = cv2.connectedComponents(mask)
    totals = np.zeros(count)
    group = []
    for w in walls:
        x1, y1, x2, y2 = wall_rect(w)
        index = labels[min(shape[0] - 1, max(0, round((y1 + y2) / 2))), min(shape[1] - 1, max(0, round((x1 + x2) / 2)))]
        group.append(index)
        totals[index] += w['end'] - w['start']
    totals[0] = 0
    return [w for w, index in zip(walls, group) if index == totals.argmax()]


def usual_thickest(walls, stroke):
    """Outer wall thickness: the thickest value a fair share of the walls have.

    Counters and stair flights also have parallel edges, but wider apart, so
    anything far thicker than the usual wall must run along most of the outline.
    Below `stroke` it may be just one heavy line, so that counts for less.
    """
    near = lambda t: [w for w in walls if abs(w['t'] - t) <= max(1, .12 * t)]
    length = lambda group: sum(w['end'] - w['start'] for w in group)
    sizes = sorted({round(w['t']) for w in walls})
    common = max(sizes, key=lambda t: length(near(t)) * (.5 if t < stroke else 1))
    edges = {d: [f(w['axis'] for w in walls if w['dir'] == d) for f in (min, max) if any(w['dir'] == d for w in walls)] for d in 'hv'}
    def outlines(group):
        sides = {(w['dir'], k) for w in group for k, e in enumerate(edges[w['dir']]) if abs(w['axis'] - e) <= 2 * common}
        return len(sides) >= 3
    fits = [t for t in sizes if common <= t <= 3.2 * common and length(near(t)) >= .1 * length(walls) and (t <= 2 * common or outlines(near(t)))]
    return max(fits or [common])


def without_text(walls, boxes):
    """A dimension line beside another rule looks like a wall, but has a figure inside."""
    def empty(w):
        x1, y1, x2, y2 = wall_rect(w)
        return not any(x1 < x + bw / 2 < x2 and y1 < y + bh / 2 < y2 and min(bw, bh) > .2 * w['t'] and max(bw, bh) > 1.1 * w['t'] for x, y, bw, bh in boxes)
    return [w for w in walls if empty(w)]


def structure(ink, boxes=()):
    span = max(ink.shape)
    seg = max(22, span * .018)
    walls, _ = find_walls(ink, seg, 3, span * .03)
    core = connected_structure(without_text(walls, boxes), ink.shape, span * .035)
    if len(core) < 4:
        raise PlanError('No clear walls found. Use a sharper drawing where walls are filled or drawn as two parallel lines.')
    thickest = usual_thickest([w for w in core if w['end'] - w['start'] > 4 * w['t']] or core, .003 * span)
    walls, strokes = find_walls(ink, max(16, min(seg, thickest * 2.2)), max(3, thickest * .3), thickest * 1.3 + 1)
    return without_text(walls, boxes), strokes, thickest


def filled_only(ink, walls, thickest):
    """On drawings with filled walls, drop thin lines so door leaves cannot pair up as walls."""
    fill = np.concatenate([wall_profile(ink, w, w['start'], w['end'])[2] for w in walls])
    if (fill > .7).mean() < .75:
        return None
    size = max(3, round(min(thickest * .3, min(w['t'] for w in walls) * .7)))
    return cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel(size, size))


def without_frame(ink, boxes=()):
    """Take off a sheet border and title block rules, which would read as outer walls.

    They run almost the whole sheet. So can the walls of a tightly cropped plan, so
    the lines only go when the building left behind stands clear of the sheet edge.
    """
    height, width = ink.shape
    rules = cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel(.85 * width, 1)) | cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel(1, .85 * height))
    if not rules.any():
        return ink
    bare = ink & (1 - cv2.dilate(rules, kernel(3, 3)))
    try:
        walls, _, thickest = structure(bare, boxes)
    except PlanError:
        return ink
    x1, y1, x2, y2 = extent_of(connected_structure(walls, ink.shape, thickest * 7))
    clear = sum((x1 > .04 * width, y1 > .04 * height, x2 < .96 * width, y2 < .96 * height))
    return bare if clear >= 3 and (x2 - x1) * (y2 - y1) > .15 * width * height else ink


def group_axes(walls):
    """Collinear walls, longest first, so offsets run along one line."""
    groups = []
    for w in sorted(walls, key=lambda w: w['start'] - w['end']):
        for g in groups:
            if g['dir'] == w['dir'] and abs(g['axis'] - w['axis']) <= max(3, .45 * max(g['t'], w['t'])):
                g['walls'].append(w)
                break
        else:
            groups.append({'dir': w['dir'], 'axis': w['axis'], 't': w['t'], 'walls': [w]})
    return groups


# --------------------------------------------------------------------- scale

def consensus(votes, tolerance=.015):
    """The scale most votes agree on, and the share of printed sizes supporting it."""
    best = (0, 0, [])
    for center, _, _ in votes:
        near = [(v, w) for v, w, _ in votes if abs(v / center - 1) < tolerance]
        weight = sum(w for _, w in near)
        if weight > best[0]:
            best = (weight, center, near)
    near = sorted(best[2])
    half, total = sum(w for _, w in near) / 2, 0
    for value, weight in near:
        total += weight
        if total >= half:
            backing = {s for v, _, s in votes if abs(v / best[1] - 1) < tolerance}
            return value, len(backing) / len({s for _, _, s in votes})
    return None, 0


def dimension_lines(items, strokes, bounds, reach):
    """Printed lengths beside the plan, each with the line it measures."""
    x1, y1, x2, y2 = bounds
    found = []
    for item in items:
        value = parse_measure(item['text'])
        if not value or value[0] <= 0 or x1 < item['cx'] < x2 and y1 < item['cy'] < y2:
            continue
        for direction in 'hv':
            along, across = (item['cx'], item['cy']) if direction == 'h' else (item['cy'], item['cx'])
            size = min(item['w'], item['h'])
            image, cross = strokes[direction], strokes['h' if direction == 'v' else 'v']
            low, high = max(0, round(across - 2.6 * size - (item['w'] / 2 if direction == 'v' and not item['vertical'] else 0))), min(image.shape[0], round(across + 2.6 * size))
            best = None
            edge_a, edge_b = (y1, y2) if direction == 'h' else (x1, x2)
            for row in range(low, high):
                if edge_a - 2 <= row <= edge_b + 2:
                    continue
                columns = np.flatnonzero(image[row, max(0, round(along) - 2):round(along) + 3])
                if not len(columns):
                    continue
                line = image[row]
                zeros = np.flatnonzero(line == 0)
                position = np.searchsorted(zeros, round(along))
                a = zeros[position - 1] + 1 if position else 0
                b = zeros[position] - 1 if position < len(zeros) else len(line) - 1
                if best is None or abs(row - across) < abs(best[2] - across):
                    best = (a, b, row)
            if best and best[1] - best[0] > 3 * size:
                a, b, row = best
                found.append({'dir': direction, 'start': float(a), 'end': float(b), 'row': row, 'value': value[0], 'unit': value[1], 'item': item, 'cross': cross})
    return found


def tick_spans(line, ink, size):
    """A dimension chain is one long line; ticks crossing it bound each figure."""
    source = ink if line['dir'] == 'h' else cv2.transpose(ink)
    row, reach = line['row'], max(3, round(size * .25))
    a, b = round(line['start']), round(line['end'])
    above = source[max(0, row - reach - 1):row - 1, a:b + 1]
    below = source[row + 2:row + reach + 2, a:b + 1]
    if not above.size or not below.size:
        return []
    ticks = np.flatnonzero((above.mean(0) > .6) & (below.mean(0) > .6)) + a
    along = line['item']['cx'] if line['dir'] == 'h' else line['item']['cy']
    left, right = ticks[ticks < along], ticks[ticks > along]
    return [(float(left[-1]), float(right[0]))] if len(left) and len(right) else []


def clear_span(barrier, x, y, direction, spread):
    """Width of the open space around a point, looking past door gaps."""
    source = barrier if direction == 'h' else cv2.transpose(barrier)
    along, across = (round(x), round(y)) if direction == 'h' else (round(y), round(x))
    if not (0 <= along < source.shape[1]):
        return None
    lefts, rights = [], []
    for offset in np.linspace(-spread, spread, 7):
        row = round(across + offset)
        if not 0 <= row < source.shape[0]:
            continue
        hits = np.flatnonzero(source[row])
        position = np.searchsorted(hits, along)
        if position < len(hits) and hits[position] == along:
            continue
        if position:
            lefts.append(hits[position - 1])
        if position < len(hits):
            rights.append(hits[position])
    if not lefts or not rights:
        return None
    left, right = max(lefts), min(rights)
    return right - left - 1


def floating_totals(items, lines, bounds):
    """Overall sizes printed beside the plan without a dimension line."""
    x1, y1, x2, y2 = bounds
    taken = {id(l['item']) for l in lines}
    found = []
    for item in items:
        value = parse_measure(item['text'])
        if not value or not value[1] or id(item) in taken:
            continue
        if not item['vertical'] and not y1 < item['cy'] < y2 and abs(item['cx'] - (x1 + x2) / 2) < .08 * (x2 - x1):
            found.append(('h', value[0]))
        if not x1 < item['cx'] < x2 and abs(item['cy'] - (y1 + y2) / 2) < .08 * (y2 - y1):
            found.append(('v', value[0]))
    return found


def estimate_scale(labels, lines, totals, walls, ink, barrier, centres, thickest):
    """Every printed size votes on pixels per metre.

    Two things are not stated on many drawings, so each reading is tried and the
    one whose votes agree best wins: whether bare figures are metres or feet, and
    whether room sizes run between wall faces or between wall centre lines.
    """
    bare = any(not l['unit'] for l in lines) or any(l['pair'] and not l['pair'][2] for l in labels)
    options = []
    for unit, factor in (('m', 1), ('ft', .3048)) if bare else (('m', 1),):
        for centred in (False, True):
            votes = []
            for line in lines:
                value = line['value'] * (1 if line['unit'] else factor)
                if not .3 <= value <= 200:
                    continue
                spans = {(line['start'], line['end']), *tick_spans(line, ink, min(line['item']['w'], line['item']['h']))}
                votes += [((b - a) / value, 1.5 + min(2.5, (b - a) / max(barrier.shape) * 4), id(line)) for a, b in spans if b - a > 8]
            for direction, value in totals:
                axes = [w['axis'] for w in walls if w['dir'] != direction]
                votes.append(((max(axes) - min(axes) + (0 if centred else thickest)) / value, 2, direction))
            for label in labels:
                if not label['pair']:
                    continue
                w, l, known = label['pair']
                w, l = (w, l) if known else (w * factor, l * factor)
                source = centres if centred else barrier
                across = clear_span(source, label['x'], label['y'], 'h', label['size'] * 1.2)
                down = clear_span(source, label['x'], label['y'], 'v', label['size'] * 2.5)
                for side, span, value, other in (('w', across, w, l), ('l', down, l, w)):
                    if span and span > 10:
                        votes.append((span / value, 1, (id(label), side)))
                        votes.append((span / other, .25, (id(label), side)))
            if votes:
                ppm, share = consensus(votes)
                # Walls are 10-35 cm; the wrong unit makes them three times that or a third.
                fit = round(abs(math.log(thickest / ppm / .21)) / .8) if bare else 0
                options.append((fit, -share + (.08 if centred else 0), ppm, share, unit, centred))
    if not options:
        return None, 0, 'm', False
    _, _, ppm, share, unit, centred = min(options)
    return ppm, share, unit, centred


# ------------------------------------------------------------------ openings

def arc_evidence(ink, group, a, b, t):
    """How well a door swing fits the gap a..b: (score, hinge, double)."""
    source = ink if group['dir'] == 'h' else cv2.transpose(ink)
    best = (0, 'left', False)
    height, width = source.shape

    def swing(hinge, sign, radius, side):
        angles = np.linspace(.12, math.pi / 2 - .1, 36)
        hits = []
        for start in (0, side * t / 2, -side * t / 2):  # hinged on the centre line or a face
            xs, ys = hinge + sign * radius * np.cos(angles), group['axis'] + start + side * radius * np.sin(angles)
            ok = np.zeros(len(angles), bool)
            for dx in (-2, -1, 0, 1, 2):
                for dy in (-1, 0, 1):
                    px, py = np.round(xs + dx).astype(int), np.round(ys + dy).astype(int)
                    inside = (px >= 0) & (py >= 0) & (px < width) & (py < height)
                    ok[inside] |= source[py[inside], px[inside]] > 0
            hits.append(ok.mean())
        return max(hits)
    for side in (1, -1):
        for hinge, sign, name in ((a, 1, 'left'), (b, -1, 'right')):
            for radius in (b - a, (b - a) * 1.04, (b - a) * .96):
                score = swing(hinge, sign, radius, side)
                if score > best[0] + .02:
                    best = (score, name, False)
        double = max(min(swing(a, 1, r, side), swing(b, -1, r, side)) for r in ((b - a) / 2, (b - a) * .48, (b - a) * .52))
        if double > best[0] + .02:
            best = (double, 'left', True)
    return best


def wall_profile(ink, group, lo, hi):
    """Along a wall axis: where both faces have ink, and the share of ink between them."""
    source = ink if group['dir'] == 'h' else cv2.transpose(ink)
    t, axis = group['t'], group['axis']
    lo, hi = max(0, round(lo)), min(source.shape[1] - 1, round(hi))
    slack = max(2, round(t * .2))
    top, bottom = axis - t / 2, axis + t / 2

    def rows(a, b):
        return source[max(0, round(a)):max(0, round(b)) + 1, lo:hi + 1]
    face_a, face_b = rows(top - slack, top + slack).any(0), rows(bottom - slack, bottom + slack).any(0)
    inner = rows(top + slack, bottom - slack)
    fill = inner.mean(0) if inner.size else np.ones(hi - lo + 1)
    return lo, face_a & face_b, fill


def openings_along(group, crossings, ink, ppm):
    """Solid stretches and door gaps on one wall line."""
    solids = [[w['start'], w['end'], w['t'], True] for w in group['walls']]
    # Short stubs between a door and a corner are below the wall length limit.
    lo, hi = min(s[0] for s in solids) - 3 * ppm, max(s[1] for s in solids) + 3 * ppm
    offset, both, _ = wall_profile(ink, group, lo, hi)
    for a, b in runs(both):
        a, b = a + offset, b + offset
        touches = any(c[0] - 3 <= b and a <= c[1] + 3 for c in crossings)
        if touches and b - a >= max(3, .04 * ppm) and b - a < 1.2 * ppm and not any(s[0] - 2 <= a and b <= s[1] + 2 for s in solids):
            solids.append([float(a), float(b), group['t'], True])

    def joined(a, b):
        """Too narrow for a door (often a label drawn over the wall), or both faces run through."""
        return b - a < .5 * ppm or both[round(a) - offset:round(b) - offset].mean() > .9
    pieces = sorted(solids + [[c[0], c[1], group['t'], False] for c in crossings], key=lambda p: (p[0], p[1]))
    merged, corner = [], max(2, .06 * ppm)  # a wall this far past a crossing only fills its corner
    for piece in pieces:
        if merged and (piece[0] <= merged[-1][1] + max(3, .05 * ppm) or piece[3] and merged[-1]['end_own'] and joined(merged[-1][1], piece[0])):
            last = merged[-1]
            last['own'] = last['own'] or piece[3]
            if piece[1] > last['end'] + corner:
                last['end_own'] = piece[3]
            elif not piece[3] and piece[1] >= last['end'] - corner:
                last['end_own'] = False
            last['start_own'] = last['start_own'] and (piece[3] or piece[0] > last['start'] + corner)
            last[1] = last['end'] = max(last['end'], piece[1])
        else:
            merged.append({'start': piece[0], 'end': piece[1], 1: piece[1], 'own': piece[3], 'start_own': piece[3], 'end_own': piece[3]})
    gaps = []
    for left, right in zip(merged, merged[1:]):
        a, b = left['end'], right['start']
        width = (b - a) / ppm
        if not .5 <= width <= 6.5 or not (left['own'] or right['own']):
            continue
        score, hinge, double = arc_evidence(ink, group, a, b, group['t'])
        free = left['end_own'] or right['start_own']
        gaps.append({'a': a, 'b': b, 'width': width, 'arc': score, 'hinge': hinge, 'double': double, 'free': free})
    return merged, gaps


def find_windows(wall, ink, ppm, solid):
    offset, both, fill = wall_profile(ink, {**wall}, wall['start'], wall['end'])
    source = ink if wall['dir'] == 'h' else cv2.transpose(ink)
    band = wall['t'] * .15
    top, bottom = max(0, round(wall['axis'] - band)), round(wall['axis'] + band) + 1
    centre = cv2.dilate(source[top:bottom, offset:offset + len(both)], kernel(1, 3))
    shortest = max(6, round(.32 * ppm))
    centre = cv2.morphologyEx(centre, cv2.MORPH_CLOSE, kernel(3, 1))
    line = cv2.morphologyEx(centre, cv2.MORPH_OPEN, kernel(shortest, 1)).any(0) if centre.size else np.zeros(len(both), bool)
    glazed = both & (fill < .72) if solid else both & line & (fill < .85)
    glazed = cv2.morphologyEx(glazed.astype(np.uint8)[None], cv2.MORPH_CLOSE, kernel(5, 1))[0]
    return [(a + offset, b + offset) for a, b in runs(glazed) if shortest <= b - a <= 3.6 * ppm]


# --------------------------------------------------------------------- rooms

def turning(a, b, c):
    return (b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])


def region_polygon(mask, ppm):
    """Outline of a room mask with near-straight edges made straight."""
    contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    contour = max(contours, key=cv2.contourArea)
    x, y, w, h = cv2.boundingRect(contour)
    if mask.sum() > .955 * w * h:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
    points = cv2.approxPolyDP(contour, max(2, .07 * ppm), True)[:, 0].astype(float)
    points = np.where(points > [x + w / 2, y + h / 2], points + 1, points)  # pixel index -> pixel edge
    for _ in range(3):
        n = len(points)
        for i in range(n):
            a, b = points[i], points[(i + 1) % n]
            dx, dy = abs(b - a)
            for k, small, large in ((1, dy, dx), (0, dx, dy)):
                if small and small <= max(2, .14 * large):
                    a[k] = b[k] = (a[k] + b[k]) / 2
        keep = [i for i in range(n) if math.dist(points[i], points[i - 1]) > .05 * ppm]
        if len(keep) >= 4:
            points = points[keep]
        n = len(points)
        turn = [abs(turning(points[i - 1], points[i], points[(i + 1) % n])) > .5 * max(1, math.dist(points[i - 1], points[(i + 1) % n])) for i in range(n)]
        if sum(turn) >= 4:
            points = points[turn]
    return [tuple(map(float, p)) for p in points]


def split_region(mask, labels, ppm, unit):
    """Open-plan spaces: cut between labels, where the printed sizes put the line."""
    if len(labels) < 2:
        return [(mask, labels[0] if labels else None)]
    ys, xs = np.nonzero(mask)
    x1, x2, y1, y2 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
    best = None
    for axis, low, high in (('x', x1, x2), ('y', y1, y2)):
        ordered = sorted(labels, key=lambda l: l[axis])
        for i in range(1, len(ordered)):
            left, right = ordered[i - 1], ordered[i]
            gap = right[axis] - left[axis]
            if best is None or gap > best[0]:
                best = (gap, axis, left, right, low, high, ordered[:i], ordered[i:])
    _, axis, left, right, low, high, first, second = best
    cut = (left[axis] + right[axis]) / 2
    k = 0 if axis == 'x' else 1
    sized = lambda l: l['pair'][k] * (1 if l['pair'][2] or unit == 'm' else .3048) * ppm if l['pair'] else None
    options = []
    if len(first) == 1 and sized(left):
        options.append(low + sized(left))
    if len(second) == 1 and sized(right):
        options.append(high - sized(right))
    options = [o for o in options if left[axis] < o < right[axis]]
    if options:
        cut = sum(options) / len(options)
    a, b = mask.copy(), mask.copy()
    if axis == 'x':
        a[:, round(cut):], b[:, :round(cut)] = 0, 0
    else:
        a[round(cut):], b[:round(cut)] = 0, 0
    return split_region(a, first, ppm, unit) + split_region(b, second, ppm, unit)


def find_stairs(strokes, bounds, ppm):
    """Five or more equal, evenly spaced treads."""
    result = []
    for direction in 'hv':
        count, _, stats, centres = cv2.connectedComponentsWithStats(strokes[direction], connectivity=8)
        x1, y1, x2, y2 = bounds if direction == 'h' else (bounds[1], bounds[0], bounds[3], bounds[2])
        treads = sorted((float(c[1]), int(s[0]), int(s[0] + s[2]), int(s[1]), int(s[1] + s[3])) for s, c in zip(stats[1:], centres[1:]) if s[3] <= max(4, .05 * ppm) and .55 * ppm <= s[2] <= 2.6 * ppm and x1 < c[0] < x2 and y1 < c[1] < y2)
        used = set()
        for i, tread in enumerate(treads):
            if i in used:
                continue
            flight, step = [i], None
            for j in range(i + 1, len(treads)):
                gap = treads[j][0] - treads[flight[-1]][0]
                if gap > .42 * ppm:
                    break
                if gap < .17 * ppm or max(abs(treads[j][1] - tread[1]), abs(treads[j][2] - tread[2])) > .12 * ppm:
                    continue
                if step and abs(gap - step) > max(2, .15 * step):
                    break
                step = step or gap
                flight.append(j)
            if len(flight) >= 5:
                used.update(flight)
                a, b = treads[flight[0]][0], treads[flight[-1]][0]
                turn = lambda r: r if direction == 'h' else (r[1], r[0], r[3], r[2])
                result.append({'rect': turn((tread[1], a, tread[2], b)), 'steps': len(flight) - 1, 'dir': direction, 'treads': [turn((treads[k][1], treads[k][3], treads[k][2], treads[k][4])) for k in flight]})
    flights = []
    for s in result:  # two flights side by side are one U-shaped stair
        partner = next((f for f in flights if f['dir'] == s['dir'] and f['shape'] == 'straight' and beside(f['rect'], s['rect'], s['dir'], .5 * ppm)), None)
        if partner:
            a, b = partner['rect'], s['rect']
            partner.update(rect=(min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])), steps=partner['steps'] + s['steps'], shape='u-shaped', treads=partner['treads'] + s['treads'])
        else:
            flights.append({**s, 'shape': 'straight'})
    return flights


def beside(a, b, direction, gap):
    k = 1 if direction == 'h' else 0
    overlap = min(a[k + 2], b[k + 2]) - max(a[k], b[k])
    apart = max(a[1 - k], b[1 - k]) - min(a[3 - k], b[3 - k])
    return overlap > .6 * min(a[k + 2] - a[k], b[k + 2] - b[k]) and -2 <= apart <= gap


def diagonal_walls(ink, walls, thickest, bounds):
    """Filled walls at an angle, left over once the upright ones are removed."""
    size = max(3, round(thickest * .4))
    rest = cv2.morphologyEx(ink, cv2.MORPH_OPEN, kernel(size, size))
    for w in walls:
        paint(rest, w, 2, 0)
    x1, y1, x2, y2 = bounds
    found = []
    contours, _ = cv2.findContours(rest, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    for contour in contours:
        (cx, cy), (w, h), angle = cv2.minAreaRect(contour)
        length, thick = max(w, h), min(w, h)
        if h > w:
            angle += 90
        off_axis = abs((angle + 45) % 90 - 45)
        if length < 2.5 * thickest or not .3 * thickest <= thick <= 1.6 * thickest or off_axis < 8 or not (x1 < cx < x2 and y1 < cy < y2):
            continue
        if cv2.contourArea(contour) < .7 * w * h:
            continue
        ux, uy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
        reach = length / 2 + thick * .3
        found.append({'a': (cx - ux * reach, cy - uy * reach), 'b': (cx + ux * reach, cy + uy * reach), 't': thick})
    return found


# ------------------------------------------------------------------ assembly

def analyze(image_path, known_width=None, known_length=None, reader=None):
    gray = flatten(load_gray(image_path))
    if gray.std() < 2:
        raise PlanError('No clear walls found. The drawing looks blank.')
    angle = skew_angle(gray)
    if angle:
        gray = rotate(gray, angle)
    original = gray.shape
    work = resized(gray, max(1000, min(WORK_SIDE, max(gray.shape) * (2 if max(gray.shape) < 1000 else 1))))
    ink = (work < 208).astype(np.uint8)
    ink = without_frame(ink)
    structure(ink)  # fail fast, before the slower text pass

    # Text: find it all, then read only what lies near the building.
    page = resized(gray, max(1600, min(OCR_SIDE, max(gray.shape))))
    factor = page.shape[1] / work.shape[1]
    reader = reader or Reader()
    boxes = reader.boxes(page)
    clean = ink.copy()
    rects = [[round(v / factor) for v in cv2.boundingRect(box)] for box in boxes]
    for rect in rects:
        erase_text(clean, *rect)
    walls, strokes, thickest = structure(clean, rects)
    # Treads run close to walls and would fuse with them. Take them out, then look again.
    flights = find_stairs(strokes, (0, 0, clean.shape[1], clean.shape[0]), thickest / .22)
    if flights:
        for flight in flights:
            across = cv2.transpose(strokes['v']) if flight['dir'] == 'h' else strokes['h']
            for x1, y1, x2, y2 in flight['treads']:
                area = np.s_[max(0, y1 - 1):y2 + 1, max(0, x1 - 1):x2 + 1]
                clean[area] &= across[area]  # leave the lines the treads run into
        walls, strokes, thickest = structure(clean, rects)
        walls = [w for w in walls if not any(within(wall_rect(w), f['rect'], thickest * .4) for f in flights)]
    core = connected_structure(walls, clean.shape, thickest * 7)
    filled = filled_only(clean, core, thickest)
    if filled is not None:
        walls, _, thickest = structure(filled, rects)
        core = connected_structure(walls, clean.shape, thickest * 7)
    bounds = extent_of(core)
    margin = max(bounds[2] - bounds[0], bounds[3] - bounds[1]) * .22
    near = [b for b in boxes if bounds[0] - margin < b[:, 0].mean() / factor < bounds[2] + margin and bounds[1] - margin < b[:, 1].mean() / factor < bounds[3] + margin]
    items = read_text(reader, page, near, factor)
    labels = find_labels(items)

    # Scale.
    barrier = np.zeros_like(clean)
    for w in core:
        paint(barrier, w)
    lines = dimension_lines(items, strokes, bounds, margin)
    inside = [l for l in labels if bounds[0] < l['x'] < bounds[2] and bounds[1] < l['y'] < bounds[3]]
    centres = np.zeros_like(clean)
    for w in core:
        paint(centres, {**w, 't': 0})
    totals = floating_totals(items, lines, bounds)
    ppm, agreement, unit, centred = estimate_scale(inside, lines, totals, core, clean, barrier, centres, thickest)
    printed = ppm
    for _ in range(2):
        if known_width:
            ppm = (bounds[2] - bounds[0]) / known_width
        elif known_length:
            ppm = (bounds[3] - bounds[1]) / known_length
        if not ppm:
            break
        # Leave out a north arrow or title block that only just reaches the walls.
        bounds = extent_of(connected_structure(core, clean.shape, .8 * ppm))
        core = [w for w in core if touching(wall_rect(w), bounds, ppm)]
        bounds = extent_of(core)
    if ppm:  # a house can stand inside a larger dimensioned plot
        x1, y1, x2, y2 = widen(bounds, lines, ppm, unit)
        inside = [l for l in labels if x1 < l['x'] < x2 and y1 < l['y'] < y2]
    if not ppm or not math.isfinite(ppm) or ppm <= 0:
        raise PlanError('No room sizes or dimensions could be read. Enter the overall plot width in feet or metres, then analyze again.')
    notes = []
    if (known_width or known_length) and printed and agreement > .5 and abs(printed / ppm - 1) > .06:
        notes.append(f'The size you entered differs from the printed dimensions, which suggest a width of about {(bounds[2] - bounds[0]) / printed:.2f} m. Check which is right.')

    # Walls again, now that a wall's thickness limits are known in metres.
    walls = [w for w in core if .04 * ppm <= w['t'] <= .62 * ppm]
    walls = connected_structure(walls, clean.shape, (1.1 if filled is None else 2.2) * ppm)
    walls += [w for w in short_stubs(clean if filled is None else filled, walls, ppm) if not any(within(wall_rect(w), f['rect'], thickest * .4) for f in flights)]
    groups = group_axes(walls)
    openings, spans, soft = [], [], []
    for index, group in enumerate(groups):
        half = lambda w: w['t'] / 2
        crossings = [(w['axis'] - half(w), w['axis'] + half(w)) for w in walls if w['dir'] != group['dir'] and w['start'] - .12 * ppm - group['t'] <= group['axis'] <= w['end'] + .12 * ppm + group['t']]
        solids, gaps = openings_along(group, crossings, clean, ppm)
        doors = []
        for gap in gaps:
            swings = gap['arc'] >= .55
            if all(w.get('short') for w in group['walls']) and gap['arc'] < .6:
                continue
            if gap['width'] <= 1.4 and (gap['free'] or gap['arc'] >= .7) or gap['width'] <= 4 and swings and (gap['free'] or gap['arc'] >= .7):
                doors.append({**gap, 'swing': gap['hinge'] if swings else 'none'})
            elif gap['free']:
                soft.append((group, gap))
        built = wall_spans(group, solids, doors, index)
        spans.append([w for w in built if w['doors'] or not w['short']])
    walls = [w for group in spans for w in group]
    if not walls:
        raise PlanError('No clear walls found. Use a sharper drawing where walls are filled or drawn as two parallel lines.')
    join_corners(walls, ppm)
    walls = without_islands(walls, clean.shape, ppm, bounds)
    slanted = diagonal_walls(clean, walls, thickest, bounds)

    # Rooms are the enclosed spaces.
    barrier = np.zeros_like(clean)
    for w in walls:
        paint(barrier, w)
    for d in slanted:
        cv2.line(barrier, tuple(map(round, d['a'])), tuple(map(round, d['b'])), 1, max(1, round(d['t'])))
    barrier = cv2.morphologyEx(barrier, cv2.MORPH_CLOSE, kernel(3, 3))
    regions, outside = enclosed(barrier, ppm)
    if any(outside[clamp(l['y'], outside.shape[0]), clamp(l['x'], outside.shape[1])] for l in inside if l['known']) and soft:
        # A named room leaks outdoors: close the wide gaps in its walls too.
        for group, gap in soft:
            cv2.rectangle(barrier, *corners(group, gap['a'], gap['b']), 1, -1)
        regions, outside = enclosed(barrier, ppm)

    faint = weak_lines(work, ppm)
    taken = np.zeros_like(barrier)
    drafts = []
    for region in regions:
        taken |= region
        own = [l for l in inside if holds(region, l)]
        real = [l for l in own if l['known'] or l['pair'] and l['name']] or [l for l in own if l['pair']][:1] or sorted(own, key=lambda l: -l['size'])[:1]
        drafts += split_region(region, distinct(real), ppm, unit)
    open_air = [l for l in inside if (l['known'] or l['pair'] and l['name']) and not taken[clamp(l['y'], taken.shape[0]), clamp(l['x'], taken.shape[1])] and not barrier[clamp(l['y'], taken.shape[0]), clamp(l['x'], taken.shape[1])]]
    drafts += unenclosed(open_air, barrier | taken, faint, widen(bounds, lines, ppm, unit), ppm, unit, notes)

    # The plot runs to the overall dimension lines when they enclose the walls.
    x1, y1, x2, y2 = plot_extent(walls, slanted, lines, ppm, unit, centred)
    ppm_y = ppm
    width, length = (x2 - x1) / ppm, (y2 - y1) / ppm
    if known_width:
        width, ppm = known_width, (x2 - x1) / known_width
        ppm_y = ppm if not known_length else ppm_y
        length = (y2 - y1) / ppm_y
    if known_length:
        length, ppm_y = known_length, (y2 - y1) / known_length
    point = lambda x, y: {'x': round(min(max(0, (x - x1) / ppm), width), 4), 'y': round(min(max(0, (y - y1) / ppm_y), length), 4)}

    dimensions = []
    for axis, value, text in (('x', known_width, 'User supplied plot width'), ('y', known_length, 'User supplied plot length')):
        if value:
            dimensions.append({'id': uid('dimension'), 'text': text, 'axis': axis, 'valueMeters': value, 'confidence': 1, 'status': 'confirmed'})
    for line in lines:
        value = line['value'] * (1 if line['unit'] or unit == 'm' else .3048)
        whole = width if line['dir'] == 'h' else length
        if abs(value / whole - 1) < .03 and not any(d['axis'] == ('x' if line['dir'] == 'h' else 'y') for d in dimensions):
            dimensions.append({'id': uid('dimension'), 'text': line['item']['text'], 'axis': 'x' if line['dir'] == 'h' else 'y', 'valueMeters': round(value, 4), 'confidence': round(line['item']['confidence'], 2), 'status': 'review'})

    # Output walls with their doors and windows.
    fills = [wall_profile(clean, w, w['start'], w['end'])[2] for w in walls]
    solid = np.median(np.concatenate(fills)) > .8
    indoors = np.zeros_like(barrier)
    for region, label in drafts:
        if not (label and label.get('name') and OUTDOOR.search(label['name'])):
            indoors |= region
    out_walls, out_doors, out_windows = [], [], []
    for w in walls:
        scale = ppm if w['dir'] == 'h' else ppm_y
        exterior, room_side = is_exterior(w, indoors, ppm)
        start, end = (point(w['start'], w['axis']), point(w['end'], w['axis'])) if w['dir'] == 'h' else (point(w['axis'], w['start']), point(w['axis'], w['end']))
        size = math.dist(start.values(), end.values())
        if size < .08:
            continue
        wall = {'id': uid('wall'), 'start': start, 'end': end, 'thickness': round(max(.07, min(.5, w['t'] / (ppm_y if w['dir'] == 'h' else ppm))), 3), 'height': 2.8,
                'type': 'exterior' if exterior else 'interior', 'materialKey': 'painted-wall', 'color': '#f0ede5', 'source': 'detected'}
        out_walls.append(wall)

        def place(a, b):
            offset = max(0, (a - w['start']) / scale)
            return round(offset, 4), round(min(b - a, w['end'] - w['start']) / scale if offset == 0 else min((b - a) / scale, size - offset), 4)
        for door in w['doors']:
            offset, across = place(door['a'], door['b'])
            out_doors.append({'id': uid('door'), 'wallId': wall['id'], 'offset': offset, 'width': across, 'height': 2.1, 'swing': door['swing'], 'openAngle': 80, 'color': '#ac8059', 'source': 'detected',
                              'confidence': round(.9 if door['arc'] >= .7 else .7 if door['swing'] != 'none' else .5, 2)})
        for a, b in find_windows(w, clean, ppm, solid) if exterior and room_side else []:
            if any(a < d['b'] and d['a'] < b for d in w['doors']):
                continue
            offset, across = place(a, b)
            small = across < .85
            out_windows.append({'id': uid('window'), 'wallId': wall['id'], 'offset': offset, 'width': across, 'height': .6 if small else 1.2, 'sillHeight': 1.5 if small else .9, 'color': '#b9d5de', 'source': 'detected', 'confidence': .75})
    for d in slanted:
        out_walls.append({'id': uid('wall'), 'start': point(*d['a']), 'end': point(*d['b']), 'thickness': round(max(.07, min(.5, d['t'] / ppm)), 3), 'height': 2.8, 'type': 'exterior', 'materialKey': 'painted-wall', 'color': '#f0ede5', 'source': 'detected'})

    stairs = [{'id': uid('stair'), 'boundary': [point(*p) for p in rect_points(s['rect'])], 'fromLevel': 0, 'toLevel': 1, 'direction': 'up', 'shape': s['shape'], 'height': 2.8,
               'steps': max(3, min(40, s['steps'])), 'rotation': 0, 'source': 'detected'} for s in flights if (s['rect'][2] - s['rect'][0]) / ppm < 7 and (s['rect'][3] - s['rect'][1]) / ppm < 7 and bounds[0] < s['rect'][0] and s['rect'][2] < bounds[2] and bounds[1] < s['rect'][1] and s['rect'][3] < bounds[3]]
    rooms = output_rooms(drafts, point, ppm, ppm_y, unit, thickest * .8 if centred else 0, stairs, dimensions, notes)
    if not rooms:
        raise PlanError('Walls were found, but they do not enclose any rooms. Use a clearer drawing, or trace it in the editor.')

    if angle:
        notes.insert(0, f'The drawing was straightened by {abs(angle):.1f} degrees.')
    if not (known_width or known_length):
        notes.append('Scale comes from the printed dimensions. Confirm the plot width and length.' if agreement > .5 else 'The printed dimensions disagree with each other, so the scale is uncertain. Confirm the plot width and length.')
    notes.append('Check doors, windows and any room marked for review against the drawing. Wall and window heights are assumed.')
    matched = sum(r['dimensionStatus'] == 'matched' for r in rooms) / len(rooms)
    confidence = round(min(.95, .35 + .3 * (1 if known_width else agreement) + .3 * matched), 2)
    height, across = original
    ratio = across / work.shape[1]
    return {'schemaVersion': 1, 'unit': 'ft' if any("'" in clean_dimension(i['text']) and (i['pair'] or parse_measure(i['text'])) for i in items) or unit == 'ft' else 'm',
            'plot': {'width': round(width, 4), 'length': round(length, 4), 'marlaSquareFeet': 272.25}, 'walls': out_walls, 'rooms': rooms, 'doors': out_doors, 'windows': out_windows,
            'stairs': stairs, 'columns': [], 'furniture': [],
            'metadata': {'confidence': confidence, 'analysisEngine': 'cv-ocr', 'accuracyStatus': 'draft', 'analysisNotes': notes, 'dimensions': dimensions,
                         'imageRegistration': {'width': across, 'height': height, 'left': x1 * ratio, 'top': y1 * ratio, 'pixelsPerMeter': ppm * ratio, 'pixelsPerMeterY': ppm_y * ratio, 'rotation': round(-angle, 3)}}}


def within(inner, outer, slack):
    x, y = (inner[0] + inner[2]) / 2, (inner[1] + inner[3]) / 2
    inside = outer[0] + slack < x < outer[2] - slack and outer[1] - slack < y < outer[3] + slack
    return inside and inner[1] > outer[1] - 4 * slack and inner[3] < outer[3] + 4 * slack


def touching(rect, bounds, ppm):
    """Whether a wall lies in the building, give or take a porch wall's reach."""
    slack = .3 * ppm
    return rect[0] >= bounds[0] - slack and rect[1] >= bounds[1] - slack and rect[2] <= bounds[2] + slack and rect[3] <= bounds[3] + slack


def extent_of(walls):
    rects = [wall_rect(w) for w in walls]
    return [min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)]


def clamp(value, size):
    return min(size - 1, max(0, round(value)))


def holds(region, label):
    """Whether a label lies in a region, allowing for a stray line across the text."""
    x, y = clamp(label['x'], region.shape[1]), clamp(label['y'], region.shape[0])
    return region[max(0, y - 8):y + 9, max(0, x - 8):x + 9].mean() > .5


def rect_points(r):
    return [(r[0], r[1]), (r[2], r[1]), (r[2], r[3]), (r[0], r[3])]


def corners(group, a, b):
    lo, hi = group['axis'] - group['t'] / 2, group['axis'] + group['t'] / 2
    points = ((a, lo), (b, hi)) if group['dir'] == 'h' else ((lo, a), (hi, b))
    return [tuple(map(round, p)) for p in points]


def erase_text(ink, x, y, w, h):
    """Remove strokes that lie wholly inside a text box, so crossing walls survive."""
    pad = 3
    x1, y1, x2, y2 = max(0, x - pad), max(0, y - pad), min(ink.shape[1], x + w + pad), min(ink.shape[0], y + h + pad)
    patch = ink[y1:y2, x1:x2]
    if not patch.size:
        return
    count, labels, stats, _ = cv2.connectedComponentsWithStats(patch, connectivity=8)
    for i in range(1, count):
        px, py, pw, ph, _ = stats[i]
        if px > 0 and py > 0 and px + pw < x2 - x1 and py + ph < y2 - y1:
            patch[labels == i] = 0


def without_islands(walls, shape, ppm, bounds):
    """Drop short pieces standing alone inside a room, such as a headboard."""
    kept, rest = [], walls
    while rest:
        group = connected_structure(rest, shape, .2 * ppm)
        if not group:
            break
        x1, y1, x2, y2 = extent_of(group)
        edge = .4 * ppm
        alone = x1 > bounds[0] + edge and y1 > bounds[1] + edge and x2 < bounds[2] - edge and y2 < bounds[3] - edge
        if not kept or not alone or any(w['doors'] for w in group) or sum(w['end'] - w['start'] for w in group) > 2.5 * ppm:
            kept += group
        chosen = {id(w) for w in group}
        rest = [w for w in rest if id(w) not in chosen]
    return kept


def short_stubs(ink, walls, ppm):
    """Stubs between a door and a corner, too short for the main wall pass."""
    usual = [w['t'] for w in walls]
    found, _ = find_walls(ink, max(6, .11 * ppm), max(3, min(usual) * .7), max(usual) * 1.2)
    result = []
    for s in found:
        if s['end'] - s['start'] > .9 * ppm or not any(abs(s['t'] - t) <= max(1.5, .2 * t) for t in usual):
            continue
        if any(w['dir'] == s['dir'] and abs(w['axis'] - s['axis']) < w['t'] and w['start'] - 3 <= s['end'] and s['start'] <= w['end'] + 3 for w in walls):
            continue
        if any(w['dir'] != s['dir'] and w['start'] - w['t'] <= s['axis'] <= w['end'] + w['t'] and min(abs(s['start'] - w['axis']), abs(s['end'] - w['axis'])) <= w['t'] / 2 + .06 * ppm for w in walls):
            result.append({**s, 'short': True})
    return result


def wall_spans(group, solids, doors, index):
    """Walls on one line, each running through its doors."""
    spans = []
    for piece in solids:
        if not piece['own']:
            continue
        a, b = piece['start'], piece['end']
        inside = [w for w in group['walls'] if w['start'] < b and w['end'] > a]
        t = max(inside, key=lambda w: w['end'] - w['start'])['t'] if inside else group['t']
        spans.append({'short': all(w.get('short') for w in inside), 'dir': group['dir'], 'axis': group['axis'], 'start': a, 'end': b, 't': t, 'doors': [], 'line': index, 'parts': inside})
    for door in doors:
        left = next((s for s in spans if abs(s['end'] - door['a']) < 4), None)
        right = next((s for s in spans if abs(s['start'] - door['b']) < 4), None)
        if left and right and left is not right:
            left['end'] = right['end']
            left['doors'] += [door] + right['doors']
            left['parts'] += right['parts']
            left['short'] = left['short'] and right['short']
            spans.remove(right)
        elif left:
            left['end'] = door['b']
            left['doors'].append(door)
        elif right:
            right['start'] = door['a']
            right['doors'].insert(0, door)
    # Split where an outer wall continues as a thinner inner wall.
    result = []
    for span in spans:
        parts = sorted(span.pop('parts'), key=lambda w: w['start'])
        cuts = []
        for left, right in zip(parts, parts[1:]):
            if abs(left['t'] - right['t']) > max(2, .28 * max(left['t'], right['t'])):
                cut = (left['end'] + right['start']) / 2
                door = next((d for d in span['doors'] if d['a'] - 2 <= cut <= d['b'] + 2), None)
                cuts.append((door['b'] if door else cut, right))
        start, thick = span['start'], (parts[0] if parts else span)['t']
        axis = (parts[0] if parts else span)['axis']
        for cut, right in cuts + [(span['end'], None)]:
            if cut - start > 2:
                members = [w for w in parts if w['start'] < cut and w['end'] > start]
                main = max(members, key=lambda w: w['end'] - w['start']) if members else {'t': thick, 'axis': axis}
                result.append({**span, 'start': start, 'end': cut, 't': main['t'], 'axis': main['axis'], 'doors': [d for d in span['doors'] if start - 2 <= d['a'] and d['b'] <= cut + 2]})
            start = cut
    return result


def join_corners(walls, ppm):
    """Run each end to the centre line of the wall it meets."""
    moves = []
    for w in walls:
        for side in ('start', 'end'):
            best = None
            for other in walls:
                if other['dir'] == w['dir'] or not other['start'] - w['t'] - .12 * ppm <= w['axis'] <= other['end'] + w['t'] + .12 * ppm:
                    continue
                distance = abs(other['axis'] - w[side])
                if distance <= other['t'] / 2 + .16 * ppm and (best is None or distance < best[0]):
                    best = (distance, other['axis'])
            if best:
                moves.append((w, side, best[1]))
    for w, side, value in moves:
        doors = w['doors']
        if side == 'start' and (not doors or value <= doors[0]['a'] + 2) or side == 'end' and (not doors or value >= doors[-1]['b'] - 2):
            w[side] = value


def enclosed(barrier, ppm):
    """Spaces that cannot be reached from the edge of the sheet."""
    padded = cv2.copyMakeBorder(1 - barrier, 1, 1, 1, 1, cv2.BORDER_CONSTANT, value=1)
    count, labels, stats, _ = cv2.connectedComponentsWithStats(padded, connectivity=4)
    outside = labels[0, 0]
    regions = []
    for i in range(1, count):
        if i == outside or stats[i][4] < .7 * ppm * ppm or min(stats[i][2:4]) < .55 * ppm:
            continue
        mask = (labels == i).astype(np.uint8)
        # Drop slivers that leak through an imperfect corner.
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel(.3 * ppm, .3 * ppm))[1:-1, 1:-1]
        if mask.sum() >= .7 * ppm * ppm:
            regions.append(mask)
    return regions, (labels == outside).astype(np.uint8)[1:-1, 1:-1]


def weak_lines(work, ppm):
    """Faint or single lines, which bound porches and lawns."""
    pale = (work < 241).astype(np.uint8)
    return cv2.morphologyEx(pale, cv2.MORPH_OPEN, kernel(.8 * ppm, 1)) | cv2.morphologyEx(pale, cv2.MORPH_OPEN, kernel(1, .8 * ppm))


def distinct(labels):
    result = []
    for label in labels:
        twin = next((l for l in result if l['name'] == label['name'] and not (l['pair'] and label['pair'])), None)
        if not twin:
            result.append(label)
    return result


def metres(label, unit):
    w, l, known = label['pair']
    return (w, l) if known or unit == 'm' else (w * .3048, l * .3048)


def unenclosed(labels, blocked, faint, bounds, ppm, unit, notes):
    """Porches and lawns: use thin boundary lines, else the printed size."""
    drafts = []
    x1, y1, x2, y2 = map(round, bounds)
    frame = np.ones_like(blocked)
    pad = round(.35 * ppm)
    frame[max(0, y1 - pad):y2 + pad, max(0, x1 - pad):x2 + pad] = 0
    free = 1 - (blocked | faint | frame)
    count, regions, stats, _ = cv2.connectedComponentsWithStats(free, connectivity=4)
    touching = set(np.unique(regions[cv2.dilate(frame, kernel(3, 3)) > 0]))
    for label in labels:
        x, y = clamp(label['x'], blocked.shape[1]), clamp(label['y'], blocked.shape[0])
        near = regions[max(0, y - 3):y + 4, max(0, x - 3):x + 4]
        ids = [i for i in np.unique(near) if i]
        index = max(ids, key=lambda i: stats[i][4]) if ids else 0
        printed = metres(label, unit) if label['pair'] else None
        if index and index not in touching:
            _, _, w, h, area = stats[index]
            fits = printed and abs(w / ppm / printed[0] - 1) < .15 and abs(h / ppm / printed[1] - 1) < .15
            if fits or not printed and .8 * ppm * ppm < area < .5 * (x2 - x1) * (y2 - y1) and sum(regions[clamp(l['y'], blocked.shape[0]), clamp(l['x'], blocked.shape[1])] == index for l in labels) == 1:
                drafts.append(((regions == index).astype(np.uint8), label))
                continue
        if printed:
            w, h = printed[0] * ppm, printed[1] * ppm
            left, top = best_fit(blocked | faint, x, y, w, h, bounds)
            mask = np.zeros_like(blocked)
            cv2.rectangle(mask, (round(left), round(top)), (round(left + w) - 1, round(top + h) - 1), 1, -1)
            drafts.append((mask, {**label, 'guessed': True}))
        elif label['known']:
            notes.append(f'{label["name"]} was read, but its boundary is not closed. Draw it in the editor.')
    return drafts


def best_fit(lines, x, y, w, h, bounds):
    """Slide the printed footprint around its label to where the lines agree best."""
    x1, y1, x2, y2 = bounds
    total = np.cumsum(np.cumsum(np.pad(lines.astype(np.int32), ((1, 0), (1, 0))), 0), 1)
    height, width = lines.shape

    def ink(a, b, c, d):
        a, c = (int(min(width, max(0, v))) for v in (a, c))
        b, d = (int(min(height, max(0, v))) for v in (b, d))
        return total[d, c] - total[b, c] - total[d, a] + total[b, a]
    best = None
    for left in np.linspace(max(x1, x - w * .72), max(x1, min(x2 - w, x - w * .28)), 28):
        for top in np.linspace(max(y1, y - h * .72), max(y1, min(y2 - h, y - h * .28)), 28):
            edge = ink(left - 4, top, left + 1, top + h) / h + ink(left + w - 1, top, left + w + 4, top + h) / h + ink(left, top - 4, left + w, top + 1) / w + ink(left, top + h - 1, left + w, top + h + 4) / w
            inner = ink(left + 5, top + 5, left + w - 5, top + h - 5) / (w * h)
            score = min(edge, 8) - 30 * inner - .4 * (abs(left + w / 2 - x) / w + abs(top + h / 2 - y) / h)
            if best is None or score > best[0]:
                best = (score, left, top)
    return best[1], best[2]


def plot_extent(walls, slanted, lines, ppm, unit, centred):
    rects = [wall_rect({**w, 't': 0} if centred else w) for w in walls]
    for d in slanted:
        rects.append((min(d['a'][0], d['b'][0]), min(d['a'][1], d['b'][1]), max(d['a'][0], d['b'][0]), max(d['a'][1], d['b'][1])))
    return widen([min(r[0] for r in rects), min(r[1] for r in rects), max(r[2] for r in rects), max(r[3] for r in rects)], lines, ppm, unit)


def widen(extent, lines, ppm, unit):
    """Grow an extent to the overall dimension lines that enclose it."""
    extent = list(extent)
    for direction, a, b in (('h', 0, 2), ('v', 1, 3)):
        span = extent[b] - extent[a]
        fits = [l for l in lines if l['dir'] == direction and abs((l['end'] - l['start']) / ppm / (l['value'] * (1 if l['unit'] or unit == 'm' else .3048)) - 1) < .025
                and l['start'] <= extent[a] + 4 and l['end'] >= extent[b] - 4 and l['end'] - l['start'] < span * 1.7]
        if fits:
            best = max(fits, key=lambda l: l['end'] - l['start'])
            extent[a], extent[b] = min(extent[a], best['start']), max(extent[b], best['end'])
    return extent


def is_exterior(w, indoors, ppm):
    """Whether the wall has open air on one side, and a room on the other."""
    reach = w['t'] / 2 + max(3, .1 * ppm)
    source = indoors if w['dir'] == 'h' else cv2.transpose(indoors)
    sides = []
    for sign in (-1, 1):
        row = round(w['axis'] + sign * reach)
        a, b = max(0, round(w['start'] + w['t'])), round(w['end'] - w['t'])
        sides.append(source[row, a:b].mean() if 0 <= row < source.shape[0] and b > a else 0)
    return min(sides) < .5, max(sides) >= .5


def output_rooms(drafts, point, ppm, ppm_y, unit, wall, stairs, dimensions, notes):
    rooms, spare = [], 0
    for mask, label in sorted(drafts, key=lambda d: -int(d[0].sum())):
        if mask.sum() < .5 * ppm * ppm_y:
            continue
        polygon = region_polygon(mask, ppm)
        xs, ys = [p[0] for p in polygon], [p[1] for p in polygon]
        left, right, top, bottom = min(xs), max(xs), min(ys), max(ys)
        printed = metres(label, unit) if label and label['pair'] else None
        status = 'review'
        if printed:
            measured = ((right - left + wall) / ppm, (bottom - top + wall) / ppm_y)
            error = lambda size: max(abs(measured[0] / size[0] - 1), abs(measured[1] / size[1] - 1))
            if error(printed[::-1]) < .04 < error(printed):
                printed = printed[::-1]  # some drawings print length first
            close = max(abs(measured[0] - printed[0]), abs(measured[1] - printed[1]))
            if error(printed) < .04 or close < .08:
                status = 'matched'
                if len(polygon) == 4:
                    cx, cy, w, h = (left + right) / 2, (top + bottom) / 2, printed[0] * ppm, printed[1] * ppm_y
                    polygon = rect_points((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
            if label.get('guessed'):
                status = 'review'
        flights = [s for s in stairs if inside_polygon(s['boundary'], [point(*p) for p in polygon])]
        name = label['name'] if label and label['name'] else None
        if not name:
            spare += 1
            name = 'Stairs' if flights else f'Room {spare}'
        outdoor = bool(OUTDOOR.search(name))
        room = {'id': uid('room'), 'name': name, 'boundary': [point(*p) for p in polygon], 'floorMaterialKey': 'tile' if outdoor or WET.search(name) else 'wood', 'outdoor': outdoor,
                'ceilingHeight': 2.8, 'source': 'detected', 'dimensionStatus': status}
        if printed:
            room['declaredSize'] = {'width': printed[0], 'length': printed[1], 'sourceText': label['sizeText'], 'confidence': round(label['confidence'], 2)}
            dimensions.append({'id': uid('dimension'), 'text': label['sizeText'], 'axis': 'room', 'valueMeters': printed[0], 'lengthMeters': printed[1], 'roomId': room['id'], 'confidence': round(label['confidence'], 2), 'status': 'review'})
            if status == 'review':
                notes.append(f'{name}: ' + ('its boundary is open, so the printed size was placed around the label.' if label.get('guessed') else 'the printed size does not match the space drawn. The drawn outline was kept.'))
        elif not label:
            notes.append(f'{name}: no name was read inside this space.')
        rooms.append(room)
    return rooms


def inside_polygon(boundary, polygon):
    cx, cy = sum(p['x'] for p in boundary) / len(boundary), sum(p['y'] for p in boundary) / len(boundary)
    return cv2.pointPolygonTest(np.array([[p['x'], p['y']] for p in polygon], np.float32), (cx, cy), False) >= 0


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('image_path')
    parser.add_argument('--plot-width', type=float)
    parser.add_argument('--plot-length', type=float)
    args = parser.parse_args()
    try:
        print(json.dumps(analyze(args.image_path, args.plot_width, args.plot_length)))
    except Exception as error:  # reported to the app as JSON
        print(json.dumps({'error': str(error)}), file=sys.stderr)
        raise SystemExit(1)
