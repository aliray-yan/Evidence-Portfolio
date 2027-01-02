class_name ApexInputs
extends RefCounted

var throttle := 0.0
var brake := 0.0
var steering := 0.0
# Full-range steering rate. Analogue devices are already smooth, so they may use a faster one.
var steer_rate := 2.0

func step(gas: float, stop: float, turn: float, dt: float) -> void:
	throttle = move_toward(throttle, clampf(gas, 0, 1), 3.0 * dt)
	brake = move_toward(brake, clampf(stop, 0, 1), 6.0 * dt)
	var target := clampf(turn, -1, 1) if absf(turn) > 0.04 else 0.0
	steering = move_toward(steering, target, steer_rate * dt)
