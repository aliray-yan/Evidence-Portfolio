import numpy as np
import pytest

from training.exchange_motion import descriptor, quality, subset


def test_motion_uses_ordered_transitions_and_ignores_static_appearance():
    rng = np.random.default_rng(42)
    frame = rng.integers(0, 255, (72, 100, 3), dtype=np.uint8)
    # Farneback can yield small numerical residuals even on an identical texture.
    uniform = np.zeros_like(frame)
    still = descriptor([uniform] * 8)
    assert still.shape == (60,) and np.max(abs(still)) < 1e-4
    moving = []
    for i in range(8):
        picture = uniform.copy()
        picture[20:45, 12 + 3 * i : 34 + 3 * i] = frame[20:45, 12:34]
        moving.append(picture)
    assert np.isfinite(descriptor(moving)).all()
    assert np.linalg.norm(descriptor(moving) - still) > 0.1
    with pytest.raises(ValueError):
        descriptor(moving[:4])


def test_motion_partition_sampling_is_order_independent_and_selection_balances_sources():
    rows = [dict(id=str(i), dataset="a", split="train", label=1) for i in range(80)]
    assert subset(rows) == subset(list(reversed(rows))) and len(subset(rows)) == 55
    example = [dict(dataset="many", label=1)] * 10 + [dict(dataset="small", label=0)]
    assert quality(example, [1] * 11, 0.5) == 0.5
