# Local setup and physical-phone acceptance

## Verified environment

Python 3.11.9, FastAPI 0.115.0, Pydantic 2.9.2, Uvicorn 0.30.6, pytest 8.3.3, HTTPX 0.28.1, websockets 16.0; Node 24.21.0/npm 12.2.0; Godot 4.6.3 stable official. Java 25.0.1 and Android SDK build-tools 36.0.0 successfully signed and verified the debug export. Docker Desktop engine 29.7.2 is running; this phase does not require containers.

The machine has two SDK locations. The export helper uses ANDROID_HOME, whose SDK has platforms/build-tools required by the editor. Android Studio's ADB is also usable through its SDK's `platform-tools` directory. Use the SDK selected in Android Studio rather than guessing a path.

Godot's [official Android export instructions](https://docs.godotengine.org/en/stable/tutorials/export/exporting_for_android.html) recommend JDK 17; higher JDK versions are supported, and JDK 25 was verified for this debug export. Future Gradle/AAB release builds remain untested.

## Fresh checkout

1. Follow README installation and dashboard build commands. If npm's package-script policy blocks esbuild, review the package and approve only the trusted esbuild install script if the platform binary is missing. This environment's build succeeded without enabling it.
2. Download the official matching editor from https://github.com/godotengine/godot-builds/releases/tag/4.6.3-stable. Extract under `.tools/godot` or pass another path to the export helper.
3. For this helper, create an empty `_sc_` file beside the Godot executable to enable portable editor state. Run `--headless --path simulator --editor --import` once. State stays under the ignored editor tools directory.
4. Install matching Android export templates in Godot's ordinary templates directory. The helper copies the Android templates to portable editor state. Set ANDROID_HOME and JAVA_HOME to real local SDK/JDK directories.
5. Run `scripts/export_android.ps1`. Output: `artifacts/apex-racing-debug.apk`, arm64-v8a, Android minimum API 24, debug-signed. This is a development build, not a store release.

## Connect a physical phone

1. Enable Developer options (tap Build number in About phone) and USB debugging. Phone vendors may put these under different settings pages.
2. Plug in a data-capable USB cable, unlock the phone and accept the RSA debugging prompt. Android Studio's Device Manager or `adb devices -l` should show `device`, not `unauthorized`.
3. Prefer USB for installation. Use `adb install -r artifacts/apex-racing-debug.apk`; select a USB serial with `adb -s <serial>` if multiple devices are listed. Installation preserves app data when signing/package identity match. Do not uninstall another signed app automatically on a signature mismatch.
4. Wireless alternative: pair through Android Studio's “Pair devices using Wi-Fi” and the phone's Wireless debugging pairing-code screen. Both devices must be on the same Wi-Fi. Pairing is separate from ordinary Wi-Fi connection. A missing USB device does not imply ADB is paired wirelessly.

## Real driving acceptance

Drive a full lap in the direction the car initially faces; brake before corners. LAP 1 changes to LAP 2 after the ordered sector/start-line crossings. Leaving the road or reversing invalidates the lap time but does not discard the recording. The dashboard's four-wheel panel shows each contact/surface, load, suspension and component estimates; selectors expose the remaining signals. Old schema 1.0 recordings retain their original views.

1. Start `scripts/start_lan.ps1` on the computer. It prints the pairing token for local onboarding and also keeps it in ignored `.local/pairing-token.txt`. The token never appears in API config or browser bundles.
2. Find the computer's Wi-Fi IPv4 address with `ipconfig`. Open `http://<wifi-ip>:8000` on the computer. Use the same address in the Android game; 127.0.0.1 on the phone refers to the phone.
3. In the game, enter the token, tap Test connection, then Start recording. Drive with throttle/brake/steering. Dashboard values should change with your input and show LIVE SIGNAL.
4. Tap End & save. Wait for “Session saved.” Confirm recorded sample count and select the completed session in the browser.
5. Stop the service with Ctrl+C, then restart the same helper. It retains both storage and pairing token. Confirm that the same completed session and samples are still available.
6. For a brief disconnect test, pause driving, stop/restart the server, then resume. The client retains at most 600 samples. Missing sequences and client drops are visible; it does not promise zero loss.

If using the plain server command, tokens generated per invocation change after restart. Keep a stable APEX_PAIRING_TOKEN or use the LAN helper. The game's Reconnect button applies a new endpoint/token to the existing session without discarding its queue.

## Troubleshooting

- Connection refused: verify service is running and explicitly listening on LAN, not localhost only.
- Timeout: verify same Wi-Fi, correct IPv4 address, no guest-network client isolation, and no VPN route conflict.
- Windows firewall: allow the local Python server on the trusted Private network when Windows prompts. If a rule is needed, scope inbound TCP 8000 to the Private profile and local subnet. Do not disable the firewall or expose the service on a router/public internet.
- Pairing failure (401): re-enter the token from the running service. Test connection verifies authorization before creating a session.
- Development USB shortcut: after installing the debug APK, run `python scripts/configure_phone.py --serial <usb-serial> --endpoint http://<wifi-ip>:8000`. It copies address/token via stdin into the debug app's private files, sets file mode 600, and verifies the saved values without printing credentials. Reopen the app to load them. Release builds do not read this development file; no credentials are embedded in the APK.
- Server rejection: the game displays the error code and retains the unacknowledged batch. Fix the cause before continuing.
- After an app force-stop, in-memory unacknowledged samples are lost. The server retains all previously committed samples; a new app launch creates a new session.

Data lives under project `data/` by default. Stop the service and back up the directory including WAL state before moving it. Do not delete files while the service runs. Runtime, pairing files, databases, editor caches and APKs are excluded from version control.

In this Codex task, starting the LAN server inside the restricted network sandbox made the phone time out despite correct Wi-Fi and an existing Python firewall allow rule. Running the same paired service with approved local-network access resolved the timeout; the phone then received an explicit 401 for a mistyped token. No firewall rule or network-profile change was made.
