extends SceneTree

# Free drive must work with no server and must never queue telemetry.
var world: Node3D
var steps := 0

func _initialize() -> void:
	world = load("res://scenes/main.tscn").instantiate()
	root.add_child.call_deferred(world)

func _physics_process(_delta: float) -> bool:
	steps += 1
	if steps == 4:
		assert_true(world.hud.panel.visible, "panel visible before driving")
		world.start_free_drive()
		world.hud.touch.throttle = 1.0
	elif steps == 124:
		assert_true(world.driving and world.model.speed_mps > 5, "car drives offline")
		assert_true(world.telemetry.queue.is_empty() and world.telemetry.sequence == 0, "nothing recorded offline")
		assert_true(world.hud.start_button.disabled, "recording cannot start mid-drive")
		assert_true(not world.hud.panel.visible, "panel hidden while driving")
		world.paused = true
	elif steps == 126:
		assert_true(world.hud.panel.visible, "panel returns when paused")
		print("PASS: offline free drive, no telemetry queued")
		quit(0)
	return false

func assert_true(condition: bool, label: String) -> void:
	if not condition:
		push_error("Mode test failed: " + label)
		quit(1)
