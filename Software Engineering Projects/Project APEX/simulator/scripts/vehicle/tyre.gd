class_name ApexTyre
extends RefCounted

const RADIUS_M := 0.33
const INERTIA_KGM2 := 1.4
var omega := 0.0
var slip_ratio := 0.0
var slip_angle := 0.0
var force := Vector2.ZERO # Longitudinal, lateral (right).
var grip := 0.0
var brake_torque := 0.0
var drive_torque := 0.0
var abs_active := false
var tc_active := false
var components := ApexComponents.new()

func step(long_speed: float, side_speed: float, load: float, surface_mu: float, engine_torque: float, requested_brake: float, dt: float, use_abs := false, use_tc := false) -> void:
	var initial_omega := omega
	grip = surface_mu * components.grip_multiplier() * clampf(pow(maxf(load, 100) / 1800.0, -0.08), 0.7, 1.2)
	var limit := grip * load
	# Driving aids are idealized: they cap torque at the grip left over from cornering.
	var usable_torque := 0.95 * RADIUS_M * sqrt(maxf(limit * limit - force.y * force.y, 0.09 * limit * limit))
	tc_active = use_tc and absf(engine_torque) > usable_torque
	drive_torque = clampf(engine_torque, -usable_torque, usable_torque) if tc_active else engine_torque
	abs_active = use_abs and absf(long_speed) > 2.0 and requested_brake * components.brake_multiplier() > usable_torque
	omega += drive_torque / INERTIA_KGM2 * dt
	brake_torque = minf(usable_torque if abs_active else requested_brake * components.brake_multiplier(), absf(omega) * INERTIA_KGM2 / dt)
	omega = move_toward(omega, 0, brake_torque / INERTIA_KGM2 * dt)
	var reference_speed := maxf(2.0, maxf(absf(long_speed), absf(omega * RADIUS_M)))
	var stiffness := 10.0 * load
	# Implicit wheel-inertia response avoids explicit slip-force oscillation at rest.
	var longitudinal := stiffness * (omega * RADIUS_M - long_speed) / (reference_speed + stiffness * dt * RADIUS_M * RADIUS_M / INERTIA_KGM2)
	slip_angle = atan2(side_speed, maxf(absf(long_speed), 2.0))
	var lateral := -limit * tanh(7.0 * slip_angle)
	force = Vector2(longitudinal, lateral).limit_length(limit)
	omega -= force.x * RADIUS_M / INERTIA_KGM2 * dt
	omega = clampf(omega, -600, 600)
	slip_ratio = clampf((omega * RADIUS_M - long_speed) / maxf(2.0, absf(long_speed)), -100, 100)
	var slip_power := absf(force.x * (omega * RADIUS_M - long_speed)) + absf(force.y * side_speed)
	components.step(slip_power, brake_torque * (absf(initial_omega) + absf(omega)) * 0.5, absf(long_speed), dt)

func telemetry(contact: bool, compression: float, load: float, surface: String) -> Dictionary:
	return {"contact": contact, "surface": surface, "compression_m": compression, "normal_load_n": load,
		"angular_speed_rad_s": omega, "slip_ratio": slip_ratio, "slip_angle_rad": slip_angle,
		"longitudinal_force_n": force.x, "lateral_force_n": force.y, "grip_coefficient": grip,
		"tyre_temp_c": components.tyre_temp_c, "brake_temp_c": components.brake_temp_c,
		"wear": components.wear, "drive_torque_nm": drive_torque, "brake_torque_nm": brake_torque}
