import numpy as np

from training.automatic_exchange_items import exchanges, person_ids, search_areas


def person(x, hand_x):
    pts = np.zeros((17, 3))
    pts[9] = [hand_x, 50, 0.95]
    return dict(box=[x, 0, x + 50, 100], conf=0.9, points=pts.tolist())


def sample(x, near_a, near_b, reverse=False):
    people = [person(0, near_a), person(50, near_b)]
    hist = [1.0] + [0.0] * 31
    return dict(people=people[::-1] if reverse else people, objects=[dict(box=[x - 6, 44, x + 6, 56], score=0.8, appearance=hist)])


def test_transfer_requires_a_moving_item_and_persistent_distinct_holders():
    frames = [sample(30, 30, 73), sample(38, 39, 73, True), sample(47, 15, 48), sample(56, 15, 56, True)]
    events, two = exchanges(frames)
    assert two
    assert [v["frame"] for v in events[0]] == [0, 1, 2, 3]
    for f in frames:
        f["objects"] = []
    assert exchanges(frames) == ([], True)


def test_stationary_object_and_person_id_reset_do_not_establish_an_exchange():
    assert not exchanges([sample(35, 35, 73), sample(35, 35, 73), sample(35, 0, 35), sample(35, 0, 35)])[0]
    frames = [sample(30, 30, 75), sample(35, 36, 75), sample(43, 0, 43), sample(50, 0, 50)]
    frames[1]["people"] = frames[1]["people"][:1]
    assert not exchanges(frames)[0]
    assert person_ids([], [(1, person(0, 5))], 2) == ([], 2)


def test_wrist_crops_are_bounded_even_at_an_image_edge():
    crops = search_areas([person(0, 0), person(50, 80), person(0, 2)], (108, 200, 3))
    assert crops[0] == [0, 0, 200, 108]
    assert len(crops) <= 5
    assert all(0 <= x < r <= 200 and 0 <= y < b <= 108 for x, y, r, b in crops)
