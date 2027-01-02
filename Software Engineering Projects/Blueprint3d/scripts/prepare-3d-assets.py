"""Shrinks CC0 Poly Haven downloads into the files the 3D view loads.

Usage: backend/.venv/Scripts/python scripts/prepare-3d-assets.py DOWNLOAD_DIR
DOWNLOAD_DIR holds one folder per asset: textures as Diffuse/nor_gl/Rough .jpg,
models as 1k glTF, the sky as sky.hdr. See frontend/public/3d/CREDITS.txt.
"""
import io
import json
import os
import struct
import sys
from pathlib import Path

os.environ['OPENCV_IO_ENABLE_OPENEXR'] = '0'
import cv2
import numpy as np
from PIL import Image

SOURCE = Path(sys.argv[1])
TARGET = Path(__file__).resolve().parents[1] / 'frontend/public/3d'
# asset: (name in the app, pixels, how far the colour is taken towards neutral so it can be tinted)
TEXTURES = {
    'laminate_floor_02': ('floor-oak', 1024, 0), 'oak_veneer_01': ('oak', 768, 0), 'walnut_veneer': ('walnut', 768, 0),
    'rough_linen': ('linen', 768, 1), 'wool_boucle': ('wool', 768, 1), 'marble_01': ('stone', 768, 0),
    'painted_plaster_wall': ('plaster', 768, 1), 'leafy_grass': ('grass', 1024, 0), 'concrete_pavement': ('paving', 768, 1),
    'large_floor_tiles_02': ('tile', 768, 1),
}
# Per-channel gain: photographs are taken flat, and the lawn in autumn.
CONTRAST = {'tile': .3, 'paving': .5}  # weathered originals
GRADE = {'floor-oak': (1.4, 1.42, 1.44), 'grass': (.70, .86, .60), 'paving': (.86, .83, .78), 'oak': (1.12, 1.1, 1.06)}
MODELS = {'potted_plant_02': 'plant', 'modern_arm_chair_01': 'armchair', 'modern_coffee_table_01': 'coffee-table',
          'modern_ceiling_lamp_01': 'pendant', 'ceramic_vase_01': 'vase', 'hanging_picture_frame_02': 'picture'}


def neutral(image, amount, contrast=.8):
    """Removes the overall colour and brightness but keeps the weave."""
    if not amount:
        return image
    grey = np.asarray(image.convert('L'), np.float32)
    grey = np.clip((grey / grey.mean() - 1) * contrast + 1, .4, 1.12) * 222
    return Image.fromarray(np.clip(grey, 0, 255).astype(np.uint8)).convert('RGB')


def texture(asset, name, pixels, amount):
    for file, suffix, size, quality in (('Diffuse', 'color', pixels, 82), ('nor_gl', 'normal', pixels, 86), ('Rough', 'rough', pixels // 2, 78)):
        image = Image.open(SOURCE / asset / f'{file}.jpg').convert('RGB').resize((size, size), Image.LANCZOS)
        if suffix == 'color':
            if name == 'wool':
                continue  # a tartan: only its weave is used
            image = neutral(image, amount, CONTRAST.get(name, .8))
            if name == 'floor-oak':  # less orange
                image = Image.blend(image, image.convert('L').convert('RGB'), .3)
            if name in GRADE:
                image = Image.fromarray(np.clip(np.asarray(image, np.float32) * GRADE[name], 0, 255).astype(np.uint8))
        image.save(TARGET / f'{name}-{suffix}.webp', quality=quality, method=6)


def model(asset, name, pixels=512):
    """Packs a glTF and its resized pictures into one .glb."""
    path = next((SOURCE / asset).glob('*.gltf'))
    gltf = json.loads(path.read_text(encoding='utf-8'))
    blob = bytearray((path.parent / gltf['buffers'][0]['uri']).read_bytes())
    for picture in gltf.get('images', []):
        image = Image.open(path.parent / picture.pop('uri'))
        alpha = image.mode in ('RGBA', 'LA', 'P')
        image = image.convert('RGBA' if alpha else 'RGB').resize((pixels, pixels), Image.LANCZOS)
        out = io.BytesIO()
        image.save(out, 'PNG', optimize=True) if alpha else image.save(out, 'JPEG', quality=84)
        blob += b'\0' * (-len(blob) % 4)
        gltf['bufferViews'].append({'buffer': 0, 'byteOffset': len(blob), 'byteLength': len(out.getvalue())})
        picture.update(bufferView=len(gltf['bufferViews']) - 1, mimeType='image/png' if alpha else 'image/jpeg')
        blob += out.getvalue()
    blob += b'\0' * (-len(blob) % 4)
    gltf['buffers'] = [{'byteLength': len(blob)}]
    head = json.dumps(gltf, separators=(',', ':')).encode()
    head += b' ' * (-len(head) % 4)
    total = 12 + 8 + len(head) + 8 + len(blob)
    (TARGET / f'{name}.glb').write_bytes(struct.pack('<4sII', b'glTF', 2, total) + struct.pack('<I4s', len(head), b'JSON') + head + struct.pack('<I4s', len(blob), b'BIN\0') + blob)


def sky():
    image = cv2.imread(str(SOURCE / 'green_point_park/sky.hdr'), cv2.IMREAD_ANYDEPTH | cv2.IMREAD_COLOR)
    y, x = np.unravel_index(image.sum(axis=2).argmax(), image.shape[:2])
    print('sky', image.shape, 'sun at', x / image.shape[1], y / image.shape[0], 'peak', image.max(), 'mean', image.mean())
    small = cv2.resize(image, (512, 256), interpolation=cv2.INTER_AREA)
    # The app adds its own sun, so take the disc out of the light the sky gives.
    small = np.minimum(small, 6)
    # Cameras balance white to the daylight; without this every shadow turns blue.
    small += (small.mean(axis=2, keepdims=True) - small) * .6
    cv2.imwrite(str(TARGET / 'sky-light.hdr'), small)
    cv2.imwrite(str(TARGET / 'sky.jpg'), (np.clip(np.clip(image * 1.25, 0, None) ** (1 / 2.2), 0, 1) * 255).astype(np.uint8), [cv2.IMWRITE_JPEG_QUALITY, 84])


TARGET.mkdir(parents=True, exist_ok=True)
for asset, (name, pixels, amount) in TEXTURES.items():
    texture(asset, name, pixels, amount)
for asset, name in MODELS.items():
    model(asset, name)
sky()
print(round(sum(f.stat().st_size for f in TARGET.iterdir()) / 1e6, 1), 'MB in', len(list(TARGET.iterdir())), 'files')
