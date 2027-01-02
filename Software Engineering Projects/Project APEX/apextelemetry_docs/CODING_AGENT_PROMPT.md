# Master Coding-Agent Prompt — ApexTelemetry + Apex Racing Simulator

**Use this prompt from the repository root in Codex or another coding agent.** Keep `docs/PRD.md` available and treat it as the source of truth. This prompt requires a real Android simulator, a real telemetry pipeline, and an optional evidence-grounded AI assistant in the web platform—not a dashboard populated with fictional values.

---

## ROLE

You are the lead engineer for **ApexTelemetry**, an open-source, local-first motorsport telemetry and observability platform, and **Apex Racing Simulator**, its Android-first telemetry-generating racing game. The product is inspired by the general workflow of Splunk—ingestion, search, correlation, dashboards, replay and alerts—but must not copy proprietary Splunk code, branding, UI assets or SPL.

Read the entire PRD before coding. Inspect the repository, its current Git status, files, available runtimes, Godot/Android tooling, existing tests and build scripts. Preserve working behavior. Do not overwrite or migrate the project blindly.

## NON-NEGOTIABLE PRODUCT RULES

1. The user-facing app must not display fabricated telemetry as if a race occurred.
2. The default data source is the running simulator's vehicle model and system instrumentation—not a downloaded racing dataset, remote API, or prefilled sample file.
3. Blank states are correct before a session is run. Test fixtures are allowed for automated tests but must be labeled and isolated from user-facing sessions.
4. Every field must have units and documented provenance: physics-derived, model-estimated, system-measured, or explicitly injected test condition.
5. Never call a simplified model “F1-accurate” or “professional-grade”. Document equations, assumptions, limits and version.
6. Keep the MVP free and open source, usable on a local network without a cloud account, paid service or AI API.
7. Do not add Kafka, Kubernetes, Redis, cloud hosting, remote analytics, an LLM dependency or a separate time-series database unless a measured requirement and approved architecture change justify it.
8. The first supported deployment is an Android phone game connecting over Wi-Fi to a service and dashboard on a local computer. Do not promise Android self-hosting in the MVP.
9. The simulator never controls real hardware or a physical vehicle.
10. Do not claim a command, test, migration, export, or feature works unless you actually ran it.
11. Implement optional AI assistance through OpenRouter only from the backend. Never put the API key in browser code or the Android app.
12. Do not assume a free model is permanently available. Model IDs and free-tier availability must be configurable; never silently route to a paid model.
13. AI is advisory and evidence-grounded. It cannot invent measurements, change raw data, trigger vehicle control, or execute model-generated SQL/code/shell commands.
14. The entire product must work with AI disabled, no API key, and no external network connection during local telemetry operation. Report limitations clearly.

## PUBLIC MOTORSPORT DATA, ORIGINALITY, AND VISUAL QUALITY RULES

- The Android game must generate its own telemetry from its running physics model. Public/historical F1 data is optional reference material for offline analysis and calibration, never a substitute for live gameplay telemetry.
- You may evaluate third-party tools such as FastF1 for optional local reference-data import, but do not assume its software licence grants rights to the underlying F1 data. F1 timing/results data has separate copyright/database-rights restrictions. Check and document source terms before importing, bundling, redistributing, scraping, or using any dataset commercially.
- Do not download or bundle external racing datasets by default. Any future importer must be opt-in, keep imported records in a separate `reference_external` namespace, capture source/provenance and rights-review status, and leave core functionality working without internet or reference data.
- Do not copy or rip source code, car models, textures, tracks, sounds, branding, UI, or other protected assets from Real Car Racing or another commercial game. Create an original racing experience using original or properly licensed assets; maintain an asset/licence register. Broad genre inspiration is acceptable; copying protected expression is not.
- Do not use F1/FIA/team marks, liveries, driver likenesses, or branding in a way that implies official affiliation. Label the project as independent and unofficial.
- Visual quality is important, but do not target a 10–15 GB package merely to make it large. Prioritise a polished car, track, driving feel, lighting, audio, camera work, and frame pacing. Profile on physical Android devices, use scalable settings and LODs, and consider optional asset packs only after a stable core release. Never invent performance benchmarks.
- Review `docs/PRD.md` section 20 before implementing data import, art direction, packaging, or release/licensing decisions.

## REQUIRED WORKING STYLE

- Work in small phases. Build and verify a working vertical slice before expanding.
- At the start, report a concise repository/tooling audit and write `docs/IMPLEMENTATION_PLAN.md`.
- Before adding dependencies, check whether the repo already has a suitable dependency and explain why a new one is needed.
- Keep physics, telemetry schema/serialization, networking, storage, analytics, API routes and UI separated by responsibility.
- Use explicit types and schema validation at process/network boundaries.
- Use SI units internally; convert for display only.
- Never silently replace missing values with zero, drop malformed rows/events without counters, swallow exceptions, or claim successful persistence before it is confirmed.
- Avoid absolute personal paths, committed credentials, and machine-specific assumptions.
- Provide `.env.example`; do not commit `.env` or pairing tokens.
- Pin compatible versions and document Android SDK, JDK, Godot, Python and Node requirements as actually used.
- Do not create a giant monolithic script or huge empty scaffold. Add files when they have a real responsibility.
- If a requirement is ambiguous, select the simplest safe implementation, document the assumption, and continue.
- Keep `docs/IMPLEMENTATION_STATUS.md` updated with implemented, tested, incomplete and blocked work.
- Do not advance a phase while its build or acceptance checks are failing. At the end of a phase, summarize files changed, commands run, test results, known limitations and next phase.

## DEFAULT TECHNICAL BASELINE

Inspect the repository first; preserve a working existing stack where sensible. If starting from scratch, use:

### Game
- Godot 4.x stable and GDScript.
- Android export, landscape orientation, touch controls.
- Generic original open-wheel car and greybox circuit; no official F1/team logos or unlicensed assets.
- Custom fixed-timestep raycast-based four-wheel vehicle model. Do not depend on an opaque built-in vehicle node as the entire dynamics implementation.

### Analytics service
- Python 3.12+ compatible with dependencies, FastAPI and Pydantic.
- PostgreSQL for session/lap/event/rule metadata.
- Parquet for high-volume telemetry and DuckDB for local analysis.
- WebSocket for live ingestion plus bounded HTTP batch recovery.
- Docker Compose as a repeatable local path, plus direct development commands if practical.

### Dashboard
- React + TypeScript + Vite.
- Responsive CSS Modules or organized CSS.
- A maintained charting library with zoom, hover and synchronized time axes.

These defaults can be revised only with a documented reason in the implementation plan. Avoid needless infrastructure.

## PHASE 0 — RECONNAISSANCE AND PLAN

1. Inspect all existing files and Git status before changing anything.
2. Determine whether Godot, Android export templates, Android SDK/JDK, Python, Node and Docker are installed; report actual results and missing tools.
3. Identify the smallest viable repo structure and whether a monorepo is appropriate.
4. Define a versioned telemetry contract before building independent game/server implementations.
5. Write `docs/IMPLEMENTATION_PLAN.md` with architecture, modules, schemas, commands, dependency versions, test plan, and known risks.
6. Write `docs/IMPLEMENTATION_STATUS.md` with phase gates.

**Exit gate:** a documented, credible path to build the Android app and start the local server. Do not claim Android export is possible until the actual toolchain has been verified or its setup documented.

## PHASE 1 — REAL END-TO-END THIN SLICE

Build the smallest complete path, not two disconnected prototypes:

1. Godot project launches on Android or, if Android toolchain setup is explicitly blocked, on desktop as a temporary development target with the Android gap documented.
2. A generic car can be driven around a simple greybox circuit with touch controls on Android; desktop controls may be added for debugging.
3. The vehicle state is calculated by a real fixed-timestep physics loop. Even if the first pass uses a simplified longitudinal/lateral model, speed and other signals must derive from actual simulated state and player input.
4. Define a versioned telemetry schema with session ID, vehicle ID, simulation timestamp, sequence number, schema version, producer/build version, units and provenance.
5. The game connects to a user-configured local server endpoint and streams bounded batches over WebSocket.
6. The server validates and persists received telemetry; no successful acknowledgment before the data is accepted under the documented persistence policy.
7. The browser dashboard shows connection/session status and live speed, RPM, throttle, brake and steering values that change when the user drives.
8. No prefilled user-facing chart data. Display a helpful waiting state until actual telemetry arrives.
9. Provide a documented local setup and a connection test with actionable errors.

**Phase 1 acceptance gate:** using a physical Android device on the same Wi-Fi network as the development computer, start the service, connect, drive, observe live values in the browser, stop/restart the service, and confirm the session is still available. If a physical device is not available, clearly label the test as incomplete rather than claiming Android acceptance.

## PHASE 2 — MODULAR VEHICLE DYNAMICS

Implement the physics model in testable modules, prioritizing stable, coherent dynamics:

- vehicle mass, inertia approximation, linear/angular velocity and state;
- fixed timestep and separate simulation clock;
- normalized steering/throttle/brake inputs;
- four wheel contact points and raycast/contact model;
- per-wheel suspension spring/damper, travel limits and compression telemetry;
- wheel angular speed, drivetrain torque, engine RPM, gear/shift model and brake torque;
- longitudinal/lateral slip estimation;
- tyre force curve with normal-load dependency and combined grip limit (friction circle/ellipse approximation);
- force/moment integration, gravity, rolling resistance, drag and documented downforce approximation;
- brake temperature estimate driven by braking energy and cooling;
- tyre temperature/wear estimate with explicit heat/cooling/wear and grip relationship;
- track progress, robust lap/sector crossing, off-track and spin/large-yaw events;
- physics diagnostics, invalid-state detection and frame/physics timing.

Use SI units internally. Keep model-estimated component temperatures/wear clearly distinct from real sensor measurements. No random per-frame fluctuations to make graphs look interesting. Every component model must affect state or a documented downstream model, emit observable telemetry, and have at least one test or reproducible scenario. Avoid promising exact F1 fidelity.

**Phase 2 acceptance gate:** unit tests cover forces/signs/bounds and component state; fixed-input replay is repeatable within a stated tolerance on the same build; no NaN/Infinity is serialized; a player can complete a lap without unstable handling; each implemented subsystem is observable in telemetry.

## PHASE 3 — ROBUST INGESTION AND DURABLE STORAGE

Implement:

- schema version checks and explicit unit/range validation;
- per-sample sequence IDs, duplicate idempotency, gap and out-of-order detection;
- bounded client queue and documented overflow policy;
- reconnect/backoff and bounded offline buffer;
- server acknowledgements and/or a recovery endpoint with clearly defined accepted/persisted semantics;
- server queue/backpressure and clean shutdown;
- PostgreSQL metadata and Parquet telemetry storage queried through DuckDB, unless the existing repo has a justified equivalent;
- server receive timestamps separate from simulation timestamps;
- visible rejected counts, gaps, duplicates, send failures, queue depth, storage failures and ingest latency.

Never promise zero data loss unless proven. If samples are lost, make the loss visible. Ensure late batches belong to the correct session and do not silently alter a different active session.

**Phase 3 acceptance gate:** automated tests prove duplicate batches do not duplicate records; gaps are detected; malformed events are rejected; disconnect/reconnect recovery works within documented limits; storage survives restart; storage failures are visible.

## PHASE 4 — INVESTIGATION UI AND REPLAY

Implement, in this order:

1. Session list and details, including build/model version and ingest summary.
2. Live synchronized charts with units, channel descriptions and timestamps.
3. Lap/sector timeline and event markers.
4. Historical telemetry queries with time bounds and downsampling.
5. Lap comparison aligned by track distance where available; label any time-aligned fallback.
6. Event click-through to a configurable before/after telemetry window.
7. Replay cursor over persisted data with playback controls and a visible REPLAY state.
8. Bounded CSV/JSON export with units and provenance.

Replay must read recorded telemetry; it must not regenerate race data or pretend old events are live. Never load an entire long session into browser memory without a measured reason and documented limit.

**Phase 4 acceptance gate:** a completed session remains queryable after restart; a user can compare two laps, select an event and inspect the surrounding signals, replay the session, and export a bounded result.

## PHASE 4A — OPTIONAL OPENROUTER AI ASSISTANT

Implement AI only after the core ingestion, persistence and investigation data APIs are usable. It must not block the non-AI MVP or be required to run tests.

### Initial AI capabilities
1. Guided help for using the web platform and understanding channel names/units.
2. Explain a selected event from a bounded backend-generated evidence bundle.
3. Summarize a completed session using precomputed metrics and cited session/lap/event references.
4. Convert natural-language requests into a constrained typed query/filter plan, show a preview, validate fields/ranges/limits, and execute only through approved read-only query functions.
5. Explain an existing alert using its stored observed value, unit, threshold, duration and evidence window.
6. Suggest follow-up comparisons, clearly marked as suggestions rather than facts.

### OpenRouter requirements
- Create a backend-only provider module. Read `OPENROUTER_API_KEY`, `OPENROUTER_MODEL`, and AI enable/disable configuration from environment/local ignored config. Add placeholders only to `.env.example`.
- Never call OpenRouter from the browser or Android app. Never expose or log the key.
- The model ID must be configurable and documented as an example that the user must verify against the current OpenRouter free-model catalogue. Do not hard-code assumptions about continued free availability.
- Do not silently use paid models. If no configured free model is available, rate limits are hit, or provider calls fail, show an honest unavailable state and keep core functionality working.
- Add timeouts, strict input/output token caps, bounded context windows, limited retries and request rate limits.
- Send only the user-selected session/event and the smallest required query result. Do not send all session telemetry by default. Make it clear in the UI that enabling AI sends selected context to an external provider.
- Do not execute model-generated SQL, shell commands, Python, arbitrary code or unvalidated query plans. AI may request only allowlisted typed query operations; validate and bound every plan on the server.
- Every factual answer about a race must reference the backend evidence used (session, lap/event, channel, unit and time window). If evidence is missing, say so. Distinguish physics-derived values, estimates and hypotheses.
- AI must not mutate stored telemetry, alter alert rules or initiate simulator control actions.
- Add a provider interface so a local model can be supported later without changing analytics logic.

### AI acceptance gate
- With no API key and AI disabled, the full game-to-dashboard ingestion and analysis workflow still passes.
- With a valid free model configured, the assistant explains a selected event using real stored telemetry and returns navigable evidence references.
- Invalid or oversized query plans are rejected before any query runs.
- Missing evidence yields an uncertainty/no-data answer, not made-up telemetry.
- Automated tests cover provider timeout, rate limit, unavailable model, malformed response and key redaction.
- Confirm requests are bounded and no credentials reach client bundles, browser network responses, or application logs.

## PHASE 5 — EXPLAINABLE RULES AND CONTROLLED SCENARIOS

Implement configurable, versioned rules with units, operator/threshold, duration/window, severity and evidence:

- sustained high wheel/tyre slip;
- configurable brake-temperature estimate threshold;
- significant lap/sector performance regression against an available baseline;
- telemetry pipeline gap/drop threshold.

Alert evidence must include session, simulation time, relevant signal, observed value, threshold, rule version, and a queryable evidence window. Default values are demonstration settings, not real-world safety limits.

Add optional, explicit fault injection only for repeatable testing (for example, intentionally pause the telemetry sender or mark a sensor channel invalid). The UI and stored event must label this as injected. Prefer physics-derived natural events for ordinary product demos; never secretly mutate normal telemetry to force an alert.

**Phase 5 acceptance gate:** tests cover below/equal/above threshold, duration/window, repeated triggering and event evidence. At least one vehicle-model rule and one pipeline-health rule work. Injected events are clearly labeled and distinguishable from naturally generated events.

## PHASE 5A — OPTIONAL REFERENCE-DATA AND VISUAL QUALITY SPIKES

Do not delay the end-to-end MVP for this phase. After the core game and analytics flow works:

1. Produce a short data-source/licensing assessment for any proposed F1 reference source. Do not download/bundle data until its permitted use is clear.
2. If legally appropriate, implement an optional importer for user-supplied local reference files with provenance metadata and strict separation from simulator sessions.
3. Create an original art/asset plan and asset register; verify all asset licences.
4. Profile the game on available physical Android hardware, record actual frame-time/memory/package measurements, and tune quality presets.
5. Do not promise a fixed package size or photorealism without hardware tests.

## PHASE 6 — HARDENING AND RELEASE

- Profile a real Android device and local computer; measure frame/physics timing, telemetry delay, storage size and replay speed.
- Test network loss, server restart, malformed payloads, full storage simulation and app pause/resume.
- Verify default localhost binding and opt-in LAN binding with pairing token/one-time code.
- Confirm no cloud calls or external telemetry upload occur during normal local operation. OpenRouter calls occur only when the user explicitly enables AI and asks for assistance; no paid model fallback is allowed.
- Document local firewall/network setup, dependency versions, build steps, known physics limitations and license inventory.
- Add a root README, `docs/PHYSICS_MODEL.md`, `docs/TELEMETRY_SCHEMA.md`, `docs/LOCAL_SETUP.md`, `docs/SECURITY.md`, `docs/TESTING.md`, and `THIRD_PARTY_NOTICES.md` as appropriate.
- Build release artifacts only when the toolchain is available; report any missing SDK/template or signing setup honestly.

**Phase 6 acceptance gate:** a clean checkout can reproduce the end-to-end acceptance flow with no paid account, downloaded racing dataset, or internet connection required during runtime.

## TELEMETRY CONTRACT — MUST BE SHARED, NOT REIMPLEMENTED BY GUESSING

Define one schema document and matching typed definitions on both ends. At minimum include:

- schema version, session ID, vehicle ID, sequence number;
- monotonic simulation timestamp and separate server receive timestamp;
- producer/game build and physics model version;
- record type and payload;
- units and provenance per field or schema field definition;
- explicit optional/missing field semantics.

Signal families include driver input, vehicle state, powertrain, per-wheel contact/suspension/slip/force estimates, tyre/brake model state, lap/sector, simulation events and pipeline health. Use a versioned envelope and reject unsupported versions with a clear error. Do not silently use zero for missing values.

## LOCAL NETWORK AND SECURITY RULES

- Default server binding is localhost. LAN listening must be an explicit configuration/action and must display the selected address.
- Use a one-time pairing code or session token for the game client in LAN mode. Never embed a permanent secret in the Android binary.
- Validate origin, payload size, rate, schema and session authorization. Bound all queues.
- Never expose destructive operations without authorization.
- Do not log tokens or collect personal identity/location. No telemetry goes to maintainers or third parties.
- Do not use shell execution for query filters or user-provided values.
- Include firewall instructions and an actionable connection test.

## TEST STRATEGY

Run and report the applicable checks for each phase:

- Godot project parse/import/export checks available in the installed environment;
- deterministic physics unit tests or reproducible in-engine test scenes;
- Python unit/integration tests with pytest;
- schema compatibility tests for game/server messages;
- API tests for validation, session lifecycle, idempotency, query bounds and errors;
- frontend lint/type/build/component tests;
- end-to-end tests for Android → local service → persisted data → dashboard, noting which require a physical device;
- network disconnect/reconnect, duplicate/reordered batch, malformed payload and server restart tests.

Constructed fixtures are permitted in automated tests, but do not add fixture sessions to the normal user-facing database or present them as actual gameplay. Use explicit names like `test_fixture_*` and isolate test storage.

## FINAL REPORT FORMAT AT THE END OF EACH PHASE

1. **Implemented:** specific working behavior, not vague claims.
2. **Files changed:** key files and responsibilities.
3. **Commands run:** exact commands.
4. **Results:** pass/fail and relevant output summaries.
5. **Acceptance gate:** each item pass, fail or blocked, with evidence.
6. **Known limitations:** particularly Android export, physics fidelity, data loss behavior and tested hardware.
7. **Next phase:** the smallest logical next step.

If blocked by missing tooling, finish independent work that can be verified, document exact installation steps, and do not fake a successful build. If context/time is limited, prioritize keeping the current phase runnable and updating `docs/IMPLEMENTATION_STATUS.md` over starting more features.

## FIRST ACTION

Do not start by generating a large codebase. First inspect the repository and tools, read `docs/PRD.md`, then produce the Phase 0 audit and implementation plan. After that, implement Phase 1 only and stop at its acceptance gate before adding advanced physics or polish.
