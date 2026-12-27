"""Write the free-GPU notebook that runs training.retrain_fight from the private package."""

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "training/SentinelAI_Fight_Retraining_Kaggle.ipynb"

INTRO = """# SentinelAI fight model retraining
Adds staged fights and ordinary contact to the first model's RWF-2000 clips. Research use only.

1. Keep this notebook **private**.
2. **Add Input:** the private dataset made from `sentinel-fight-package.zip`, and `magicearth25/video-violence-detection-dataset` (the collection used for the first model).
3. **Settings:** Accelerator **GPU T4 x2**, Internet **On**.
4. **Save Version → Save & Run All.** It keeps running after the page is closed.
5. When it finishes, download `sentinel-fight-r3d18-v2.zip` from **Output**.
"""

SETUP = """from pathlib import Path
import json, shutil, subprocess, sys
import torch
assert torch.cuda.is_available(), 'Turn on GPU T4 x2 in Settings.'
print('GPU:', torch.cuda.get_device_name(0))
torch.zeros(1).cuda() + 1  # fails early if this GPU is not supported by the installed PyTorch

WORK = Path('/kaggle/temp/sentinel')
PACKAGE = WORK / 'package'
WORK.mkdir(parents=True, exist_ok=True)
found = sorted(Path('/kaggle/input').rglob('rwf-split.json'))
archives = sorted(Path('/kaggle/input').rglob('sentinel-fight-package*.zip'))
assert len(found) == 1 or len(archives) == 1, 'Attach the private sentinel-fight-package dataset once.'
if not PACKAGE.exists():
    if found:
        shutil.copytree(found[0].parent, PACKAGE)
    else:
        shutil.unpack_archive(archives[0], PACKAGE)
CODE = PACKAGE / 'code'
sys.path.insert(0, str(CODE))
from training.data import dataset_roots
roots = [p for p in dataset_roots('/kaggle/input') if p.name.casefold().replace('-', '').replace('_', '') == 'rwf2000']
assert len(roots) == 1, 'Attach magicearth25/video-violence-detection-dataset once.'
RWF = roots[0]
print('RWF-2000:', RWF)
"""

DOWNLOAD = """# Released by its authors for research and education; every file is checked against its published checksum.
from training.retrain_fight import airtlab_download
AIRTLAB = airtlab_download(WORK / 'airtlab')
print('AIRTLab clips:', len(list(AIRTLAB.rglob('*.mp4'))))
"""

TRAIN = """OUTPUT = Path('/kaggle/working/sentinel-fight-r3d18-v2')
subprocess.run([sys.executable, '-u', '-m', 'training.retrain_fight', '--rwf', str(RWF), '--airtlab', str(AIRTLAB),
                '--package', str(PACKAGE), '--output', str(OUTPUT), '--authorized-datasets'], cwd=CODE, check=True)
"""

RESULT = """manifest = json.loads((OUTPUT / 'manifest.json').read_text())
print(json.dumps({'threshold': manifest['threshold'], 'development': manifest['training']['development'],
                  'held_out_rwf': manifest['evaluation'], 'minutes': manifest['training']['seconds'] / 60}, indent=1))
print('Download from Output:', OUTPUT.name + '.zip')
"""


def build(target=TARGET):
    cells = [{"cell_type": "markdown", "metadata": {}, "source": INTRO.splitlines(keepends=True), "id": "fight-000"}]
    for number, source in enumerate((SETUP, DOWNLOAD, TRAIN, RESULT), 1):
        cells.append(
            {
                "cell_type": "code",
                "metadata": {},
                "source": source.splitlines(keepends=True),
                "id": f"fight-{number:03}",
                "execution_count": None,
                "outputs": [],
            }
        )
    notebook = {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
            "language_info": {"name": "python", "version": "3.11"},
        },
        "cells": cells,
    }
    Path(target).write_text(json.dumps(notebook, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return target


if __name__ == "__main__":
    print(build())
