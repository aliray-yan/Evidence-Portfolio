import numpy as np
import pytest

from training.exchange_camera_visibility import contained_fraction
from training.exchange_pose_localization import associate, match_quality, pair_features, source_rows
from training.exchange_visible_item import track, validate_annotations


def person(x, wrist_confidence=0.8):
    points = np.zeros((17, 3))
    points[9:11] = [[x + 2, 6, wrist_confidence], [x + 7, 6, wrist_confidence]]
    return dict(box=[x, 0, x + 10, 20], points=points.tolist(), conf=0.9)


def test_pair_matching_requires_distinct_annotated_actors():
    left, right = person(0)["box"], person(20)["box"]
    assert match_quality([left, right], [right, left]) == 1
    assert match_quality([left, left], [right, left]) == 0
    assert match_quality(None, [right, left]) == 0
    assert contained_fraction(left, [1, 0, 11, 20]) == pytest.approx(0.9)


def test_tracking_handles_order_changes_and_missing_people():
    a, b, bystander = person(0), person(30), person(85)
    assert associate([a, b], [b, a]) == {0: a, 1: b}
    assert associate([a, b], [bystander]) == {}
    assert associate([a, b], []) == {}


def test_missing_wrist_measurements_do_not_create_hand_contact():
    a, b = person(0, 0), person(10, 0)
    observations = [{}, {0: a, 1: b}, {}]
    features = pair_features(observations, 0, 1)
    assert np.isfinite(features).all()
    assert features[3] == 2 and features[5] == 0
    assert features[-2] == pytest.approx(1 / 3)
    assert features[-1] == 0
    assert np.allclose(features, pair_features(observations, 1, 0))


def test_localization_experiment_uses_separate_cameras_and_days():
    rows = source_rows()
    train = [r for r, _, _ in rows if r["split"] == "train"]
    dev = [r for r, _, _ in rows if r["split"] == "dev"]
    assert len(train) == 22 and len(dev) == 14
    assert sum(r["label"] for r in dev) == 7
    for key in ("name", "camera", "day"):
        assert {r[key] for r in train}.isdisjoint(r[key] for r in dev)


def test_item_labels_preserve_frame_order_and_visible_ownership():
    data = {"frames": [[7, "A", [0, 0, 4, 5]], [9, "uncertain", None], [11, "B", [4, 2, 8, 7]]]}
    validate_annotations(data, [7, 9, 11], 10, 8)
    for bad in (
        [[7, "A", None], [11, "B", [4, 2, 8, 7]]],
        [[11, "B", [4, 2, 8, 7]], [7, "A", [0, 0, 4, 5]]],
        [[7, "A", [0, 0, 4, 5]], [11, "B", [4, 2, 12, 7]]],
    ):
        with pytest.raises(ValueError):
            validate_annotations({"frames": bad}, [7, 9, 11], 10, 8)


def test_tracker_abstains_on_a_featureless_patch_and_handles_known_motion():
    rng = np.random.default_rng(13)
    a = np.zeros((32, 40, 3), np.uint8)
    b = a.copy()
    box = [2, 5, 14, 18]
    assert track([a, b], box) == [box, None]
    a[5:18, 2:14] = rng.integers(0, 255, size=(13, 12, 3), dtype=np.uint8)
    b[7:20, 9:21] = a[5:18, 2:14]
    assert track([a, b], box) == [box, [9, 7, 21, 20]]
