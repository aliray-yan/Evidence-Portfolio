import numpy as np
import pytest

from training import reviewer_exchange_regions as study


def test_regions_stay_in_bounds_and_have_limited_area():
    for cx, cy, span in [(0, 0, 4000), (320, 180, 40), (900, -20, 0)]:
        x, y, r, b = study.region(cx, cy, span, 320, 180)
        assert 0 <= x < r <= 320 and 0 <= y < b <= 180
        assert (r - x) * (b - y) <= 0.20 * 320 * 180


def test_marked_interaction_region_scores_above_distant_bystander():
    annotations = [[11, 12, 29, 31], [12, 12, 32, 31]]
    assert study.label_fit([8, 8, 34, 34], annotations) > study.label_fit([45, 45, 71, 71], annotations)


def test_no_motion_and_no_people_produce_no_candidate():
    frames = [np.zeros((80, 100, 3), np.uint8) for _ in range(8)]
    assert study.proposals(frames, [[], [], []]) == []
    assert study.choose([], None) is None


def test_training_selector_never_sees_target_camera(monkeypatch):
    examples = [
        dict(row=dict(camera=cam, name=f"{cam}-{i}"), review=dict(outcome=outcome), options=[cam], files=[])
        for cam in ["A", "B", "C"]
        for i, outcome in enumerate(("transfer", "no_visible_transfer", "indeterminate"))
    ]
    monkeypatch.setattr(study, "selector", lambda rows: {e["row"]["camera"] for e in rows})

    def choose(options, trained_on):
        assert options[0] not in trained_on
        assert len(trained_on) == 2
        return (0, 0, 10, 10)

    monkeypatch.setattr(study, "choose", choose)
    monkeypatch.setattr(study, "embedding", lambda *args: [1])
    x, y, rows = study.cross_camera_inputs(examples, None)
    assert len(x) == len(y) == len(rows) == 6
    assert y.count(1) == 3 and y.count(0) == 3
    assert all(r["outcome"] != "indeterminate" for r in rows)


@pytest.mark.parametrize(
    "hits,false,located,eligible", [(4, 1, 4, True), (3, 0, 7, False), (7, 2, 7, False), (7, 0, 3, False), (7, 0, 0, False)]
)
def test_development_gate_requires_detection_specificity_and_localization(hits, false, located, eligible):
    rows = [dict(publisher_transfer=True, flag=i < hits, actors_covered=i < located, region=[0, 0, 20, 20]) for i in range(7)]
    rows.extend(dict(publisher_transfer=False, flag=i < false, actors_covered=None, region=None) for i in range(7))
    result = study.development_result(rows)
    assert result["eligible_for_fresh_test"] is eligible
    assert result["missing_proposal"] == 7
    assert result["detected_and_located"] == min(hits, located)
    for row in rows:
        row["actors_covered"] = None
    assert not study.development_result(rows)["eligible_for_fresh_test"]
