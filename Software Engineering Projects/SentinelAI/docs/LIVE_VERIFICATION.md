# Live-stream verification

## 31 December 2026

Two cameras at once, before and after the converted person finder, with 640 × 360, 15 fps copies of two owner recordings through the real MediaMTX server, bridge, decoder and analysis workers. No browser was open. Each run lasted 60 seconds.

| Run, in order | Person finder | Checked for handovers, two cameras | Fight windows missed | Handover result delay (p95) | Lowest free memory |
|---:|---|---:|---:|---:|---:|
| 1 | before | 78%, 71% | 1 of 10, 1 of 11 | 2.6–3.0 s | 1.7 GB |
| 2 | converted | 96%, 91% | 1 of 10, 1 of 10 | 1.5–2.3 s | 1.6 GB |
| 3 | converted | 93%, 91% | 1 of 10, 1 of 10 | 2.3–2.6 s | 1.7 GB |
| 4 | before | 75%, 70% | 1 of 10, 1 of 10 | 3.2–3.4 s | 1.0 GB |

[Rule and result](../evaluation/streaming/people-runtime-protocol-20261231.md) · [Numbers](../evaluation/streaming/people-runtime-20261231.json)

## 27 December 2026

One, two and three cameras at once. FFmpeg published 640 × 360, 15 fps H.264 copies of three owner recordings to the real MediaMTX server; the real bridge, decoder, `StreamAnalysis` workers and installed models did the rest. No browser was open. Runs lasted 45 or 60 seconds, one after another, on the development laptop with other programs open.

| Cameras | Handover encoder | Handover coverage per camera | Exchange result delay (p95) | Fight windows missed per camera | Fight result delay (p95) | Lowest free memory |
|---:|---|---:|---:|---:|---:|---:|
| 1 | CPU | 72% | 2.7 s | 1 of 10 | 2.1 s | 2.1 GB |
| 2 | CPU | 32%, 32% | 6.0–6.1 s | 1 of 10 | 3.2–5.4 s | 1.8 GB |
| 3 | CPU | 23%, 13%, 15% | 6.1–6.3 s | 3 of 9 | 11.4–12.2 s | 1.8 GB |
| 1 | GPU | 99%, 99% (two runs) | 0.3–0.4 s | 1 of 8, 1 of 11 | 1.0–1.2 s | 1.5 GB |
| 2 | GPU, first run | 78%, 74% | 2.9–3.0 s | 1 of 8, 1 of 7 | 2.2–4.0 s | 1.6 GB |
| 2 | GPU, second run | 57%, 55% | 4.3–4.4 s | 1 of 10 | 4.2–4.6 s | 1.5 GB |
| 2 | GPU, third run | 66%, 65% | 3.1–4.0 s | 1 of 11, 1 of 10 | 2.1–4.4 s | 1.5 GB |
| 3 | GPU | 6%, 11%, 7% | 5.9–6.2 s | 5–6 of 9 | 17.4–18.9 s | 0.5 GB |

Two cameras are supported and three are refused. The last row ran short of memory, so it does not show that the GPU made three cameras worse. The one-camera CPU result is below the 97% measured on 22 December; the laptop was busier and sideways-picture checks have been added since. The first GPU runs used a test version of the encoder at the same precision; the later ones used `sentinel_ml/exchange_gpu.py` as installed.

Agreement of the GPU encoder with the CPU model: 459 windows from the three recordings, 76 above the threshold, no decision changes, largest score difference 0.000012, largest feature difference 0.00007. This is agreement with the installed model, not detection accuracy. [Numbers](../evaluation/streaming/several-cameras-20261227.json)

## 22 December 2026

Live classifiers now load in the background when a session is created, before the camera connects. They previously loaded when the first samples arrived. An optional runtime for the fight model on the integrated Intel GPU was also built and compared with the installed CPU runtime. All runs used the installed weights and the same looped EmaroLab source at 640 × 360 and 15 fps.

| Run, in order | Fight runtime | Playback | Seconds with a complete exchange score | Skipped samples | Gap resets | Median fight inference | Median free memory |
|---|---|---:|---:|---:|---:|---:|---:|
| Ten minutes | GPU | 600.0 s | 457.544 | 542 | 43 | 0.33 s | 1.0 GB |
| Ten minutes | CPU | 600.1 s | 585.682 | 82 | 3 | 1.12 s | 1.7 GB |
| Balanced 1 | CPU | 150.1 s | 142.209 | 54 | 1 | 1.25 s | 1.5 GB |
| Balanced 2 | GPU | 150.0 s | 152.253 | 15 | 1 | 0.25 s | 1.4 GB |
| Balanced 3 | GPU | 150.1 s | 150.782 | 11 | 1 | 0.25 s | 1.7 GB |
| Balanced 4 | CPU | 150.1 s | 151.002 | 10 | 1 | 0.95 s | 2.1 GB |

Scored seconds can slightly exceed playback because the measured playback interval starts after the camera connects.

The ten-minute runs are not a controlled comparison. An unrelated Java/Gradle build started about 5.5 minutes into the GPU run, and free memory fell below 700 MB. Within that run, status intervals with more than 1.1 GB free averaged 97% coverage and intervals with less than 0.7 GB free averaged 57%. The four shorter runs alternated the runtimes and recorded outside load. Both runtimes covered nearly all footage after startup. Balanced run 1 lost most of its skipped samples before the first status reading, while Windows maintenance tasks were active.

The GPU runtime reduced fight inference time and did not improve coverage. It needed about 265 MB more backend memory, so the CPU remains the default. `SENTINEL_FIGHT_GPU=1` selects the GPU when a verified conversion is installed. Its scores differed from the CPU by at most 0.000002 on 35 windows from 18 local videos, with zero threshold decision changes. Only one of those windows was above the threshold, so this is evidence of numerical agreement and says nothing about detection accuracy.

The ten-minute CPU result is higher than the 412.373 and 419.886 seconds measured on 23 and 24 November. The code change alone does not explain it. Early loading can only recover seconds at the start, median fight inference was about 2 seconds in November and about 1 second today, and free memory was similar. The cause of the slower November inference was not identified. Treat about 97% as the result on this laptop with no other heavy program running. Expect lower coverage when memory or processor time is short.

All six runs completed playback, replay, case preservation, manual interval review and accessibility checks. Evidence: [GPU ten minutes](../evaluation/streaming/gpu-fight-20261222.json), [CPU ten minutes](../evaluation/streaming/cpu-prewarm-20261222.json) and balanced runs [1](../evaluation/streaming/balanced-1-cpu-20261222.json), [2](../evaluation/streaming/balanced-2-gpu-20261222.json), [3](../evaluation/streaming/balanced-3-gpu-20261222.json) and [4](../evaluation/streaming/balanced-4-cpu-20261222.json).

## 24 November 2026

The receiver now defers colour conversion until a decoded frame could be selected by the fight model or is due for exchange analysis. It retains all source timestamps and at most one additional original frame while deciding whether a conversion is needed. Four automated comparisons at 10, 15, 24 and 30 fps with timing jitter produced byte-identical fight tensors, sample IDs and sampling error. The fight model retains its original memory layout. An alternating isolated test on four clips measured a median 0.777 seconds in the installed layout and 0.878 seconds in the alternative, with zero threshold decision changes. [Layout experiment](../evaluation/streaming/fight-layout-20261123.json)

The ten-minute repeat used the installed models and the same looped EmaroLab source as the previous day. Playback advanced 600.095 seconds in 601.123 elapsed seconds. The viewer reported zero dropped frames. Exchange analysis completed 1,429 overlapping windows covering 419.886 distinct source seconds, compared with 412.373 seconds previously. It skipped 689 samples and reset its consecutive history 43 times. There were 75 findings on the loop and 588 of their 600 sampled timestamps matched viewer callbacks. Emitted-exchange result latency had a median of 0.781 seconds and a 95th percentile of 3.281 seconds. The test replayed and preserved the same selected finding. The host also ran a separate practice workspace and browser/build checks during this session, so the size of the coverage difference cannot be attributed solely to the code change. [Full measurements](../evaluation/streaming/deferred-rgb-20261124.json)

## 23 November 2026

Two desktop Chromium sessions streamed the EmaroLab pair 2 trial 1 handover through MediaMTX with the installed fight and exchange models. During 601.588 elapsed seconds, playback advanced 600.113 seconds. All sampled playback rates were 1. The viewer reported zero dropped video frames. The browser supplied receive timestamps but no camera capture timestamps. The median interval from receiver arrival to display callback was 2.472 seconds and the 95th percentile was 2.493 seconds. Physical phone-to-display latency still requires the final Android test.

The exchange detector completed 1,319 overlapping windows covering 412.373 distinct source seconds. The worker skipped 712 exchange frames, including nine that expired in the queue, and reset its consecutive-frame history 54 times. It emitted 75 findings on the repeated recording. Of 600 sampled exchange timestamps, 588 appeared in the viewer callback log. For the fight model, 1,849 of 1,904 sampled timestamps appeared, and none of the 119 completed fight windows raised an alert. Missing callbacks prevent confirmation of alignment for those samples. The active classifiers supply no action bounding boxes.

The 95th-percentile delay for emitted exchange findings was 3.734 seconds and inference took 0.781 seconds at the 95th percentile. For the fight model these values were 2.828 and 2.782 seconds. Sampled backend memory peaked at 809.2 MB and reported backend CPU use at 44.2%. Host load was uncontrolled. The source-interval list opened from the keyboard, its focused automated accessibility check passed, and the reviewer replayed and preserved the same exchange finding. These measurements describe a single looped desktop source. [Full counters, timing distributions and resources](../evaluation/streaming/coverage-review-20261123.json)

## 21 November 2026

A 90-second run on an EmaroLab handover loop missed the expected alert under load. The repeat after the queue deadline change produced nine learned findings, matched every sampled exchange timestamp to a displayed frame, and replayed and preserved the same finding. The worker scored 53.999 unique seconds and skipped 152 samples, including nine expired samples. Both runs' limitations and results are in [the coverage report](EXCHANGE_COVERAGE_PILOT.md).

## 19 November 2026

Matched runs used an EmaroLab handover loop and the installed classifiers. The revised receiver completed 1,063 exchange windows and skipped 896 exchange samples. Playback advanced 600.161 seconds over 602.122 elapsed seconds. The classifier missed the repeated handover. [Before/after coverage, timing and artifacts](EXCHANGE_COVERAGE_PILOT.md)

## Learned-exchange profile on 16 November 2026

**Passed:** ten-minute continuous local streaming with the actual selected
DINOv2/GRU exchange classifier and R3D-18 fight model. Two Chromium contexts,
MediaMTX and a looped attributed cash control supplied 640 × 360 / 15 fps video,
without audio. Replay played and explicit preservation created an investigation
link. Test time was 10.3 minutes, 10.6 minutes including runner setup/shutdown.
This is not physical Android, independent accuracy or general sustained reliability.

| Measurement | Observed |
| --- | --- |
| Measurement wall time / playback advance | 601.495 / 600.111 seconds |
| Playback-to-wall-time ratio | 0.99770; every sampled playback rate was 1 |
| Browser-reported dropped frames | 0 of 9,010 total frames at measurement end |
| Completed / skipped violence windows | 119 / 1 |
| Processed / skipped exchange samples | 2,077 / 336 |
| Completed exchange temporal windows / gap resets | 1,343 / 214 |
| Emitted exchange findings | 61; repeated stock footage, not 61 independent incidents |
| Violence inference median / nearest-rank p95 | 1.718 / 2.282 seconds |
| Violence result after window closes, median / p95 / maximum | 1.734 / 2.297 / 6.781 seconds |
| Emitted exchange inference median / p95 | 0.235 / 0.437 seconds; positive emitted results only |
| Emitted exchange result delay median / p95 / maximum | 0.656 / 1.266 / 1.390 seconds after final sample reached analysis |
| Final recent exchange sample delay p95 | 1.328 seconds; rolling recent samples, including non-emitted observations |
| Receiver packet-receive to frame-callback median / p95 | 2.4769 / 2.4922 seconds for a 2.5-second requested buffer |
| Violence uniform sample timing error median / maximum | 0.0356 / 0.0631 seconds |
| Exact analyzed RTP samples seen in viewer callbacks | Violence: 1,874 / 1,904; emitted exchanges: 481 / 488 |
| Backend RSS median / maximum sampled | 750.45 / 790.6 MiB |
| Backend CPU median / maximum sampled | 35.65% / 52.9%, normalized across eight logical CPUs |
| Whole-system RAM median / maximum sampled | 87.85% / 93.4% |
| Adapter dropped encoded units / decoder errors | 0 / 0 |
| Final replay ring | 7,855,141 bytes, below its 24 MiB cap |

The learned lane retained at most four pending source samples plus the in-flight
sample. All windows still used eight genuine 4 Hz samples; missing samples reset
history. **Smooth playback did not imply complete analysis:** 336 exchange samples
were skipped and 214 gaps reset temporal history. The independent detectors
competed for CPU, so the isolated 142–148 ms timing cannot be advertised as the
combined live cost. AC power was observed during this run; unrelated host activity
was not controlled. Backend RSS excludes browser/MediaMTX; system RAM includes
everything running. The earlier interrupted queue-one/queue-four runs are not a
controlled comparison proving queue superiority.

The 2.5-second viewing target covered typical result delay from the final sample
or completed window in this run, but not every delay or the entire context window.
Fight classification first needs five seconds of context; exchange windows span
approximately 1.75 seconds. Neither timing is an event-onset detection guarantee.
Late results retain their original timestamp and replay; playback never slows for
AI. Both current classifiers supply no action boxes. Exact RTP matches verify
source-frame identity, not spatial localization accuracy. Unmatched samples are
not assigned to unrelated displayed frames.

Camera `captureTime` was unavailable, so sensor-to-display latency remains
unmeasured. Receive-to-callback timing covers only the receiver part of the path.
The looped cash control produced no violence flags; this is not a positive
violence-accuracy test. New stock accuracy checks, including the chess-handshake
false alert, are recorded separately in [fresh validation](FRESH_EXCHANGE_VALIDATION.md).

The full report is `.local/live-benchmark/native-learned-20261116/report.json`;
the media-free summary is `evaluation/streaming/learned-native-20261116.json`.
Protocol: `evaluation/streaming/learned-native-protocol-20261116.json`.
Desktop and 390px publisher captures were opened and checked after this run.
Their later counters differ because video continued during replay/preservation.
Android physical continuous streaming/reconnect testing remains last.

The preceding attempts stopped at 554.207 seconds on 13 November and 410.502
seconds on 14 November without completion or replay/preservation verification.
No process remained when work resumed; their interruption causes are unestablished.
Original reports and `evaluation/streaming/learned-native-interrupted-*.json`
summaries are retained. This successful rerun does not convert them into passes.

## Historical geometric vision-only profile — 7 November 2026

The ten-minute rerun passed with actual installed R3D-18, YOLO26n and MediaPipe hand models, two local Chromium contexts, MediaMTX and synthetic 640 × 360 / 15 fps video. No microphone or speech analysis was used. Replay played successfully and explicit preservation created an investigation case. Total test time was 10.6 minutes (11.3 minutes including runner/server setup and shutdown).

| Measurement | Observed |
| --- | --- |
| Measurement wall time / playback advance | 601.580 / 600.111 seconds |
| Playback-to-wall-time ratio | 0.99756; sampled playback rate always 1 |
| Browser-reported dropped frames at measurement end | 3 of 8,714 total frames |
| Completed / skipped violence windows | 96 / 25 |
| Completed / skipped exchange samples | 722 / 317 |
| Violence inference median / p95 | 2.938 / 4.602 seconds |
| Violence result after window closes, median / p95 / maximum | 3.000 / 4.633 / 32.640 seconds, including startup |
| Sampled latest exchange-call duration, median / p95 | 0.485 / 3.001 seconds; sampled status, **not all inference calls** |
| Receiver packet-receive to frame-callback time, median / p95 | 2.477 / 2.498 seconds for a 2.5-second target |
| Uniform frame-sampling timestamp error, median / maximum | 0.0346 / 0.0625 seconds |
| Exact analyzed RTP timestamps observed in viewer callbacks | 1,454 of 1,536 samples |
| Backend RSS median / maximum sampled | 672.2 / 794.6 MiB |
| Backend CPU median / maximum sampled | 37.9% / 56.4%, normalized across logical CPUs |
| Whole-system RAM median / maximum sampled | 76.3% / 89.9% |
| Adapter dropped encoded units / decoder errors | 434 / 0 |
| Replay ring bytes at final sample | 9,607,672; below its 24 MiB cap |

This establishes normal-speed playback for this run, **not complete analysis coverage or reliable event detection**. The scene has no people, so it is not a worst-case person/hand workload. Other host activity was not controlled. Counts cover the measurement endpoint; the stream continued during replay, preservation and screenshots, whose later counters can therefore differ. No exchange event occurred in the synthetic pattern, and this is not a test of positive exchange accuracy.

The current 2.5-second receiver target is shorter than the median three-second violence-result delay. Even the four-second UI maximum cannot cover the measured p95. Findings may therefore arrive late, and the correct response is a timestamped alert with replay, never a box on unrelated current video or slower playback. Each fight decision also needs its full five-second window: these inference figures cannot be advertised as event-onset detection times. Sampling gaps reset incomplete exchange hypotheses, reducing coverage rather than fabricating continuous tracks.

The browser exposed no camera `captureTime`, so **sensor-to-display latency remains unmeasured**. Receive-to-callback timing measures only part of the path. Unmatched RTP samples can reflect missed viewer callbacks/frames or capture boundaries; they are not silently assigned another frame. Exact-frame box logic and late separation were verified with an explicitly synthetic observation in the separate two-browser test; real spatial localization accuracy remains unmeasured.

The first current-profile attempt on 6 November failed after 97 violence windows: the source stopped updating, the session was interrupted, and the test reached its 720-second timeout. Its progress and failure are preserved as `.local/live-benchmark/vision-first-failed-progress.json` and `vision-first-failed-test.json`. The cause of that interruption is not established. The harness now checkpoints measurements, stops if publishing is lost and measures a wall-time interval instead of sixty sleep-plus-request cycles. No access lease or interruption safeguard was relaxed for the rerun.

Raw successful measurements: `.local/live-benchmark/report.json`; compact versioned summary: `evaluation/streaming/vision-only-20261107.json`. Reproduce with the opt-in command in [LIVE_STREAMING.md](LIVE_STREAMING.md). Physical Android/Wi-Fi, interruption recovery, populated scenes and independent model accuracy remain separate acceptance checks.

## Historical audio-enabled profile

The 4 November measurements below describe a retired audio-enabled implementation. No speech service remains active; these numbers must not be used as current-profile results.

4 November 2026. Measurements below are actual executions on the CPU-only workstation, not published model benchmarks or policing-domain accuracy claims.

## Completed sustained run

The opt-in Playwright test completed successfully in 11.1 minutes, including setup and shutdown. It used two local Chromium contexts, synthetic 640 × 360 / 15 fps camera input, repeated authored EN-02 speech, MediaMTX, the real installed R3D-18 and Whisper models, and an isolated database. Source data did not leave the computer.

| Measurement | Observed |
| --- | --- |
| Measurement wall time | 619.552 seconds |
| Video playback advance | 616.031 seconds |
| Playback/wall-time ratio | 0.9943 |
| Browser playback rate | 1 throughout sampled observations |
| Browser-reported dropped frames | 0 at final sample |
| Completed violence windows | 88 |
| Completed speech windows | 20 |
| Violence inference median / p95 | 2.469 / 3.665 seconds |
| Violence result after window closes, median / p95 | 2.492 / 3.749 seconds |
| Maximum violence result delay, including initialization | 21.235 seconds |
| Speech inference median / p95 | 25.445 / 33.808 seconds |
| Backend RSS median / maximum sampled | 742.85 / 884.6 MiB |
| Backend CPU median / maximum sampled | 26.55% / 43.8%, normalized across logical CPUs |
| Whole-system RAM median / maximum sampled | 85.9% / 95.8% |
| Adapter dropped encoded units | 2,179 |
| Exact source RTP samples observed in viewer callbacks | 1,390 / 1,408 |

This establishes continuous normal-speed local playback while actual AI runs, **not complete analysis coverage**. Backend decode errors were zero, but adapter congestion and skipped windows occurred under memory pressure. The first run's skipped-video counter omitted fully missing intervals, and its audio gap counter incorrectly included sender-clock corrections. Those counters were corrected afterward; the raw run is retained, not rewritten to imply better coverage.

RTP matches verify that sampled source frames can be recognized at the viewer, including across independent paths. Eighteen source samples were not observed in the bounded viewer callback capture; exact-frame overlay logic does not guess matches for absent frames. This is not a measured bounding-box localization accuracy result. The active R3D model has no boxes.

The browser did not expose `captureTime` in this run, so **camera-to-display latency was not directly measured**. A separate connected-browser check observed approximately 2.48 seconds average receiver buffering for a 2.5-second request. That is a receiver measurement, not a phone sensor-to-screen guarantee. Physical Wi-Fi latency and audio word alignment need independent measurement.

Raw artifact: `.local/live-benchmark/ten-minute-before-clock-fix.json`. The summary preserves startup and resource pressure. Audio used greedy live decoding; faster decoding alone did not make every 20-second audio window finish in real time on this load.

## Corrections and follow-up scope

The receiver now uses one decoder thread and detects microphone gaps on the 48 kHz RTP clock rather than changing NTP estimates. Incomplete five-second boundaries are rejected, wholly missing intervals are counted, and pending queues remain bounded. A shorter follow-up exercises these changes plus actual original-stream replay and explicit case preservation. Its final result is recorded below after execution; the ten-minute run above predates these corrections.

## Automated checks already executed

- Seven live-session tests: role/privacy restrictions, consent/CSRF, bounded ingestion, idempotence, stop/restart recovery, encrypted privacy processing, clear replay expiry and signaling revocation.
- Seven source-stream tests: wraparound, exact sampling contract, missing boundaries, count/byte/time bounds, actual H.264 + Opus replay decode, encrypted result access, bounded queue replacement and connection role/logout checks.
- Two frontend timestamp tests: wraparound/late classification and exact-frame-only box admission.
- Actual two-browser MediaMTX video/audio test passed, with no clip-upload records, normal-speed playback, source timestamps, owner restriction and successful session shutdown. Axe found no violations on the captured phone and reviewer views.
- The application production build passed. Full application regressions are separate from the targeted streaming checks.

## Limits

Synthetic camera and repeated authored speech are technical fixtures, not independent test footage. Actual Android continuous streaming, interrupted Wi-Fi recovery, different browsers, multiple cameras, hardware capture latency, calibrated model probabilities, spatial violence boxes and independently annotated bribery/violence quality are not established by these checks. No emergency services were contacted.
