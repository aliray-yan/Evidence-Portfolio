"""Snapshot and verify actual completed sessions across a service restart."""
import argparse
import hashlib
import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SNAPSHOT = ROOT / ".local/restart-before.json"


def snapshot(endpoint, session):
    samples = httpx.get(f"{endpoint}/api/v1/sessions/{session['session_id']}/telemetry?limit=600").raise_for_status().json()
    digest = hashlib.sha256(json.dumps(samples, sort_keys=True).encode("utf-8")).hexdigest()
    return {"session_id": session["session_id"], "state": session["state"], "count": session["count"], "missing_samples": session["missing_samples"], "window_sha256": digest}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=["before", "after"])
    parser.add_argument("--endpoint", required=True)
    args = parser.parse_args()
    endpoint = args.endpoint.rstrip("/")
    if args.stage == "before":
        sessions = httpx.get(f"{endpoint}/api/v1/sessions").raise_for_status().json()
        snapshots = [snapshot(endpoint, session) for session in sessions if session["state"] == "completed"]
        if not snapshots:
            raise RuntimeError("No completed physical driving session to verify")
        SNAPSHOT.write_text(json.dumps(snapshots, indent=2), encoding="utf-8")
        for saved in snapshots:
            print(f"Captured {saved['session_id'][:8]}: {saved['count']} committed samples")
    else:
        for saved in json.loads(SNAPSHOT.read_text(encoding="utf-8-sig")):
            session = httpx.get(f"{endpoint}/api/v1/sessions/{saved['session_id']}").raise_for_status().json()
            if snapshot(endpoint, session) != saved:
                raise RuntimeError("Persisted session mismatch after restart")
            print(f"PASS {saved['session_id'][:8]}: {saved['count']} samples, completed state and telemetry window identical after restart")


if __name__ == "__main__":
    main()
