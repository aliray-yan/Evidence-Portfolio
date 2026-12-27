# Closer view before the handover model

Written 24 December 2026, before any clip below was scored with a closer view.

**Why:** on one phone video the installed model scored three handovers 0.11–0.24 on the whole picture and 0.90–0.96 on a crop chosen by hand after seeing the video. This asks whether an automatic crop helps on other footage. That video is development footage and does not count towards the result.

**Finding the crop.** YOLO26n finds people in samples 1 and 5 of each eight-sample window (480 pixels, minimum score 0.35, boxes drawn around a pair removed). In each looked-at sample the rule takes the two people with the smallest sideways gap relative to their height, among pairs whose heights differ by at most a factor of two. The crop covers those pairs in both samples and stays fixed for the window. With no such pair, or people under 60 pixels tall, there is no closer view and the whole-picture score is used alone.

**Options compared on development clips only:**

- Body part, as a share of each person's box height measured from its top: `upper` 0–75%, or `middle` 12–90%. Each side is widened by 5% of the taller person's height.
- Use: `replace` the whole-picture score, or flag when `either` view passes.
- Cutoff for the closer view: 0.60, 0.70, 0.80 or 0.90. The whole picture keeps 0.60.

**Development clips:** the train and dev clips of EmaroLab and MEVA, and the dev clips of CAP, Cornell and SBU. The option is chosen by the highest average share of handovers caught over the four sources that contain them, among options that add no more than 3 percentage points of false flags over all ordinary development windows. Ties go to fewer false flags, then the higher cutoff.

**Test, opened once after the option is fixed:** the test clips of CAP, Cornell, SBU, EmaroLab (both sets), MEVA and the four-camera challenge. The installed model has been scored on these before, but no closer-view rule was chosen with them.

**It is switched on only if all of these hold:**

1. At least 5 more handovers caught across EmaroLab, MEVA and the challenge.
2. At most 1 handover lost across Cornell and SBU.
3. At most 3 more ordinary windows flagged across all test sources.
4. On complete ordinary CAP phone videos, scored four times a second as the app does, at most 2 more videos with an alert.

The ten even-numbered LIMU recordings stay unused. If a mark is missed, the closer view stays off and the result is recorded.

## Addendum: the rule on continuous video

Written 24 December 2026 after the clip test (marks 1–3 met) and before any complete video was scored.

Continuous video produces a new window at every sample. The people are found in every sample, and each window still uses samples 1 and 5. To avoid a slightly different crop each time, the previous crop is kept while it overlaps the new one by at least 0.7 (intersection over union). When the crop changes, the eight samples in the window are encoded again with the new crop, so no window mixes two views. The 0.7 was chosen for cost and was not tuned on scores.

Mark 4 uses this exact application code with the installed runtime on all 47 CAP videos, next to the whole-picture code on the same decoded samples. Complete EmaroLab development recordings are also run to check that the held crop still finds handovers. That second check is a sanity check, not a mark.

**Change for speed, also before any CAP video was scored:** after two EmaroLab development videos the code was too slow for live video. People are now looked for in every second sample, and the sample in between reuses the last answer, at most a quarter of a second old. Samples that need a new crop are encoded together in one batch.

**To save time on mark 4:** the whole picture is scored only for CAP videos where the closer view raised an alert. A video flagged only by the whole picture would then go unnoticed, which can make the closer view look worse but never better.

## Change after the test

At the user's request, uploads now check the whole picture first and use the closer view only when it raises nothing (`middle`, `either`, 0.60). This was decided after the test clips were opened. On the saved scores it catches 44 of 67 handovers with 6 of 116 false flags, against 43 and 5 for the tested option. Live video keeps the tested option because both views are too slow there.
