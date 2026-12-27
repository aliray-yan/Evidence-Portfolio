# Can the exchange detector recognize a handover on a different camera?

This experiment began on 30 November 2026. It compares the installed DINOv2/GRU model with a new video-action classifier. Both see the same eight ordered RGB samples. The label of interest is a visible object transfer. A document handover counts as a transfer. It can be entirely routine. These data carry no label for bribery, payment or intent.

## Independent reviewer annotations and training on 9 December 2026

The project participant completed all 22 training sequences in the offline review. The importer verified the export against the package and the per-frame image checksums and mapped the boxes back to original camera pixels. Of 176 frames, the reviewer marked an item with A in 17, with B in 19, with both in 23, and with an unclear holder in two. The other 115 frames were marked unseen. Some rectangles surround a participant or both hands. These 61 regions provide approximate interaction locations. They do not establish the object's identity or provide tight object boundaries.

| Publisher's interaction label | Reviewer saw a transfer | Reviewer saw no visible transfer | Reviewer marked indeterminate |
| --- | ---: | ---: | ---: |
| Object transfer | 7 | 2 | 2 |
| Ordinary contact | 0 | 9 | 2 |

Five of the seven visible transfers came from one camera. The other two came from one camera each. The study uses the reviewer's seven positive and eleven negative decisions for fitting, with the four indeterminate windows excluded. All 22 belong to training. The existing 14 camera-development windows are labeled by the publisher and come from separate cameras and recording dates. This is a development comparison because earlier research already used those 14 windows.

The candidate produces several small regions from movement, people and wrists. It learns which regions resemble the reviewer-marked interaction areas. Each training clip's region is chosen using location examples from other cameras, then a classifier learns from eight ordered frames in that crop. During evaluation it must find the area in the full camera image on its own. The research code saves the fitted model before scoring and records the region, timestamps as native frame indices and result for every development window. [Training and evaluation protocol](../evaluation/visual-training/reviewer-region-protocol-20261209.md)

**Measured outcome.** Two of seven transfer windows triggered an alert. None of the seven ordinary contacts triggered. The selector produced a region for every window. Its chosen region contained the centers of both annotated participants in zero of six transfer windows with usable reference positions. The seventh transfer lacked a reference pair. Neither of the two alerts has verified coverage of both participants. The candidate missed the predeclared detection and location targets and remains outside the dashboard. These figures apply to a participant-center criterion. They do not measure tight item localization. [Predictions, native frame indices and regions](../evaluation/visual-training/reviewer-region-development-20261209.json)

The earlier agent-marked item boxes and the reviewer rectangles both cover the same 20 frames across three clips. The median reviewer box area was about 31 times the earlier box area. None met 0.5 intersection over union with the earlier box. This comparison measures a difference in the extent of the annotations. It gives no independent ground truth on the object’s outline.

**Where the initial selector failed.** All six transfer windows with a complete reference pair had a proposed crop that contained both people. In all six, that region ranked below fifth. Four of seven ordinary-contact windows had a covering region ranked first. This check reproduced the original selected crop in every window before consulting publisher positions. [All proposal ranks and missing references](../evaluation/visual-training/reviewer-region-coverage-20261209.json)

For the follow-up, the training selector learned to rank a crop containing both participants above crops that missed them. Its geometry supervision uses only publisher positions from training cameras. Transfer classification uses the same eighteen reviewer decisions and a frozen cutoff. This second experiment was designed after inspecting the first result and reuses the development footage. [Follow-up protocol](../evaluation/visual-training/reviewer-pair-ranking-protocol-20261209.md)

### Follow-up result: ranking crops by participant pair

The follow-up ran on 9 December and was written up on 22 December. The selector learned from 12,819 crop comparisons across the 22 training windows.

| Measure on the 14 development windows | First selector | Pair-ranking follow-up | Needed for a fresh-camera test |
| --- | ---: | ---: | ---: |
| Transfers flagged | 2/7 | 3/7 | At least 4 |
| Ordinary contacts falsely flagged | 0/7 | 1/7 | At most 1 |
| Transfers whose crop covered both participants, where a reference exists | 0/6 | 4/6 | At least half |
| Flagged transfers with verified coverage | 0 | 1 | At least 2 |

**Decision: failed.** The follow-up met the false-alert and coverage criteria and missed the other two. It does not qualify for a fresh-camera test and is not installed. [Predictions, regions and hashes](../evaluation/visual-training/reviewer-pair-ranking-development-20261209.json)

Better crops did not produce better recognition. Three transfers had both participants inside the crop and still scored below the 0.5 cutoff. Two of the three flagged transfers used a crop that missed at least one participant, so those alerts cannot be credited to seeing the handover.

The alerts also depended on the camera. This breakdown was made after the result was known and was not a predeclared test.

| Camera | Transfers flagged | Ordinary contacts falsely flagged |
| --- | ---: | ---: |
| G330 | 3/3 | 1/3 |
| G423 | 0/3 | 0/1 |
| G424 | 0/1 | No examples |
| G299 | No examples | 0/3 |

Every alert came from G330. The model may be responding to that camera's view as much as to the handover. Comparing scores without a cutoff, a transfer outscored an ordinary contact in 63% of pairs, against 82% for the first selector. With seven examples per class, neither figure is a reliable estimate.

**Check on 22 December.** The model, protocol, review, encoder and code hashes match the saved result. The metrics recompute from the saved windows, and scoring all 14 windows again from the frozen model gave the same regions, scores and coverage.

**What this means for the next experiment.** These 14 windows have now guided several rounds of design and should not be used to claim an improvement. More independent reviewer labels and positive examples from more cameras are needed, because five of the seven positives come from camera G421. Record how often the item is actually visible, and fix the test and release criteria before opening a new camera panel. The ten even-numbered LIMU clips remain reserved.

### Reproducing both 9 December experiments

For reproduction, import the matching review as described below and restore the frozen R3D-18 and pose weights. The study expects the exact verified MEVA training and development frames. Finished output files are protected against overwrite. Use a separate research checkout for a repeat run.

```powershell
& .local/runtime/Scripts/python.exe -m training.reviewer_exchange_regions
& .local/runtime/Scripts/python.exe -m training.diagnose_reviewer_regions
& .local/runtime/Scripts/python.exe -m training.reviewer_pair_ranking
& .local/runtime/Scripts/python.exe -m pytest -o addopts='' -q tests/test_reviewer_pair_ranking.py tests/test_reviewer_exchange_regions.py tests/test_exchange_label_review.py tests/test_automatic_exchange_items.py tests/test_exchange_pose_localization.py tests/test_exchange_action_study.py tests/test_exchange_motion.py
```

The six targeted suites passed all 42 tests on 9 December. On 22 December the seven test files in the command above passed all 45 tests. The fit and evaluation ran on the laptop CPU. This experiment did not measure live streaming performance.

## Automatic object selection on 8 December 2026

The tracking experiments in early December started with a person pointing to the object. This round tested whether the software could find the item on its own. A pretrained Ultralytics YOLOE small object detector searched the original image and up to four wrist regions chosen by the existing pose detector. The candidate looked for a similar item close to one participant and subsequently to a different participant. It used consecutive video samples and source frame indices. The development criteria and the model’s publisher checksum were recorded before scoring. [Experiment protocol](../evaluation/visual-training/automatic-item-protocol-20261208.md) · [Model and download receipt](../evaluation/visual-training/yoloe-source-20261208.json)

| Question | Measured result |
| --- | --- |
| Did an automatic proposal overlap a labeled item by at least 50% intersection over union? | 4 of 20 visible training boxes |
| Did it find the same target with both participants? | 0 of 3 annotated training handovers |
| Did it flag a development transfer? | 0 of 7 transfers |
| Did it falsely flag ordinary hand contact? | 0 of 7 ordinary contacts |

The study scored 136 source frames across 17 windows. Three training windows had item-level labels from agent inspection. The other 14 were the existing camera development set, with interaction labels from the dataset publisher. One development window lacked two usable people for the wrist-based comparison. The candidate emitted no development alerts and failed the criteria for a fresh camera test. The installed detector still serves the dashboard. No independent or reserved footage was consumed in this round. [Evidence by recording and frame](../evaluation/visual-training/automatic-item-development-20261208.json)

### Offline independent review

The prepared review contains all 22 MEVA training windows, eight frames each. The 176 lossless images retain the source pixel scale. The crop uses publisher participant positions plus a 20% margin where positions exist. This assists item annotation and does not measure the software’s ability to locate people. The reviewer sees numbered windows without publisher outcomes, model predictions or prior item boxes. Images and annotations stay on this workstation. The review is research data collection and does not write case decisions.

1. From the project folder open `.local/exchange-research/item-label-review/review.html` in a desktop browser. Use **Play sequence** to see the movement, then use **Previous frame** and **Next frame** to inspect it. **Source size** displays each source pixel at its original size and lets you scroll a large crop.
2. Follow one item. Choose its holder and draw a box when it is visible. Select **No item I can distinguish** if the pixels do not support a box. For an unclear handover, select **Indeterminate** as the window outcome.
3. Select **Check window**, then choose the next numbered window. **Export review** saves a JSON copy and **Resume saved review** restores it. Partial exports are supported. Use a fresh browser profile for a second independent reviewer.
4. Once all 22 windows are complete, import the export with the command below. The importer verifies the package, source mapping, image hashes, labels and bounds. It maps boxes back to original frame coordinates. Keep individual exports when comparing raters. A submitted label is an observation from its reviewer.

```powershell
$py = '.local/runtime/Scripts/python.exe'
# Rebuild the index if restoring the verified research data on another workstation.
& $py -m training.review_exchange_training_pixels
& $py -m training.exchange_label_review
# Replace this path with the actual completed export.
& $py -m training.exchange_label_review --accept "$env:USERPROFILE/Downloads/sentinel-item-review.json"
```

The next reliability experiment should use independently reviewed training boxes, estimate how often the transfer is actually visible, and report missed transfers and false alerts separately. Set the test and release criteria before opening a fresh camera panel. If too few items can be seen on both sides, additional staged footage with clearer objects and recorded holder changes is needed. The ten even-numbered Kyushu laboratory clips remain reserved.

**Verification on this laptop.** The 33 targeted Python tests passed on 8 December. A separate test in a fresh, offline Edge session passed source-size viewing, sequence playback, keyboard box entry, validation, reload, partial export, restore and narrow-screen layout. These checks exercise the research software. No participant annotations are counted from them.

```powershell
& .local/runtime/Scripts/python.exe -m pytest -o addopts='' -q tests/test_exchange_label_review.py tests/test_automatic_exchange_items.py tests/test_exchange_pose_localization.py tests/test_exchange_action_study.py tests/test_exchange_motion.py
node scripts/check_exchange_label_review.mjs
```

## Release decision on 1 December 2026

**Keep the installed model. The candidate recovered all six previously missed lab transfers, but its improvement did not carry over to surveillance footage.** One of eight new camera transfers triggered, on camera G436. Two of eight ordinary contacts triggered there as well. No transfer triggered on the other three cameras. The candidate failed five of the seven release checks. [Full paired predictions and release checks](../evaluation/visual-training/camera-action-results-20261130.json)

| Test and outcome counted | Installed | Candidate |
| --- | ---: | ---: |
| New MEVA transfers detected | 0/8 | 1/8 |
| New MEVA ordinary contacts falsely flagged | 0/8 | 2/8 |
| Earlier MEVA transfers detected | 0/10 | 0/10 |
| Earlier MEVA ordinary contacts falsely flagged | 0/10 | 2/10 |
| Previously missed EmaroLab transfers detected | 0/6 | 6/6 |
| Pre-contact windows from those lab trials falsely flagged | 0/2 | 0/2 |
| CAP controls falsely flagged | 0/35 | 0/35 |
| Cornell transfers detected / controls falsely flagged | 33/35 · 3/35 | 33/35 · 3/35 |
| SBU transfers detected / controls falsely flagged | 3/4 · 0/24 | 4/4 · 0/24 |
| Earlier EmaroLab transfers detected / controls falsely flagged | 0/4 · 0/2 | 4/4 · 0/2 |

These denominators refer to sampled windows. In the separate whole-video checks, both models flagged the cash and document clips and left the normal clip clear. The candidate also flagged 13 of 30 windows in the handshake clip. The installed model left that clip clear. The candidate flagged 10 of 18 cash windows, one of 33 document windows and zero of 57 normal windows. A clip counted as flagged if at least one complete window crossed its threshold.

Fitting used 526 training windows. Selection on 150 development windows chose the local-view radial-basis head at a threshold of 0.52 (rounded). It detected 5/7 development-camera transfers and falsely flagged 1/7 ordinary contacts there. The separate evaluation covered 183 windows plus the 138 full-clip control windows. On the 133 examples shared with the installed model’s archived reference, all decisions matched and the largest score difference was below 0.000001.

## Independent lab check and camera-crop diagnosis on 3 December

At Kyushu University’s LIMU site, both models saw the same 237 complete windows across five handover clips and five handshake clips. The installed model alerted on **all five handovers and all five handshakes**. The candidate alerted on **two handovers and zero handshakes**. The other ten verified LIMU recordings remain reserved. These are whole-clip labels. Multiple flagged windows in a clip count as one alerted clip. [Per-clip results and original frame indices](../evaluation/visual-training/limu-action-first-panel.json)

On the four-camera surveillance panel, the candidate produced a two-person crop for six of sixteen windows. Four of those six crops excluded all annotated participants, including three transfers. When the candidate used the full frame, some participants were only two to three pixels tall at the encoder input. That size describes the downsampled input and can differ substantially from the original recording.

For diagnosis, the same frozen classifier received crops centered on the participants identified by the dataset publisher. It flagged **3/8 transfers and 0/8 ordinary contacts**. The automatic system achieved **1/8 and 2/8** respectively. Even with publisher assistance it missed five transfers. The diagnostic used actor positions available only in labeled research data. [Crop coverage and diagnostic predictions](../evaluation/visual-training/camera-actor-diagnostic-20261201.json)

## Following wrists and objects

The next experiment trained a participant-pair selector using separate camera days. It had eleven matching and 467 nonmatching candidate pairs across 22 training windows. On 14 development windows the earlier crop and the pose selector each located the intended pair once. Even a perfect choice among the proposed pairs could have matched the annotated people in only five of the 14 windows. One of the 14 lacked a complete reference pair. The action classifier flagged 6/7 transfers and 1/7 ordinary contacts using the new selector. The corresponding older results were 5/7 and 1/7. The selector failed its localization criterion. [Pose experiment](../evaluation/visual-training/pose-localization-development-20261203.json) · [Proposal coverage](../evaluation/visual-training/pose-proposal-availability-20261203.json)

Review of the 22 training windows yielded three initial object tracks on two cameras. The 20 visible boxes identify approximate item locations in the original RGB frames. Four obscured or indistinct observations have no box. Holder A and B denote local participants in each recording. The labels come from agent inspection and await independent human verification. [Training annotations](../evaluation/visual-training/visible-item-training-20261203.json)

With an annotated starting box, simple appearance matching recovered 0/10 labeled receiver-side boxes at an intersection-over-union of at least 0.5. A pretrained NanoTrack tracker recovered 1/10 at four samples per second and 4/10 using every original 30 Hz frame. The denser comparison used 159 verified frames across the three clips and the same ten receiver-side boxes. These measurements describe tracking after manual initialization. [Sparse tracker results](../evaluation/visual-training/nanotrack-item-results-20261203.json) · [Native-frame results](../evaluation/visual-training/visible-item-native-tracker-20261203.json) · [NanoTrack source and checksums](../evaluation/visual-training/nanotrack-source-20261203.json)

## Research sources and splits

| Source | Purpose | Separation |
| --- | --- | --- |
| MEVA surveillance video | 22 new fitting examples and 16 reserved test examples. Each test camera has both annotated transfers and ordinary hand contact. | The 16 test examples come from distinct five-minute episodes on four cameras. Training and development use different days and cameras. The cameras belong to one facility and may share participants. |
| EmaroLab staged handovers | 21 additional clips examined before fitting. Twenty yielded 31 labeled windows of transfers or clearly separated participants before contact. | Participant pairs 1–5 belong to training and 6–7 to development. Six previously missed transfers from the earlier evaluation remain regression examples. |
| Prior SentinelAI research inventory | Provides additional interactions, including CAP controls, SBU interactions and Cornell handovers. Four earlier full-length staged controls exercise repeated alerts throughout a clip. | Within each original partition and source/class, selection follows a fixed hash of the example ID. No new train/test split was made for an already seen clip. |
| Kyushu University LIMU indoor interactions | Twenty original videos, ten handovers and ten handshakes, verified by ZIP CRC and local SHA-256. The downloaded AVI files are 320 × 240 at 15 frames per second. | Whole-clip labels only. The preselected first panel uses odd-numbered recordings from each class. Even-numbered recordings are reserved. No LIMU clip contributes to fitting or threshold selection. |

The MEVA clips and annotations come from the Multiview Extended Video with Activities project. EmaroLab credits Alessandro Carfì, Francesco Foglino, Barbara Bruno and Fulvio Mastrogiovanni. The Kyushu University Laboratory for Image and Media Understanding published the LIMU interaction data. Raw recordings stay in local research storage. Per-example sources and checksums are in the manifests. [MEVA project and attribution](https://mevadata.org/) · [EmaroLab source](https://github.com/EmaroLab/Handover-Dataset) · [LIMU publisher](https://limu.ait.kyushu-u.ac.jp/~resource/dataset/en/interaction_dataset.html)

## How the candidate works

The frozen torchvision R3D-18 video encoder represents the entire view. The project’s YOLO person detector also proposes a region around two people when it can locate them. A second encoder pass compares moving frames with a repeated middle frame to estimate the contribution of motion. Optical flow supplies additional movement measurements. The repeated frame is used only as a mathematical reference within the encoder. All evidence and predictions refer back to the original frames. Person rectangles cannot establish which object moved or precisely where a handover occurred. [Video encoder weights](https://download.pytorch.org/models/r3d_18-b3b3357e.pth)

The fitting code compares regularized linear and radial-basis heads. It chooses the input features, optional fallback to the installed model, and threshold using development examples. Source and class weights keep a large source from dominating. At evaluation, the candidate and comparator use their frozen thresholds. On known regression examples, the installed scores are checked against the records saved when that model was installed. Video scores are uncalibrated.

MEVA’s two source labels are `person_transfers_object` and `hand_interacts_with_person`. The selection code excludes overlapping annotations of these two classes. It cannot guarantee that every object is visible, identify an item or turn an ordinary touch into proof of an exchange. One camera contributes four of the eight transfer examples, another two, and the other cameras one each. Aggregate counts should be read alongside camera coverage.

The release criteria were written before seeing the new camera scores. The candidate needs at least four of eight transfers across three cameras, two more transfers than the installed model and at most one false alert on eight ordinary contacts. It must also pass the full staged controls, avoid additional CAP false alerts and recover at least two of six previously missed lab transfers. [Frozen criteria](../evaluation/visual-training/camera-reliability-protocol-20261130.md)

## Reproduction on this workstation

Use the project root and its existing research environment. The existing training inventory, installed comparator, original staged controls, YOLO weights and original R3D-18 weights are required. The R3D-18 file in `.local/models/exchange-action-pretrain` has SHA-256 `b3b3357ead25631ec9c57362ff2128a92d0427e01e2cd184951a44380c3f2e9d`. The application does not download or activate this research model on startup.

```powershell
$py = '.local/runtime/Scripts/python.exe'
& $py -m training.exchange_camera_challenge restore .local/datasets/exchange
& $py -c "from pathlib import Path; from training.emaro_data import inventory; inventory(Path('.local/datasets/exchange'), acquire=True, manifest=Path('evaluation/visual-training/action-lab-20261130.json'))"
& $py -m training.limu_exchange
$env:OPENBLAS_NUM_THREADS = '1'
& $py -u -m training.exchange_action_study fit
& $py -u -m training.exchange_action_study evaluate
& $py -u -m training.evaluate_limu_exchange
& $py -m pytest -q tests/test_exchange_action_study.py tests/test_exchange_motion.py
```

Fitting resumes verified feature work from `.local/exchange-action-features`. The trained head is in `.local/models/exchange-action-20261130/head.json`. A finished head or report is protected against overwrite. Use a separate research checkout for an independent rerun. A previously inspected evaluation panel becomes regression evidence for later model versions.
