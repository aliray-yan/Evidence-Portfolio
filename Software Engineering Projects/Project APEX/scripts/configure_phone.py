"""Provision this project's debug app over USB without secrets in arguments/logs."""
import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--serial", required=True)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--adb", default=shutil.which("adb") or str(Path(os.environ.get("ANDROID_HOME", "")) / "platform-tools/adb.exe"))
    args = parser.parse_args()
    parsed = urlparse(args.endpoint)
    if parsed.scheme not in ("http", "https") or not parsed.hostname or parsed.username or parsed.password:
        parser.error("Endpoint must be a plain HTTP(S) server address")
    token = (ROOT / ".local/pairing-token.txt").read_text(encoding="utf-8").strip()
    payload = json.dumps({"endpoint": args.endpoint.rstrip("/"), "token": token}).encode("utf-8")
    result = subprocess.run([args.adb, "-s", args.serial, "shell", "-T", "run-as", "org.apextelemetry.racing", "sh", "-c", "'umask 077; cat > files/connection.json'"], input=payload, capture_output=True)
    if result.returncode:
        # The command contains no credentials, and run-as errors do not echo stdin.
        raise RuntimeError(result.stderr.decode("utf-8", errors="replace"))
    subprocess.run([args.adb, "-s", args.serial, "shell", "run-as", "org.apextelemetry.racing", "chmod", "600", "files/connection.json"], check=True, capture_output=True)
    verified = subprocess.run([args.adb, "-s", args.serial, "shell", "-T", "run-as", "org.apextelemetry.racing", "cat", "files/connection.json"], capture_output=True, check=True)
    if json.loads(verified.stdout) != json.loads(payload):
        raise RuntimeError("Private configuration verification failed")
    print("Development app configured in private storage. Reopen the app, then Test connection.")


if __name__ == "__main__":
    main()
