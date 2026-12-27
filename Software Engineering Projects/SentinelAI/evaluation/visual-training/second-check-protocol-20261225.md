# A second check before a live handover alert

Written 25 December 2026, before any second check was trained or scored.

**Why.** In the live phone tests a handshake (Testing8) and empty hands (Testing9) were flagged as handovers with scores of 0.87 to 0.96, as high as real ones. The installed model was trained on whole pictures. Live video shows it the closer view of two people, which it never saw in training.

**What was measured first, with the installed model and the live code (one view per window, four samples a second):**

- UT-Interaction clips (handshake, hug, kick, point, punch, push): no alerts in the clips scored so far. The model was trained on these clips, so they say nothing about new video.
- LIMU, odd-numbered clips (opened earlier): 5 of 5 handover clips flagged and 3 of 5 handshake clips flagged.
- Testing3: all three handovers flagged, plus a handshake at 14.8 s and hand movements at 20 to 22 s.
- Testing4: five of eight handovers flagged, no false alert.

**The second check.** A small extra model with the same design as the installed one reads the same picture features and is trained on the closer view, with the whole picture where two people are not found. An alert needs both models. It can only remove alerts, never add one. The installed model does not change.

**Training footage:** only the training clips of SBU, Cornell, CAP, UT, EmaroLab and MEVA. Each source and label gets equal weight. Five copies with different random starts are averaged, so one lucky start cannot decide.

**Options compared on development footage only:**

- limit for the second check: 0.1, 0.2, 0.3, 0.4, 0.5 or 0.6;
- one passing window is enough, or two in a row are needed.

**Development footage:** the development clips of all sources, LIMU odd-numbered clips, Testing3 and Testing4.

**Choice:** the option with the fewest false alerts in the development videos (alerts less than two seconds apart count as one) among those that lose at most 1 of the 13 real handover events found today (5 LIMU clips, 3 in Testing3, 5 in Testing4) and at most 3 of the handovers found today in the development clips. Ties go to fewer lost handovers, then to the lower limit. If no option removes at least half of the false alerts in the development videos, the idea is rejected and no test footage is opened.

**Test, opened once after the option is fixed:**

1. Test clips of all sources (used in earlier studies, not for this one): at most 2 of the handovers found today are lost, and there are no more false flags than today.
2. Only if mark 1 is met, the ten reserved even-numbered LIMU clips: at most 1 handover clip found today is lost, and at least half of today's flagged handshake clips are no longer flagged.

A window rule needing two in a row cannot be measured on single test windows; it is then measured on the LIMU clips only.

It is switched on only if all marks are met. A new live phone test follows in either case.

## Result: rejected on development footage

Added after scoring on 25 December. Today the live code finds 13 of 13 development events and gives 7 false alerts. Every option of the second check left 1 or 2 false alerts but kept at most 10 of the 13 handovers; 12 were needed. It rejected all three handovers in Testing3 (scores near 0), so it does not recognise phone footage. No test clip and no reserved LIMU clip was opened. Needing two passing windows in a row, without a second model, kept 12 of 13 but still gave 5 of the 7 false alerts. [Numbers](second-check-development-20261225.json)
