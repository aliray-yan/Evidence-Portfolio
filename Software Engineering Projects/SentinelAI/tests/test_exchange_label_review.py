import json

import pytest

from training import exchange_label_review as review


@pytest.fixture
def sample(tmp_path, monkeypatch):
    pack = tmp_path / "package"
    pack.mkdir()
    index = tmp_path / "index.json"
    crop = [10, 20, 90, 80]
    key = "view-01"
    indices = list(range(0, 60, 8))
    index.write_text(json.dumps({key: {"source": "test-recording", "crop": crop, "frames": indices}}))
    monkeypatch.setattr(review, "INDEX", index)
    monkeypatch.setattr(review, "PACK", pack)
    frames = []
    marks = {}
    for offset, i in enumerate(indices):
        image = pack / f"{key}-{i}.png"
        image.write_bytes(bytes([i]))
        frames.append({"index": i, "image": image.name, "sha256": review.digest(image)})
        marks[str(i)] = {"state": "holder_A" if offset < 4 else "holder_B", "box": [2, 3, 12, 13]}
    clips = [{"id": key, "height": 60, "width": 80, "frames": frames}]
    checksum = review.digest(index)
    manifest = {"clips": clips, "mapping_sha256": checksum, "package": review.package_id(clips, checksum)}
    (pack / "manifest.json").write_text(json.dumps(manifest))
    document = {"format": 1, "package": manifest["package"], "reviews": {key: {"outcome": "transfer", "frames": marks}}}
    return document, manifest


def test_import_uses_original_pixel_coordinates_and_is_repeatable(sample, tmp_path):
    doc, _ = sample
    path = tmp_path / "review.json"
    path.write_text(json.dumps(doc))
    result = review.accept(path)
    assert review.accept(path) == result
    (record,) = json.loads(result.read_text())["records"]
    assert record["recording"] == "test-recording"
    assert record["frames"][0] == {"index": 0, "state": "holder_A", "box": [12, 23, 22, 33]}


@pytest.mark.parametrize("change", ["mapping", "image", "manifest"])
def test_import_rejects_stale_source_mapping_or_images(sample, tmp_path, change):
    doc, manifest = sample
    path = tmp_path / "review.json"
    path.write_text(json.dumps(doc))
    if change == "mapping":
        review.INDEX.write_text("{}")
    elif change == "image":
        (review.PACK / manifest["clips"][0]["frames"][0]["image"]).write_bytes(b"changed")
    else:
        manifest["clips"][0]["width"] += 1
        (review.PACK / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="changed"):
        review.accept(path)
    assert not (review.PACK / "completed").exists()


@pytest.mark.parametrize("outcome", ["no_visible_transfer", "indeterminate"])
def test_uncertain_or_absent_object_needs_no_invented_box(sample, outcome):
    doc, manifest = sample
    row = doc["reviews"]["view-01"]
    row["outcome"] = outcome
    for mark in row["frames"].values():
        mark.update(state="item_unseen", box=None)
    review.validate(doc, manifest)


@pytest.mark.parametrize(
    "problem", ["reverse", "missing_frame", "unexpected_window", "bad_box", "unseen_box", "missing_box", "empty", "version", "wrong_pack"]
)
def test_rejects_unsupported_or_incomplete_review(sample, problem):
    doc, manifest = sample
    row = doc["reviews"]["view-01"]
    marks = row["frames"]
    if problem == "reverse":
        for mark in marks.values():
            mark["state"] = "holder_B" if mark["state"] == "holder_A" else "holder_A"
    elif problem == "missing_frame":
        del marks["0"]
    elif problem == "unexpected_window":
        doc["reviews"]["extra"] = row
    elif problem == "bad_box":
        marks["0"]["box"][2] = 81
    elif problem == "unseen_box":
        marks["0"]["state"] = "item_unseen"
    elif problem == "missing_box":
        del marks["0"]["box"]
    elif problem == "empty":
        doc = []
    elif problem == "version":
        doc["format"] = True
    elif problem == "wrong_pack":
        doc["package"] = "another export"
    with pytest.raises(ValueError):
        review.validate(doc, manifest)
