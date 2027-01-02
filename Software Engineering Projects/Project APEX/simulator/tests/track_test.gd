extends SceneTree

var world: Node3D
var steps := 0
var peak_speed := 0.0
var max_offset := 0.0

func _initialize() -> void:
	world = load("res://scenes/main.tscn").instantiate()
	root.add_child.call_deferred(world)

func _physics_process(_delta: float) -> bool:
	steps += 1
	if steps < 4:
		return false
	var car: ApexDynamics = world.model
	var projection := car.track.project(car.position)
	var input := ApexAutopilot.controls(car)
	car.step(input.x, input.y, input.z)
	peak_speed = maxf(peak_speed, car.speed_mps)
	max_offset = maxf(max_offset, float(projection.distance_m))
	if car.invalid or car.solver_warnings > 0 or steps > 6000:
		push_error("Track scenario failed: steps=%s speed=%s offset=%s contact=%s invalid=%s warnings=%s" % [steps, car.speed_mps, max_offset, car.contacts, car.invalid, car.solver_warnings])
		quit(1)
	elif car.laps.completed >= 2:
		if not car.laps.last_lap_valid or max_offset > 6.0:
			push_error("Lap left track: %s m" % max_offset)
			quit(1)
		else:
			print("PASS: two laps with real engine ray contacts; last %.2fs, peak %.1f km/h, maximum centerline offset %.2fm, no solver warnings" % [car.laps.last_lap_us / 1e6, peak_speed * 3.6, max_offset])
			quit(0)
	return false
