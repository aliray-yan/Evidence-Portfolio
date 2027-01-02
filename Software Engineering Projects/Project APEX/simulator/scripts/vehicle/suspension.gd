class_name ApexSuspension
extends RefCounted

const REST_M := 0.42
const TRAVEL_M := 0.24
const SPRING_N_M := 40000.0
const DAMPER_NS_M := 3000.0
const MAX_LOAD_N := 16000.0

static func solve(distance_m: float, normal_speed: float, touching: bool) -> Vector2:
	if not touching:
		return Vector2.ZERO
	var compression := clampf(REST_M + ApexTyre.RADIUS_M - distance_m, 0, TRAVEL_M)
	# Distance and speed are measured along the contact normal of a stationary surface.
	var load := clampf(SPRING_N_M * compression - DAMPER_NS_M * normal_speed, 0, MAX_LOAD_N)
	return Vector2(compression, load)
