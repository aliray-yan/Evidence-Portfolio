extends SceneTree

var client := ApexTelemetryClient.new()
var model := ApexDynamics.new()
var steps := 0
var started := false
var finished := false
var elapsed := 0.0

func _initialize() -> void:
	root.add_child(client)
	client.session_ready.connect(func(): started = true)
	client.session_completed.connect(func():
		print("TEST_FIXTURE_SESSION=" + client.session_id)
		print("PASS: Godot physics -> authenticated WebSocket -> committed acknowledgement -> completion")
		quit(0))
	client.call_deferred("start_session", OS.get_environment("APEX_TEST_ENDPOINT"), OS.get_environment("APEX_TEST_TOKEN"))

func _process(delta: float) -> bool:
	elapsed += delta
	if elapsed > 30:
		push_error("Integration timeout: " + client.message)
		quit(1)
		return false
	if started and steps < 360:
		model.step(1.0 if steps < 240 else 0.0, 1.0 if steps >= 240 else 0.0, 0.15)
		steps += 1
		if steps % 3 == 0:
			client.enqueue(model)
	elif started and not finished:
		finished = true
		client.finish()
	return false
