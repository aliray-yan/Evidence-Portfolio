"""The closer view chooses where the handover model looks. Synthetic people and scores only."""

from collections import deque
from types import SimpleNamespace

import numpy as np
import pytest
import torch

from backend import closer_view, exchange_adapter, learned_exchange
from backend.closer_view import CloserExchange, closest_pair, crop_for

LEFT, RIGHT = (100, 100, 200, 500), (260, 120, 360, 500)


WHOLE = {(720, 1280), (1280, 720)}


def logits(score):
    return torch.tensor([[0.0, float(np.log(score / (1 - score)))]])


def closer(people, whole=0.1, near=0.9):
    """A real CloserExchange with people from `people(sample number)`, recorded encoder input and one score per view."""
    model = CloserExchange.__new__(CloserExchange)
    model.manifest = {"threshold": 0.6, "contract": {"frames": 8}}
    model.frames, model.encoded, looked = deque(maxlen=8), [], []

    def encoder(batch):
        model.encoded.append(tuple(batch.shape))
        return torch.full((len(batch), 4), float(batch.shape[1:] not in WHOLE))

    def find_pair(rgb):
        looked.append(int(rgb[0, 0, 0]))
        return people(looked[-1])

    model.spec = SimpleNamespace(preprocess=lambda rgb: torch.zeros(rgb.shape[:2]))
    model.encoder, model.find_pair, model.looked = encoder, find_pair, looked
    model.head = lambda features: logits(near if features.max() else whole)
    model.reset()
    return model


def feed(model, numbers):
    return [model.observe(np.full((720, 1280, 3), n, np.uint8), n / 4) for n in numbers]


def test_the_nearest_similar_sized_people_are_chosen():
    far, child, tiny = (900, 100, 1000, 500), (205, 400, 250, 500), (201, 100, 210, 140)
    assert closest_pair([far, LEFT, tiny, child, RIGHT]) == (LEFT, RIGHT)
    assert closest_pair([LEFT]) is None and closest_pair([LEFT, child]) is None


def test_crop_covers_the_hands_of_both_people_and_stays_inside_the_picture():
    assert crop_for([(LEFT, RIGHT), None], 1280, 720) == (80, 148, 380, 462)
    assert crop_for([((0, 0, 50, 700), (60, 0, 1280, 700))], 1280, 720)[::2] == (0, 1280)
    assert crop_for([None, None], 1280, 720) is None


def crops(model):
    return [shape for shape in model.encoded if shape[1:] not in WHOLE]


@pytest.mark.parametrize("score", [0.1, 0.9])
def test_only_the_whole_picture_is_used_when_no_pair_is_found(score):
    model = closer(lambda _: None, whole=score)
    *waiting, value = feed(model, range(8))
    assert waiting == [None] * 7 and value["closer_view"] is None
    assert value["flagged"] == (score > 0.6) and value["score"] == pytest.approx(score)
    assert model.encoded == [(8, 720, 1280)]


def test_no_closer_look_when_the_whole_picture_already_raises_an_alert():
    model = closer(lambda _: (LEFT, RIGHT), whole=0.7, near=0.9)
    value = feed(model, range(8))[-1]
    assert value["flagged"] and value["score"] == pytest.approx(0.7) and value["closer_view"] is None
    assert not crops(model)


def test_a_closer_look_follows_when_the_whole_picture_raises_nothing():
    value = feed(closer(lambda _: (LEFT, RIGHT), whole=0.1, near=0.9), range(8))[-1]
    assert value["flagged"] and value["score"] == pytest.approx(0.9) and value["closer_view"]
    quiet = feed(closer(lambda _: (LEFT, RIGHT), whole=0.4, near=0.2), range(8))[-1]
    assert not quiet["flagged"] and quiet["score"] == pytest.approx(0.4) and quiet["closer_view"] is None


def test_live_video_gets_one_view_per_window():
    model = closer(lambda n: (LEFT, RIGHT) if n < 16 else None, whole=0.3, near=0.2)
    model.one_view = True
    values = feed(model, range(8))
    assert values[-1]["closer_view"] and values[-1]["score"] == pytest.approx(0.2)
    assert crops(model) == model.encoded
    values = feed(model, range(8, 28))
    assert values[-1]["closer_view"] is None and values[-1]["score"] == pytest.approx(0.3)


def test_steady_people_are_encoded_once_and_looked_for_in_every_second_sample():
    model = closer(lambda n: (LEFT, (260 + n, 120, 360 + n, 500)))
    values = feed(model, range(12))
    assert model.looked == [0, 2, 4, 6, 8, 10]
    assert [shape[0] for shape in crops(model)] == [8, 1, 1, 1, 1]
    assert len({shape[1:] for shape in crops(model)}) == 1
    left, top, right, bottom = values[-1]["closer_view"]
    assert 0 < left < right < 1 and 0 < top < bottom < 1


def test_a_window_never_mixes_two_views_when_people_move():
    moved = tuple(np.add(LEFT, (600, 0, 600, 0))), tuple(np.add(RIGHT, (600, 0, 600, 0)))
    model = closer(lambda n: moved if n >= 8 else (LEFT, RIGHT))
    for number in range(16):
        value = feed(model, [number])[0]
        if value:
            assert len({s.crop for s in model.frames}) == 1
    assert value["closer_view"][0] > 0.5


def test_a_gap_or_a_turned_phone_starts_again():
    model = closer(lambda _: (LEFT, RIGHT))
    feed(model, range(8))
    assert model.held
    assert feed(model, [20]) == [None] and len(model.frames) == 1 and model.held is None
    assert model.observe(np.zeros((1280, 720, 3), np.uint8), 5.25) is None and len(model.frames) == 1
    with pytest.raises(ValueError, match="increasing"):
        model.observe(np.zeros((1280, 720, 3), np.uint8), 5.25)


def test_two_cameras_keep_separate_views():
    model = closer(lambda _: (LEFT, RIGHT))
    first, second = model.fork(), model.fork()
    feed(first, range(8))
    assert first.held and second.held is None and not second.frames and not model.frames


@pytest.mark.parametrize(("switch", "expected"), [(True, "people.pt"), (False, "")])
def test_the_switch_decides_whether_people_are_looked_for(monkeypatch, switch, expected):
    chosen = []
    monkeypatch.setattr(learned_exchange, "LearnedExchange", lambda *args: chosen.append(args))
    config = SimpleNamespace(learned_exchange_model="exchange", person_model="people.pt", closer_view=switch)
    exchange_adapter.create_exchange(config)
    assert chosen == [("exchange", expected)]


def test_alerts_say_where_the_model_looked(monkeypatch):
    monkeypatch.setattr(learned_exchange, "verify_installation", lambda _: {"name": "fixture"})
    monkeypatch.setattr(closer_view, "CloserExchange", lambda *_: closer(lambda _: (LEFT, RIGHT)))
    adapter = learned_exchange.LearnedExchange("fixture", "people.pt")
    tracker = adapter.new_tracker()
    assert tracker.model.one_view and not adapter.model.one_view
    for n in range(8):
        events, _ = adapter.frame(np.full((720, 1280, 3), n, np.uint8), n / 4, tracker)
    assert events[0]["closer_view"] == [0.0625, 0.2056, 0.2969, 0.6417]
