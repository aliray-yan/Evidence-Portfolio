# ApexTelemetry + Apex Racing Simulator

Drive an original greybox car, stream its simulated state to your own computer, and inspect locally committed telemetry in a browser. Android-first, independent and unofficial. No cloud, downloaded racing data, or AI key is required.

This workspace implements the first two milestones of the supplied planning pack: a real Android-to-dashboard pipeline and a modular four-wheel vehicle model. Suspension, wheel slip/grip, drivetrain, estimated tyre/brake states and lap/sector tracking are observable in recordings. It is an educational approximation, not a validated F1 simulator. Earlier bicycle-model recordings remain readable.

## Run locally

Python 3.11+ and Node 22.12+ are supported by this pinned stack; development here used Python 3.11.9 and Node 24.21.0. Install and build:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e './server[test]'
cd dashboard
npm ci
npm run build
cd ..
cd server
..\.venv\Scripts\python.exe -m app
```

Open http://127.0.0.1:8000. The dashboard starts empty. The development environment also has all pinned Python requirements preinstalled; `python -m app` works from `server/` without a new environment there.

For a phone on the same Wi-Fi, activate the environment if you created it, then run from the project root:

```powershell
.\.venv\Scripts\Activate.ps1
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/start_lan.ps1
```

The helper explicitly enables LAN listening and generates a local pairing token in the ignored `.local/pairing-token.txt`. It reuses that token after restart. Enter the computer's Wi-Fi IPv4 address and token in the game. Keep the token private. Normal runtime requires no internet.

## Simulator

Open `simulator/project.godot` in Godot 4.6.3. Controls: W/Up throttle, S/Down brake, A/D or Left/Right steering, R reverse (when almost stopped), C camera, Backspace return to track, Esc pause. Android has analogue pedals and slider, tilt or button steering. Free drive works without a server and is not recorded. Enter `http://computer-wifi-ip:8000`, test the connection, then start a session. End & save flushes acknowledgements before closing the session. Pause stops physics while networking continues. Back to menu resets only after the old session has saved.

Android export uses the matching Godot templates and SDK/JDK paths from the local environment:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/export_android.ps1
```

See [local setup](docs/LOCAL_SETUP.md) for installing the engine, setting up the portable editor and installing the APK. Build artifacts are local and ignored.

## Verification and scope

See [implementation status](docs/IMPLEMENTATION_STATUS.md), [testing](docs/TESTING.md), [shared schema](docs/TELEMETRY_SCHEMA.md), [physics equations](docs/PHYSICS_MODEL.md), and [security](docs/SECURITY.md). The original four planning documents are preserved in `apextelemetry_docs/`; the PRD is also available in `docs/PRD.md`.

Durability currently uses SQLite transactions with FULL synchronization and WAL. PostgreSQL metadata plus Parquet/DuckDB are scheduled for Phase 3. Replay, lap comparison, investigation/alerts, external dataset import and AI remain deferred.

Source license for a future public release is proposed as Apache-2.0 in the PRD; this private development slice has not been published. See [dependency notices](THIRD_PARTY_NOTICES.md) and [asset register](docs/ASSET_REGISTER.md) before distribution.
