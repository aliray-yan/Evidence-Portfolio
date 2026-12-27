# People zoom before the fight model

Written 23 December 2026 20:38, before any zoomed clip was scored.

**Question:** does showing the fight model only the part of the picture with people in it help in places it was not trained on?

**One fixed setting, no tuning.** In each five-second window the YOLO26n person detector looks at 5 of the 16 frames (numbers 1, 5, 9, 13 and 16) at 480 pixels, minimum score 0.35. The crop covers every person found in those frames, plus 25% on each side, widened to the model's 171:128 shape, and never smaller than 40% of the frame in either direction. The same crop is used for all 16 frames. With no person found, the whole frame is used. Each model keeps its own threshold.

**Clips:** UT-Interaction (120), SBU participants 04 and 06 (28) and CAP phone videos (47), with the installed model and the retrained one. CAP frames are turned upright by the decoder instead of the server's conversion, so the unzoomed CAP score is measured again the same way.

**What the result can decide:** these clips have already been scored once, so this is a feasibility check. Zoom goes no further unless, for one model, it catches at least 10 more of the 60 UT attacks without more UT or CAP false alarms than that model has unzoomed. Even then it is not switched on: it would first need its own training run and the RWF-2000 held-out test.
