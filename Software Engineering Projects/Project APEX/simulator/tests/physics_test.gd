extends SceneTree

var failures := 0

func check(condition: bool, message: String) -> void:
	if not condition:
		push_error(message)
		failures += 1

func _initialize() -> void:
	components()
	lap_crossings()
	contacts_and_energy()
	slopes()
	reverse_gear()
	driving_aids()
	collisions()
	recovery()
	var first := ApexDynamics.new()
	var second := ApexDynamics.new()
	for index in 3600:
		var gas := 1.0 if index < 1800 else 0.0
		var brake := 1.0 if index >= 1800 else 0.0
		var steering := 0.2 if index < 900 else -0.2
		first.step(gas, brake, steering)
		second.step(gas, brake, steering)
		if not is_finite(first.speed_mps) or not is_finite(first.rpm) or first.speed_mps < 0 or first.position.distance_to(second.position) > 0.000001:
			push_error("Physics determinism/bounds failed")
			quit(1)
			return
	if first.speed_mps != 0.0 or first.ticks != 3600:
		push_error("Braking/clock check failed")
		quit(1)
		return
	var slow := ApexDynamics.new()
	var turn := ApexDynamics.new()
	for index in 600:
		slow.step(1, 0, 0, false)
		turn.step(1, 0, 0.6)
	if turn.position.x <= 0:
		push_error("Positive steering must turn right")
		quit(1)
		return
	check(not first.invalid and first.solver_warnings == 0, "Deterministic run must not trigger a solver intervention")
	check(ApexTelemetryClient.finite_payload(first.sample(0,0,0)), "All nested telemetry must be finite")
	check(not ApexTelemetryClient.finite_payload({"nested": [{"value": NAN}]}), "Nested non-finite serialization guard")
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path("res://../.local"))
	var file := FileAccess.open(ProjectSettings.globalize_path("res://../.local/physics-test-sample.json"), FileAccess.WRITE)
	file.store_string(JSON.stringify(first.sample(0, 0, 0)))
	file.close()
	var client := ApexTelemetryClient.new()
	client.session_id = "test_fixture"
	for index in 600:
		client.queue.append(first.sample(index, 599, 0))
	var encoded := client.prepare_batch()
	check(encoded.to_utf8_buffer().size() <= 60000 and client.in_flight.size() > 0, "Recovery batch respects wire byte limit")
	client.http.free()
	client.free()
	print("Physics component checks: %s failures; 3600-step fixed-input repeatability within 1e-6 m" % failures)
	quit(0 if failures == 0 else 1)

func components() -> void:
	var resting := ApexSuspension.solve(0.70, 0, true)
	check(resting.x > 0 and resting.y > 0, "Suspension supports compressed wheel")
	check(ApexSuspension.solve(0.70, -1, true).y > resting.y, "Damper opposes compression")
	check(ApexSuspension.solve(0.70, 1, true).y < resting.y, "Damper unloads in rebound")
	check(ApexSuspension.solve(0, -100, true).y == ApexSuspension.MAX_LOAD_N, "Suspension force cap")
	check(ApexSuspension.solve(0.4, 0, false) == Vector2.ZERO, "Airborne suspension has no load")
	var tyre := ApexTyre.new()
	tyre.omega = 80
	tyre.step(15, 6, 2000, 1.3, 0, 0, 1.0/240.0)
	check(tyre.force.x > 0 and tyre.force.y < 0, "Tyre acceleration/slip force signs")
	check(tyre.force.length() <= tyre.grip * 2000 + 0.01, "Combined force friction circle")
	var low_load := ApexTyre.new()
	var high_load := ApexTyre.new()
	low_load.step(10, 20, 1000, 1.3, 0, 0, 1.0/240.0)
	high_load.step(10, 20, 3000, 1.3, 0, 0, 1.0/240.0)
	check(high_load.force.length() > low_load.force.length() and high_load.grip < low_load.grip, "Load increases force with sublinear grip")
	var cold := ApexComponents.new()
	var original_grip := cold.grip_multiplier()
	cold.tyre_temp_c = 80
	check(cold.grip_multiplier() > original_grip, "Tyre warming changes grip")
	var fresh_grip := cold.grip_multiplier()
	for index in 600:
		cold.step(50000, 100000, 30, 1.0/60.0)
	check(cold.wear > 0 and cold.brake_temp_c > 22, "Dissipated energy heats brakes and wears tyres")
	cold.tyre_temp_c = 80
	check(cold.grip_multiplier() < fresh_grip, "Wear reduces grip")
	var hot := cold.brake_temp_c
	for index in 600:
		cold.step(0, 0, 30, 1.0/60.0)
	check(cold.brake_temp_c < hot, "Brakes cool with no energy input")
	cold.brake_temp_c = 900
	check(cold.brake_multiplier() < 1, "Overheated brakes fade")
	var power := ApexPowertrain.new()
	for index in 120:
		power.step(1, 150, 1.0/60.0)
	check(power.gear > 1 and power.rpm <= 14000, "Automatic gearbox shifts with wheel speed")
	var filtered := ApexInputs.new()
	filtered.step(2, -1, 3, 1.0/60.0)
	check(filtered.throttle > 0 and filtered.throttle < 1 and filtered.brake == 0 and filtered.steering < 1, "Inputs clamp and smooth")

func contacts_and_energy() -> void:
	var car := ApexDynamics.new()
	for index in 180:
		car.step(0, 0, 0)
	var load := 0.0
	for wheel in car.wheels.values():
		load += wheel.normal_load_n
	check(absf(load - 720.0*9.81) < 5 and car.contacts == 4, "Static four-wheel load supports vehicle weight")
	car.position.y += 0.3
	car.step(0, 0, 0)
	check(car.contacts == 0 and car.velocity.y < 0, "Airborne vehicle falls under gravity")
	for index in 180:
		car.step(0, 0, 0)
	check(car.contacts == 4 and absf(car.velocity.y) < 0.01, "Landing suspension settles")
	for index in 600:
		car.step(0.7, 0, 0)
	check(car.speed_mps > 15 and car.drag_n > 0 and car.downforce_n > 0, "Drive and aero respond to speed")
	var before := car.speed_mps
	for index in 90:
		car.step(0, 0, 0)
	check(car.speed_mps < before, "Coasting loses kinetic energy")
	for index in 900:
		car.step(0, 1, 0)
	check(car.speed_mps == 0 and car.tyres[0].components.brake_temp_c > 22, "Braking to rest converts energy to heat")
	var faulty := ApexDynamics.new()
	faulty.step(NAN, 0, 0)
	check(faulty.invalid and faulty.ticks == 0, "Invalid input halts the clock")

func lap_crossings() -> void:
	var lap := ApexLaps.new()
	for index in 302:
		lap.step(float(index % 300), 300, true, index * 50000, 3)
	check(lap.completed == 1 and lap.last_lap_valid and lap.sector_event_count == 3, "Ordered sectors award one full lap")
	var line := ApexLaps.new()
	for progress in [0.0, 1.0, 299.0, 0.0, 1.0, 299.0, 0.0]:
		line.step(progress, 300, true, 50000, 3)
	check(line.completed == 0, "Start-line oscillation cannot award laps")
	var cut := ApexLaps.new()
	for index in 302:
		cut.step(float(index % 300), 300, index != 150, index * 50000, 3)
	check(cut.completed == 1 and not cut.last_lap_valid and cut.offtrack_event_count == 1, "Off-track lap is recorded as invalid")
	var jump := ApexLaps.new()
	jump.step(0, 300, true, 0, 3)
	jump.step(200, 300, true, 50000, 3)
	jump.step(0, 300, true, 100000, 3)
	check(jump.completed == 0 and not jump.valid, "Teleport/shortcut cannot award a lap")

# An endless plane tilted so that driving toward -Z climbs.
func on_slope(car: ApexDynamics, slope: float) -> void:
	var normal := Vector3(0, cos(slope), sin(slope))
	car.contact_provider = func(origin: Vector3, reach: float) -> Dictionary:
		var ground := -origin.z * tan(slope)
		if origin.y < ground or origin.y - ground > reach:
			return {}
		return {"position": Vector3(origin.x, ground, origin.z), "normal": normal, "surface": "asphalt"}

func slopes() -> void:
	var slope := deg_to_rad(8)
	var parked := ApexDynamics.new()
	on_slope(parked, slope)
	for index in 300:
		parked.step(0, 1, 0)
	var load := 0.0
	for wheel in parked.wheels.values():
		load += wheel.normal_load_n
	check(absf(load - 720.0 * 9.81 * cos(slope)) < 60, "Slope support equals the normal part of weight: %s" % load)
	check(parked.speed_mps < 0.01 and absf(parked.pitch_rad - slope) < 0.03, "Brakes hold on a hill and the body follows it: %s" % parked.pitch_rad)
	var rolling := ApexDynamics.new()
	on_slope(rolling, slope)
	for index in 60:
		rolling.step(0, 1, 0)
	var from := rolling.velocity
	for index in 120:
		rolling.step(0, 0, 0)
	var gained := (rolling.velocity - from).length() / 2.0
	var expected := 9.81 * sin(slope) - 96.0 / 720.0
	check(rolling.velocity.z > 0 and absf(gained - expected) < 0.15, "Unbraked car rolls downhill at g sin(slope): %s vs %s" % [gained, expected])
	var flat := ApexDynamics.new()
	var climbing := ApexDynamics.new()
	on_slope(climbing, slope)
	for index in 300:
		flat.step(0.6, 0, 0)
		climbing.step(0.6, 0, 0)
	check(climbing.speed_mps > 5 and climbing.speed_mps < flat.speed_mps - 2, "Climbing is slower than flat ground")
	check(climbing.position.y > 5 and climbing.contacts == 4 and climbing.solver_warnings == 0, "Car stays planted while climbing")

func reverse_gear() -> void:
	var car := ApexDynamics.new()
	for index in 180:
		car.step(0.6, 0, 0)
	car.reverse_requested = true
	car.step(0, 0, 0)
	check(car.gear > 0, "Reverse is refused at speed")
	for index in 400:
		car.step(0, 1, 0)
	var stopped := car.position.z
	for index in 180:
		car.step(0.5, 0, 0)
	check(car.gear == -1 and car.position.z > stopped + 1 and car.speed_mps < 25, "Reverse drives backwards")
	car.reverse_requested = false
	for index in 400:
		car.step(0, 1, 0)
	for index in 120:
		car.step(0.5, 0, 0)
	check(car.gear > 0 and car.velocity.z < 0, "Forward gear returns after stopping")

func driving_aids() -> void:
	var cars: Array[ApexDynamics] = [ApexDynamics.new(), ApexDynamics.new()]
	var worst := [0.0, 0.0]
	var launch := [0.0, 0.0]
	var acted := [false, false]
	for which in 2:
		var car := cars[which]
		car.aids_enabled = which == 0
		for index in 240:
			car.step(1, 0, 0)
			launch[which] = maxf(launch[which], car.tyres[2].slip_ratio)
			acted[which] = acted[which] or car.tc_active
		while car.speed_mps > 5:
			car.step(0, 1, 0)
			worst[which] = minf(worst[which], car.tyres[0].slip_ratio)
			acted[which] = acted[which] or car.abs_active
	check(launch[0] < 0.4 * launch[1], "Traction control limits wheelspin: %s" % [launch])
	check(worst[0] > -0.3, "ABS keeps the front wheels turning: %s" % [worst])
	check(acted[0] and not acted[1], "Aids report only when enabled and acting")

# A wall whose face is the plane x = 8, pushing back toward -X.
func wall(car: ApexDynamics) -> void:
	car.collision_provider = func(body: Transform3D) -> Array:
		var hits := []
		for corner in [Vector3(-0.95, 0, -2), Vector3(0.95, 0, -2), Vector3(-0.95, 0, 2), Vector3(0.95, 0, 2)]:
			var at: Vector3 = body * corner
			if at.x > 8:
				hits.append({"point": at, "normal": Vector3.LEFT, "depth_m": at.x - 8})
		return hits

func collisions() -> void:
	var head_on := ApexDynamics.new()
	wall(head_on)
	head_on.heading_rad = PI / 2
	head_on.velocity = Vector3(20, 0, 0)
	for tyre in head_on.tyres:
		tyre.omega = 20 / ApexTyre.RADIUS_M
	var fastest_return := 0.0
	var deepest := 0.0
	for index in 120:
		head_on.step(0, 0, 0)
		fastest_return = minf(fastest_return, head_on.velocity.x)
		deepest = maxf(deepest, head_on.position.x)
	check(fastest_return < -1 and fastest_return > -6, "Head-on impact loses most energy: %s" % fastest_return)
	check(deepest < 6.3, "Car does not pass through the wall: %s" % deepest)
	check(head_on.collision_events == 1 and head_on.last_collision_mps > 15, "One impact is counted once with its speed: %s at %s" % [head_on.collision_events, head_on.last_collision_mps])
	var glancing := ApexDynamics.new()
	wall(glancing)
	glancing.position.x = 6.5
	glancing.heading_rad = deg_to_rad(8)
	glancing.velocity = Vector3(sin(glancing.heading_rad), 0, -cos(glancing.heading_rad)) * 25
	for tyre in glancing.tyres:
		tyre.omega = 25 / ApexTyre.RADIUS_M
	var before := glancing.velocity.length()
	var gained := false
	for index in 60:
		glancing.step(0, 0, 0)
		gained = gained or glancing.velocity.length() > before + 0.01
	check(not gained and glancing.velocity.z < -15, "Glancing impact slides along the wall without gaining energy: %s" % glancing.velocity)

func recovery() -> void:
	var car := ApexDynamics.new()
	car.spawn_on_track()
	car.position += Vector3(30, 0, 5)
	for index in 30:
		car.step(1, 0, 0)
	car.recover()
	car.step(0, 0, 0)
	check(car.on_track and car.recoveries == 1 and not car.laps.valid and car.speed_mps < 0.5, "Recovery returns to track and voids the lap")
