# Continuous camera streaming

Updated 14 November 2026. This extends the existing application; Capture & upload still supports finished videos. Live cameras publishes one continuous camera-only video stream, with independent playback and analysis. This is a browser application, not a native Android background service.

## Start and test

On a fresh Windows checkout, use the project Python environment:

```powershell
python -m pip install -r requirements.txt -r requirements-vision.txt -r requirements-ai.txt -r requirements-exchange.txt -r requirements-streaming.txt
python -m backend.setup_streaming --bridge
npm.cmd run build
```

The installer pins and verifies the official MediaMTX v1.21.3 Windows archive and installs a local Go toolchain to build the small RTP adapter. Models are separate: follow LOCAL_AI.md and the Kaggle bundle instructions. Missing models are shown as unavailable. There are no inference-time model downloads or cloud video transfers.

1. Start the existing private HTTPS test server with `start-mobile-test.cmd`. Use the same server URL on phone and desktop; the prepared URL is `https://192.168.1.9:8443` while that Wi-Fi address and certificate remain valid.
2. On Android Chrome, sign in with the uploader account, open **Live cameras**, enter a neutral title, declare a staged test and confirm consent. Choose **Create camera session**, then **Start camera**. Keep the page visible and phone unlocked.
3. On the desktop, sign in as the reviewer, open **Live cameras** and the same session. The authorized clear feed connects automatically. Microphone access is disabled.
4. Start with a 2.5-second viewing target. The slider permits 0–4 seconds. Compare it with the observed receiver-buffer measurement; the browser controls the actual delay. Playback never slows down or waits for AI.
5. Inspect **Analysis coverage** and **Timestamped findings**. A score below the model threshold is not proof of safety. An earlier finding must not label the current video. Choose **Replay interval** while it is retained, or **Preserve for review** to create a case through the existing encrypted evidence/privacy workflow.
6. End the session. Queued ordinary uploads resume; preserved intervals can be investigated, annotated and reviewed in the existing case workspace.

The phone owner sees their own local camera. Only supervisors/admins can receive the clear remote feed, visual findings and replay. Stream establishment, sensitive result access, replay, preservation and closure are audited. Existing-recording upload and physical short camera submission have already been verified; physical Android **continuous WebRTC** and interrupted-Wi-Fi behavior still need a separate test.

## Architecture and timestamps

Phone H.264 video → WebRTC/WHIP → private MediaMTX → WebRTC/WHEP viewer. A loopback RTSP reader consumes the same original source in parallel. The small Go adapter depacketizes H.264 and Opus and forwards original RTP timestamps, SSRC, RTCP-derived NTP, receive time and gap counters to Python. Python decodes in memory and submits bounded windows to the installed models. No completed recording is required to play or analyze the live stream.

The source video clock is 90 kHz, with explicit 32-bit wraparound handling. MediaMTX preserves the source H.264 RTP timestamp when forwarding WebRTC. The viewer obtains the displayed frame's RTP timestamp through `requestVideoFrameCallback`. Clock epochs isolate reconnects. If frame timestamp metadata is unavailable, frame overlays are disabled instead of guessed. Arrival time is retained separately from source time, so an on-time result does not become mislabeled as late simply because the viewer advances.

Audio packets from legacy clients are ignored; no ASR, speaker/sound analysis, phrase matching or audiovisual classification runs. Samples retain source video frame timestamps. The selected [learned exchange model](LEARNED_EXCHANGE_INTEGRATION.md) compares eight consecutive samples at 4 Hz and supplies window scores without action boxes. The earlier [geometric baseline](VISION_ONLY.md) remains a fallback only when no learned model is explicitly configured. An invalid learned selection fails visibly. The learned model detected new handovers but also falsely flagged a chess-handshake clip; see [fresh validation](FRESH_EXCHANGE_VALIDATION.md).

## Model contract and overload policy

- R3D-18 consumes 16 uniform RGB samples spanning five seconds, with the Kaggle resize/crop/normalization contract. Incomplete boundaries, large timing gaps or insufficient frames yield no score. The model's threshold and checksum travel with each result.
- R3D-18 produces a **clip score**, not spatial boxes or an exact action frame. No bounding boxes are fabricated. The frontend's box interface accepts only genuine normalized coordinates tied to an exact source frame; no spatial violence detector is active. Since 23 December 2026 a fight alert also carries a still from the middle of its window with YOLO26n person boxes. They show where people were, not who fought.
- Experimental person/hand/rectangular-patch analysis samples 2 fps. Before/contact/after observations are required. Gaps over 0.8 seconds reset an incomplete transfer hypothesis. Returned boxes are actual proposals tied to sampled frames, not currency or violence localization. Ordinary document transfers can satisfy the same geometry. Confidence is labeled heuristic support.
- The selected native DINOv2/GRU model instead samples 4 Hz, retains eight consecutive frames, and resets incomplete history on a source-time gap over 0.4 seconds. It reports uncalibrated model scores and actual sampled timestamps, with no spatial/currency/intent claim. The rail shows completed temporal windows, history resets and recent exchange result delay. A reset reduces coverage; it is not a negative prediction.
- Violence and the geometric baseline each retain one pending item. The learned exchange queue holds eight samples. When it fills, new arrivals count as skipped until the worker drains the existing burst. Before scoring an exchange sample, the worker checks its age after loading the model and acquiring the inference lock. Samples waiting longer than six seconds expire. The dashboard shows these expirations, skipped samples, and unique seconds covered by scored windows. Late results retain their original source timestamps.
- Creating a live session loads the exchange and fight models in the background, one after the other. Loading took about 18 seconds in total on the development laptop, so a camera started immediately after the first session of a server run still loses its first seconds. Later sessions reuse the loaded models. A failed early load is retried and reported by the analysis worker.
- Each fight window also keeps small gray pictures, about ten a second, to measure whether the whole picture moved fast. A marked window adds a note to the finding; it never changes the score or hides an alert. A failed measurement adds nothing.
- The fight model runs on the CPU by default. `SENTINEL_FIGHT_GPU=1` uses a verified full-precision OpenVINO conversion on an Intel integrated GPU, prepared with `python -m sentinel_ml.fight_gpu <bundle> <videos...>`. Loading checks the source weights, artifact hashes, library version, device and a stored CPU reference. A failed check or a failed inference returns to the CPU model with the same weights. Results record the runtime that was used.
- The handover encoder runs on the integrated GPU when a verified conversion is installed (`python -m sentinel_ml.exchange_gpu <bundle> <videos...>`), with the same checks and CPU fallback. `SENTINEL_EXCHANGE_GPU=0` keeps it on the CPU.
- The person finder behind the closer view runs as a verified OpenVINO conversion on the CPU when one is installed (`python -m backend.people_runtime <model> <videos...>`). Other picture shapes than 16:9 and any failure use the original network. `SENTINEL_PEOPLE_RUNTIME=0` turns it off.
- Low free memory reduces coverage. Close development tools and other large programs before a demonstration, and keep at least 1.5 GB free.
- The adapter caps its queue at 256 encoded units and 8 MiB. The replay ring caps both age (60 seconds) and compressed size (24 MiB). Decode windows and frontend result history are bounded. Replay may expire sooner due to byte limits; no hidden infinite recording is kept.
- Two cameras may stream at once, each in its own session with one publisher and three reviewer connections. They share the models strictly in turn, so each camera is checked less often than one alone; [measurements](LIVE_VERIFICATION.md#27-december-2026). The default camera target is 640 × 360 at 15 fps, with a 1280 × 720 limit. New ordinary processing jobs wait while any camera is live; already-running jobs can finish.

Five seconds of temporal context already exceeds a 2.5-second viewing buffer for the first frame in a violence window. A two-second inference does **not** mean a two-second event-to-result delay. Learned exchange windows need approximately 1.75 seconds between their first and last samples, plus computation; temporal rules also require before/contact/after observations. Buffer recommendations consider both measured analysis lanes and remain capped at four seconds. Late alerts and replay are necessary, even when the models keep up on average.

## Replay, privacy and persistence

Replay remuxes original encoded packets into an in-memory MP4, starting at the preceding keyframe. Current sessions contain video only; audio is not stored in the live ring. This does not re-encode or blur the original. It is restricted to authorized reviewers, expires, and is audited. The clear live access and short rolling buffer are explicitly disclosed in recording consent, as requested for this demonstration.

Finding payloads, including source snapshots, are encrypted before SQLite persistence. Audit records contain identifiers, not quotations. Explicit preservation sends the retained interval into the existing encrypted case workflow; default stored review derivatives remain blurred. Preserve is idempotent per finding. Original exchange findings are mapped onto the keyframe-aligned case timeline and retained even if reanalysis differs. Preserved clear snapshot/provenance access remains reviewer-only. Stopping a session does not retroactively preserve every moment. Retention handles live results; backups/secrets and SQLite metadata still need host-volume encryption for deployment.

Browser session, role and connection leases are rechecked. Missing heartbeats expire within 15 seconds. Logout/role revocation closes access; inability to confirm revocation shuts down the streaming process. MediaMTX HTTP signaling, control and RTSP bind to loopback; the application proxies only authorized WHIP/WHEP offers. ICE/SRTP media listens on a local UDP port. There is no public tunnel, TURN relay, automatic emergency call or dispatch integration.

## Measurements and reproducible tests

The actual-model sustained test is opt-in, uses an isolated database, a generated pattern or an explicitly selected attributed stock clip with no microphone, and never inherits a cloud key:

```powershell
$env:SENTINEL_STREAM_BENCH='1'
$env:SENTINEL_BENCH_OUTPUT='.local/live-benchmark/new-measurement'
# Optional: exercise positive transfers with the existing licensed stock control.
$env:SENTINEL_BENCH_VIDEO='.local/visual-exchange-evaluation/cash.mp4'
$env:SENTINEL_BENCH_EXPECT_TRANSFER='1'
npx.cmd playwright test e2e/live-benchmark.spec.ts
Remove-Item Env:SENTINEL_STREAM_BENCH
Remove-Item Env:SENTINEL_BENCH_OUTPUT,Env:SENTINEL_BENCH_VIDEO,Env:SENTINEL_BENCH_EXPECT_TRANSFER
```

Use the project Python environment on PATH and the installed Playwright Chromium path if needed, as in VERIFICATION.md. Artifacts are `report.json` and `progress.json` in the selected output directory. Existing reports cannot be overwritten. The optional authorized research source is converted to bounded 640 × 360 / 15 fps fake-camera input; this does not simulate a real phone. The report records wall-clock and playback duration, source-RTP sample matches, frame drops, browser capture timestamps when available, inference/result latency, queue gaps, backend RSS/CPU and system RAM. Completion requires measurement, continuity, replay playback and explicit preservation checks. Browser capture time is an RTCP estimate, not hardware-measured camera latency. Backend CPU is normalized by logical CPU count; RSS excludes browser and MediaMTX, while system RAM includes everything running.

Earlier audio-enabled profiles are historical. Current vision-only measurements are separated in [LIVE_VERIFICATION.md](LIVE_VERIFICATION.md). A generated test pattern proves streaming/inference plumbing, not accuracy on people or the worst-case cost of four visible hands. No unexecuted performance claim is implied.

## Troubleshooting and remaining verification

- **Page opens but stream does not:** check current Chrome, camera permission, same non-guest Wi-Fi and the MediaMTX runtime. HTTPS alone does not prove UDP media reachability. Any Windows Firewall permission should be restricted to the installed MediaMTX program, private network and local subnet. Do not disable the firewall or forward router ports.
- **Unavailable service:** install/build the verified streaming runtime, restart the application and inspect the visible service error. `SENTINEL_STREAMING=0` explicitly disables it.
- **Replay expired:** the rolling interval was not preserved before expiry or belongs to an earlier connection. Do not treat an absent replay as stored evidence.
- **Skipped analysis:** close competing heavy workloads, retain the single-camera/low-resolution profile, and inspect coverage counters. The live picture can continue while analysis is incomplete.
- **Model score without a box:** expected for R3D-18 and the selected DINOv2/GRU exchange classifier. A trained spatial detector and separate evaluation are needed for real action localization.

Physical Android Wi-Fi, browser compatibility, overnight reliability, multi-camera operation and independent policing-domain model quality remain separate acceptance work. Software timing tests are not accuracy validation or a basis for declaring misconduct.

Primary interface references: [browser buffer target](https://developer.mozilla.org/en-US/docs/Web/API/RTCRtpReceiver/jitterBufferTarget), [frame timestamp metadata](https://developer.mozilla.org/en-US/docs/Web/API/HTMLVideoElement/requestVideoFrameCallback), [MediaMTX browser streaming](https://mediamtx.org/docs/read/web-browsers).
