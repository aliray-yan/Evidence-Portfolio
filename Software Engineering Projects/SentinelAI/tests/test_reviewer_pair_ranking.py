import numpy as np

from training import reviewer_pair_ranking as ranking


def test_geometry_learns_to_prefer_a_covering_proposal_and_ignores_missing_reference():
    actors = [[20, 20, 30, 40], [40, 20, 50, 40]]
    good = ((10, 10, 60, 60), [2.0, 1.0])
    bad = ((70, 70, 90, 90), [0.2, -1.0])
    head, counts = ranking.fit_preferences(
        [
            dict(training_actors=actors, options=[bad, good]),
            dict(training_actors=[], options=[bad, good]),
            dict(training_actors=actors, options=[good]),
        ]
    )
    assert counts == {"windows": 1, "preference_pairs": 1}
    assert ranking.base.choose([bad, good], head) == good[0]


def test_pair_selector_fit_excludes_current_camera_and_transfer_fit_excludes_uncertain(monkeypatch):
    examples = [
        dict(row=dict(camera=cam, name=f"{cam}{i}"), review=dict(outcome=outcome), files=[], options=[cam])
        for cam in "ABC"
        for i, outcome in enumerate(("transfer", "no_visible_transfer", "indeterminate"))
    ]

    def fit(items):
        assert all(
            any(e["review"]["outcome"] == "indeterminate" and e["row"]["camera"] == camera for e in items)
            for camera in {e["row"]["camera"] for e in items}
        )
        return {e["row"]["camera"] for e in items}, {}

    def choose(options, model):
        assert options[0] not in model
        return (0, 0, 40, 40)

    monkeypatch.setattr(ranking, "fit_preferences", fit)
    monkeypatch.setattr(ranking.base, "choose", choose)
    monkeypatch.setattr(ranking.base, "embedding", lambda *args: np.zeros(2))
    x, y, rows = ranking.training_inputs(examples, None)
    assert len(x) == len(rows) == 6 and sorted(y) == [0, 0, 0, 1, 1, 1]


def test_missing_proposal_abstains_without_an_encoder():
    assert ranking.score_window(None, {"selector": None}, {"options": []}) == (None, None)
