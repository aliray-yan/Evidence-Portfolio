# Which way is up in a live picture

Written 25 December 2026, before any test video below was checked.

**Why:** a phone held sideways with auto-rotate off sends people lying on their side. On the owner's recordings, turned on purpose, the installed models then raised no handover alert (5 upright in each video) and flagged 9 of 14 (Testing4) and 4 of 8 (Testing3) ordinary five-second windows as fights (0 of 7 and 0 of 4 upright).

**First idea, rejected on development pictures:** comparing the person detector's scores in three directions. Its boxes show whether people stand or lie in the picture, but on Testing3 it scored upright and upside-down people almost equally.

**Rule.** The installed MediaPipe pose model (`pose_landmarker_lite`, up to three people, minimum scores 0.3) looks at the current picture. Each person's direction is the line from the middle of the hips to the middle of the shoulders. A person counts when the four points have a visibility of at least 0.5 and the line is at least 8% of the picture's long side. A look gives an answer only when every counted person points the same way, within 30 degrees of a quarter turn. An upside-down answer is ignored.

- Looks happen every half second.
- The first turn needs 3 looks in a row that agree. After a direction has been confirmed, a change needs 6.
- A look without an answer neither helps nor resets the count. A different answer resets it.

**Development:** Testing3, Testing4 and 45 EmaroLab videos, each also turned left and right, chose the 8% and the numbers of looks.

**Test, run once:** the complete CAP phone videos that supplied no development clip, each upright and turned left and right.

**It is switched on only if all of these hold:**

1. At most 5% of the upright videos are ever turned.
2. At most 5% of the sideways copies end in a wrong new direction.
3. At least 80% of the sideways copies end upright, among videos in which at least three looks at the upright picture give an answer.
4. One look takes at most 0.1 s (median) on this laptop.

**Not covered:** no footage of a person lying on the floor alone was available.

## Result of the first test: failed

Forty complete CAP videos. Eight of the 40 upright videos (20%) were turned at some point; the limit was 5%. Two of 80 sideways copies ended in a wrong direction and 75 of 78 were corrected. The mistakes came from people bending over, sitting far away or lying on a bed, and once from a false detection before the person had fully appeared. This rule was never switched on.

## Second rule

Chosen on the 87 development videos, which now include those 40. Two things changed:

- **Legs:** the line from the ankles to the hips must point the same way as the back. The pose model's estimated ankle positions are used even when the legs are hidden or outside the picture. A person whose back and legs disagree makes the look give no answer.
- **Counting:** every answer adds one to its direction (at most 10) and takes one from the others. The picture is turned when another direction leads the current one by 4.

On the development videos this turned none of the 87 upright ones and corrected 168 of 174 sideways copies; two ended wrong and four stayed unchanged. After a phone was turned midway in Testing3 and Testing4, the change took seven looks (3 to 3.5 s).

**Second test, run once:** all 120 UT-Interaction videos (pushing, punching, kicking, hugging, pointing, shaking hands), one recording per pair and camera from Cornell pairs without a development clip, and the eight stock control videos. None had been used for this rule. Videos under two seconds are left out because they allow too few looks. The four pass marks stay the same.

**Easier than the first test:** most people in this footage stand, and nobody lies down. The CAP videos were harder and are no longer independent.

## Result of the second test: passed

141 videos (119 UT, 14 Cornell, 8 stock). [Every video](<picture-direction-test2-20261225.json>) · [First test](<picture-direction-test1-20261225.json>)

| Mark | Result |
|---|---|
| Upright videos ever turned, at most 5% | 2 of 141 (1.4%): met |
| Sideways copies ending wrong, at most 5% | 0 of 282: met |
| Sideways copies corrected, at least 80% | 259 of 264: met |
| One look, at most 0.1 s | 0.066 s median, 0.118 s for the slowest 5%: met |

Both wrong turns were in stock close-ups (`cash-report`, `documents`) that show hands and parts of bodies. Two of eight such videos is a high share, so close-ups of hands remain a risk.

**Change after the test, for speed:** once a direction has the full ten points, the next look comes after 2 seconds instead of half a second, until an answer disagrees. The final code was run again on the saved body points of both sets: the counts above were the same, and no upright development video was turned. These videos were already opened, so this is a check for damage and not new evidence.
