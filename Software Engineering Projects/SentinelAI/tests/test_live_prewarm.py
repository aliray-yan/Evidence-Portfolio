"""Live classifiers load once, before video, and a failure stays retryable."""

from types import SimpleNamespace

from backend.pipeline import Processor


def processor(monkeypatch, **models):
    loads = []
    config = SimpleNamespace(violence_model="fight", learned_exchange_model="exchange", person_model="people", **models)

    class Fight:
        def __init__(self, directory):
            loads.append(directory)

    monkeypatch.setattr("backend.vision.LocalViolence", Fight)
    monkeypatch.setattr("backend.people.PeopleFinder", lambda model: loads.append(model) or object())
    monkeypatch.setattr("backend.pipeline.create_exchange", lambda c: loads.append("exchange") or object())
    monkeypatch.setattr("backend.retrieval.SearchService", lambda *a: None)
    return Processor(None, None, config), loads


def wait(p):
    if p.prewarm_thread:
        p.prewarm_thread.join(5)
        assert not p.prewarm_thread.is_alive()


def test_models_load_once_with_exchange_first(monkeypatch):
    p, loads = processor(monkeypatch)
    p.prewarm_live()
    wait(p)
    p.prewarm_live()
    wait(p)
    # Boxes are only an aid, so the detectors that raise findings are ready first.
    assert loads == ["exchange", "fight", "people"] and None not in (p.exchange, p.vision, p.people)


def test_the_pose_model_is_ready_before_the_first_picture(monkeypatch):
    p, loads = processor(monkeypatch, pose_model="pose")
    monkeypatch.setattr("backend.picture_direction.PosePoints", lambda model: loads.append(model) or object())
    p.prewarm_live()
    wait(p)
    p.prewarm_live()
    wait(p)
    assert loads == ["exchange", "pose", "fight", "people"] and p.pose_points


def test_unconfigured_models_start_no_work(monkeypatch):
    p, loads = processor(monkeypatch)
    p.config.violence_model = p.config.learned_exchange_model = p.config.person_model = ""
    p.prewarm_live()
    assert p.prewarm_thread is None and not loads


def test_one_failed_model_does_not_block_the_other_and_can_retry(monkeypatch):
    p, loads = processor(monkeypatch)

    def broken(config):
        raise OSError("missing")

    monkeypatch.setattr("backend.pipeline.create_exchange", broken)
    p.prewarm_live()
    wait(p)
    assert p.exchange is None and p.vision is not None
    monkeypatch.setattr("backend.pipeline.create_exchange", lambda c: "loaded")
    p.prewarm_live()
    wait(p)
    assert p.exchange == "loaded" and loads == ["fight", "people"]
