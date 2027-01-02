class_name ApexDynamics
extends RefCounted

const FIXED_DT := 1.0 / 60.0
const SUBSTEPS := 4
const MASS_KG := 720.0
const WHEELBASE_M := 2.8
const INERTIA := Vector3(900, 1100, 350)
const OFFSETS := [Vector3(-0.85, 0, -1.4), Vector3(0.85, 0, -1.4), Vector3(-0.85, 0, 1.4), Vector3(0.85, 0, 1.4)]
# Chassis contact with barriers: mostly inelastic, with scraping friction.
const RESTITUTION := 0.2
const SCRAPE_MU := 0.4
const WHEEL_NAMES := ["fl", "fr", "rl", "rr"]
var inputs := ApexInputs.new()
var powertrain := ApexPowertrain.new()
var track := ApexTrack.new()
var laps := ApexLaps.new()
var tyres: Array[ApexTyre] = [ApexTyre.new(), ApexTyre.new(), ApexTyre.new(), ApexTyre.new()]
var wheels: Dictionary = {}
var contact_provider := Callable()
# Returns [{point, normal, depth_m}] for a chassis transform. Unset means nothing to hit.
var collision_provider := Callable()
var reverse_requested := false
var aids_enabled := true
var abs_active := false
var tc_active := false
var collision_events := 0
var last_collision_mps := 0.0
var collision_cooldown := 0.0
var recoveries := 0
var speed_mps := 0.0
var heading_rad := 0.0
var pitch_rad := 0.0
var roll_rad := 0.0
var yaw_rate := 0.0
var pitch_rate := 0.0
var roll_rate := 0.0
var position := Vector3(0, 0.705855, 0)
var velocity := Vector3.ZERO
var ticks := 0
var throttle := 0.0
var brake := 0.0
var steering := 0.0
var rpm := 1100.0
var gear := 1
var acceleration := Vector3.ZERO
var drag_n := 0.0
var downforce_n := 0.0
var contacts := 0
var on_track := true
var progress_m := 0.0
var spin_events := 0
var spinning := false
var invalid := false
var solver_warnings := 0
var physics_step_ms := 0.0
var frame_ms := 0.0
var slow_frames := 0
var physics_overruns := 0

func spawn_on_track() -> void:
	position = track.points[0] + Vector3(0, 0.725855, 0)
	var tangent := track.points[1] - track.points[0]
	heading_rad = atan2(tangent.x, -tangent.z)

# Puts a stuck car back on the centreline. The lap no longer counts.
func recover() -> void:
	var at := track.point_at(progress_m)
	var tangent := track.point_at(progress_m + 2.0) - at
	position = at + Vector3(0, 0.725855, 0)
	heading_rad = atan2(tangent.x, -tangent.z)
	velocity = Vector3.ZERO
	pitch_rad = 0.0
	roll_rad = 0.0
	yaw_rate = 0.0
	pitch_rate = 0.0
	roll_rate = 0.0
	for tyre in tyres:
		tyre.omega = 0.0
	reverse_requested = false
	powertrain.select_reverse(false)
	laps.valid = false
	recoveries += 1

func body_basis() -> Basis:
	return Basis.from_euler(Vector3(pitch_rad, -heading_rad, roll_rad))

func step(throttle_input: float, brake_input: float, steering_input: float, _legacy_on_track: bool = true) -> void:
	if invalid:
		return
	var started := Time.get_ticks_usec()
	if not is_finite(throttle_input) or not is_finite(brake_input) or not is_finite(steering_input) or not _finite_state():
		invalid = true
		return
	inputs.step(throttle_input, brake_input, steering_input, FIXED_DT)
	throttle = inputs.throttle
	brake = inputs.brake
	steering = inputs.steering
	var previous_velocity := velocity
	if absf(velocity.dot(Vector3(sin(heading_rad), 0, -cos(heading_rad)))) < 1.5:
		powertrain.select_reverse(reverse_requested)
	abs_active = false
	tc_active = false
	collision_cooldown = maxf(0, collision_cooldown - FIXED_DT)
	for substep in SUBSTEPS:
		_integrate(FIXED_DT / SUBSTEPS)
		if not _finite_state():
			invalid = true
			return
	acceleration = (velocity - previous_velocity) / FIXED_DT
	speed_mps = Vector2(velocity.x, velocity.z).length()
	rpm = powertrain.rpm
	gear = powertrain.gear
	ticks += 1
	var projection := track.project(position)
	progress_m = projection.progress_m
	on_track = projection.on_track
	laps.step(progress_m, track.length_m, on_track, time_us(), maxf(3, speed_mps * FIXED_DT * 2.0))
	var forward := Vector3(sin(heading_rad), 0, -cos(heading_rad))
	var sideslip := absf(atan2(velocity.dot(Vector3(cos(heading_rad), 0, sin(heading_rad))), maxf(absf(velocity.dot(forward)), 1)))
	var now_spinning := speed_mps > 5 and (absf(yaw_rate) > 1.8 or sideslip > 0.75)
	if now_spinning and not spinning:
		spin_events += 1
	spinning = now_spinning
	physics_step_ms = (Time.get_ticks_usec() - started) / 1000.0
	if physics_step_ms > FIXED_DT * 1000:
		physics_overruns += 1

func _integrate(dt: float) -> void:
	var basis := body_basis()
	var angular_velocity := Basis(Vector3.UP, -heading_rad) * Vector3(pitch_rate, -yaw_rate, roll_rate)
	var horizontal := Vector3(velocity.x, 0, velocity.z)
	var magnitude := horizontal.length()
	drag_n = 0.48 * magnitude * magnitude
	downforce_n = minf(12000, 1.3 * magnitude * magnitude)
	var force := Vector3(0, -MASS_KG * 9.81, 0) - basis.y * downforce_n - horizontal.normalized() * drag_n
	var moment := Vector3.ZERO
	powertrain.step(throttle, (tyres[2].omega + tyres[3].omega) * 0.5, dt)
	contacts = 0
	var ground_normal := Vector3.ZERO
	for index in 4:
		var offset: Vector3 = basis * OFFSETS[index]
		var origin := position + offset
		var hit: Dictionary = contact_provider.call(origin, 0.75) if contact_provider.is_valid() else _flat_contact(origin, 0.75)
		var contact := not hit.is_empty()
		var suspension := Vector2.ZERO
		var normal := Vector3.UP
		var surface := "air"
		var point_velocity := velocity + angular_velocity.cross(offset)
		var contact_arm := offset + Vector3(0, -0.7, 0)
		if contact:
			contacts += 1
			surface = hit.surface
			normal = hit.normal
			ground_normal += normal
			contact_arm = hit.position - position
			suspension = ApexSuspension.solve((origin.y - hit.position.y) * normal.y, point_velocity.dot(normal), true)
			var support := normal * suspension.y
			force += support
			moment += offset.cross(support)
		var angle := steering * 0.50 / (1.0 + magnitude / 32.0) if index < 2 else 0.0
		var forward := Vector3(sin(heading_rad + angle), 0, -cos(heading_rad + angle)).slide(normal).normalized()
		var right := forward.cross(normal)
		var road_velocity := velocity + angular_velocity.cross(contact_arm)
		var long_speed := road_velocity.dot(forward)
		var torque := powertrain.drive_torque * 0.5 if index >= 2 else 0.0
		var surface_mu := 1.30 if surface == "asphalt" else (1.05 if surface == "curb" else (0.5 if surface == "grass" else 0.0))
		var tyre := tyres[index]
		tyre.step(long_speed, road_velocity.dot(right), suspension.y, surface_mu, torque, brake * (1000.0 if index < 2 else 700.0), dt, aids_enabled, aids_enabled)
		abs_active = abs_active or tyre.abs_active
		tc_active = tc_active or tyre.tc_active
		var tyre_force := forward * tyre.force.x + right * tyre.force.y
		if contact:
			tyre_force -= forward * clampf(long_speed * 30.0, -24, 24)
		force += tyre_force
		moment += contact_arm.cross(tyre_force)
		wheels[WHEEL_NAMES[index]] = tyre.telemetry(contact, suspension.x, suspension.y, surface)
	velocity += force / MASS_KG * dt
	# Static brake hold prevents tiny wheel-inertia oscillations from rolling a stopped car.
	if contacts == 4 and throttle < 0.01 and brake > 0.1 and Vector2(velocity.x, velocity.z).length() < 0.12:
		# Hold along the ground only, so the springs still carry the right share of weight on a slope.
		ground_normal = ground_normal.normalized()
		velocity = ground_normal * velocity.dot(ground_normal)
		for tyre in tyres:
			tyre.omega = 0
	position += velocity * dt
	_resolve_collisions()
	# Small-angle pitch/roll approximation: world moments projected into the yaw frame.
	var local_moment := Basis(Vector3.UP, -heading_rad).inverse() * moment
	pitch_rate += (local_moment.x - 700.0 * pitch_rate) / INERTIA.x * dt
	roll_rate += (local_moment.z - 500.0 * roll_rate) / INERTIA.z * dt
	yaw_rate += (-moment.y - 80.0 * yaw_rate) / INERTIA.y * dt
	pitch_rad += pitch_rate * dt
	roll_rad += roll_rate * dt
	heading_rad = wrapf(heading_rad + yaw_rate * dt, -PI, PI)
	if absf(pitch_rad) > 0.45 or absf(roll_rad) > 0.45:
		solver_warnings += 1
		pitch_rad = clampf(pitch_rad, -0.45, 0.45)
		roll_rad = clampf(roll_rad, -0.45, 0.45)
		pitch_rate = 0
		roll_rate = 0
		laps.valid = false

# Impulses at the contact points, in the horizontal plane. Rollover is not modeled.
func _resolve_collisions() -> void:
	if not collision_provider.is_valid():
		return
	var correction := Vector3.ZERO
	for hit in collision_provider.call(Transform3D(body_basis(), position)):
		var normal: Vector3 = hit.normal
		correction += normal * maxf(0, hit.depth_m - correction.dot(normal))
		var arm: Vector3 = hit.point - position
		arm.y = 0
		var approach := (velocity + Vector3(0, -yaw_rate, 0).cross(arm)).dot(normal)
		if approach >= 0:
			continue
		if approach < -0.5 and collision_cooldown == 0:
			collision_events += 1
			last_collision_mps = -approach
		collision_cooldown = 0.25
		var impulse := -(1 + RESTITUTION) * approach / _inverse_mass(arm, normal)
		_apply_impulse(arm, normal * impulse)
		var slide := velocity + Vector3(0, -yaw_rate, 0).cross(arm)
		slide.y = 0
		slide = slide.slide(normal)
		if slide.length() > 0.001:
			var tangent := slide.normalized()
			_apply_impulse(arm, -tangent * minf(SCRAPE_MU * impulse, slide.length() / _inverse_mass(arm, tangent)))
	position += correction

func _inverse_mass(arm: Vector3, direction: Vector3) -> float:
	return 1.0 / MASS_KG + pow(arm.cross(direction).y, 2) / INERTIA.y

func _apply_impulse(arm: Vector3, impulse: Vector3) -> void:
	velocity += impulse / MASS_KG
	yaw_rate -= arm.cross(impulse).y / INERTIA.y

static func _flat_contact(origin: Vector3, reach: float) -> Dictionary:
	if origin.y < 0 or origin.y > reach:
		return {}
	return {"position": Vector3(origin.x, 0, origin.z), "normal": Vector3.UP, "surface": "asphalt"}

func _finite_state() -> bool:
	return position.is_finite() and velocity.is_finite() and is_finite(heading_rad) and is_finite(yaw_rate) and is_finite(pitch_rad) and is_finite(roll_rad) and velocity.length() < 120 and absf(position.x) < 100000 and absf(position.z) < 100000 and absf(position.y) < 1000

func time_us() -> int:
	return roundi(ticks * 1000000.0 / 60.0)

func sample(sequence: int, queue_depth: int, dropped: int) -> Dictionary:
	var right := Vector3(cos(heading_rad), 0, sin(heading_rad))
	var forward := Vector3(sin(heading_rad), 0, -cos(heading_rad))
	return {
		"sequence": sequence, "simulation_time_us": time_us(), "speed_mps": speed_mps, "rpm": rpm, "gear": gear,
		"throttle": throttle, "brake": brake, "steering": steering, "position_x_m": position.x, "position_z_m": position.z, "heading_rad": heading_rad,
		"client_queue_depth": queue_depth, "client_dropped_samples": dropped,
		"dynamics": {"position_y_m": position.y, "yaw_rate_rad_s": yaw_rate, "pitch_rad": pitch_rad, "roll_rad": roll_rad,
			"longitudinal_accel_mps2": acceleration.dot(forward), "lateral_accel_mps2": acceleration.dot(right),
			"velocity_x_mps": velocity.x, "velocity_y_mps": velocity.y, "velocity_z_mps": velocity.z,
			"drag_n": drag_n, "downforce_n": downforce_n, "shift_remaining_s": powertrain.shift_remaining,
			"wheels": wheels.duplicate(true), "contact_count": contacts, "on_track": on_track, "track_progress_m": progress_m,
			"lap": laps.completed + 1, "lap_valid": laps.valid, "lap_elapsed_us": time_us() - laps.lap_start_us,
			"last_lap_us": laps.last_lap_us, "last_lap_valid": laps.last_lap_valid, "sector": laps.next_gate,
			"last_sector_us": laps.last_sector_us, "lap_events": laps.lap_event_count, "sector_events": laps.sector_event_count,
			"offtrack_events": laps.offtrack_event_count, "spin_events": spin_events, "solver_warnings": solver_warnings,
			"collision_events": collision_events, "last_collision_mps": last_collision_mps, "recoveries": recoveries,
			"aids_enabled": aids_enabled, "abs_active": abs_active, "tc_active": tc_active,
			"physics_step_ms": physics_step_ms, "frame_ms": frame_ms, "slow_frames": slow_frames, "physics_overruns": physics_overruns}
	}
