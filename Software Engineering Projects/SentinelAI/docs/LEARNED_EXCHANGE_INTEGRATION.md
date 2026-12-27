# Learned visual-transfer integration

The [19 November pilot](EXCHANGE_COVERAGE_PILOT.md) covers retraining, original CCTV evaluation and the revised live receiver. The following installation measurements are from 16 November.

The trained DINOv2/GRU detector is now installed for local FYP review at
`.local/models/exchange-reviewed-9dcdef5530fa`, selected by
`.local/ai-selection.json`. Restart the application to load the selection.
There is no additional training job to wait for. Android retesting remains last.

This model classifies possible object-transfer windows, **not currency, intent,
bribery or guilt**. Ordinary legitimate transfers can be flagged. Alerts keep the
required pending-human-review label, an uncalibrated model score, actual timestamps
and evidence references. It supplies no action bounding boxes. New processing
and streaming remain vision-only, without microphone or speech analysis.

## Why native execution was selected

The earlier original and OpenVINO FP32 runs failed the 250 ms per-sample p95
budget. NNCF INT8 calibration completed using 256 frames from 32 training windows
only. Its own complete 460-window reserved evaluation passed the quality checks:
Cornell TP112/FN8/FP9/TN213, SBU TP3/FN1/FP0/TN24 and CAP FP0/TN90.
Nevertheless it failed repeated CPU speed checks. Compression did not establish
a usable speed improvement on this i5-8265U laptop.

Power and decoding were investigated explicitly. The initial battery/mixed runs,
the three AC-powered runs and three single-decoder-thread INT8 runs are all kept
under `evaluation/visual-training/screening-v4-int8-*-20261113.json`. Failed runs
were not replaced with successful ones. The owner connected the charger between
the battery/mixed and declared AC protocols.

Original Torch execution with two inference threads, one OpenCV thread, one
FFmpeg decoder thread and forward sequential decoding passed **three declared
AC-powered actual-video runs**. Per-sample nearest-rank p95: **147.67, 147.30,
141.61 ms**. All 138 control predictions in each run exactly retained their
original scores, flags and sampled timestamps. No model weights, threshold 0.60,
RGB preprocessing, eight-frame window or 4 Hz sampling were changed.

The native profile reuses the exact original cached-feature reserved predictions;
it does **not** claim a new 460-video inference run. Every ID, label, score and
aggregate report is checked against the frozen inventory and original report.
The original model's Cornell result is TP112/FN8/FP10/TN212, SBU TP3/FN1/FP0/TN24,
CAP FP0/TN90. The distinction from the separately measured INT8 result matters.

These are reused laboratory/stock evaluations, with only four positive SBU
examples. They are neither independent field accuracy nor a policing validation.
The four stock controls remain attributed in [vision-only verification](VISION_ONLY.md).
Cash and envelope transfers were detected; handshake and normal controls were
unflagged. An envelope/document transfer is not evidence of bribery.

On 14 November, four new licensed controls were evaluated with labels frozen
before inference. Both handovers were flagged and paper pickup was unflagged,
but the chess-handshake clip produced a false alert (maximum score 0.9388).
All sources, labels and outcomes are in [fresh validation](FRESH_EXCHANGE_VALIDATION.md).
This confirms a generalization limitation; no threshold was changed to hide it.
The active detector remains experimental for local human review.

## Integration and safeguards

- `backend.exchange_import` accepts an explicitly supplied trusted local bundle,
  rechecks assets/libraries/evaluation and all three performance runs, builds a
  verified installation, then optionally selects it. Editing a manifest flag
  cannot activate a bare research bundle. This is local operator trust, not a
  cryptographically signed model certification service.
- `backend.exchange_adapter` chooses the explicitly selected learned detector.
  An invalid selection produces an error; it does not silently use the old
  geometric baseline. Without a learned selection, the baseline remains available.
- `backend.learned_exchange` shares weights but forks independent bounded stream
  history. Eight genuine consecutive samples are required; a gap over 0.4 s resets
  history. Complete overlapping windows are scored, while emitted candidate
  alerts are limited to one per two source seconds. Missing coverage is not a
  negative finding. Uploaded events merge overlapping flagged windows.
- Upload and original-stream processing use the same model. Sampling cadence
  maintains four samples/second at 15 fps without accumulated rounding drift.
  Source RTP timestamps, current connection epoch, queue limits, late-result
  rules, protected replay and explicit case preservation remain intact.
- Dashboard coverage distinguishes model scores from heuristic support and shows
  learned windows, history resets and measured exchange result latency. The
  viewing-buffer recommendation considers both detectors and stays capped at 4 s;
  video playback never waits for inference.
- Model/library/source hashes and screening records travel with the installation.
  Previous selection is backed up at `.local/ai-selection.before-learned-exchange.json`.
  Explicit empty `SENTINEL_LEARNED_EXCHANGE_MODEL` disables learned selection for
  that process; do not delete or overwrite research results to roll back.

## Executed verification

- **385 Python tests passed** on 14 November, no failures or skips, in 117.128 s;
  one expected duplicate-ZIP-member warning. This includes the bounded four-sample
  queue check. `.local/exchange-research/native-full-tests-20261114.xml` is the receipt.
- **31 frontend tests passed**; production build passed. Initial sandbox denial
  prevented the build tool from reading a parent directory; the approved rerun
  passed. No source failure was hidden.
- The earlier complete **14 browser journeys passed** on 12 November. The current
  actual-model sustained browser check also passed on 16 November. Its desktop
  and 390px publisher screenshots were opened and checked, including the new
  coverage rows and genuine learned-score label without fabricated boxes.
- Actual installed-model upload: **30.186 seconds**, detected learned transfer,
  zero transcript segments, four protected artifacts, deleted original, valid
  audit chain. Isolated case `SA-26-F3FCF36B`; report
  `.local/ai-verification/learned-native-pipeline-20261113.json`.
  `partial` is intentional: unavailable capabilities remain disclosed.
- Extended installed-model workflow **passed on 16 November**, with 37.169 seconds
  of actual processing: learned transfer, four protected artifacts, zero transcript,
  original deletion, reviewer note and reasoned dismissal, JSON/HTML exports and
  valid audit chain. Citizen review was denied; empty reason and duplicate/stale
  decision were rejected. Isolated case `SA-26-4759926F`, report
  `.local/ai-verification/learned-native-workflow-20261116.json`.
- The 13 and 14 November combined stream attempts stopped at 554.207 and
  410.502 seconds, respectively, without completion. Their causes are unestablished;
  no benchmark process remained when work resumed. Both original reports and
  compact `evaluation/streaming/learned-native-interrupted-*.json` summaries are
  retained. Neither counts as a ten-minute pass or a fair controlled queue comparison.
- **The 16 November combined stream passed:** 601.495 seconds measured,
  600.111 seconds playback, rate 1, zero browser-reported drops, genuine learned
  findings, successful replay and explicit preservation. It scored 119 fight
  windows and 1,343 exchange windows; one fight window and 336 exchange samples
  were skipped, with 214 exchange history resets. Backend RSS peaked at 790.6 MiB
  sampled; whole-system RAM reached 93.4%. All latency/coverage measurements are
  in [live verification](LIVE_VERIFICATION.md) and
  `evaluation/streaming/learned-native-20261116.json`. It uses a looped attributed
  stock control, not Android or new accuracy evidence. Temporal gaps remain a
  limitation; no complete live analysis-coverage claim is made.

## Reproduction

Use the project's Python environment and keep this laptop plugged in. Run heavy
benchmarks separately from tests/training. Source research footage and weights
remain in ignored `.local` storage; a fresh clone does not contain them.

```powershell
.\.local\runtime\Scripts\python.exe -m backend.verify_pipeline --expect-learned-transfer --output .local/ai-verification/new-learned-check.json
.\.local\runtime\Scripts\python.exe -m pytest
npm.cmd test
npm.cmd run build
```

For an independently re-created installation, read the fixed native protocol
`evaluation/visual-training/cpu-native-protocol-20261113.json`, run all three
`training.evaluate_learned_exchange` rounds, register the unchanged execution
with `training.register_native_exchange`, screen using
`training.screen_exchange_runtime`, then use `backend.exchange_import --activate`.
Each CLI exposes `--help`. Existing reports are protected against overwriting.
Pinning in `requirements-exchange-dino.txt` supplies the native model libraries;
the native receipt also verifies their exact installed versions. OpenVINO/NNCF
are optional research dependencies and are not used by the selected model.

## Remaining boundaries

Independent source-separated validation, event-onset accuracy, continuous false
alarms/hour, occlusion/viewpoint/lighting tests and reviewer agreement are still
research work. Current timing supports this laptop under the measured conditions,
not every 8 GB computer or battery operation. Physical Android streaming/reconnect
testing stays last. Currency recognition and guilt determination are not
implemented capabilities; do not describe them as successful model outputs.
