# Visual exchange and live coverage, 19–25 November 2026

## Further camera evaluation on 24 November

The extension added 40 labelled MEVA recordings and 320 verified RGB frames to the original 30-recording cohort. It assigned 20 recordings from six cameras to training, eight from three other cameras to development and twelve from five other cameras to evaluation. Training and evaluation used different days and cameras. Four evaluation cameras had appeared in earlier evaluations, and G505 was new to the earlier 30-recording cohort. All twelve evaluation recordings were new. Multiple cameras can show the same facility and participants. [Assignments and sources](../evaluation/visual-training/meva-extension-20261123.json) · [Pixel checksums](../evaluation/visual-training/meva-extension-rgb-20261123.json)

An initial annotation search found only two eligible positives on 13 March. Before fitting or scoring, selection included previously unused recordings on 15 March and froze the six available transfers and six comparison interactions. Extraction starts before the selected interval so an AVI seek cannot silently skip the first requested frame. Only exact source indices at the original sampling cadence are accepted. Research images stay in local storage. [Public MEVA source](https://mevadata.org/)

The interrupted initial run produced an inventory. Training completed on 24 November using the verified feature cache. The frozen DINOv2 encoder and GRU used 2,554 windows across training, development and evaluation. Training ran 13 epochs and development selected epoch 1. Each model below saw the same original RGB windows and used its own frozen threshold.

| Model | Transfers detected out of six | Ordinary hand interactions flagged out of six |
|---|---:|---:|
| Installed model | 0 | 0 |
| EmaroLab candidate | 0 | 0 |
| Original CCTV candidate | 1 | 0 |
| Extended CCTV candidate | 1 | 2 |

The new head added two false alerts at the same transfer count as the original CCTV candidate. It stays in research storage. Direct inference reproduced the new head's saved decisions for all twelve examples. A larger set of close-view handovers and routine exchanges with visible objects would help test whether the camera contains enough information to distinguish them. Detection of cash or intent remains unverified. [Per-recording scores and frozen models](../evaluation/visual-training/meva-extension-results-20261124.json)

The exchange classifier looks for visible object handovers. Its score has no calibration for cash, bribery, or intent. A reviewer can inspect the relevant frames and dismiss the alert. Physical Android testing follows the desktop measurements.

## Training and source rights

The new candidate shares the installed DINOv2 encoder. Its inventory contains 2,484 research windows across all splits. The 24 new windows contribute 13 for fitting, five for development and six for held-out evaluation. Training stopped after 18 epochs. Development selected epoch 6 and a threshold of 0.875. The training sampler gives previously labeled SBU and CAP handshakes four times their usual weight within their negative class, while keeping the total weight of each source and class unchanged. Training uses RGB data only.

Alessandro Carfì, Francesco Foglino, Barbara Bruno and Fulvio Mastrogiovanni released their human-to-human handover dataset for research use. The [pinned source manifest](../evaluation/visual-training/emaro-pilot-20261119.json) identifies all eighteen trials, their checksums, local research terms, and the reviewed intervals. Trial 1 and trial 17 came from nine volunteer pairs. Pairs 1–5 supply training windows, pairs 6–7 development, and pairs 8–9 evaluation. Some pre-contact periods are long enough to label separately. Two uncertain trials have no labeled window. Labels are approximate readings from contact sheets by a single reviewer. All pairs share a lab background. Keep the original videos in private local research storage. [Publisher and terms](https://github.com/EmaroLab/Handover-Dataset)

The candidate detected all four held-out EmaroLab handovers and falsely flagged one of two pre-contact windows. Cornell transfer hits stayed at 112/120 with eight false alerts among 222 negatives, compared with ten before. SBU stayed at 3/4 transfers and 0/24 false alerts. CAP stayed at 0/90 false alerts. The older Cornell, SBU and CAP evaluations reuse previously inspected splits.

MEVA supplies an additional CCTV check from Kitware and IARPA under CC BY 4.0. Credit Kellie Corona, Katie Osterdahl, Roderic Collins and Anthony Hoogs, *MEVA: A Large-Scale Multiview, Multimodal Video Dataset for Activity Detection*, WACV 2021. Six labeled examples cover ordinary hand interaction and object transfer, three of each. The publisher's example MP4s include annotation overlays. Only the original camera frames qualify for the model comparison. Multiple cameras can show the same venue and participants. [Publisher, source access, and attribution](https://mevadata.org/)

Model directory: `.local/models/exchange-emaro-20261119`. Raw source files, samples and contact sheets live under `.local/exchange-research/`. Recreate the pilot inputs with `python -m training.emaro_data --dataset .local/datasets/exchange`. The trainer takes the existing v4 inventory, encoder and feature cache, plus `--emaro --backbone dinov2-small-gru-v1 --static-negative-fraction .25 --epochs 40`. A new empty output folder preserves the completed run.

## Model selection on 21 November

| Fixed full-frame evaluation | Installed model | EmaroLab candidate |
|---|---:|---:|
| Held-out EmaroLab handovers detected | 0 of 4 | 4 of 4 |
| False alerts before EmaroLab handovers | 0 of 2 | 1 of 2 |
| MEVA CCTV transfers detected | 0 of 3 | 0 of 3 |
| False alerts on MEVA ordinary hand interactions | 0 of 3 | 0 of 3 |

The two models scored the same 48 original MEVA frames. Each eight-frame window covers 1.75 seconds centered in the publisher's annotated activity. A transfer might occur elsewhere in a longer annotation. The evaluation measures these windows only. Thresholds were frozen before comparison. The lab gain did not carry over to these CCTV views, and the candidate increased pre-contact false alerts. The installed model remains selected for experimental human review. The six CCTV windows are now exposed and cannot serve as a fresh evaluation after further development. [Original source URLs, indices and checksums](../evaluation/visual-training/meva-windows-20261119.json) · [All scores and decisions](../evaluation/visual-training/exchange-pilot-comparison-20261121.json)

To reproduce from the project root in PowerShell with the two completed model bundles available, use a fresh report destination.

```powershell
$python = '.\.local\runtime\Scripts\python.exe'
& $python -m training.emaro_data --dataset .local/datasets/exchange
& $python -m training.fetch_meva_windows --destination .local/exchange-research/meva
& $python -m training.compare_exchange_pilot --active .local/models/exchange-reviewed-9dcdef5530fa --candidate .local/models/exchange-emaro-20261119 --dataset .local/datasets/exchange --meva .local/exchange-research/meva --output .local/exchange-research/comparison-repeat.json
```

### What the detector could see

In the three positive CCTV windows, the people were approximately 19–38 pixels tall after full-frame preprocessing to 224 pixels. MEVA supplies person boxes, so hand size cannot be measured from these annotations. A diagnostic enlarged the region covering both annotated people plus a 15% margin. Both heads still missed all three transfers. A separate automatic test ran the existing YOLO26n person detector on the middle sample and chose the closest pair relative to person height. The candidate then flagged one of the three transfers. It also returned two correctly unflagged ordinary interactions and abstained on the third because YOLO found fewer than two people. The installed head missed all three transfers with automatic crops. These are repeat measurements on exposed examples. The diagnostic does not supply action boxes or justify activating automatic cropping. [Per-camera sizes, regions, scores and abstentions](../evaluation/visual-training/meva-regions-20261121.json)

Reproduce the diagnosis with the same local Python environment and a new output file. The six small geometry annotations can be fetched from the publisher on first use.

```powershell
& $python -m training.diagnose_meva_exchange --active .local/models/exchange-reviewed-9dcdef5530fa --candidate .local/models/exchange-emaro-20261119 --person .local/models/yolo26n-evaluation/yolo26n.pt --meva .local/exchange-research/meva --output .local/exchange-research/crop-repeat.json
```

## Streaming and evidence

The receiver reuses a video color-conversion context. PyAV 18 uses one conversion thread. Older supported versions use their own thread settings. The two models share the laptop with the browser and relay. Passive OpenMP waiting and a zero Intel thread block time are backend defaults. Existing operator settings take precedence.

The learned queue holds up to eight pending RGB samples. When that queue fills, the receiver counts and skips new samples until the worker drains the accepted burst. This permits continuous eight-sample windows at 4 Hz during contention. The dashboard separately reports missing sampling opportunities in the decoded timeline. A lower alert count can mean an event occurred during a coverage gap.

The browser test uses a looping EmaroLab research video, two Chromium sessions, MediaMTX, the installed fight and exchange models, and a requested 2.5-second buffer. The first run used the four-sample queue and passive scheduling. The second uses the same source and passive scheduling with the revised receiver and eight-sample queue. Host memory pressure and concurrent desktop activity can vary between runs.

For new uploaded clips, the highest scoring window in a merged event supplies its eight frame references, review snapshot target, and excerpt interval. The event still retains the full merged start and end time.

| Ten-minute desktop measurement | Earlier receiver | Revised receiver |
|---|---:|---:|
| Playback seconds / elapsed seconds | 600.175 / 602.396 | 600.161 / 602.122 |
| Frames dropped by the viewing browser | 0 | 0 |
| Complete eight-sample exchange windows | 110 | 1,063 |
| Gaps that reset the exchange history | 563 | 65 |
| Exchange samples processed / skipped | 989 / 1,069 | 1,525 / 896 |
| Fight windows processed / skipped | 93 / 28 | 120 / 1 |
| Recent exchange result delay, p95 at end | 2.070 s | 4.553 s |
| Fight result delay across entire run, p95 | 5.672 s | 3.172 s |
| Viewer receive-to-display callback delay, p95 | 2.500 s | 2.495 s |
| Backend memory / machine CPU share, sampled p95 | 786 MB / 42.6% | 786 MB / 44.7% |

Both runs passed playback continuity, original-interval replay and case preservation. Neither run produced an exchange alert on the repeated handover. The after-run matched 1,855 of 1,920 sampled fight-frame RTP timestamps to viewer callbacks. Camera capture time was unavailable. No claim about physical phone latency or current exchange-overlay alignment follows from these runs. The revised queue trades time for coverage. Its recent p95 exchange delay exceeded the four-second recommended buffer, so late alerts still require timestamped replay. The desktop also had more free memory in the second run. [Before](../evaluation/streaming/emaro-before-20261119.json) · [After](../evaluation/streaming/emaro-after-20261119.json)

New sessions also show the union of the source intervals for which the classifier completed a window. Overlapping windows contribute their overlapping time only once. Gaps and initial warm-up contribute zero covered seconds. This counter was added after the timed runs.

On 21 November a separate 90-second browser run used EmaroLab pair 2, trial 1. The installed model had scored one offline transfer window above its threshold. The stream produced zero exchange alerts. It scored eight overlapping windows covering 6.473 seconds of source footage. At the final sample the recent p95 result delay reached 60.743 seconds. The browser advanced 90.811 seconds over 92.017 seconds with zero reported drops. The expected-positive assertion failed before replay and preservation. [Failed run and counters](../evaluation/streaming/emaro-positive-20261121.json)

The live worker now skips a queued exchange sample if it has waited over six seconds when inference can start. This includes time spent acquiring the model lock or loading weights. The elapsed limit combines the four-second maximum viewing buffer with one additional exchange window and bounds how long stale work can compete with current footage. In-flight inference can still finish late. The dashboard reports expired samples inside the skipped count.

The repeat used the same source and 90-second test. Playback advanced 90.156 seconds in 90.472 seconds at normal speed, with zero browser drops. Nine learned findings were emitted on the loop. All 72 sampled RTP timestamps matched viewer callbacks. The reviewer replayed and preserved the same finding. The worker completed 168 overlapping windows covering 53.999 seconds, skipped 152 exchange samples including nine expired samples, and ended with a recent p95 delay of 2.661 seconds. The earlier run began while an offline comparison was finishing. The two observations cannot establish the isolated effect of the deadline. [Repeat run and all counters](../evaluation/streaming/emaro-expiry-20261121.json)

## Additional camera training protocol

The separate camera cohort uses the official MEVA release at revision `421841a75577b697c314e952e585aecbb1b99e17`. Fitting selects training-grade annotations from 5 and 9 March 2018, with 7 and 11 March available if additional examples are needed. Development uses evaluation-grade annotations for 12 March, and final evaluation uses 15 March. Each split uses different camera IDs. Evaluation also excludes the six camera IDs in the earlier CCTV diagnosis. A labeled object-transfer interval is positive and a hand interaction is a comparison class. Overlapping conflicting action labels are excluded. Eight genuine RGB samples span 1.75 seconds centered on the activity, including immediate context for short actions. The initial inventory check found too few unique five-minute slots on 5 March. Cohort selection was revised before model scoring to reserve test cameras first and allow distinct recordings in the same slot within a split. People or scenarios can recur across this facility. [Publisher](https://mevadata.org/)

### Completed training and held-out camera comparison, 23 November

On the same day, a separate ten-minute local streaming test used the **installed** classifiers. It scored 412.373 distinct seconds of exchange footage during 601.588 elapsed seconds, while the viewer played 600.113 seconds. Replay and preservation of the selected exchange finding passed. The 75 alerts were on one repeated source, and 588 of their 600 samples matched viewer callback timestamps. [Detailed live measurements](LIVE_VERIFICATION.md#23-november-2026)

The cohort contains 30 recordings with 240 verified original frames. Sixteen windows from eight cameras on 5, 7 and 9 March supplied training examples. Six windows from four other cameras on 12 March supplied development examples. Eight windows from five more cameras on 15 March were reserved for the final comparison. Every split contains equal numbers of labeled transfers and hand interactions. The partition and original frame checksums were frozen before fitting. [Source assignments](../evaluation/visual-training/meva-cohort-20261121.json) · [RGB checksums](../evaluation/visual-training/meva-cohort-rgb-20261121.json)

The 21 November run had saved its inventory and feature cache when it stopped. It produced no model bundle. Training restarted from the verified source data in a new output folder on 23 November. The full inventory contained 2,514 windows across all sources and partitions. The candidate used uncropped frames, the frozen DINOv2 encoder and the GRU. Seed 42, the development-only selection rule, handshake weighting and 25% stationary negatives matched the EmaroLab experiment. Training stopped after 17 epochs. Development selected epoch 5 and threshold 0.475. The trainer measured 264.161 seconds including local data verification and feature preparation.

| Fixed decisions on the eight reserved camera windows | Installed model | EmaroLab candidate | CCTV-trained candidate |
|---|---:|---:|---:|
| Transfers detected, out of four | 0 | 0 | 1 |
| Ordinary hand interactions falsely flagged, out of four | 0 | 0 | 2 |

The direct RGB comparison reproduced the new candidate's original held-out confusion matrix. On the exposed EmaroLab split it detected four handovers and correctly left two pre-contact windows unflagged. On the reused Cornell split it detected 112 of 120 handovers and falsely flagged 11 of 222 negatives. SBU remained at 3/4 transfers and 0/24 false flags. CAP remained at 0/90 false flags. These are fixed-window results. The new candidate missed three CCTV transfers and flagged two ordinary interactions, so it stays in research storage and the application keeps its previously screened model. These eight camera windows are now exposed. Improving this result requires fresh training material and another independently reserved comparison. [All scores, thresholds, training settings and source metrics](../evaluation/visual-training/meva-cohort-results-20261123.json)

The acquisition code uses original source presentation timestamps. Some AVI decoders returned frame 139 before frame 138, for example. Extraction continues within a bounded interval to obtain all eight exact requested indices. The two-hour-folder check handles original camera recordings spanning an hour boundary. The verified environment used PyAV 18.1.0 and Pillow 10.4.0. Raw recordings and images stay in local research storage.

To reproduce, use fresh output paths and the existing verified base assets.

```powershell
$python = '.\.local\runtime\Scripts\python.exe'
& $python -m training.meva_cohort restore --root .local/datasets/exchange
& $python -m training.train_exchange --dataset .local/datasets/exchange --encoder .local/models/exchange-dino-gru-v4-resume1-20261111/encoder.pt --cache .local/exchange-dino-features --inventory .local/models/exchange-dino-gru-v4-resume1-20261111/inventory.json --output .local/models/exchange-meva-repeat --version dino-meva-repeat --backbone dinov2-small-gru-v1 --epochs 40 --static-negative-fraction .25 --emaro --meva
& $python -m training.compare_camera_cohort --root .local/datasets/exchange --active .local/models/exchange-reviewed-9dcdef5530fa --emaro .local/models/exchange-emaro-20261119 --camera .local/models/exchange-meva-repeat --output .local/exchange-research/camera-comparison-repeat.json
```
## Motion experiment on 25 November 2026

Six additional staged handover recordings were reserved before either classifier saw them. They are trials 2, 8 and 14 for EmaroLab pairs 8 and 9. These people were excluded from training, but the room and the test pairs appear in an older evaluation. A reviewer used contact sheets to select six transfer intervals and two clear approach intervals. The publisher supplies the handover task labels. Precise transfer onset, object type and intent lack independent annotation. Local research footage is excluded from redistribution. Credit goes to Alessandro Carfì, Francesco Foglino, Barbara Bruno and Fulvio Mastrogiovanni. [EmaroLab source](https://github.com/EmaroLab/Handover-Dataset) · [Checksums, source links and frozen windows](../evaluation/visual-training/emaro-motion-holdout-20261125.json)

The experiment measured motion in seven transitions across the eight ordered RGB samples. It removed the median camera translation, measured movement in the center and surround of the moving region, and fitted a regularized logistic classifier to three phases. Source and class weighting and feature scaling used training data. Development data selected the threshold of 0.36. The older research inventory was verified before extracting features. The deterministic per-source and class caps are in the training script. Distant motion, occlusion and moving backgrounds remain possible confounders.

| Reserved footage | Motion model | Installed model |
| --- | --- | --- |
| Six fresh staged transfers | Flagged 5, missed 1 | Flagged 0, missed 6 |
| Two fresh approach intervals | Flagged 0 | Flagged 0 |
| Ten transfers on reserved MEVA camera windows | Flagged 6, missed 4 | See earlier camera comparisons for their exact test subsets |
| Ten ordinary MEVA hand interactions | Flagged 5 | See earlier camera comparisons |
| Twenty-five reserved CAP negative windows | Flagged 16 | Separate prior evaluation |

On this run the median cost of computing all seven transitions was 92 ms per window. The 95th percentile was 171 ms. This excludes video decoding and live competition for CPU time. The approach intervals are easy controls. The MEVA and CAP results rule out promoting motion alone to the live alert stream. The research report contains the fitted coefficients, per-window predictions and source checksums. [Results](../evaluation/visual-training/exchange-motion-results-20261125.json)

The frozen motion classifier also ran on the same 138 timestamped windows as the previous four staged controls. It flagged the cash and document handovers, left the handshake unflagged and falsely flagged normal activity. The installed model passed those four clip-level controls. Each row in the comparison identifies the publisher page and verified source digest. [Matched controls](../evaluation/visual-training/exchange-motion-controls-20261125.json)

Reproduce with the project Python and new output filenames.

```powershell
$python = '.\.local\runtime\Scripts\python.exe'
& $python -c "from training.emaro_data import inventory; from training.exchange_motion import FRESH; inventory('.local/datasets/exchange', acquire=True, manifest=FRESH)"
& $python -m training.exchange_motion --dataset .local/datasets/exchange --inventory .local/models/exchange-meva-extended-20261124/inventory.json --installed .local/models/exchange-reviewed-9dcdef5530fa --output .local/exchange-research/motion-repeat.json
& $python -m training.exchange_motion_controls --candidate .local/exchange-research/motion-repeat.json --reference .local/exchange-research/external-v4-native-decoder1-round1-20261113.json --videos .local/visual-exchange-evaluation --output .local/exchange-research/motion-controls-repeat.json
```

