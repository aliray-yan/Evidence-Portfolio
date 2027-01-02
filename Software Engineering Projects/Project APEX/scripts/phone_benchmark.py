"""Install the debug build on one USB phone and collect its frame-time report.

Usage: python scripts/phone_benchmark.py [--serial <id>]. The game starts the drive by itself.
"""
import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ADB = Path(os.environ.get("ANDROID_HOME", "")) / "platform-tools" / "adb.exe"
APK = ROOT / "artifacts" / "apex-racing-debug.apk"
PACKAGE = "org.apextelemetry.racing"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    adb = [str(ADB)] + (["-s", args.serial] if args.serial else [])

    def run(*command):
        return subprocess.run([*adb, *command], capture_output=True, text=True, encoding="utf-8", errors="replace")

    if run("get-state").stdout.strip() != "device":
        raise SystemExit("Connect one phone by USB and allow debugging, then run this again.")
    installed = run("install", "-r", str(APK))
    if installed.returncode:
        raise SystemExit(f"Install failed; accept the prompt on the phone: {installed.stderr.strip()}")
    # The debug build starts its benchmark when it finds this file, then deletes it.
    run("shell", "run-as", PACKAGE, "touch", "files/run-benchmark")
    run("shell", "am", "force-stop", PACKAGE)
    run("logcat", "-c")
    run("shell", "monkey", "-p", PACKAGE, "-c", "android.intent.category.LAUNCHER", "1")
    print("Leave the phone alone for about 30 seconds.", flush=True)
    deadline = time.monotonic() + args.timeout
    while time.monotonic() < deadline:
        time.sleep(2)
        match = re.search(r"APEX_BENCHMARK=(\{.*\})", run("logcat", "-d", "-s", "godot").stdout)
        if match:
            report = json.dumps(json.loads(match.group(1)), indent=2)
            (ROOT / ".local" / "phone-benchmark.json").write_text(report, encoding="utf-8")
            print(report)
            return
    raise SystemExit("No report before the timeout. Is the phone unlocked?")


if __name__ == "__main__":
    main()
