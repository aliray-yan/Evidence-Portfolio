extends SceneTree

# Real barriers in the real scene: head-on, sideways and scraping, at several places round the lap.
var world: Node3D
var car: ApexDynamics
var cases := []
var case := -1
var ticks := 0
var worst_offset := 0.0
var hits := 0
var failed := false

func _initialize() -> void:
	world = load("res://scenes/main.tscn").instantiate()
	root.add_child.call_deferred(world)
	for place in [0.05, 0.3, 0.55, 0.8]:
		for angle in [90.0, -90.0, 25.0, -25.0]:
			cases.append([place, angle])

func _physics_process(_delta: float) -> bool:
	ticks += 1
	if case < 0 and ticks < 4:
		return false
	if case < 0 or ticks > 180:
		if case >= 0:
			hits += mini(1, car.collision_events)
			if car.collision_events == 0 or car.invalid or worst_offset > 11.0:
				push_error("Barrier case %s: hits %d offset %.2f invalid %s" % [cases[case], car.collision_events, worst_offset, car.invalid])
				failed = true
		case += 1
		ticks = 4
		worst_offset = 0.0
		if case == cases.size():
			if not failed:
				print("PASS: %d barrier impacts at up to 144 km/h contained" % hits)
			quit(1 if failed else 0)
			return false
		car = ApexDynamics.new()
		car.contact_provider = world.model.contact_provider
		car.collision_provider = world.model.collision_provider
		car.progress_m = car.track.length_m * cases[case][0]
		car.recover()
		car.heading_rad += deg_to_rad(cases[case][1])
		car.velocity = Vector3(sin(car.heading_rad), 0, -cos(car.heading_rad)) * 40
		for tyre in car.tyres:
			tyre.omega = 40 / ApexTyre.RADIUS_M
	car.step(0.5, 0, 0)
	worst_offset = maxf(worst_offset, float(car.track.project(car.position).distance_m))
	return false
