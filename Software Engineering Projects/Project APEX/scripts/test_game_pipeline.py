"""Isolated in-engine integration test. Never writes the product's session store."""
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
GODOT = ROOT / ".tools/godot/Godot_v4.6.3-stable_win64_console.exe"


def wait_ready(url: str, process):
    for _ in range(100):
        if process.poll() is not None:
            raise RuntimeError(process.stderr.read().decode("utf-8", errors="replace"))
        try:
            if httpx.get(url + "/health", timeout=0.5).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.1)
    raise RuntimeError("Test service did not become ready")


def main():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    url = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory(prefix="test_fixture_apex_") as directory:
        env = {**os.environ, "APEX_DB_PATH": str(Path(directory) / "test_fixture.sqlite3"), "APEX_PAIRING_TOKEN": "test_fixture_isolated_token", "APEX_TEST_TOKEN": "test_fixture_isolated_token", "APEX_TEST_ENDPOINT": url}
        command = [sys.executable, "-m", "app", "--port", str(port)]
        kwargs = {"cwd": ROOT / "server", "env": env, "stdout": subprocess.DEVNULL, "stderr": subprocess.PIPE}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        process = subprocess.Popen(command, **kwargs)
        try:
            wait_ready(url, process)
            game = subprocess.run([str(GODOT), "--headless", "--path", str(ROOT / "simulator"), "--script", "res://tests/transport_test.gd"], env=env, capture_output=True, text=True, timeout=40)
            print(game.stdout)
            if game.returncode or "ERROR" in game.stderr:
                raise RuntimeError(game.stderr or "Godot test failed")
            match = re.search(r"TEST_FIXTURE_SESSION=([0-9a-f-]+)", game.stdout)
            if not match:
                raise RuntimeError("No completed fixture session returned")
            session_id = match.group(1)
            session = httpx.get(f"{url}/api/v1/sessions/{session_id}").json()
            assert session["state"] == "completed" and session["count"] == 120
            assert session["missing_samples"] == 0
            process.terminate()
            process.wait(timeout=10)
            process = subprocess.Popen(command, **kwargs)
            wait_ready(url, process)
            restored = httpx.get(f"{url}/api/v1/sessions/{session_id}").json()
            assert restored["count"] == 120 and restored["state"] == "completed"
            samples = httpx.get(f"{url}/api/v1/sessions/{session_id}/telemetry").json()
            assert max(sample["speed_mps"] for sample in samples) > 5
            sys.path.insert(0, str(ROOT / "server"))
            from app.schema import DriveSample
            for sample in samples:
                DriveSample.model_validate({key: value for key, value in sample.items() if key != "received_at_utc"})
            assert session["schema_version"] == "1.2" and session["physics_model_version"] == "four-wheel-0.3"
            print("PASS: all 120 Godot-generated samples validate; real service restart preserves completion and samples")
        finally:
            process.terminate()
            process.wait(timeout=10)
            process.stderr.close()


if __name__ == "__main__":
    main()
