class_name ApexHud
extends CanvasLayer

signal test_pressed
signal start_pressed
signal free_drive_pressed
signal reconnect_pressed
signal end_pressed
signal resume_pressed
signal reset_pressed
signal benchmark_pressed
signal action(name: String)
signal settings_changed

const SETTINGS_PATH := "user://settings.cfg"
const KEYS := {KEY_R: "reverse", KEY_C: "camera", KEY_BACKSPACE: "recover", KEY_ESCAPE: "pause"}
var root := Control.new()
var touch := ApexTouchControls.new()
var address := LineEdit.new()
var pairing := LineEdit.new()
var start_button := Button.new()
var free_drive_button := Button.new()
var resume_button := Button.new()
var end_button := Button.new()
var steering_mode := OptionButton.new()
var aids := CheckBox.new()
var sound := CheckBox.new()
var network := Label.new()
var readout := Label.new()
var panel := PanelContainer.new()

func _ready() -> void:
	root.set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	root.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(root)
	root.add_child(touch)
	touch.action.connect(func(value: String): action.emit(value))
	var corner := VBoxContainer.new()
	corner.mouse_filter = Control.MOUSE_FILTER_IGNORE
	root.add_child(corner)
	corner.add_child(panel)
	var settings := VBoxContainer.new()
	settings.add_theme_constant_override("separation", 10)
	panel.add_child(settings)
	var title := Label.new()
	title.text = "APEX / RACING SIMULATOR"
	settings.add_child(title)
	var drive := _row(settings)
	_button(drive, free_drive_button, "Free drive (not recorded)", free_drive_pressed)
	_button(drive, resume_button, "Resume", resume_pressed)
	_button(drive, Button.new(), "Back to menu", reset_pressed)
	if OS.is_debug_build():
		_button(drive, Button.new(), "Benchmark", benchmark_pressed)
	address.text = "http://127.0.0.1:8000"
	address.placeholder_text = "http://computer-wifi-ip:8000"
	settings.add_child(address)
	pairing.secret = true
	pairing.placeholder_text = "Pairing token from the server"
	settings.add_child(pairing)
	var recording := _row(settings)
	_button(recording, Button.new(), "Test connection", test_pressed)
	_button(recording, start_button, "Start recording", start_pressed)
	_button(recording, Button.new(), "Reconnect", reconnect_pressed)
	_button(recording, end_button, "End & save", end_pressed)
	end_button.disabled = true
	var options := _row(settings)
	for label in ["Steer: slider", "Steer: tilt", "Steer: buttons"]:
		steering_mode.add_item(label)
	options.add_child(steering_mode)
	aids.text = "ABS + traction"
	options.add_child(aids)
	sound.text = "Sound"
	options.add_child(sound)
	_load_settings()
	steering_mode.item_selected.connect(func(_index: int): _apply_settings())
	aids.toggled.connect(func(_on: bool): _apply_settings())
	sound.toggled.connect(func(_on: bool): _apply_settings())
	# Kept outside the panel so link status stays visible while driving.
	network.text = "Free drive needs no server. To record, enter your computer address, test, then start."
	network.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	network.custom_minimum_size = Vector2(560, 40)
	corner.add_child(network)
	readout.set_anchors_and_offsets_preset(Control.PRESET_TOP_RIGHT)
	readout.offset_left = -340
	readout.add_theme_font_size_override("font_size", 21)
	root.add_child(readout)
	get_viewport().size_changed.connect(_fit_safe_area)
	_fit_safe_area()

# Keeps controls clear of camera cut-outs and rounded corners on wide phones.
func _fit_safe_area() -> void:
	var margin := Vector4(24, 20, 24, 20)
	if OS.has_feature("mobile"):
		var window := Vector2(DisplayServer.window_get_size())
		var safe := Rect2(DisplayServer.get_display_safe_area())
		var scale_value := get_viewport().get_visible_rect().size / window
		margin.x = maxf(margin.x, safe.position.x * scale_value.x + 8)
		margin.z = maxf(margin.z, (window.x - safe.end.x) * scale_value.x + 8)
	root.offset_left = margin.x
	root.offset_top = margin.y
	root.offset_right = -margin.z
	root.offset_bottom = -margin.w

# Throttle, brake, steering from touch, tilt or keyboard.
func controls() -> Vector3:
	var keyboard_steer := float(Input.is_physical_key_pressed(KEY_D) or Input.is_physical_key_pressed(KEY_RIGHT)) - float(Input.is_physical_key_pressed(KEY_A) or Input.is_physical_key_pressed(KEY_LEFT))
	var throttle := 1.0 if Input.is_physical_key_pressed(KEY_W) or Input.is_physical_key_pressed(KEY_UP) else touch.throttle
	var brake := 1.0 if Input.is_physical_key_pressed(KEY_S) or Input.is_physical_key_pressed(KEY_DOWN) else touch.brake
	return Vector3(throttle, brake, clampf(keyboard_steer + touch.steering, -1, 1))

func steer_rate() -> float:
	return 2.5 if touch.mode == ApexTouchControls.Steering.BUTTONS or touch.steering == 0 else 6.0

func _unhandled_key_input(event: InputEvent) -> void:
	if event.pressed and not event.echo and KEYS.has(event.keycode):
		action.emit(KEYS[event.keycode])

func _load_settings() -> void:
	var file := ConfigFile.new()
	file.load(SETTINGS_PATH) # A missing file leaves the defaults below.
	steering_mode.select(clampi(int(file.get_value("controls", "steering", 0)), 0, 2))
	aids.button_pressed = bool(file.get_value("controls", "aids", true))
	sound.button_pressed = bool(file.get_value("audio", "enabled", true))
	touch.mode = steering_mode.selected as ApexTouchControls.Steering

func _apply_settings() -> void:
	touch.mode = steering_mode.selected as ApexTouchControls.Steering
	touch.release()
	var file := ConfigFile.new()
	file.set_value("controls", "steering", steering_mode.selected)
	file.set_value("controls", "aids", aids.button_pressed)
	file.set_value("audio", "enabled", sound.button_pressed)
	file.save(SETTINGS_PATH)
	settings_changed.emit()

func show_state(model: ApexDynamics, driving: bool, paused: bool) -> void:
	panel.visible = not driving or paused
	touch.visible = driving and not paused
	resume_button.visible = driving and paused
	free_drive_button.visible = not driving
	# Only offer what works now: a free drive has nothing to save.
	start_button.visible = not start_button.disabled
	end_button.visible = not end_button.disabled
	if touch.reverse_on != model.reverse_requested:
		touch.reverse_on = model.reverse_requested
		touch.queue_redraw()
	var aid := "  ABS" if model.abs_active else ("  TC" if model.tc_active else "")
	readout.text = "%03d km/h  %s  %d RPM%s\nLAP %d  •  SECTOR %d  •  %s\nLast lap: %s" % [roundi(model.speed_mps * 3.6), "R" if model.gear < 0 else "G%d" % model.gear, roundi(model.rpm), aid, model.laps.completed + 1, model.laps.next_gate, "VALID" if model.laps.valid else "INVALID", ("%.2f s" % (model.laps.last_lap_us / 1000000.0)) if model.laps.last_lap_us > 0 else "—"]

func _row(parent: Control) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation", 10)
	parent.add_child(row)
	return row

func _button(parent: Control, button: Button, text: String, pressed: Signal) -> void:
	button.text = text
	button.custom_minimum_size.y = 44
	button.pressed.connect(func(): pressed.emit())
	parent.add_child(button)
