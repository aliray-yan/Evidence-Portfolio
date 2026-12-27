"""Process-local CPU defaults set before any model library is imported.

Idle OpenMP workers should sleep so video decoding, WebRTC and the other model
can use the laptop's cores. This changes scheduling, never sample cadence or
model weights. Explicit operator settings take precedence.
"""

import os


def configure():
    os.environ.setdefault("OMP_WAIT_POLICY", "PASSIVE")
    os.environ.setdefault("KMP_BLOCKTIME", "0")


def settings():
    return {key: os.environ.get(key) for key in ("OMP_WAIT_POLICY", "KMP_BLOCKTIME")}
