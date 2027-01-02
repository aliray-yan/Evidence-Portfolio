extends SceneTree

var failures := 0

func check(condition: bool, label: String) -> void:
	if not condition:
		push_error(label)
		failures += 1

func touch(at: Vector2, index: int, pressed: bool) -> InputEventScreenTouch:
	var event := InputEventScreenTouch.new()
	event.position = at
	event.index = index
	event.pressed = pressed
	return event

func _initialize() -> void:
	var pad := ApexTouchControls.new()
	root.add_child(pad)
	run.call_deferred(pad)

func run(pad: ApexTouchControls) -> void:
	pad.set_anchors_preset(Control.PRESET_TOP_LEFT)
	pad.size = Vector2(1600, 720)
	var emitted := []
	pad.action.connect(func(value: String): emitted.append(value))
	pad._input(touch(Vector2(200, 650), 0, true))
	pad._input(touch(Vector2(1520, 600), 1, true))
	check(pad.steering == 0 and pad.throttle > 0.4 and pad.throttle < 0.7, "Pedal is analogue while another finger steers")
	var drag := InputEventScreenDrag.new()
	drag.index = 0
	drag.position = Vector2(265, 650)
	pad._input(drag)
	check(absf(pad.steering - 0.5) < 0.01 and pad.throttle > 0.4, "Slider steers proportionally from where the thumb landed")
	pad._input(touch(pad.zones().camera.get_center(), 2, true))
	check(emitted == ["camera"] and pad.throttle > 0.4, "Buttons work while both thumbs are busy")
	pad._input(touch(Vector2(265, 650), 0, false))
	check(pad.steering == 0 and pad.throttle > 0.4, "Lifting one finger releases only its control")
	pad.mode = ApexTouchControls.Steering.BUTTONS
	pad._input(touch(Vector2(100, 650), 0, true))
	check(pad.steering == -1, "Left button steers left")
	pad.release()
	check(pad.steering == 0 and pad.throttle == 0, "Release clears everything")
	check(ApexTouchControls.tilt_steering(Vector3(0, -9.8, 0)) == 0, "Level phone drives straight")
	check(absf(ApexTouchControls.tilt_steering(Vector3(9.8 * sin(deg_to_rad(15)), -9.8 * cos(deg_to_rad(15)), 0)) - 0.474) < 0.01, "Tilt is proportional")
	check(ApexTouchControls.tilt_steering(Vector3(-9.8, 0, 0)) == -1 and ApexTouchControls.tilt_steering(Vector3.ZERO) == 0, "Tilt clamps and tolerates a missing sensor")
	for rpm in range(1100, 14001, 100):
		var total := 0.0
		for index in 3:
			total += ApexCarAudio.layer_weight(rpm, index)
		check(absf(total - 1.0) < 0.001, "Engine layers always sum to full volume at %d" % rpm)
	print("Controls and audio checks: %d failures" % failures)
	quit(0 if failures == 0 else 1)
