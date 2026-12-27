# Fight model retraining protocol, 23 December 2026

Written before any candidate was trained or scored.

## Why

The installed model `rwf-r3d18-v1` flagged none of 30 staged kicks, punches and pushes, and it flagged an ordinary handshake and a documents handover. It was trained only on RWF-2000.

## Training footage

| Source | Terms | Use |
|---|---|---|
| RWF-2000 | Research; the owner confirmed authorized use for the first model | The original 1,271 training and 318 development clips, matched by SHA-256 |
| AIRTLab violence dataset | Released for research and education | Clips in both camera views. Contiguous blocks of clip numbers form training and development, and both views of an action stay together |
| SBU Kinect Interaction v2 | Research only | Participants 01, 02 and 07 for training; 03 and 05 for development |

AIRTLab does not say which actors appear in each clip, so its development clips are not independent people.

## Test footage, never used for training, selection or the threshold

| Panel | Contents |
|---|---|
| RWF-2000 held-out | The same 400 clips used for the first model |
| UT-Interaction | All 120 clips: 60 kicks, punches and pushes; 60 handshakes, hugs and pointing |
| SBU participants 04 and 06 | 12 kicks, punches and pushes; 16 other interactions |
| Cornell handovers | Every fourth readable recording; ordinary handovers only |
| CAP handheld | Ordinary activities only |

The 13 videos from the 22 December customer check are reported as a known-problem check. They are not blind.

The ten reserved LIMU clips stay unopened.

## Candidates

All use the same R3D-18 network, input frames and size, so the application's speed does not change. Each starts from Kinetics-400 weights.

- **A:** train the last block, as before, with the added footage.
- **B:** train the last two blocks.
- **C:** train the whole network with a smaller rate for early layers.

One candidate and one threshold are chosen on development footage only: the highest mean of RWF balanced accuracy and staged balanced accuracy, with an RWF false-alarm rate no higher than the installed model's 30 of 162.

## Release rules

The candidate replaces the installed model only if every rule passes at its chosen threshold.

1. RWF held-out: at most 37 false alarms in 200 calm clips, and at least 172 of 200 fights caught.
2. UT-Interaction: at least 30 of 60 violent actions caught, and at most 6 of 60 others flagged.
3. SBU held-out people: at least 8 of 12 violent actions caught, and at most 2 of 16 others flagged.
4. Cornell and CAP: no more false alarms than the installed model on each panel.

If a rule fails, the installed model stays and the result is recorded.

## Amendment, 23 December 2026 19:11, while the training run was still queued

No candidate existed when this was written.

- Scoring the installed model showed that phone videos with a rotation tag reached every detector lying on their side: 26 of the 47 CAP videos. The application now turns them upright before analysis, and the panel script uses the same preparation step.
- First CAP score, before that fix: 34 of 47 ordinary videos wrongly flagged (20 of the 26 sideways, 14 of the 21 upright). Cornell and CAP are scored again with the fix, and the corrected scores are the ones rule 4 uses.
- Rule 4 is stricter for CAP: the candidate must wrongly flag **fewer** CAP videos than the installed model. An equal number fails. Cornell is unchanged.
