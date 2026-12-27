# Teaching the handover check with phone footage

Written 25 December 2026, before any model was trained on the owner's set A videos. When this was written, only one set A result was known: today's live code flags 25 of 236 windows in `5-own-items`, where nothing is handed over.

**Footage.** Set A is seven phone videos of the same two people in one room: 11 bottle handovers, 10 money handovers, 10 money handovers filmed closer, and one video each of handshakes, empty hands (mostly waving), own items and pretend punches. The moments of the 31 handovers were read by eye from pictures every half second. Set B, with other people and another room, does not exist yet.

**Training.** The same small model as in the [first second check](second-check-protocol-20261225.md): the research training clips plus set A, each window also mirrored. A set A window is a handover example when the item changes hands inside it, at least 0.4 s after its start and 0.3 s before its end. Windows that only touch a handover are left out. Everything else is a "no handover" example. Each source and label has equal weight. Five copies with different random starts are averaged.

**Two ways to use it are compared:**

- **both must agree:** an alert needs today's model (0.60) and the new one;
- **new one alone:** the new model replaces today's score in live video.

Limits for the new model: 0.1 to 0.9 in steps of 0.1. One passing window is enough, or two in a row are needed.

**Development footage, not used for training:** the development clips of all research sources, the odd-numbered LIMU clips, Testing3 and Testing4. Today: 13 handovers found and 7 false alerts in those videos; 45 handovers found and 2 false flags in the clips.

**Choice:** the option with the fewest false alerts in the development videos among those that keep at least 12 handovers there, keep at least 42 in the development clips and have at most 2 false flags in the clips. It must remove at least half of the 7 false alerts. Ties go to more handovers found, then to "both must agree", then to the lower limit. If nothing qualifies, the idea is rejected.

**Set A itself** can only be checked by leaving parts out: each video is cut into two halves, and each half is scored by a model that did not train on it. The people and the room are the same in both halves, so this result is too favourable and is only reported.

**Weakness known in advance.** The person in the striped shawl also appears in Testing3, and the owner's family appears in several recordings. Good results there do not show that it works on strangers.

**Final test, opened once after the option is fixed.** Set B decides: at least 80 % of its handovers found, no more handovers lost than one compared with today's code, and at most half of today's false alerts. Before set B exists, the new model is **not** switched on for normal use. The ten reserved even-numbered LIMU clips stay closed until then as well.

## Result: rejected on development footage

Added after scoring on 25 December. No option met the marks. "Both must agree" with limit 0.1 came closest: 12 of 13 handovers kept, 5 false alerts left, 3 allowed. All five were LIMU handshakes between people the model had not trained on.

| Set A | Handovers found today | False alerts today |
|---|---:|---:|
| Bottle | 0 of 11 | 0 |
| Money, 2 m | 10 of 10 | 0 |
| Money, 1 m | 9 of 10 | 0 |
| Handshakes | – | 10 |
| Waving | – | 0 |
| Own items | – | 9 |
| Pretend punches | – | 10 |

Checked in halves (same people and room, so too favourable), "both must agree" at 0.5 kept the same 19 handovers and left 1 of 29 false alerts. The new model alone at 0.5 also found 8 of 11 bottle handovers, but gave 12 false alerts in set A. So the model can learn this scene; it needs more people and rooms before that carries over.

**Money.** The object finder named money in 0 of 30 pictures around the handovers at 2 metres and 3 of 30 at 1 metre. At 2 metres the note is hidden by the fingers even in the full 1280 × 720 picture.

[Numbers](phone-footage-development-20261225.json)
