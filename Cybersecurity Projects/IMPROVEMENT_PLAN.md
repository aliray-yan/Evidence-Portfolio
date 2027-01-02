# Improvement plan: Desktop EDR, Mobile EDR and SIEM

Work from 1 upwards. **1 is the most urgent**, and larger numbers come later. Visual design is last.

- **Projects:** `EDR` = EDR-Ihadrs-master, `MOBILE` = IHADRSMobile-main, `SIEM` = secureops-main
- **Size:** S = small change, M = several files, L = large feature
- **(check)** = found by reading the code, not reproduced yet. Confirm it before fixing.
- `spiderffootclone` is not part of this plan.

Screens that show false information, or lack a needed action, are treated as functionality, so they come before the design phase.

## Overview

| # | Project | Task | Size | Done |
|---|---|---|---|---|
| **Phase 1** | | **Urgent: broken core features and security holes** | | |
| 1 | EDR | Stop the whitelist hiding attacks | M | [x] |
| 2 | EDR | Record failed Windows logins correctly | M | [x] |
| 3 | SIEM | Remove default secrets and public passwords | S | [x] |
| 4 | SIEM + MOBILE | Stop devices overwriting each other's alerts | M | [x] |
| 5 | SIEM | Stop malformed alerts crashing ingestion | S | [x] |
| 6 | MOBILE | Detect manually installed apps | S | [x] |
| 7 | SIEM | Fix session refresh | S | [x] |
| 8 | EDR | Make response actions real, or report failure | L | [x] |
| 9 | EDR | Secure the local API | S | [x] |
| 10 | SIEM + EDR | Remove false numbers and statuses | M | [x] |
| 11 | SIEM | Update vulnerable packages | M | [x] |
| 12 | EDR | Make a fresh install pass its tests | S | [ ] |
| **Phase 2** | | **Reliability and unfinished features** | | |
| 13 | EDR | Fix the empty log files | S | [ ] |
| 14 | EDR | Stop self-monitoring and lost file events | M | [ ] |
| 15 | EDR | Add rules for the two missed attacks | S | [ ] |
| 16 | EDR | Fix alert suppression, cleanup and quarantine | M | [ ] |
| 17 | SIEM | Add the missing alert actions and fix queue order | M | [ ] |
| 18 | SIEM | Fix indicator extraction | S | [ ] |
| 19 | SIEM | Fix threat intelligence lookups | M | [ ] |
| 20 | MOBILE | Notice new app installs live | M | [ ] |
| 21 | MOBILE | Make the rules and daily scan actually run | L | [ ] |
| 22 | MOBILE | Improve SMS phishing detection | M | [ ] |
| 23 | MOBILE | Fix the alert queue and repeated alerts | M | [ ] |
| 24 | MOBILE | Protect the SIEM connection and local login | M | [ ] |
| 25 | SIEM | Protect the audit trail and separate sample data | M | [ ] |
| 26 | SIEM | Finish or hide unfinished features | L | [ ] |
| 27 | MOBILE | Clean up the build | S | [ ] |
| 28 | SIEM | Add tests and a production setup | M | [ ] |
| **Phase 3** | | **Bigger upgrades** | | |
| 29 | ALL | Give every device its own key | M | [ ] |
| 30 | EDR | Replace polling with Sysmon or Windows events | L | [ ] |
| 31 | EDR | Add file hashes, signatures and process links | M | [ ] |
| 32 | SIEM | Collect and search raw logs | L | [ ] |
| 33 | SIEM | Add detection and correlation rules | L | [ ] |
| 34 | EDR + MOBILE | Make the ML real, or remove it | L | [ ] |
| 35 | MOBILE | Finish or remove the empty monitors | L | [ ] |
| 36 | ALL | Test the three projects together | M | [ ] |
| 37 | ALL | Make the READMEs match reality | S | [ ] |
| **Phase 4** | | **Design** | | |
| 38 | SIEM | Fix invisible icons and small-screen navigation | S | [ ] |
| 39 | SIEM | Improve keyboard use, Settings and theme | M | [ ] |
| 40 | EDR | Improve colour use and the alert list | S | [ ] |
| 41 | MOBILE | Rebuild the navigation | M | [ ] |
| 42 | MOBILE | Fix dark mode and severity colours | S | [ ] |
| 43 | MOBILE | Simplify Settings and Network | M | [ ] |
| 44 | ALL | Use shared severity colours and status names | S | [ ] |
| 45 | ALL | Final visual check and portfolio screenshots | S | [ ] |

---

## Phase 1: Urgent

### 1. EDR: Stop the whitelist hiding attacks
- **Problem:** everything in System32 and Program Files is trusted, as are names such as `python.exe` and `chrome.exe`. In a replay, 11 of 12 simulated attacks were missed.
- **Fix:** match exact path and parent together instead of whole folders or bare names. A whitelist entry should silence one named rule, not skip all detection. Also fix path patterns with a `*` in the middle, which never match.
- **Where:** `config/rules.yaml`, `src/ihadrs/detection/engine.py`
- **Done when:** a permanent attack-replay test catches at least 10 of the 12, and replaying the recorded normal processes stays quiet (it gave 3 alerts with the whitelist off).
- **Result:** 10 of 12 attacks caught. All 35,967 recorded events replayed with 0 alerts. Nothing is trusted by name or folder any more; the EDR skips only processes it starts itself. `whitelist.exceptions` silences one rule for one path. The test is `tests/unit/test_attack_replay.py`.

### 2. EDR: Record failed Windows logins correctly
- **Problem:** failed logins (event 4625) are never recorded, so brute-force detection cannot work. Logoffs (4634) are saved as failed logins.
- **Fix:** read event fields by name for each event ID, and handle one bad event without losing the whole batch. Move the PowerShell call off the main async loop.
- **Where:** `src/ihadrs/monitors/auth_monitor.py`
- **Done when:** a real mistyped Windows password appears as a failure, and repeated failures raise a brute-force alert.
- **Result:** real mistyped passwords in the Windows log are read as failed logins. In `tests/unit/test_auth_monitor_windows.py`, 20 failures raise one alert and 4 do not. Also fixed: each login was reported several times.

### 3. SIEM: Remove default secrets and public passwords
- **Problem:** the published default signing secret works, the seeded accounts share a public password, and the login page fills in the admin details.
- **Fix:** refuse to start with default secrets outside a clear demo mode. Generate the first admin password once and force a change. Remove the pre-filled login and the hint.
- **Where:** `backend/app/config.py`, `backend/app/services/auth_service.py`, `frontend/src/pages/Login.jsx`, `.env.example`
- **Done when:** the server refuses default secrets, and no working password is in the repository.
- **Result:** the server refuses missing, short or published secrets, and the published EDR key. Each built-in account gets a random one-time password that must be changed, and old databases are upgraded on start. `DEMO_MODE=true` uses random secrets. The test is `backend/tests/test_secrets.py`.

### 4. SIEM + MOBILE: Stop devices overwriting each other's alerts
- **Problem:** a second device sending the same alert ID turned a critical alert into a low one. Mobile IDs are not unique per phone. A closed alert also stays closed when it happens again.
- **Fix:** identify alerts by source, device and alert ID. Never lower severity automatically. Reopen or link an alert that fires again.
- **Where:** `backend/app/services/alert_service.py`, `edr_normalizer.py`, and mobile `SocIntegrationRepository.kt`
- **Done when:** two devices sending the same ID create two alerts.
- **Result:** alerts are matched by source, device and ID. Severity only rises. Closed and resolved alerts reopen on a new detection; a false positive reopens only if severity rises; an identical resend changes nothing. Mobile IDs now include the phone. Tests: `backend/tests/test_alert_identity.py` and mobile `SocAlertIdTest.kt`.

### 5. SIEM: Stop malformed alerts crashing ingestion
- **Problem:** unexpected types in `triggered_rules` or `mitre_techniques` cause a server error. A 5 MB description is accepted.
- **Fix:** validate the types, limit field and request sizes, and return a clear 4xx error. One bad alert must not reject a whole batch.
- **Where:** `backend/app/api/v1/ingest.py`, `backend/app/services/edr_normalizer.py`
- **Done when:** tests with bad and oversized data never produce a 500.
- **Result:** bad alerts get a 422 with the reason, and requests over 10 MB get a 413. In a batch, good alerts are stored and bad ones are listed in `rejected`; the desktop and mobile agents now keep those marked as failed instead of sent. Also fixed a crash on broken links such as `http://[broken`. Tests: `backend/tests/test_malformed_alerts.py`.

### 6. MOBILE: Detect manually installed apps
- **Problem:** Android's own APK installer is on the trusted list, and apps with no recorded installer pass too. Package names starting with `com.google.` and similar are trusted by name alone.
- **Fix:** trust only real app stores, treat a missing installer as unknown, and check the signing certificate instead of the name.
- **Where:** `data/repository/AppRepository.kt`
- **Done when:** an APK installed by hand on a phone is flagged as an unknown source.
- **Result:** trust now needs a preinstalled store as the installer, the same signing key as an app that came with the phone, or a factory install date. Checked on a real Android 15 phone with 443 apps: hand-installed apps are flagged, and no store, system or factory app is. Tests: `InstallSourceCheckerTest.kt`.

### 7. SIEM: Fix session refresh
- **Problem:** the refresh endpoint crashes on a date comparison, and the frontend never calls it, so users are logged out after 30 minutes.
- **Fix:** use one timezone format. On a 401, refresh once and retry before signing the user out.
- **Where:** `backend/app/api/v1/auth.py`, `frontend/src/services/api.js`
- **Done when:** a session continues past 30 minutes, and an expired refresh token returns to login.
- **Result:** the page renews its session by itself, including the live alert feed, and works with several tabs open. Each refresh token works once. Also fixed: two sign-ins in the same second crashed, and signing out with an expired token left the session open. Tests: `backend/tests/test_sessions.py` and `frontend/e2e/secureops.spec.js`.

### 8. EDR: Make response actions real, or report failure
- **Problem:** automated response is never started. The API answers "queued" to anything, even a made-up action.
- **Fix:** connect `AutoResponder` in `app.py`. Reject unknown actions and return the true result. Default to manual approval, because semi-automatic mode currently approves itself after 10 seconds. Protect critical Windows processes.
- **Where:** `src/ihadrs/app.py`, `src/ihadrs/response/auto_responder.py`, `src/ihadrs/api/server.py`
- **Done when:** killing a harmless test process works and is audited, and an invalid action returns an error.
- **Do after 1**, so false alerts cannot trigger responses.
- **Result:** six actions are real (kill, suspend, block IP, block a program's network, quarantine, collect forensics); anything else returns an error. Manual is the default, and semi-automatic waits for approval through the API and cancels if nobody answers. Windows, its files and the EDR itself are protected, and every attempt is stored in the `audit_log` table (the audit log file stays empty until task 13). Also fixed: blocking an IP never worked, and `--dry-run` did not cover the API. Real firewall blocking was tested with a fake firewall only. Tests: `tests/unit/test_response_actions.py`.

### 9. EDR: Secure the local API
- **Problem:** the default token is the word `ihadrs`, any website origin is accepted, and any Host header works.
- **Fix:** generate a random token on first run, allow only the local dashboard's origin and host, and compare tokens in constant time.
- **Where:** `config/settings.yaml`, `src/ihadrs/api/server.py`
- **Done when:** the old token, other origins and other hosts are all rejected.
- **Result:** a random token is created on the first run in `data/api_token`; old shared tokens and an empty token no longer work. Other websites get a 403 and other hosts a 400. The Windows launcher signs the dashboard in with a one-time code, and the desktop app reads the token file. Actions from task 8 now work without setting a token yourself. Remote access needs its address in `cors_origins`. Tests: `tests/unit/test_api_security.py`.

### 10. SIEM + EDR: Remove false numbers and statuses
- **Problem:** the SIEM's MTTR (42m), MTTC (18h) and SLA (94%) are hardcoded. The EDR says "Protected" whenever its API replies, even with no monitors running. Its rule counts disagree (28 and 30), and API errors look like empty lists.
- **Fix:** calculate the values or show "Not enough data". Base "Protected" on monitor health. Show disabled rules as disabled, and show errors as errors.
- **Where:** `backend/app/api/v1/dashboard.py`, `src/ihadrs/web/static/js/dashboard.js`, `src/ihadrs/api/server.py`
- **Done when:** stopping a monitor changes the badge, and an empty SIEM shows no invented figures.
- **Result:** MTTR (arrival to first resolved), MTTC (case opened to closed), SLA and all rates are calculated, or say "Not enough data". Missed SLA deadlines were never recorded before, so "breached" always read 0; it now comes from the deadline. The EDR badge reads protected, partly protected or not protected, on the web and desktop, and lists monitors that failed to start. Rules show as active out of total (28 of 30 by default: R014 and R025 are off). Failed requests show an error in the EDR and SIEM. Still open: a monitor that runs but keeps failing only counts as degraded after 100 errors, and nothing measures CPU or RAM in the desktop app, so they show "--". Tests: `backend/tests/test_dashboard.py`, `tests/unit/test_api.py`, `tests/unit/test_ui_status.py`, `e2e/secureops.spec.js`.

### 11. SIEM: Update vulnerable packages
- **Problem:** `npm audit` reports 17 vulnerable packages, 2 of them critical. `python-jose`, `cryptography`, `python-multipart` and `pytest` also have known issues.
- **Fix:** update in small steps and run the tests after each one.
- **Done when:** both audits show nothing critical or high, and the build still passes.
- **Result:** both audits show 0 known vulnerabilities (before: 17 frontend packages, 6 backend packages). `python-jose` has flaws with no fix, so PyJWT replaced it; existing sign-ins keep working. FastAPI had to move from 0.115 to 0.170, because the old version held back a vulnerable `starlette`. React Router moved from 6 to 7. Tested after each backend step, then again from a clean install. Still open: `passlib` is no longer maintained and logs a harmless "error reading bcrypt version" message. Tests: `backend/tests/test_auth.py`.

### 12. EDR: Make a fresh install pass its tests
- **Problem:** a fresh install gives 41 failures and 6 errors. Most come from unpinned test packages. Six were real failures caused by the whitelist and are fixed by task 1. The model-training tests in `test_classification.py` scan every running program and can time out on a busy PC.
- **Fix:** pin the development packages, set a test API token, and update the old `setuptools`.
- **Where:** `requirements-dev.txt`, `pyproject.toml`
- **Done when:** a new environment passes every test.

---

## Phase 2: Reliability and unfinished features

### 13. EDR: Fix the empty log files
- **Problem:** a formatting error leaves the JSON event and audit logs at 0 bytes.
- **Where:** `src/ihadrs/logging/logger.py`
- **Done when:** both files contain valid JSON lines and no logging errors appear.

### 14. EDR: Stop self-monitoring and lost file events
- **Problem:** the EDR watches its own files (about 4,655 events in 2 hours) and dropped file events when its buffer filled.
- **Fix:** exclude only its own data and log folders, write events in batches, and show dropped events as a health warning.
- **Done when:** a 2-hour run has no self-generated events and reports any loss.

### 15. EDR: Add rules for the two missed attacks
- **Problem:** `certutil` downloads and `wevtutil` log clearing have no matching rule. Rule R010 (program launched from Temp or Downloads) never fires, because `ends_with` ignores a list of values.
- **Where:** `config/rules.yaml`, `src/ihadrs/detection/rule_engine.py`
- **Done when:** the attack replay catches 12 of 12, and R010 has a passing test.

### 16. EDR: Fix alert suppression, cleanup and quarantine
- **Fix:**
  - A continuing attack must raise a reminder instead of staying silent (check).
  - Run the existing database cleanup function every day.
  - Give quarantined files unique names so they cannot overwrite each other (check).
  - Report errors when a threat fails to save (check).
- **Done when:** each point has a test.

### 17. SIEM: Add the missing alert actions and fix queue order
- **Problem:** an open alert only offers "Escalate". Resolved and false-positive alerts appear above new ones.
- **Fix:** add assign, change status, false positive with a reason, notes and create case. Show open alerts first by default.
- **Where:** `frontend/src/components/alerts/AlertDetails.jsx`, `backend/app/api/v1/alerts.py`
- **Done when:** an alert can go from new to closed without leaving its page, and every step appears in the timeline.

### 18. SIEM: Fix indicator extraction
- **Problem:** `powershell.exe`, `invoice.docx`, Android package names and version numbers are treated as domains or IPs, which raises risk scores.
- **Where:** `extract_iocs` in the backend validators
- **Done when:** tests with these examples extract only real indicators.

### 19. SIEM: Fix threat intelligence lookups
- **Fix:**
  - Add key support for URLhaus and MalwareBazaar. Both now reject requests without one.
  - Write the summary from the provider results (check).
  - Keep the Shodan key out of error messages and the cache (check).
  - Never send private IPs or internal names to outside services (check).
  - Enforce the displayed quotas (check).
- **Done when:** each provider has a test with a sample response, and "no result" is never shown as "safe".

### 20. MOBILE: Notice new app installs live
- **Problem:** Android 8+ restricts the install broadcast this app relies on, so new installs are probably missed (check on a phone).
- **Fix:** register the receiver while the monitoring service runs, and compare installed apps regularly as a backup.
- **Where:** `PackageChangeReceiver`, `MonitoringService.kt`
- **Done when:** installing a test app raises an alert within a minute.

### 21. MOBILE: Make the rules and daily scan actually run
- **Problem:** the 40 rules are only counted, never evaluated. The daily deep scan returns success without scanning.
- **Fix:** connect the rules that Android allows, remove the rest, and make `DeepScanWorker` run the real scan. Each alert should name the rule that caused it.
- **Done when:** every remaining rule has a test, and scheduled scans appear in the history.

### 22. MOBILE: Improve SMS phishing detection
- **Problem:** a normal bank OTP message scores 48, above the alert threshold of 45, while a fake prize link scores 12. The SMS switch in Settings has no effect.
- **Fix:** give weight to combinations such as an unknown link plus urgency, lower the score for normal OTP messages, and obey the switch.
- **Where:** `SmsAnalyzer.kt`, `SmsReceiver`
- **Done when:** a test set of normal and phishing messages, including local-language ones, passes.

### 23. MOBILE: Fix the alert queue and repeated alerts
- **Fix:**
  - Resend alerts that failed because of a wrong key, once the key is corrected.
  - Stop sending "Baseline protection initialized" to the SIEM after each clean scan.
  - Keep dismissed alerts dismissed unless something changes (check).
  - Do not restart monitoring after a reboot if the user turned it off (check).
  - Do not wipe local data on a database upgrade.
- **Done when:** each point has a test.

### 24. MOBILE: Protect the SIEM connection and local login
- **Problem:** unencrypted connections are allowed everywhere, the ingest key is stored in plain settings, and the password uses a fast hash.
- **Fix:** require HTTPS except in a visible lab mode, store the key using Android Keystore, use a slow password hash or the phone's biometrics, and limit login attempts.
- **Done when:** normal builds refuse HTTP, and the key is not readable in app storage.

### 25. SIEM: Protect the audit trail and separate sample data
- **Fix:**
  - Replace permanent alert deletion with archiving, limited to admins and always recorded.
  - Clearly mark sample alerts, keep them out of real figures, and leave them off by default.
  - End other sessions when a password changes (check).
- **Done when:** an analyst cannot remove an alert without a trace.

### 26. SIEM: Finish or hide unfinished features
- **Includes:** scheduled reports, SLA breaches, playbook triggers, password reset, rate limiting and user management.
- **Order:** password reset and rate limiting first, then user management, SLA, reports and playbooks.
- **Done when:** nothing visible in the app is only a placeholder.

### 27. MOBILE: Clean up the build
- **Fix:** resolve the 2 lint errors, note that JDK 17 is required (Java 25 fails), raise the target SDK, and stop release builds using the debug signing key.
- **Done when:** build, tests and lint all pass from a fresh copy.

### 28. SIEM: Add tests and a production setup
- **Problem:** there are only 8 backend tests, the browser sign-in test fails on a database with many alerts (its medium alert is not on the first page, which is sorted by priority), and Docker runs in development mode.
- **Fix:** test login, roles, ingestion and alert actions. Add a production Docker setup, and split the 764 KB frontend bundle.
- **Done when:** the main paths are tested and one command starts a production version.

---

## Phase 3: Bigger upgrades

### 29. ALL: Give every device its own key
Replace the one shared ingest key with device enrolment and a key per device. **Done when** one device can be blocked without affecting the others.

### 30. EDR: Replace polling with Sysmon or Windows events
Checking once a second misses short-lived programs. Use Sysmon or Windows event tracing, with polling as a backup. **Done when** a program that runs for under a second is recorded.

### 31. EDR: Add file hashes, signatures and process links
Fill in the file hash and signature fields, and link file changes to the process that made them. **Done when** a ransomware alert names the responsible process.

### 32. SIEM: Collect and search raw logs
Accept Windows events and syslog, store them in a common format, and add search with time filters and a retention period. This is the feature that makes it a true SIEM. **Done when** logs from two sources can be searched together.

### 33. SIEM: Add detection and correlation rules
Run rules across the collected logs, for example many failed logins followed by a success. Consider supporting Sigma rules. **Needs 32.** **Done when** a multi-step attack across two sources creates one alert.

### 34. EDR + MOBILE: Make the ML real, or remove it
The mobile model is a placeholder, and EDR retraining does nothing. Train and measure a model on a suitable dataset, or remove the claim. **Done when** accuracy and false alarms are documented, or the feature is gone.

### 35. MOBILE: Finish or remove the empty monitors
The file and permission monitors do nothing, and VPN packet capture is switched off. Build what Android allows, and remove the rest. **Done when** each monitor shown in the app produces real data.

### 36. ALL: Test the three projects together
Send a test attack from each EDR and follow it to the SIEM dashboard, including when the SIEM is offline. **Done when** this can be repeated with one documented script.

### 37. ALL: Make the READMEs match reality
Correct the claims on automated response, ML, test counts and rules. Add limits, setup steps and an architecture diagram. **Done when** every listed feature can be shown working.

---

## Phase 4: Design

Keep the current look of the desktop EDR and SIEM. These are refinements, not redesigns.

### 38. SIEM: Fix invisible icons and small-screen navigation
- Remove the extra padding that squashes icon buttons to about 4 pixels (header, dialogs and playbook steps).
- Add a slide-out menu for phones and small windows, where the sidebar disappears.
- Show severity and status beside the alert title on phones.

### 39. SIEM: Improve keyboard use, Settings and theme
- Make alert rows real links that work with the keyboard, and label the sign-out button.
- Replace the raw JSON and server path in Settings with readable fields.
- Remember the chosen theme, and show the year on old dates.
- Add helpful messages to empty case boards and tables.

### 40. EDR: Improve colour use and the alert list
- Keep red for critical alerts and the logo. Use neutral colours for category bars and "Mark FP".
- Give the file or process name more room, and show the full value on hover.
- Replace the "CR", "HI" and "MD" boxes with icons, or remove them.
- Review the PyQt desktop window, which has not been checked yet.

### 41. MOBILE: Rebuild the navigation
- Replace the text "Menu" with a bottom bar: Home, Alerts, Apps, Scan and More.
- Merge Threats and Incidents if users cannot tell them apart.
- Add back buttons on detail screens and remove duplicate titles.

### 42. MOBILE: Fix dark mode and severity colours
- Use separate dark colours with at least 4.5:1 contrast. Grey text is now 3.6:1 and red 2.7:1.
- Give Critical and High different colours, with a text label or icon as well.
- Make severity labels plain labels, because they look like buttons but do nothing.

### 43. MOBILE: Simplify Settings and Network
- Use one selector each for theme and data retention, instead of rows of buttons.
- Show a permission button only when that permission is missing.
- Move fake-data simulation to a developer section.
- Split the long Network page into Overview, Flows and Check a link.

### 44. ALL: Use shared severity colours and status names
Use the same severity colours, status names and date format in all three, while each keeps its own identity.

### 45. ALL: Final visual check and portfolio screenshots
Check each screen in light and dark mode, at phone and desktop sizes, and with empty, normal and very long data. Then take new README screenshots and record a short demo.

---

## Working rules
1. Finish and test one number before starting the next.
2. For each bug, write a test that fails first, then fix it.
3. Tick the Done box only when the "Done when" line is proven.
4. If a **(check)** item turns out to be wrong, note that here and skip it.
