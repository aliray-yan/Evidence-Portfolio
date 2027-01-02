"""Read-only, bounded-page validation of a real recording. No fixtures are inserted."""
import argparse
import hashlib
import json
import statistics
import sys
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "server"))
from app.schema import PhysicsSample, Sample


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--session-id", required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with httpx.Client(base_url=args.endpoint, timeout=15) as client:
        session = client.get(f"/api/v1/sessions/{args.session_id}").raise_for_status().json()
        validator = PhysicsSample if session["schema_version"] == "1.1" else Sample
        digest = hashlib.sha256()
        end_us = 86_400_000_000
        count = 0
        step_times = []
        peak_speed = peak_brake = peak_wear = peak_load_difference = 0.0
        while True:
            page = client.get(f"/api/v1/sessions/{args.session_id}/telemetry", params={"end_us": end_us, "limit": 600}).raise_for_status().json()
            if not page:
                break
            for value in reversed(page):
                validator.model_validate({k: v for k, v in value.items() if k != "received_at_utc"})
                digest.update(json.dumps(value, sort_keys=True, separators=(",", ":")).encode())
                count += 1
                peak_speed = max(peak_speed, value["speed_mps"] * 3.6)
                if dynamics := value.get("dynamics"):
                    step_times.append(dynamics["physics_step_ms"])
                    wheels = list(dynamics["wheels"].values())
                    peak_brake = max(peak_brake, *(w["brake_temp_c"] for w in wheels))
                    peak_wear = max(peak_wear, *(w["wear"] for w in wheels))
                    peak_load_difference = max(peak_load_difference, max(w["normal_load_n"] for w in wheels) - min(w["normal_load_n"] for w in wheels))
                    for wheel in wheels:
                        force = (wheel["longitudinal_force_n"]**2 + wheel["lateral_force_n"]**2)**0.5
                        assert force <= wheel["grip_coefficient"] * wheel["normal_load_n"] + 0.05
            first_time = page[0]["simulation_time_us"]
            if first_time == 0:
                break
            end_us = first_time - 1
        if session["state"] == "completed":
            assert count == session["count"], "Recorded count differs from scanned count"
        report = {"session_id": args.session_id, "state": session["state"], "schema_version": session["schema_version"], "validated_samples": count, "all_samples_sha256": digest.hexdigest(), "missing_samples": session["missing_samples"], "rejected_batches": session["rejected_batches"], "peak_speed_kmh": round(peak_speed, 2), "peak_brake_temp_c": round(peak_brake, 2), "peak_tyre_wear": peak_wear, "peak_wheel_load_difference_n": round(peak_load_difference, 1)}
        if step_times:
            report.update(physics_step_median_ms=round(statistics.median(step_times), 3), physics_step_max_ms=max(step_times), latest_diagnostics=session["latest"]["dynamics"])
        if args.output:
            args.output.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({k: v for k, v in report.items() if k != "latest_diagnostics"}, indent=2))


if __name__ == "__main__":
    main()
