extends Node3D

var model := ApexDynamics.new()
var telemetry := ApexTelemetryClient.new()
var circuit := ApexCircuit.new()
var car := ApexCarVisual.new()
var camera := ApexChaseCamera.new()
var hud := ApexHud.new()
var audio := ApexCarAudio.new()
var chassis_query := PhysicsShapeQueryParameters3D.new()
var driving := false
var paused := false
var autopilot := false

func _ready() -> void:
	circuit.build(model.track.points)
	for node in [circuit, car, camera, audio, hud, telemetry]:
		add_child(node)
	hud.address.text = str(get_tree().root.get_meta("apex_url", hud.address.text))
	hud.pairing.text = str(get_tree().root.get_meta("apex_token", ""))
	# Development-only provisioning; credentials are runtime app-private data, never an APK resource.
	if OS.has_feature("debug") and FileAccess.file_exists("user://connection.json"):
		var connection = JSON.parse_string(FileAccess.get_file_as_string("user://connection.json"))
		if connection is Dictionary:
			hud.address.text = str(connection.get("endpoint", hud.address.text))
			hud.pairing.text = str(connection.get("token", hud.pairing.text))
	telemetry.status_changed.connect(func(value: String): hud.network.text = value)
	telemetry.session_ready.connect(func(): driving = true; hud.end_button.disabled = false)
	telemetry.session_completed.connect(func(): driving = false; hud.end_button.disabled = true)
	hud.test_pressed.connect(func(): telemetry.test_connection(hud.address.text, hud.pairing.text))
	hud.start_pressed.connect(_start_session)
	hud.free_drive_pressed.connect(start_free_drive)
	hud.reconnect_pressed.connect(func(): telemetry.reconnect(hud.address.text, hud.pairing.text))
	hud.end_pressed.connect(func(): driving = false; telemetry.finish())
	hud.resume_pressed.connect(func(): paused = false)
	hud.action.connect(_on_action)
	hud.settings_changed.connect(_apply_settings)
	hud.reset_pressed.connect(_reset)
	hud.benchmark_pressed.connect(start_benchmark)
	model.spawn_on_track()
	model.contact_provider = _ray_contact
	var chassis := BoxShape3D.new()
	chassis.size = Vector3(1.9, 0.5, 4.0)
	chassis_query.shape = chassis
	chassis_query.collision_mask = ApexCircuit.BARRIER_LAYER
	model.collision_provider = _chassis_contacts
	_apply_settings()
	car.show_state(model)
	camera.snap_to(model)
	# scripts/phone_benchmark.py leaves this file because Android ignores launch arguments.
	var requested := FileAccess.file_exists(ApexBenchmark.REQUEST_PATH)
	if requested:
		DirAccess.remove_absolute(ApexBenchmark.REQUEST_PATH)
	if OS.is_debug_build() and (requested or "--benchmark" in OS.get_cmdline_user_args()):
		start_benchmark()

func _apply_settings() -> void:
	model.aids_enabled = hud.aids.button_pressed
	audio.enabled = hud.sound.button_pressed

func _on_action(value: String) -> void:
	if not driving:
		return
	if value == "pause":
		paused = not paused
		hud.touch.release()
	elif not paused:
		match value:
			"reverse": model.reverse_requested = not model.reverse_requested
			"camera": camera.next_view()
			"recover": model.recover()

func _start_session() -> void:
	telemetry.start_session(hud.address.text, hud.pairing.text)
	if not telemetry.session_id.is_empty():
		_lock_mode()

# A drive is either recorded from its first tick or not at all; Back to menu switches mode.
func _lock_mode() -> void:
	hud.start_button.disabled = true
	hud.free_drive_button.disabled = true

func start_free_drive() -> void:
	if driving or not telemetry.session_id.is_empty():
		return
	_lock_mode()
	driving = true
	hud.network.text = "FREE DRIVE • not recorded. To record a drive, go back to the menu and tap Start recording."

func start_benchmark() -> void:
	if driving or not telemetry.session_id.is_empty():
		return
	start_free_drive()
	hud.network.text = "BENCHMARK • automatic driver, not recorded"
	autopilot = true
	var benchmark := ApexBenchmark.new()
	benchmark.model = model
	benchmark.finished.connect(func(summary: String):
		driving = false
		hud.network.text = summary
		if "--benchmark" in OS.get_cmdline_user_args():
			get_tree().quit())
	add_child(benchmark)

func _reset() -> void:
	if telemetry.registered:
		telemetry.set_status("End & save the current session before resetting.")
		return
	get_tree().root.set_meta("apex_url", hud.address.text)
	get_tree().root.set_meta("apex_token", hud.pairing.text)
	get_tree().reload_current_scene()

func _physics_process(_delta: float) -> void:
	if driving and not paused and not telemetry.closing:
		var input := ApexAutopilot.controls(model) if autopilot else hud.controls()
		model.inputs.steer_rate = hud.steer_rate()
		model.step(input.x, input.y, input.z)
		if model.invalid:
			paused = true
			telemetry.set_status("Physics invalid; paused. End & save, then start a new session.")
		elif model.ticks % 3 == 0:
			telemetry.enqueue(model)
	car.show_state(model)
	hud.show_state(model, driving, paused)
	audio.update(model, driving and not paused)

func _process(delta: float) -> void:
	model.frame_ms = delta * 1000.0
	if driving and not paused and delta > 1.0 / 30.0:
		model.slow_frames += 1
	camera.follow(model, delta)

func _notification(what: int) -> void:
	if what == NOTIFICATION_APPLICATION_PAUSED or what == NOTIFICATION_APPLICATION_FOCUS_OUT:
		# A desktop benchmark must not stall because another window took focus.
		if autopilot and what == NOTIFICATION_APPLICATION_FOCUS_OUT:
			return
		paused = true
		hud.touch.release()

func _ray_contact(origin: Vector3, reach: float) -> Dictionary:
	var query := PhysicsRayQueryParameters3D.create(origin, origin + Vector3.DOWN * reach, ApexCircuit.GROUND_LAYER)
	var hit := get_world_3d().direct_space_state.intersect_ray(query)
	if hit.is_empty() or hit.normal.y < 0.7:
		return {}
	hit.surface = hit.collider.get_meta("surface", "grass")
	return hit

# Barrier overlaps as horizontal pushes away from the wall.
func _chassis_contacts(body: Transform3D) -> Array:
	chassis_query.transform = body
	var pairs := get_world_3d().direct_space_state.collide_shape(chassis_query, 8)
	var result := []
	for index in range(0, pairs.size(), 2):
		var push: Vector3 = pairs[index + 1] - pairs[index]
		push.y = 0
		if push.length() > 0.0001:
			result.append({"point": pairs[index], "normal": push.normalized(), "depth_m": push.length()})
	return result
