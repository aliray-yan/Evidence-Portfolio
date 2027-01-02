class_name ApexPowertrain
extends RefCounted

const RATIOS := [3.2, 2.3, 1.8, 1.45, 1.2, 1.0]
const REVERSE_RATIO := 3.0
const REVERSE_LIMIT_RPM := 5000.0
const FINAL_DRIVE := 3.7
var rpm := 1100.0
var gear := 1 # 1..6 forward, -1 reverse.
var shift_remaining := 0.0
var drive_torque := 0.0

func select_reverse(value: bool) -> void:
	if value != (gear < 0):
		gear = -1 if value else 1
		shift_remaining = 0.25

func step(throttle: float, rear_omega: float, dt: float) -> void:
	shift_remaining = maxf(0, shift_remaining - dt)
	var ratio: float = REVERSE_RATIO if gear < 0 else RATIOS[gear - 1]
	var target := clampf(absf(rear_omega) * ratio * FINAL_DRIVE * 60.0 / TAU, 1100, 14000)
	rpm = lerpf(rpm, target, minf(1, dt * 12.0))
	if shift_remaining == 0 and gear > 0:
		if rpm > 11000 and gear < 6:
			gear += 1
			shift_remaining = 0.25
		elif rpm < 4200 and gear > 1:
			gear -= 1
			shift_remaining = 0.25
	ratio = REVERSE_RATIO if gear < 0 else RATIOS[gear - 1]
	var engine_torque := 270.0 * (1.0 - 0.3 * pow((rpm - 7500.0) / 7500.0, 2))
	drive_torque = signf(gear) * throttle * engine_torque * ratio * FINAL_DRIVE * 0.9
	if shift_remaining > 0 or rpm > (REVERSE_LIMIT_RPM if gear < 0 else 13700.0):
		drive_torque = 0.0
