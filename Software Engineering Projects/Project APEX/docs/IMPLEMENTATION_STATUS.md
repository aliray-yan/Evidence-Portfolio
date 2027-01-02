# Implementation status

This file records Phases 0 to 2. For work since 2026-12-31, see [PROJECT_INFO.md](PROJECT_INFO.md).

Updated 2026-10-19 (Asia/Karachi).

## Phase 0

Audit and implementation plan complete. Source planning pack read. The workspace was initially empty; runtime/toolchain inventory is recorded in `IMPLEMENTATION_PLAN.md`. Android build and physical thin-slice acceptance are now verified below.

## Phase 1 — thin-slice acceptance passed

Implemented shared schema 1.0, a real fixed-step Godot driving model, original greybox circuit/car, landscape touch controls, session start/pause/completion, local paired HTTP/WebSocket ingestion, SQLite commit-before-ack persistence, bounded queues and queries, and a live React dashboard with speed/RPM/input plots, stored session selection, provenance and pipeline counts.

No fake sessions or downloaded racing data were seeded. Automated fixtures use isolated temporary storage. The user drove the installed Android debug app on a physical arm64 phone running API 35 and confirmed End & save. The browser visibly displayed live-changing speed/RPM/controls from that phone. After actual service restarts, both completed sessions remained intact: 1,164 samples in the driven session and 244 in the earlier session. The driven session had zero missing sequences and reported zero client drops. Session state, exact sample count and a hash of the latest bounded telemetry window were identical after restart.

### Gate evidence

| Check | Result |
|---|---|
| Repository/toolchain audit and reproducible setup | PASS; plan and setup guide saved |
| Canonical schema with units/provenance/validation | PASS; generated schema/types and actual Godot integration |
| Server validation/authentication/atomic persistence tests | PASS; 17 pytest cases |
| Dashboard TypeScript and production build | PASS; non-fatal chart bundle size advisory |
| Godot parse/import and scene startup | PASS |
| Fixed-step physics checks | PASS; 3600-step same-build repeatability |
| Real Godot sender through service and restart | PASS; 120 isolated physics samples |
| Android debug APK export/signing/verification | PASS; original icon, arm64, Java 25/SDK 36.0.0 |
| Physical USB install and Wi-Fi pairing | PASS; private runtime configuration verified |
| User driving -> visible live browser signals | PASS; user confirmation and browser screenshot |
| Physical session completion and restart persistence | PASS; exact counts and telemetry-window hashes |

Key files: `simulator/scripts/vehicle/dynamics.gd` (model), `simulator/scripts/telemetry/client.gd` (bounded sender), `simulator/scripts/main.gd` (world/controls); `server/app/schema.py`, `storage.py`, `main.py`; `dashboard/src/App.tsx`; `contracts/`; setup/export/provision/restart scripts. Exact commands and verification are in TESTING.md.

### Historical Phase 1 limits

This completes the first thin slice, not the full PRD MVP. Physics is a planar bicycle approximation with decorative wheels. No wheel suspension/tyre/temperature model, lap timing, collision solver, replay, full history explorer, alerts, AI, or PostgreSQL/Parquet/DuckDB yet. No measured Android frame-time/latency/long-session benchmark. Mobile buffering is in-memory and limited to 600 samples; force-stop loses uncommitted samples. Completed sessions reject late data in Phase 1. Pairing protects trusted-LAN writes and does not encrypt HTTP or isolate read access.

The final LAN service is left running intentionally for continued use by the user, rather than as a disposable preview. It listens only on the selected Wi-Fi IPv4 interface. Connection details remain in ignored .local/PHONE_SETUP.md; credentials are not committed. Stop the service when finished. No firewall rules/network profile were changed. The development APK and dashboard screenshots are in ignored artifacts/.

## Phase 2 — modular vehicle dynamics acceptance passed

Continued after the user explicitly requested the next stage. Build 0.2.0 / model four-wheel-0.2 adds modular normalized/smoothed inputs, four engine ray contacts, spring/damper suspension, independent wheel angular speed, rear drivetrain and automatic shifting, torque braking, load-sensitive combined tyre grip, yaw/pitch/roll and force integration, gravity/rolling resistance/drag/downforce, energy-driven tyre/brake temperature and wear estimates, track progress and lap/sector validity, event counts and execution diagnostics.

Schema 1.1 makes all implemented subsystem channels required. The server still accepts schema 1.0, rejects mismatched producer/model/session versions, and preserves original legacy payloads without migration. Batches now fit both a 16-sample and 60,000-byte sender budget. The dashboard has wheel cards and selectable plots for every numeric wheel/body channel, lap/sector state and performance counters. Legacy sessions explicitly identify unrecorded wheel channels.

### Gate evidence

| Check | Result |
|---|---|
| Component force signs, load support, friction circle, thermal/wear effect, cooling and brake fade | PASS |
| Input normalization, gearbox, braking/coast energy, airborne/landing and invalid-input guard | PASS |
| Ordered lap/sector crossing, reverse/line oscillation, off-track invalidity, shortcut rejection | PASS |
| 3600-step same-build fixed-input repeatability | PASS, trajectory tolerance 1e-6 m |
| Actual gameplay collision scene and four ray contacts | PASS, two automated valid laps; final 35.28 s, maximum centreline offset 1.69 m, no solver interventions |
| Server and compatibility tests | PASS, 30 pytest cases |
| Real engine → authenticated service → completion → actual restart | PASS, 120 isolated new-schema samples |
| Android 0.2 export, signing, version verification and USB install | PASS |
| Physical player lap and handling | PASS, user confirmed a completed lap, saved session and stable handling |
| Physical recording | PASS, 1398 samples; all nested samples validated; zero missing/rejected batches, zero client drops/solver warnings/physics overruns |
| Actual product-service restart | PASS, complete 1398-sample SHA-256 unchanged; old 1164- and 244-sample sessions unchanged |
| Dashboard desktop/mobile, signal selectors and legacy switching | PASS, real saved session; no inspected console errors/warnings |

The physical lap took 62.716667 s and correctly carried an invalid flag after two off-track entries; lap 2 began normally. It is evidence of controllable lap completion, not a clean timed lap. The session peaked at 85.02 km/h; modeled brake temperature reached 29.0°C, maximum modeled tyre wear 0.535%, and per-wheel load difference reached 5836 N. Sampled physics-step time was median 1.361 ms / max 2.193 ms on the attached phone. This is one short-session observation, not a sustained performance benchmark. Two large-yaw/sideslip entries were recorded; no numerical solver intervention occurred.

The paired product service is intentionally left available for continued phone use. Token and local recording audit files stay ignored; no service was published and no firewall/profile changes were made. Tests use isolated storage only.

### Current limitations

The model remains approximate: vertical wheel rays on flat surfaces, small-angle pitch/roll, no unsprung mass, chassis collision/rollover, reverse gear or calibrated tyre data. Mobile recovery is still bounded and in-memory. Full replay/history exploration, lap comparison, alert timelines, PostgreSQL/Parquet/DuckDB, AI and release packaging remain unimplemented. Broad disconnect/overflow stress and sustained 30-minute mobile/storage profiling are deferred.

## Next phase

Phase 3: durable, scalable ingestion and storage, including the planned PostgreSQL metadata and Parquet/DuckDB path, recovery stress checks and longer-session profiling. No Phase 3 implementation has started. No external dataset or copied game assets.
