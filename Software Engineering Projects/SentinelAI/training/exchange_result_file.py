"""Publish finished research artifacts without replacing an existing result."""
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile


def publish(path, record, *, indent=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, suffix='.part', delete=False) as output:
        temporary = Path(output.name)
    try:
        with temporary.open('w', encoding='utf-8') as output:
            json.dump(record, output, indent=indent, allow_nan=False)
            output.flush()
            os.fsync(output.fileno())
        # Publish a complete file in one operation, failing if another run won.
        os.link(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)
