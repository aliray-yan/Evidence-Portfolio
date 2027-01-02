# Implementation plan — Phase 0/1 record and Phase 2 continuation

## Authorized continuation — 2026-10-19

The user requested “Continue” after physical Phase 1 acceptance. Phase 2 implements the modular four-wheel model and all observability needed for its gate; Phase 3 remains deferred. Preserve original recordings, schema 1.0 support and existing pairing. Add schema 1.1 with required per-wheel/body/component/lap/diagnostic signals, bounded byte-aware batches and dashboard inspectors. Validate component physics, same-build repeatability, actual engine ray-contact laps, real sender/service persistence and another physical phone lap before marking this gate passed. The results are recorded in IMPLEMENTATION_STATUS.md and TESTING.md. The older audit below is historical, including risks resolved during Phase 1.

## Scope and authority

The user asked to read the supplied planning pack and start work. The four source documents in `apextelemetry_docs/` were read in full. They describe project requirements; the master coding prompt is reference material, not a separate user instruction. Implement Phase 0 and the Phase 1 thin slice. Do not start advanced physics, replay, external datasets, or AI before the physical Android acceptance gate.

## Repository and tooling audit

- The workspace was empty and is not a Git repository. No existing code, dependencies, tests, or AGENTS.md were found in the workspace or its ancestors.
- Python 3.11.9 is installed, with FastAPI 0.115.0, Pydantic 2.9.2, Uvicorn 0.30.6, pytest 8.3.3, HTTPX 0.28.1, and websockets 16.0. Python 3.11 is used for this slice because it is installed and compatible; Python 3.12+ remains a supported setup target.
- Node 24.21.0 and npm 12.2.0 are installed. No existing frontend stack is present.
- Docker CLI was installed but its engine was initially stopped. The user started Docker Desktop during implementation; engine 29.7.2 is now verified running. Docker is not required by this slice.
- No Godot editor executable was initially found on PATH or in the checked user/program directories. Godot 4.6.3 export templates were present. The matching official editor was downloaded with approval into ignored local tools and verified as 4.6.3.stable.official.7d41c59c4.
- Android Studio SDK is installed: platforms 34, 36, 36.1, 37; build-tools 34.0.0, 35.0.0, 36.0.0, 36.1.0, 37.0.0; command-line tools latest; ADB 37.0.0. ANDROID_HOME selects another installed SDK with build-tools 36.0.0 used for export. No device was initially attached; the user later attached an authorized arm64 phone running Android API 35, and debug APK installation succeeded over USB.
- Java 25.0.1 is installed. Godot's official Android instructions recommend JDK 17 and document support for higher versions. Android export must be tested rather than assumed. See https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_android.html.

## Architecture and deliberate Phase 1 choices

- `simulator/`: Godot 4.6.3, GDScript, Compatibility renderer, landscape touch controls, original procedural car and closed greybox track. A 60 Hz planar bicycle model supplies actual simulated speed, position, heading and model-estimated RPM. Four-wheel raycast suspension and tyre models belong to Phase 2.
- `server/`: FastAPI/Pydantic typed boundaries, HTTP session lifecycle and recovery, authenticated WebSocket ingestion, commit-before-ack, bounded requests, and parameterized SQLite transactions.
- `dashboard/`: React 19.2.0, TypeScript 5.9.3, Vite 7.1.7, Recharts 3.2.1. Same-origin production build served by FastAPI; Vite proxy for development. Empty before actual sessions arrive; bounded polling and synchronized signals.
- `contracts/`: one generated JSON Schema and field metadata. Pydantic definitions produce schema; Godot serialization and frontend types are verified against shared channel names and schema version.
- `docs/`: setup, model, security, testing, status, and source requirements.

SQLite is an explicit temporary persistence deviation: it provides a runnable transactional first slice without starting Docker or introducing three storage dependencies. PostgreSQL metadata plus Parquet/DuckDB remain the Phase 3 target. This slice does not claim high-volume storage performance. FastAPI and Pydantic are already installed; they provide boundary validation and API support. React/Vite/TypeScript provide the requested dashboard stack; Recharts provides hover, zoom, and common simulation-time axes. Dependencies are pinned and the frontend lockfile is retained.

## Contract and limits

Schema `1.0`, immutable session UUID and vehicle/build/model IDs. Each sample contains a nonnegative sequence, integer monotonic `simulation_time_us`, normalized controls, SI speed/position/heading, model-estimated RPM/gear, and measured client loss/queue counters. Timestamp zero is permitted only at the first sample. No missing channel becomes zero. See `TELEMETRY_SCHEMA.md`.

Default telemetry 20 Hz, physics 60 Hz. Batches contain at most 64 samples, encoded body at most 64 KiB. Client queue at most 600 samples (30 seconds at 20 Hz), dropping oldest queued samples with a visible cumulative loss counter. Retried unacknowledged batches may duplicate; storage deduplicates by session+sequence and rejects conflicting identities. ACK means committed to durable local storage, not just received. Server records receive time separately. HTTP history results are bounded to 600 samples. No AI or external data calls.

## Security and lifecycle

Default bind 127.0.0.1. A LAN address requires an explicit `--lan` option and a pairing token generated per server run or provided through ignored environment configuration. Token travels in Authorization headers, never query strings or client bundles. Server validates WebSocket origins when present, request size/rate/schema, session access, and session state. Data reads are local/LAN read-only; no deletion API in Phase 1. Closing a session requires flushing its queue; failed completion is visible. Reconnection reuses the session ID and token. Pausing stops simulation time; resetting creates a new session.

## Phase gates and validation

1. Phase 0: audit, plan, shared contract, reproducible setup path.
2. Phase 1 service: pytest validates malformed data, authorization, commit/restart durability, duplicates, gaps, bounds, and WebSocket ingestion. Test data is isolated temporary `test_fixture_*` data.
3. Phase 1 dashboard: TypeScript and production build, then browser empty-state and responsive checks against the real local service. No fixture sessions added to normal storage.
4. Phase 1 game: Godot headless import/parse, deterministic fixed-input physics checks, and an isolated in-engine integration scenario through the real WebSocket service, if the editor can be obtained.
5. Android: attempt debug APK export with installed toolchain and record exact results. Physical device gate remains incomplete until a phone is connected and a person drives while the dashboard changes, then the server is restarted and the session rechecked.

Commands and results will be recorded in `TESTING.md` and `IMPLEMENTATION_STATUS.md`. Do not mark Phase 1 accepted from desktop/test-fixture evidence alone. Stop at this gate.

## Risks

No connected Android hardware; engine download and export may require tooling/network permissions; Java/SDK compatibility is unverified. SQLite blocks during short writes and is an interim design. Fixed timestep determinism is same-build only. The simplified planar dynamics is educational, not F1-accurate. Mobile frame-time, Wi-Fi latency, and long-session performance require physical measurements.
