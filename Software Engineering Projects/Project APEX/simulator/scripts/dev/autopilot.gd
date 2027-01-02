class_name ApexAutopilot
extends RefCounted

# Pure-pursuit driver for tests and offline benchmarks. Never used in a recorded session.
const LOOKAHEAD_M := 12.0

static func controls(car: ApexDynamics) -> Vector3:
	var track := car.track
	var target := track.point_at(float(track.project(car.position).progress_m) + LOOKAHEAD_M)
	var relative := target - car.position
	var alpha := wrapf(atan2(relative.x, -relative.z) - car.heading_rad, -PI, PI)
	var steer := atan(2.0 * ApexDynamics.WHEELBASE_M * sin(alpha) / LOOKAHEAD_M) * (1 + car.speed_mps / 32.0) / 0.5
	return Vector3(clampf((16.0 - car.speed_mps) * 0.25, 0, 0.65), clampf((car.speed_mps - 18.0) * 0.2, 0, 1), steer)
