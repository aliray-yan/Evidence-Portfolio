"""CPU scheduling defaults must precede model imports and respect overrides."""

import json
import os
import subprocess
import sys
from backend.cpu_runtime import configure


def test_defaults_and_explicit_operator_override(monkeypatch):
    monkeypatch.delenv("OMP_WAIT_POLICY", raising=False)
    monkeypatch.delenv("KMP_BLOCKTIME", raising=False)
    configure()
    assert os.environ["OMP_WAIT_POLICY"] == "PASSIVE"
    assert os.environ["KMP_BLOCKTIME"] == "0"
    monkeypatch.setenv("OMP_WAIT_POLICY", "ACTIVE")
    monkeypatch.setenv("KMP_BLOCKTIME", "25")
    configure()
    assert os.environ["OMP_WAIT_POLICY"] == "ACTIVE"
    assert os.environ["KMP_BLOCKTIME"] == "25"


def test_backend_import_applies_defaults_without_loading_torch():
    env = dict(os.environ)
    env.pop("OMP_WAIT_POLICY", None)
    env.pop("KMP_BLOCKTIME", None)
    output = subprocess.check_output(
        [
            sys.executable,
            "-c",
            'import backend,sys,json; from backend.cpu_runtime import settings; print(json.dumps([settings(),"torch" in sys.modules]))',
        ],
        env=env,
        text=True,
    )
    assert json.loads(output) == [{"OMP_WAIT_POLICY": "PASSIVE", "KMP_BLOCKTIME": "0"}, False]
