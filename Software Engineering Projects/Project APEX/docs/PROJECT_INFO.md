# Project APEX: project info

The single place to see what this project is, what is done, what is left and what was decided. Update the status, decisions and work log whenever a stage finishes.

Last updated: 2026-12-31

## What it is

Two products that work together, both running locally with no cloud:

- **Apex Racing Simulator**: an Android, Formula-style driving game with its own vehicle physics.
- **ApexTelemetry**: a local server and browser dashboard that records and displays what the car did.

Main rule: every value shown comes from the simulation or is measured, and is labelled that way. Nothing is invented to fill the dashboard.

## Stack

| Part | Technology |
|---|---|
| Game | Godot 4.6.3, GDScript, Compatibility (OpenGL ES 3) renderer |
| Server | Python 3.11+, FastAPI 0.115.0, Pydantic 2.9.2, SQLite |
| Dashboard | React 19.2.0, TypeScript 5.9.3, Vite 7.1.7, Recharts 3.2.1 |
| Phone target | Android, arm64 only; tested on one API 35 phone |

## How data flows

1. `simulator/scripts/main.gd` takes the controls from the HUD and steps the physics at 60 Hz (four substeps per tick).
2. Every third tick, `telemetry/client.gd` queues a sample (20 per second, up to 600 buffered in memory).
3. Batches of up to 16 samples go over an authenticated WebSocket to `server/app/main.py`.
4. `server/app/schema.py` validates each batch and `storage.py` commits it to SQLite. Only then is it acknowledged.
5. The client removes acknowledged samples. Anything else is resent, and the server ignores exact duplicates.
6. The dashboard polls every 500 ms and shows the latest 600 samples at most (about 30 seconds).

## Where to look

| To change | Look at |
|---|---|
| Forces and car movement | `simulator/scripts/vehicle/dynamics.gd` |
| Tyres, suspension, gearbox, heat and wear | the matching file in `simulator/scripts/vehicle/` |
| Track shape and lap rules | `track.gd`, `laps.gd` in the same folder |
| Track surface, scenery, car model, camera | `simulator/scripts/world/` |
| HUD, menu panel, settings | `simulator/scripts/ui/hud.gd` |
| Touch and tilt driving controls | `simulator/scripts/ui/touch_controls.gd` |
| Sound | `simulator/scripts/world/car_audio.gd` |
| Game modes and wiring | `simulator/scripts/main.gd` |
| Benchmark and automatic test driver | `simulator/scripts/dev/` |
| Telemetry fields | `server/app/schema.py`, then `scripts/export_contract.py` |
| API and storage | `server/app/main.py`, `server/app/storage.py` |
| Dashboard | `dashboard/src/App.tsx`, `DynamicsPanel.tsx` |

## Status by phase

Phase numbers follow the PRD.

| Phase | Scope | Status |
|---|---|---|
| 0 | Audit and plan | Done |
| 1 | Phone-to-dashboard pipeline | Done, tested on a phone 2026-10-15 |
| 2 | Four-wheel physics, laps and sectors | Done, tested on a phone 2026-10-19 |
| 3 | Reliable pipeline and larger storage | Partly covered; phase not started |
| 4 | Replay, lap comparison, event search, export, AI foundation | Not started |
| 5 | Alert rules, fault injection, health charts, AI investigation | Not started |
| 6 | Release hardening and benchmarks | Not started |

Phase 3 already has batching, sequence IDs, acknowledgements, bounded buffering, reconnect, duplicate handling and gap counts from Phase 1. Missing: disconnect and overflow stress tests, long-session tests, and PostgreSQL plus Parquet/DuckDB.

### Checks run on 2026-12-31 (Stage A; see [TESTING.md](TESTING.md) for Stage B)

| Check | Result |
|---|---|
| Server tests | 30 passed |
| Physics component tests | 0 failures |
| Automated laps in the real game scene | 2 laps, last 35.28 s, no solver warnings; identical before and after the split and Jolt |
| Offline free drive | Passed, nothing queued or recorded |
| Game to server to restart | Passed, 120 samples preserved |
| Dashboard type check | Passed |
| Android build | Exported, signature-verified and run on the phone |

Not rerun: dashboard production build, and a recorded phone drive with the new build.

## Why it does not feel like a real racing game yet

| Area | Today |
|---|---|
| Car | About four coloured boxes and four cylinders |
| Track | 555 m flat loop built from 128 straight boxes, one repeating shape |
| Surroundings | Flat green slab and plain sky colour; barriers added; no terrain, trees or buildings |
| Lighting | One light, with shadows not enabled |
| Sound | Added in Stage B: engine, tyres, wind, surface and impacts, all synthesized. Recorded engine samples could sound more real |
| Effects | No smoke, skid marks, sparks, dust or brake glow |
| Camera | Done in Stage B: chase, far, onboard and nose |
| Touch controls | Done in Stage B: analogue pedals, and slider, tilt or button steering |
| Speed | 85 km/h peak in the recorded phone lap; the track is too small for more |
| Physics | Stage B added slopes, barrier collisions, reverse, ABS and traction control. No rollover or damage |
| Screen | Connection form now hides while driving; still no menus. The view now fills wide screens |
| Game loop | No ghost, best lap or opponents |

## Library review

Checked 2026-12-31 against Godot 4.6.3 and Android arm64. Terrain3D and Effekseer were run on a Windows laptop on the same date. Both were then loaded on the phone.

| Library | Licence | Decision | Reason |
|---|---|---|---|
| Jolt Physics | MIT | **Use, built in** | Godot 4.6 includes it, and it is now enabled. Use it for ray contacts, barriers and collisions. Keep our own tyre and suspension model |
| Terrain3D 1.1.0 | MIT | **Dropped** | About 2 fps on the test phone, and it crashed on Vulkan on the laptop. Use a plain terrain mesh shaped with FastNoiseLite |
| Material Maker 1.8 | MIT | **Use as a desktop tool** | Makes original asphalt, grass, curb and carbon textures. Nothing extra ships in the game |
| meshoptimizer | MIT | **Use, built in** | Godot 4.6 includes it and uses it for simplified distant models (LODs) |
| FastNoiseLite | MIT | **Use, built in** | A native Godot class. Use for terrain shape, grass variation and road bumps |
| Effekseer | MIT | **Use for effects** | Chosen by the user. Plugin 1.80.5.1 loads on the phone and on both renderers on the laptop. No actual effect has been played yet, so its cost is unknown |
| Recast Navigation | Zlib | **Later, probably not needed** | Built in, but made for characters finding paths. Opponent cars should follow a racing line |
| ozz-animation | Check before use | **Skip** | Character skeleton animation. A car does not need it, and it has no Godot integration here |
| godot_voxel | MIT | **Skip** | For diggable terrain. Its extension file on the main branch lists no Android files, and Terrain3D suits a circuit better |
| bgfx | BSD-2-Clause | **Skip** | A renderer for building your own engine. Using it means replacing Godot |

These libraries supply tools, not content. None supplies a car model, engine sound, scenery or handling. Those must be original or properly licensed, and recorded in `ASSET_REGISTER.md`.

## Decisions

| Decision | Reason |
|---|---|
| Keep Godot | The game, tests and Android export already work on it |
| Keep the custom vehicle physics | It produces the telemetry, which is the point of the project |
| Effects must follow real state | Smoke comes from slip and brake glow from modelled temperature, in line with the data rule |
| No F1 branding, copied game assets or downloaded race data | Project policy |

| Do not commit | User's instruction, 2026-12-31 |
| Free licensed car model and sounds | User's choice. Each needs a licence that allows redistribution and an entry in `ASSET_REGISTER.md` |
| Scope: one car, one circuit, ghost lap, replay, lap comparison and alert rules | Chosen by Claude at the user's request. AI opponents and the AI assistant are optional extras, done only after release work |
| Stay on SQLite | Add PostgreSQL or Parquet/DuckDB only if a 30-minute session shows it is needed. This changes the PRD plan |
| Keep the Compatibility renderer | On the phone, Vulkan used 15.6 ms of the 16.7 ms frame on today's simple scene |
| Plain mesh terrain, one shadow split to 60 m, 3D drawn at about 70% resolution by default | The only shadowed setting measured that held 60 fps on the phone. Offer higher settings as a quality option |

## Plan

Status: approved 2026-12-31. Stage A is done. Stage B is built, passes its tests and has one recorded phone drive; the driver's opinion of steering, tilt, handling and sound is pending. Each stage ends with tests and a drive on a real phone.

| Stage | Work | Finished when |
|---|---|---|
| A. Foundation | Split `main.gd` into world, car, camera, HUD and controls; allow offline driving; add a frame-time benchmark; test Jolt, Terrain3D and both renderers on the phone | Done 2026-12-31: renderer and terrain chosen from phone measurements |
| B. Driving feel | Slope-aware physics, barriers and collisions, analogue touch and tilt steering, reverse gear, driving aids, camera options, engine and tyre sound | Existing physics tests still pass and a clean phone lap feels controllable |
| C. Real circuit | One original circuit of about 3 km with hills, varied corners, smooth road mesh, terrain, trees, barriers and pit buildings | A full valid lap at a stable frame rate |
| D. Car and effects | One detailed original car, moving suspension and steering, textures, lighting, shadows, smoke, skid marks, dust, brake glow, quality presets | Looks right on the phone within the frame budget |
| E. Game loop | Menus, race HUD, best laps, ghost car, car setup | A player can start, race, retry and beat a ghost without help |
| F. Telemetry (PRD 3 and 4) | Disconnect and 30-minute tests, full-session history, track map, replay, lap comparison, event search, export | Two laps can be compared and an event found again from saved data |
| G. Alerts and optional AI (PRD 5) | At least three rules plus one pipeline alert, labelled fault injection. AI assistant only as a later extra | Each rule is proven to fire and not fire at its limits |
| H. Release (PRD 6) | Benchmarks, licence notices, signed build, clean-machine setup test, portfolio screenshots and video | A clean checkout reproduces the full demo |

### Stage A measurements

Windows laptop, Intel UHD 620, 1280x720, vsync off, run one at a time. These do not predict phone performance; they only compare options.

| Test | Compatibility | Vulkan (Mobile) |
|---|---|---|
| Game, automatic drive, 25 s: median / p95 | 3.8 / 6.3 ms | 4.0 / 7.2 ms |
| Terrain3D, 1 km, shadows: median | 37 to 43 ms | Crashed every time, also without Effekseer |
| Terrain3D, 1 km, no shadows: median | 15.6 ms | Not tested |
| Plain mesh terrain, 1 km, shadows: median | 10.1 ms | 21.3 ms |
| Plain mesh terrain, 1 km, no shadows: median | 4.9 ms | Not tested |

Terrain3D blended two textures and the plain mesh used one, so the comparison is approximate. The terrain tests other than the 37 ms run measured 5 to 7 s each.

#### Phone

Redmi Note 12 (Adreno 610, Android 15, 2400x1080), 2026-12-31. The screen limits frames to 60 per second, so 16.7 ms is the best possible result.

| Test | Median | p95 | p99 |
|---|---|---|---|
| Game, Compatibility | 16.7 ms | 17.6 ms | 18.3 ms |
| Stage B, full resolution, whole 20:9 screen | 19.0 ms | 22.3 ms | 23.1 ms |
| Stage B, 3D at 70% resolution (current) | 16.6 ms | 22.3 ms | 25.4 ms |
| Game, Vulkan | 16.7 ms | 18.2 ms | 33.8 ms |
| Terrain3D, shadows, Compatibility | 482 ms | 831 ms | 3392 ms |
| Plain terrain, no shadows | 18.3 ms | 18.9 ms | 19.1 ms |
| Plain terrain, one split to 60 m | 20.8 ms | 23.5 ms | 31.9 ms |
| Plain terrain, four splits to 100 m | 26.7 ms | 30.6 ms | 32.5 ms |
| Plain terrain, one split to 60 m, 70% resolution | 16.7 ms | 17.3 ms | 18.1 ms |

Physics took 1.3 ms median. Game runs lasted 25 s and terrain cases 8 s each, so sustained heat is not tested. Terrain3D on Vulkan was not run on the phone. The plain terrain is 1 km square, about 131,000 triangles in total, with no distant simplification, trees or car, so stage C has little spare room and must be measured as it grows.

Rerun the game test with `python scripts/phone_benchmark.py` with the phone unlocked; the game starts the drive by itself.

Stage B filled the whole screen, which draws 25% more pixels and cost 60 FPS. One run switching each suspect on and off showed that resolution was the cause; sound, touch controls and barrier checks changed the median by 0.6 ms or less. The 3D view now renders at 70% on phones, while text and buttons stay sharp. About 1 frame in 20 still takes over 22 ms, so Stage C has little spare time. Physics takes 2.3 ms (median), up from 1.3 ms.

Desktop benchmark: run Godot with `--path simulator -- --benchmark`. The library probe project and downloads are in the ignored `.tools/` folder and are not part of the game.

### Main risks

- **Phone performance.** The physics step already took 1.4 ms (median) with a simple scene. Measure before adding detail.
- **Slopes change the physics.** The model assumes flat ground with small pitch and roll angles, so stage B added slope support before a hilly track. It is tested on an artificial 8° slope, not a real hill yet.
- **Track search cost.** `track.gd` checks every segment on each tick. A longer circuit needs a local search.
- **Old recordings.** New physics or track data needs a new version label; existing recordings must stay readable.
- **Car model and sounds.** These need an original or suitably licensed source.

## Housekeeping

- None of the project is committed to git, by the user's choice. Source backups from before Stages A and B are in `.local/backups/`, on the same disk.
- `artifacts/cybersecurity-outreach-20261020` appears unrelated. It is ignored by git and has been left alone.
- LAN traffic is unencrypted, and session data can be read by anyone who can reach the server. Use trusted Wi-Fi only.

## Work log

| Date | Work |
|---|---|
| 2026-10-15 | Phase 0 and Phase 1 completed |
| 2026-10-19 | Phase 2 completed and accepted on a phone |
| 2026-12-31 | Checks rerun, libraries reviewed, this document and the plan written |
| 2026-12-31 | Stage A: game script split, offline free drive, Jolt enabled, benchmark added, terrain and renderers compared on a laptop, phone tests completed; Terrain3D and Vulkan ruled out |
| 2026-12-31 | Stage B built: slopes, barriers, reverse, driving aids, analogue and tilt controls, four cameras, sound, schema 1.2. Android build 0.3.0 exported |
| 2026-12-31 | Build 0.3.0 installed on the phone. Recorded drive over Wi-Fi: 587 samples, none missing or dropped, one 29.3 s lap (invalid, one off-track), 130 km/h, one barrier impact, ABS and traction control both used. Frame rate restored to a 60 FPS median; menu now hides actions that do not apply |

## Related documents

[PRD](PRD.md) · [Implementation status](IMPLEMENTATION_STATUS.md) · [Physics model](PHYSICS_MODEL.md) · [Telemetry schema](TELEMETRY_SCHEMA.md) · [Testing](TESTING.md) · [Setup](LOCAL_SETUP.md) · [Security](SECURITY.md) · [Asset register](ASSET_REGISTER.md)
