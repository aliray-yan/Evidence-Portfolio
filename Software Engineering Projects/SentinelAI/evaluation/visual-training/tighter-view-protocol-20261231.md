# A tighter closer view for the handover model

Written 31 December 2026, before any clip or video was scored with the new crops.

**Why.** The closer view reaches from the shoulders to about the knees, so hands stay small. In Testing4 a tighter area, chosen by hand after seeing the video, raised four cap handovers from at most 0.22 (three of them) to 0.43, 0.97, 0.79 and 0.97. The model also fits each crop into a square, so with two people side by side, cutting only the legs hardly enlarges the hands. The sides are therefore trimmed as well.

**Known in advance.** On 24 December a crop from the head to 75% of the body did slightly worse than today's crop on the development clips (54 against 55 handovers). On set A today's live code finds 19 of 31 handovers, none of the 11 bottle handovers, and gives 29 false alerts.

**Unchanged:** the handover model, its limit of 0.60, how the two people are found, how long a crop is held, and one view per window as in live video. With no pair the whole picture is used.

**Options.** Height is a share of each person's box from its top. "Trim" cuts that share of a person's box width from the outer side of the left and right person.

| Name | Height | Trim |
|---|---|---|
| today | 12–90% | none, 5% margin |
| waist | 12–65% | none, 5% margin |
| chest | 25–65% | none, 5% margin |
| waist-inner | 12–65% | 25% |
| chest-inner | 25–65% | 50% (from the middle of one person to the middle of the other) |

**Development footage only:** the 243 development clips of 24 December; the seven set A videos (31 handovers); the odd-numbered LIMU clips (5 handover, 5 handshake). Testing3 and Testing4 cannot be used because their pictures were deleted after the diagnosis.

**Counting.** As on 25 December: a handover in set A is found when an alert window ends 0 to 2.1 s after the item changed hands; a LIMU handover clip is found when it has any alert. All other alerts are false, and false alerts less than two seconds apart count as one.

**An option passes only if, compared with today's crop on the same footage:**

1. it finds at least 4 more handovers in the videos;
2. it gives no more false alerts in the videos;
3. it loses at most 1 handover in the clips;
4. it flags at most 1 more ordinary clip.

Among passing options the one with the most handovers in the videos is chosen, then the fewest false alerts, then the larger crop. If none passes, the idea is rejected and today's crop stays.

**Passing here does not switch it on.** Set A is one pair in one room. The final test needs handover footage not used before, with other people. The ten reserved even-numbered LIMU clips stay closed now: today's crop already finds all five odd-numbered LIMU handovers, so those clips can show harm but hardly any gain.

## Result: rejected on development footage

Added after scoring on 31 December. No option met all four marks, so today's crop stays.

| | Handovers found in videos, of 36 | False alerts in videos | Handovers found in clips, of 106 | Ordinary clips flagged, of 137 |
|---|---:|---:|---:|---:|
| Today | 24 | 34 | 55 | 2 |
| waist | 13 | 12 | 46 | 1 |
| chest | 11 | 6 | 40 | 0 |
| waist-inner | 24 | 31 | 51 | 3 |
| chest-inner | **31** | 29 | 51 | 5 |
| Needed | 28 or more | 34 or fewer | 54 or more | 3 or fewer |

- `chest-inner` met both video marks. It found 6 of the 11 bottle handovers, where today finds none, and all 20 money handovers. It failed both clip marks: three fewer EmaroLab handovers and one fewer MEVA, and three more ordinary clips flagged.
- Cutting only the legs (`waist`, `chest`) made things worse. It removed many false alerts, but also about half of the handovers.
- Handshakes in set A still gave 10 false alerts with `chest-inner`, the same as today.

**Notes on the run.** Today's scores were reused from 24 and 25 December; one LIMU video scored again gave the same values. The run stopped once because the measuring script did not handle two people standing almost in front of each other. A crop narrower than a quarter of its height now uses the untrimmed sides. This detail was not in the rule above; it was set before any result was read. [Numbers](tighter-view-development-20261231.json)
