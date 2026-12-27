# SkinVision AI

An AI-assisted, non-diagnostic visual skin analysis app, built from the
attached PRD. Real FastAPI backend, real Next.js frontend, and — as of
this version — real trained models, wired in and active by default.

## Current status

| Piece | Status |
|---|---|
| Frontend (Next.js, all 3 screens, full upload flow) | Real, working |
| Photo checks (face, size, focus, lighting) | Real, working (OpenCV). Independent of camera resolution |
| Where the model looked (per-finding attention map) | Real, computed from the classifier itself |
| Rule-based recommendation engine | Real, working |
| API contract, validation, error handling | Real, working |
| Skin-concern classifier (EfficientNet-B0) | **Trained, active by default.** Covers 8 concerns. It also has an output for acne scarring, but never learned it (F1 0.0), so the app leaves that out |
| Spot detector (bounding boxes, YOLOv8n) | **Trained, but weak: validation mAP50 = 0.148.** Its outlines are off by default in the UI. [`ml/kaggle_detector.ipynb`](ml/kaggle_detector.ipynb) retrains it; that has not been run on real data yet |

Both models were trained on Kaggle (Tesla T4). If either checkpoint is
ever missing or fails to load, the backend automatically falls back to
a heuristic computer-vision placeholder rather than crashing — see
[`docs/model_card.md`](docs/model_card.md) for how that works and what
each model can and can't do.

## Running it locally

See [`QUICKSTART.md`](QUICKSTART.md) for full, copy-pasteable setup —
**you do not need to train anything to run the app** (trained
checkpoints are already included). Short version:

### Backend
```bash
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
pip install -r requirements-ml.txt   # needed for the trained models
uvicorn app.main:app --reload --port 8000
```
Runs the test suite:
```bash
pytest
```

### Frontend
```bash
cd frontend
npm install
cp .env.local.example .env.local
npm run dev
```
Tests: `npm test`, `npm run lint`, `npm run build`.

Open http://localhost:3000. The frontend expects the backend at
`http://localhost:8000` (configurable via `NEXT_PUBLIC_API_URL`).

## Project layout
```
backend/    FastAPI app — quality checks, classifier/detector, recommendations
  app/ml_models/   Trained checkpoints live here (classifier + detector)
frontend/   Next.js 16 (App Router) + Tailwind v4
docs/       Model card, privacy notes, dataset audit template
ml/         Dataset audit + training scripts (for retraining/improving either model)
QUICKSTART.md   Full step-by-step, including retraining and troubleshooting
```

## What's not built yet
- **A better detector.** The retraining notebook is ready but needs a
  GPU and the original dataset; see `ml/README.md`.
- The fairness/bias audit from PRD section 11 — hasn't been run on
  either trained model yet.
- Deployment/infra (PRD section 21 phases 11-13).

## Privacy
No uploaded photo is ever written to disk, logged, or passed to a third
party. The browser strips its metadata before uploading, and the backend
keeps it in request memory only.
See [`docs/privacy.md`](docs/privacy.md).
