# New visual-transfer controls — 14 November 2026

Four additional licensed stock videos were selected before inference and were
not used to fit this model or select its threshold. Six evenly spaced snapshots
per video were inspected by the coding agent before labels were frozen. This
is a small convenience check, **not independent human annotation, field accuracy,
currency recognition or proof of bribery**. Actors are not alleged to have done
anything wrong; document handovers are legitimate object transfers.

The installed native DINOv2/GRU model and its unchanged threshold of 0.60 were
evaluated once on the original downloaded files. All outcomes are retained:

| Clip | Expected visible transfer | Model flagged clip | Maximum uncalibrated score |
| --- | --- | --- | --- |
| Report followed by cash-like handover | Yes | Yes | 0.9619 |
| Documents, followed by a handshake | Yes | Yes | 0.9528 |
| Handshake followed by a chess game | No | **Yes — false alert** | 0.9388 |
| Person picks up paper from a desk | No | No | 0.2368 |

A clip counts as detected if any complete eight-frame window is flagged. This
does not establish precise action onset. The mixed document/handshake clip also
cannot establish that the model attributed its score to the intended action.
The chess control contains hand movements and chess-piece manipulation as well
as a handshake; its false alert cannot be attributed specifically to the
handshake without temporal annotation. No threshold was changed to hide it.

The detector stays **experimental, pending human review**. Its known-stock
screening passed, but that result did not generalize perfectly to these new
examples. Broader source-separated negatives, temporal labels, blinded reviewer
agreement and false-alerts-per-hour measurements are still needed before a
reliability claim. These exposed examples must now be treated as development
evidence; future tuning requires another untouched evaluation set.

## Sources and allowed purpose

Downloaded for local model evaluation only, not training, public stock
redistribution or allegations about the people shown. Original media stays in
ignored `.local/visual-exchange-fresh-20261113/`. Public provenance contains URLs
and hashes; reports contain scores and timestamps, not media. The folder/date
and receipt script were prepared on 13 November; the two Mixkit downloads
finished on 14 November (their original receipt's fixed date is historical).

- **Report/cash-like handover:** Tima Miroshnichenko,
  [Pexels video 6693622](https://www.pexels.com/video/handing-over-report-and-money-6693622/),
  under the [Pexels License](https://www.pexels.com/license/).
- **Documents:** Kindel Media,
  [Pexels video 7981961](https://www.pexels.com/video/person-handing-documents-7981961/),
  under the [Pexels License](https://www.pexels.com/license/).
- **Chess handshake:**
  [Mixkit video 100097](https://mixkit.co/free-stock-video/two-individuals-a-man-and-a-woman-perform-a-handshake-100097/),
  under its [Stock Video Free License](https://mixkit.co/license/modal/videoFree/).
- **Paper pickup:**
  [Mixkit video 39849](https://mixkit.co/free-stock-video/hand-of-a-person-taking-a-blank-sheet-of-paper-39849/),
  under its [Stock Video Free License](https://mixkit.co/license/modal/videoFree/).

The exact downloaded URLs, SHA-256 hashes, credits and frozen labels are in
`evaluation/visual-controls-fresh-20261114/manifest.json`. The report binds that
manifest by hash and records every window in
`evaluation/visual-controls-fresh-20261114/results.json`. Inspection sheets are
kept alongside the local source files. Do not modify the frozen manifest after
evaluation; add an explicitly separate annotation revision if necessary.

## Reproduce

Use the same hash-verified local files or obtain them from their attributed
source pages. Run separately from streaming benchmarks. Choose a fresh output
filename so earlier outcomes are preserved:

```powershell
.\.local\runtime\Scripts\python.exe -m training.evaluate_fresh_exchange --bundle .local/models/exchange-reviewed-9dcdef5530fa --runtime .local/models/exchange-reviewed-9dcdef5530fa/runtime --manifest evaluation/visual-controls-fresh-20261114/manifest.json --media .local/visual-exchange-fresh-20261113 --output .local/exchange-research/fresh-repeat.json
```

This command performs actual video inference. It does not retrain, activate a
model, contact a cloud service or write case decisions.
