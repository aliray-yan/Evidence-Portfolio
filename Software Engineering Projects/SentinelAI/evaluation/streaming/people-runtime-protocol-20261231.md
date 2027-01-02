# Finding people on the graphics chip

Written 31 December 2026, before the converted model was run.

**Why.** With two cameras, 55–78% of the video is checked for handovers. The person finder (YOLO26n) still uses the processor, in every second sample of each camera.

**Change.** The same weights in full precision run on the Intel graphics chip for upright and sideways 16:9 pictures (network input 288 × 480 and 480 × 288). Picture preparation and box selection stay the installed library's own code. Any other picture shape, and any failure, uses the processor as today.

**Marks for agreement**, on at least 500 pictures from development footage (set A, CAP and EmaroLab development recordings), upright and sideways:

1. the same number of people in every picture;
2. no box edge differs by more than 0.002 of the picture size, no score by more than 0.005;
3. no handover window changes between alert and no alert when set A videos run through the live code.

**Marks for benefit.** Two cameras at once for 60 seconds each through the real analysis code, in the order processor, graphics chip, graphics chip, processor, so that a slow drift of the laptop affects both alike:

4. the average share of video checked for handovers rises by at least 10 percentage points;
5. the share of fight windows missed rises by no more than 5 percentage points;
6. at least 700 MB of memory stays free.

It is switched on only if all six are met.

## Graphics chip rejected, plan changed

Added 31 December 2026, before any two-camera run.

The graphics chip failed mark 2: over 1,474 pictures the number of people always matched and boxes moved by at most 0.0005, but one score differed by 0.006. The cause is that the chip sometimes gives a different answer for the same picture: 1 of 808 repeats with one picture shape and 16 of 1,652 when the shapes alternate. A setting for higher accuracy did not help. The installed handover encoder was checked for the same fault: 964 repeats on the same chip, none different.

The same converted network on the **processor** gave identical answers in 100 of 100 repeats. It took about 26 ms instead of 50 ms and about 55 ms of processor time instead of 350 ms. This version is tested instead, in the order installed, converted, converted, installed. Marks 1 to 6 stay as written, with one more:

7. 1,000 repeats, alternating between the two picture shapes, all give identical answers.

## Result: all marks met, switched on

Added after measuring on 31 December.

- **Agreement:** 1,114 pictures with 1,314 people: the same number of people every time, boxes within 0.0001, scores the same to three decimals. 1,000 of 1,000 repeats identical. The live code on all seven set A videos gave the same decision in all 1,527 windows (largest score difference 0.00003).
- **Two cameras:** on average 93% checked for handovers instead of 74%, 19 points more (10 needed). Missed fight windows did not rise.

| Run, in order | Person finder | Checked for handovers, two cameras | Fight windows missed | Handover result delay (p95) | Lowest free memory |
|---:|---|---:|---:|---:|---:|
| 1 | before | 78%, 71% | 1 of 10, 1 of 11 | 2.6–3.0 s | 1.7 GB |
| 2 | converted | 96%, 91% | 1 of 10, 1 of 10 | 1.5–2.3 s | 1.6 GB |
| 3 | converted | 93%, 91% | 1 of 10, 1 of 10 | 2.3–2.6 s | 1.7 GB |
| 4 | before | 75%, 70% | 1 of 10, 1 of 10 | 3.2–3.4 s | 1.0 GB |

These are short runs with recorded video and no reviewer's browser open. They say nothing about detection accuracy. [Numbers](people-runtime-20261231.json)
