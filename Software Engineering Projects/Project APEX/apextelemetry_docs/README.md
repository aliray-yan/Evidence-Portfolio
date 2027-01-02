# ApexTelemetry + Apex Racing Simulator planning pack

Revised on 2026-10-15 for an Android-first, simulator-generated telemetry project with optional OpenRouter AI assistance.

- [`PRD.md`](PRD.md) — product scope, Android simulator requirements, advanced-but-bounded vehicle dynamics, telemetry contract, analytics architecture, security, phased roadmap and acceptance criteria.
- [`CODING_AGENT_PROMPT.md`](CODING_AGENT_PROMPT.md) — copy-paste master prompt for Codex or another coding agent. It enforces a real Android-to-local-server-to-dashboard flow, forbids user-facing fake telemetry, and specifies a safe, optional OpenRouter AI assistant.

- The PRD’s Section 20 covers public F1 reference-data constraints, original-game/asset boundaries, visual quality goals, Android performance, and why package size alone is not a quality target. Read it before adding datasets or assets.

## Product shape

Apex Racing Simulator runs on an Android phone. Its vehicle model generates timestamped state while the user drives. The game streams the data over the local Wi-Fi network to ApexTelemetry running on the user's computer. A browser dashboard displays live data and supports session storage, replay, lap comparison, event investigation and explainable alerts.

## First milestone

Start with Phase 0 (inspect the repository and tooling) and Phase 1 (the end-to-end thin slice). Do not implement every advanced physics subsystem before the data path works. The first acceptance test is: drive on Android, observe physics-derived values live in the dashboard, then restart the server and confirm the session persists.

## Local-first commitment

No paid services, mandatory cloud accounts, remote telemetry uploads, or downloaded racing datasets are required. A one-time internet connection may be needed to install developer tooling/dependencies. Normal telemetry remains local. If the user explicitly enables the optional AI assistant, selected context is sent to OpenRouter; free model availability and rate limits may change, and AI gracefully disables when unavailable.

## New decisions in v2.2

- Public F1 timing/telemetry may inform offline calibration only where source terms permit. Do not bundle or redistribute raw data by default; third-party tooling does not grant rights to the underlying dataset.
- Build an original racing game inspired by the genre, not a direct clone of Real Car Racing. Use original or properly licensed assets and maintain an asset register.
- Target high-quality mobile visuals through profiling and scalable graphics, not an arbitrary 10–15 GB download target.

Useful references:
- FastF1 project: https://github.com/theOehrly/Fast-F1
- Formula 1 guidelines: https://www.formula1.com/en/information/guidelines.4EOKE9RRqevL4niTK9kWyt
- Godot mobile rendering limitations: https://docs.godotengine.org/en/3.6/tutorials/advanced/mobile_rendering_limitations.html
- Godot GPU optimisation: https://docs.godotengine.org/en/latest/tutorials/performance/gpu_optimization.html
