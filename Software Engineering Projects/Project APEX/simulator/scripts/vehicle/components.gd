class_name ApexComponents
extends RefCounted

var tyre_temp_c := 35.0
var brake_temp_c := 22.0
var wear := 0.0

func step(slip_power_w: float, brake_power_w: float, speed: float, dt: float) -> void:
	tyre_temp_c = clampf(tyre_temp_c + (0.25 * slip_power_w - (18.0 + speed * 1.5) * (tyre_temp_c - 22.0)) / 18000.0 * dt, 22, 180)
	brake_temp_c = clampf(brake_temp_c + (brake_power_w - (12.0 + speed * 2.0) * (brake_temp_c - 22.0)) / 5000.0 * dt, 22, 1000)
	wear = clampf(wear + slip_power_w * dt / 80000000.0, 0, 1)

func grip_multiplier() -> float:
	var thermal := clampf(1.0 - absf(tyre_temp_c - 80.0) * 0.003, 0.65, 1.0)
	return thermal * (1.0 - 0.35 * wear)

func brake_multiplier() -> float:
	return clampf(1.0 - maxf(0, brake_temp_c - 550.0) / 750.0, 0.4, 1)
