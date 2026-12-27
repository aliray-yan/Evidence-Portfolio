import io
import json
import time
from types import SimpleNamespace
import numpy as np
import pytest
from backend.stream_timing import clip_tensor, rtp_delta, PacketRing
from backend.stream_analysis import StreamAnalysis, camera_size_allowed


def test_sampling_and_clock_wrap():
    assert rtp_delta(100, 2**32 - 96) == 196
    frames = [
        {"seconds": i / 15, "rtp": (2**32 - 100 + i * 6000) % 2**32, "rgb": np.full((128, 171, 3), i, dtype=np.uint8)} for i in range(75)
    ]
    tensor, samples, error = clip_tensor(frames, 0, 5)
    assert tensor.shape == (3, 16, 112, 112) and tensor.flags.c_contiguous
    expected = np.linspace(0, 74, 16).round().astype(int)
    assert samples == [frames[i]["rtp"] for i in expected]
    assert error <= 1 / 30 + 0.001
    with pytest.raises(ValueError):
        clip_tensor(frames[:14], 0, 5)
    with pytest.raises(ValueError):
        clip_tensor(frames[:20] + frames[40:], 0, 5)
    with pytest.raises(ValueError):
        clip_tensor(frames[20:], 0, 5)
    with pytest.raises(ValueError):
        clip_tensor(frames[:-10], 0, 5)
    with pytest.raises(ValueError):
        clip_tensor(frames, 0, 1)


def test_ring_is_bounded_by_time_and_memory():
    ring = PacketRing(max_bytes=10, max_seconds=2)
    for i in range(10):
        ring.append({"data": b"abcd", "received": i})
    assert ring.bytes == 8 and len(ring.items) == 2
    ring.append({"data": b"a", "received": 20})
    assert ring.bytes == 1 and len(ring.items) == 1
    ring.clear()
    assert ring.bytes == 0


@pytest.mark.parametrize("fps", [10, 15, 24, 30])
def test_deferred_fight_rgb_matches_eager_pixels_and_timestamps(fps):
    from backend.stream_timing import FightFrameWindow

    rng = np.random.default_rng(fps)
    # Late first frame, jitter, variable last frame and a high source clock.
    timestamps = 120.04 + np.arange(5 * fps) / fps + rng.uniform(-0.008, 0.008, 5 * fps)
    timestamps = timestamps[timestamps < 125]

    def pixels(index):
        return np.full((128, 171, 3), index, dtype=np.uint8)

    window = FightFrameWindow(125, pixels)
    eager = []
    for i, stamp in enumerate(timestamps):
        rtp = round(stamp * 90000)
        window.append(stamp, rtp, i)
        eager.append(dict(seconds=stamp, rtp=rtp, rgb=pixels(i)))
    retained = window.finish()
    assert sum("rgb" in r for r in retained) < len(eager)
    expected, ids, error = clip_tensor(eager, 120, 125)
    actual, selected, actual_error = clip_tensor(retained, 120, 125)
    assert np.array_equal(expected, actual) and ids == selected and actual_error == error
    with pytest.raises(ValueError, match="discontinuous"):
        clip_tensor([r for r in retained if not 121 < r["seconds"] < 122], 120, 125)


def test_actual_original_h264_can_be_replayed_without_inference(tmp_path):
    import av
    from backend.pipeline import run_ffmpeg

    path = tmp_path / "source.h264"
    run_ffmpeg(
        [
            "-f",
            "lavfi",
            "-i",
            "testsrc2=size=320x240:rate=15",
            "-t",
            "6",
            "-c:v",
            "libx264",
            "-preset",
            "ultrafast",
            "-tune",
            "zerolatency",
            "-g",
            "15",
            "-f",
            "h264",
            str(path),
        ]
    )
    ring = PacketRing()
    origin = time.time() - 6
    with av.open(str(path)) as container:
        for i, p in enumerate(container.demux(video=0)):
            if not p.size:
                continue
            ring.append(
                {
                    "data": bytes(p),
                    "kind": "video",
                    "received": origin + i / 15,
                    "ntp": origin + i / 15,
                    "rtp": i * 6000,
                    "key": p.is_keyframe,
                    "config": container.streams.video[0].codec_context.extradata or b"",
                    "width": 320,
                    "height": 240,
                }
            )
    audio = tmp_path / "microphone.ogg"
    run_ffmpeg(["-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000", "-t", "6", "-c:a", "libopus", str(audio)])
    with av.open(str(audio)) as container:
        for p in container.demux(audio=0):
            if not p.size or p.pts is None or p.pts < 0:
                continue
            stamp = origin + float(p.pts * p.time_base)
            ring.append({"data": bytes(p), "kind": "audio", "received": stamp, "ntp": stamp, "rtp": p.pts, "channels": 1})
    data, meta = ring.replay(96000, 420000)
    assert meta["start_rtp"] <= 96000 and meta["duration"] >= 3.6
    with av.open(io.BytesIO(data)) as replay:
        frames = list(replay.decode(video=0))
        assert len(frames) > 50 and frames[0].width == 320 and frames[0].height == 240
    assert meta["audio"]
    with av.open(io.BytesIO(data)) as replay:
        samples = list(replay.decode(audio=0))
        assert sum(f.samples for f in samples) > 3 * 48000


def test_encrypted_results_require_reviewer_and_preserve_audit(application, login):
    owner, reviewer = login("citizen"), login("supervisor")
    # End only this test account's older sessions in the shared fixture.
    with application.state.db.transaction() as con:
        con.execute("UPDATE live_sessions SET status='ended' WHERE owner_id='demo-citizen'")
    ident = owner.post("/api/live", json={"title": "Stream privacy verification", "consent": True}).json()["id"]
    engine = application.state.streaming
    reader = StreamAnalysis(engine, ident, {"id": "demo-citizen"})
    result = reader.result("violence", {"flagged": True, "start_rtp": 10, "end_rtp": 20, "detail": "sensitive fixture phrase"})
    with engine.db.connect() as con:
        assert "sensitive fixture phrase" not in con.execute("SELECT payload FROM live_results WHERE id=?", (result,)).fetchone()[0]
    assert owner.get(f"/api/live/{ident}/results").status_code == 403
    assert reviewer.get(f"/api/live/{ident}/results").json()["items"][0]["id"] == result
    assert owner.get(f"/api/live/{ident}/results/{result}/replay").status_code == 403
    assert reviewer.get(f"/api/live/{ident}/results/{result}/replay").status_code == 410
    with engine.db.connect() as con:
        assert engine.db.verify_audit(con)["valid"]


def test_queue_replaces_whole_windows_instead_of_accumulating(application):
    reader = StreamAnalysis(application.state.streaming, "unused", {"id": "demo-citizen"})
    for i in range(4):
        reader.enqueue(reader.vision_queue, {"window": i}, "skipped_video_windows")
    assert reader.vision_queue.qsize() == 1 and reader.vision_queue.get()["window"] == 3
    assert reader.snapshot()["skipped_video_windows"] == 3


def test_reviewer_selected_interval_has_provenance_but_no_model_finding(application, login, monkeypatch, tmp_path):
    owner, reviewer = login("citizen"), login("supervisor")
    engine = application.state.streaming
    with engine.db.transaction() as con:
        con.execute("UPDATE live_sessions SET status='ended' WHERE owner_id='demo-citizen'")
    ident = owner.post("/api/live", json={"title": "Manual interval review", "consent": True, "test_recording": True}).json()["id"]
    reader = StreamAnalysis(engine, ident, {"id": "demo-citizen"})
    reader.video_origin = 2**32 - 90000
    reader.state["last_video_seconds"] = 88
    monkeypatch.setitem(engine.readers, ident, reader)
    calls = []
    from backend.pipeline import run_ffmpeg

    fixture = tmp_path / "selected.mp4"
    run_ffmpeg(["-f", "lavfi", "-i", "color=size=64x64:rate=4", "-t", "2.5", "-an", "-c:v", "libx264", str(fixture)])
    media = fixture.read_bytes()

    def replay(start, end):
        calls.append((start, end))
        return media, {
            "clock": 90000,
            "start_rtp": start - 45000,
            "end_rtp": end,
            "requested_start_rtp": start,
            "audio": False,
            "duration": 2.5,
        }

    monkeypatch.setattr(reader.ring, "replay", replay)
    params = dict(epoch=reader.epoch, start_ms=80000, end_ms=82000)
    route = f"/api/live/{ident}/interval/"
    for who, action, status in [(owner, "replay", 403), (owner, "preserve", 403)]:
        send = who.get if action == "replay" else who.post
        assert send(route + action, params=params).status_code == status
    for update, status in [
        ({"epoch": "older-clock"}, 410),
        ({"start_ms": 10000, "end_ms": 12000}, 410),
        ({"end_ms": 90000}, 422),
        ({"start_ms": 88000, "end_ms": 89000}, 410),
        ({"end_ms": 80010}, 422),
    ]:
        assert reviewer.get(route + "replay", params=params | update).status_code == status
    response = reviewer.get(route + "replay", params=params)
    assert response.content == media and response.headers["cache-control"] == "no-store"
    assert response.headers["x-replay-offset-ms"] == "500"
    assert calls == [(79 * 90000, 81 * 90000)]
    saved = reviewer.post(route + "preserve", params=params)
    assert saved.status_code == 201, saved.text
    case = saved.json()["id"]
    repeat = reviewer.post(route + "preserve", params=params)
    assert repeat.json() == {"id": case, "duplicate": True} and len(calls) == 2
    assert reviewer.get(f"/api/live/{ident}/results").json()["items"] == []
    with engine.db.transaction() as con:
        entry = con.execute("SELECT id,payload FROM live_results WHERE case_id=?", (case,)).fetchone()
        assert "human_interval_selection" not in entry["payload"]
        assert con.execute("SELECT COUNT(*) FROM notes WHERE case_id=?", (case,)).fetchone()[0] == 1
        assert con.execute("SELECT COUNT(*) FROM audit WHERE action='stream.interval_preserved' AND resource=?", (case,)).fetchone()[0] == 1
        con.execute("UPDATE live_sessions SET status='ended' WHERE id=?", (ident,))
    assert reviewer.get(route + "replay", params=params).status_code == 410
    assert reviewer.get(f"/api/live/{ident}/results/{entry['id']}/replay").status_code == 404
    assert reviewer.get(f"/api/live/{ident}").json()["preserved_cases"][0]["id"] == case


def test_replay_expires_even_when_camera_stops():
    ring = PacketRing(max_seconds=60)
    ring.append({"data": b"packet", "received": 100})
    ring.expire(at=161)
    assert not ring.items and ring.bytes == 0


def test_live_has_no_audio_analysis_lane(application):
    reader = StreamAnalysis(application.state.streaming, "unused", {"id": "demo-citizen"})
    assert not hasattr(reader, "speech") and not hasattr(reader, "audio_queue")
    assert "speech" not in reader.snapshot()
    assert reader.exchange_queue.maxsize == 1


def test_exchange_latency_is_bounded_and_informs_buffer_without_waiting_playback(application):
    reader = StreamAnalysis(application.state.streaming, "unused", {"id": "demo-citizen"})
    assert reader.exchange_latencies.maxlen == 120 and reader.exchange_inferences.maxlen == 120
    reader.exchange_latencies.extend([0.4] * 120)
    reader.exchange_inferences.extend([0.2] * 120)
    state = reader.snapshot()
    assert state["exchange_latency_p95_seconds"] == 0.4
    assert state["exchange_inference_p95_seconds"] == 0.2
    assert state["recommended_buffer_ms"] == 2000
    reader.exchange_latencies.extend([8.0] * 120)
    assert reader.snapshot()["recommended_buffer_ms"] == 4000


def test_exchange_worker_skips_expired_sample_and_scores_next_fresh_sample(application, monkeypatch):
    import queue

    reader = StreamAnalysis(application.state.streaming, "unused", {"id": "demo-citizen"})
    reader.exchange_queue = queue.Queue(2)
    observed = []

    def score(rgb, seconds, tracker, rtp):
        observed.append(rtp)
        reader.stop_event.set()
        return [], {"status": "warming_up"}

    monkeypatch.setattr(reader.processor, "exchange", SimpleNamespace(frame=score))
    now_mono = time.monotonic()
    for rtp, age in [(100, 10), (200, 0)]:
        reader.exchange_queue.put({"rgb": None, "seconds": rtp / 90000, "rtp": rtp, "received": now_mono - age})
    reader.exchange()
    assert observed == [200]
    state = reader.snapshot()
    assert state["expired_exchange_frames"] == state["skipped_exchange_frames"] == 1
    assert state["exchange_frames"] == 1


def live_reader(application, score):
    """A running reader whose camera sent one full five-second window, with the punches at its end."""
    import torch

    reader = StreamAnalysis(application.state.streaming, "stopped_session", {"id": "demo-citizen"})
    model = SimpleNamespace(model=score, manifest={"threshold": 0.92, "version": "fixture", "sha256": ""}, runtime="fixture")
    reader.load_vision = lambda: model
    frames = [{"seconds": i / 15, "rtp": i * 6000, "rgb": np.zeros((128, 171, 3), np.uint8)} for i in range(75)]
    reader.vision_queue.put({"frames": frames, "turn": 0, "start": 0, "end": 5, "completed_at": time.monotonic()})
    return reader, torch.tensor([[-9.0, 9.0]])


def test_a_window_received_before_stop_still_raises_its_alert(application):
    import threading

    checking, stopped = threading.Event(), threading.Event()

    def score(_):
        checking.set()
        assert stopped.wait(5)
        return fight

    reader, fight = live_reader(application, score)
    saved, coverage = [], []
    reader.engine = SimpleNamespace(
        config=reader.engine.config,
        storage=SimpleNamespace(cipher=SimpleNamespace(encrypt=lambda data: saved.append(json.loads(data)) or b"")),
        db=application.state.db,
    )
    reader.record_coverage = lambda: coverage.append(reader.state["video_windows"])
    with application.state.db.transaction() as con:
        con.execute(
            "INSERT OR IGNORE INTO live_sessions(id,owner_id,title,created_at,last_seen_at,status) VALUES ('stopped_session','demo-citizen','Stopped','x','x','ended')"
        )
    reader.receive = lambda: reader.stop_event.wait(5)
    reader.exchange = lambda: None
    reader.processor.prewarm_live = lambda: None
    reader.start()
    assert checking.wait(5)
    reader.stop()
    stopped.set()
    for _ in range(100):
        if coverage:
            break
        time.sleep(0.05)
    assert [(r["kind"], r["flagged"]) for r in saved] == [("violence", True)]
    assert coverage == [1]


def test_server_shutdown_does_not_wait_for_unfinished_windows(application):
    reader, _ = live_reader(application, lambda _: None)
    reader.stop(finish=False)
    reader.vision()
    assert reader.state["video_windows"] == 0 and reader.result("violence", {}) is None


def test_learned_queue_preserves_contiguous_evidence_during_overload(application):
    from types import SimpleNamespace
    from dataclasses import replace

    engine = SimpleNamespace(
        processor=application.state.streaming.processor, config=replace(application.state.config, learned_exchange_model="unit-fixture")
    )
    reader = StreamAnalysis(engine, "unused", {"id": "demo-citizen"})
    queue = reader.exchange_queue

    def offer(i):
        if reader.admit_exchange():
            reader.enqueue(queue, i, "skipped_exchange_frames")

    for i in range(10):
        offer(i)
    assert [queue.get() for _ in range(4)] == list(range(4))
    offer(10)
    assert [queue.get() for _ in range(4)] == list(range(4, 8))
    for i in range(11, 19):
        offer(i)
    assert [queue.get() for _ in range(8)] == list(range(11, 19))
    assert reader.snapshot()["skipped_exchange_frames"] == 3
    assert reader.snapshot()["exchange_queue_capacity"] == 8


def test_full_queue_declines_samples_before_rgb_conversion(application):
    from dataclasses import replace

    engine = SimpleNamespace(
        processor=application.state.streaming.processor, config=replace(application.state.config, learned_exchange_model="fixture")
    )
    reader = StreamAnalysis(engine, "test", {"id": "demo-citizen"})
    for index in range(8):
        assert reader.admit_exchange()
        reader.exchange_queue.put_nowait(index)
    assert not reader.admit_exchange()
    assert [reader.exchange_queue.get_nowait() for _ in range(8)] == list(range(8))
    assert reader.admit_exchange()
    assert reader.snapshot()["exchange_queue_capacity"] == 8


def test_transport_role_boundaries_and_logout_revoke_leases(application, login, monkeypatch):
    from backend.security import token_hash

    engine = application.state.streaming
    monkeypatch.setattr(type(engine), "available", property(lambda self: True))
    owner, reviewer, other = login("citizen"), login("supervisor"), login("officer")
    with engine.db.transaction() as con:
        con.execute("UPDATE live_sessions SET status='ended' WHERE owner_id='demo-citizen'")
    ident = owner.post("/api/live", json={"title": "Transport permission fixture", "consent": True}).json()["id"]
    assert owner.post(f"/api/live/{ident}/transport/view", content="v=0\r\n").status_code == 403
    assert reviewer.post(f"/api/live/{ident}/transport/publish", content="v=0\r\n").status_code == 403
    assert other.post(f"/api/live/{ident}/transport/publish", content="v=0\r\n").status_code == 404
    assert reviewer.post(f"/api/live/{ident}/transport/view", content="not an SDP").status_code == 415
    engine.leases["test-lease"] = {
        "session_id": ident,
        "direction": "view",
        "actor": "demo-supervisor",
        "token": token_hash(reviewer.cookies.get("sentinel_session")),
        "seen": time.monotonic(),
        "location": "",
    }
    assert owner.post(f"/api/live/{ident}/connections/test-lease/heartbeat").status_code == 404
    assert reviewer.post(f"/api/live/{ident}/connections/test-lease/heartbeat").status_code == 200
    reviewer.post("/api/auth/logout")
    engine.sweep()
    assert "test-lease" not in engine.leases


def test_camera_size_limit_ignores_how_the_phone_is_held():
    assert camera_size_allowed(1280, 720) and camera_size_allowed(720, 1280)
    assert not camera_size_allowed(1920, 1080) and not camera_size_allowed(1080, 1080)


def test_checked_share_of_a_live_session_is_kept_after_it_ends(application):
    reader = StreamAnalysis(application.state.streaming, "live_coverage_test", {"id": "demo-citizen"})
    reader.state.update(
        last_video_seconds=39.0,
        video_windows=7,
        exchange_coverage={
            "completed_windows": 12,
            "scored_source_seconds": 21.5,
            "highest_window": {"score": 0.41, "start": 3.0, "end": 4.75},
        },
    )
    reader.stop()
    reader.stop()
    with application.state.db.connect() as con:
        rows = con.execute("SELECT metadata FROM audit WHERE action='stream.coverage' AND resource='live_coverage_test'").fetchall()
    assert len(rows) == 1
    saved = json.loads(rows[0]["metadata"])
    assert saved["video_seconds"] == 39.0 and saved["fight_windows"] == 7 and saved["exchange_seconds"] == 21.5
    assert saved["exchange_highest_window"]["score"] == 0.41
