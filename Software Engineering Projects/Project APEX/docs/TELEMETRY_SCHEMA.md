# Telemetry schemas 1.0, 1.1 and 1.2

Canonical definitions: `server/app/schema.py`. Run `python scripts/export_contract.py` from the root to generate `contracts/session.schema.json`, `contracts/telemetry.schema.json`, `contracts/channels.json`, and TypeScript types. The actual Godot serializer is integration-tested against Pydantic; unsupported versions and extra/missing fields are rejected.

Session registration supplies immutable UUID `session_id`, `vehicle_id=apex-greybox-01`, `track_id=apex-loop-01`, producer/model/schema versions. Supported tuples are `1.0 / 0.1.0 / bicycle-0.1`, `1.1 / 0.2.0 / four-wheel-0.2` and `1.2 / 0.3.0 / four-wheel-0.3`; mixed tuples are rejected. Repeating the same registration is idempotent; conflicting metadata is rejected. Each batch must match its session's schema. A new driving attempt gets a new UUID and starts sequence zero.

Batch: `{schema_version: "1.2", type: "telemetry_batch", session_id, samples}` (1.0 and 1.1 also accepted). Each sample has its own sequence and monotonic integer simulation timestamp in microseconds. Sampling occurs every third 60 Hz physics step (20 Hz); first sample time is 50,000 us. Receive time is added independently as UTC ISO 8601. Simulation time pauses with the model.

| Field | Unit | Provenance | Bounds |
|---|---|---|---|
| sequence | samples | system_measured | 0..2³¹−1 integer |
| simulation_time_us | us | system_measured | 0..86,400,000,000 integer |
| speed_mps | m/s | physics_derived | 0..120 |
| position_x_m, position_z_m | m | physics_derived | −100,000..100,000 |
| heading_rad | rad | physics_derived | −π..π |
| rpm | rev/min | model_estimated | 0..20,000 |
| gear | 1 | model_estimated | 1..6 integer; schema 1.2 also allows −1 for reverse |
| throttle, brake | 1 | system_measured applied control | 0..1 |
| steering | 1 | system_measured applied control | −1..1; positive right |
| client_queue_depth | samples | system_measured | 0..600 integer |
| client_dropped_samples | samples | system_measured | cumulative 0..2³¹−1 integer |
| received_at_utc | UTC timestamp | server system_measured | only added by server |

All base channels above are required. Schemas 1.1 and 1.2 additionally require the full `dynamics` object; schema 1.0 forbids it. No null-to-zero conversion or retroactive wheel data is added to older recordings. Values must be finite; numeric strings, unknown/missing fields and incompatible integer/boolean fields are rejected.

## Four-wheel extension (1.1)

`dynamics.wheels` has exactly `fl`, `fr`, `rl`, `rr`. Each wheel requires: contact boolean; surface category (asphalt/curb/grass/air); compression (m, 0..0.24); normal load (N, 0..16000); angular speed (rad/s, ±600); longitudinal slip ratio (±100); lateral slip angle (rad, ±1.571); longitudinal/lateral force (N, ±25000); effective grip (0..2); tyre temperature (°C, 22..180); brake temperature (°C, 22..1000); wear (0..1); drive torque (N·m, 0..2000); applied brake torque (N·m, 0..1000). Airborne wheels have zero support and an air surface. Contact count must agree with all four wheel states.

Body fields include height and world velocity, yaw rate, pitch/roll, longitudinal/lateral acceleration, drag/downforce, gearbox shift time, contact count, on-track flag and track progress. Lap/sector fields include current number, elapsed/last times, validity and cumulative crossing counts. Cumulative off-track and large-yaw/sideslip entry counts expose event transitions. Zero last-lap/sector time means no crossing yet; the UI displays a dash until one occurs.

Diagnostics include actual model-step execution time, render interval, cumulative slow frames (>33.3 ms), physics overruns (>16.7 ms), and solver limit interventions. Timings are measured instrumentation and are excluded from deterministic trajectory comparisons. NaN/Infinity is rejected recursively by the game before queueing and at the server boundary. Invalid physics pauses with a visible message and retains previously committed data; it is not replaced with fake zeros.

Every scalar's unit, provenance and bounds are defined in Pydantic and exported to JSON Schema/channel metadata. Component temperatures, wear, grip and forces are model estimates; position/velocity/orientation and wheel angular speed derive from integrated physics. Inputs represent applied smoothed control at sample time. The dashboard exposes every numeric extension channel in the wheel/vehicle selectors, plus contact/surface/lap-validity states.

## Driving extension (1.2)

Schema 1.2 keeps every 1.1 field and changes or adds the following. Schema 1.1 limits are unchanged.

| Field in `dynamics` | Unit | Provenance | Bounds |
|---|---|---|---|
| wheels.*.drive_torque_nm | N·m | model_estimated | −2000..2000; negative in reverse |
| track_progress_m | m | physics_derived | 0..100,000 |
| collision_events | events | system_measured | cumulative barrier impacts above 0.5 m/s |
| last_collision_mps | m/s | physics_derived | 0..200, speed into the barrier at the last impact |
| recoveries | events | system_measured | cumulative returns to track; each one moves the car and voids the lap |
| aids_enabled, abs_active, tc_active | boolean | system_measured | setting, and whether an aid limited torque in this step |

## Persistence and delivery

At most 64 samples and 64 KiB per batch. Build 0.2 sends at most 16 samples and reduces the batch further until its UTF-8 body fits 60,000 bytes. One unacknowledged batch is in flight. Client queue limit is 600 including the protected unacknowledged prefix. Overflow removes the oldest unsent sample, increments the cumulative loss counter, and still advances sequence IDs. The mobile buffer remains in memory.

WebSocket acknowledgements include `type=ack`, matching session ID, `persisted_through_sequence`, accepted/duplicate counts and `persistence=committed`. The sequence refers to the last sample in this particular committed batch; it does **not** assert a gap-free global high-water mark. The client removes only the exact acknowledged prefix. Retried samples retain byte-equivalent normalized values, including instrumentation fields, for identity checks.

Store identity is session+sequence. Exact duplicate payloads do not duplicate rows; conflicting payloads reject and roll back the whole transaction. Batches may recover earlier missing sequences if their timestamps fit stored neighbors. Missing count is max sequence+1 minus unique count, so it decreases when gaps recover. Initial absent sequences count as gaps. Reordering is accepted subject to consistent timestamps; a cumulative reorder counter is not yet implemented.

Session states: created -> running -> completed. Completed sessions reject all late batches in Phase 1; there is no late-recovery window yet. The game flushes before completing. Abrupt termination can leave a running session stale; the UI shows SIGNAL PAUSED. Paused simulation is not a stored lifecycle state in this slice.

## Endpoints

- GET /health, GET /api/v1/config: read-only status and public contract metadata.
- POST /api/v1/connection-test: authenticated non-mutating connection/readiness check.
- POST /api/v1/sessions: create/idempotently register.
- POST /api/v1/sessions/{id}/complete: idempotent completion.
- WebSocket /api/v1/stream: authorized telemetry batches, ack/error, ping/pong.
- POST /api/v1/sessions/{id}/batches: same persistence semantics for bounded HTTP recovery.
- GET /api/v1/sessions: limit 1..100, offset; dashboard requests the latest 30.
- GET /api/v1/sessions/{id}: metadata/counts/latest sample.
- GET /api/v1/sessions/{id}/telemetry: inclusive start_us/end_us, latest limit 1..600 in ascending simulation order. This is a bounded recent window, not an entire history/replay API.

Authorization uses Bearer token headers when pairing is configured. Tokens are never URL parameters. All writes and connection tests use the same token; this is a trusted single-owner service, not multi-user tenant isolation.
