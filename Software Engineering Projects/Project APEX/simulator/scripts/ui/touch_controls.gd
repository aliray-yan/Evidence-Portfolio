class_name ApexTouchControls
extends Control

# Multitouch driving controls. Zones are handled directly because Godot buttons follow one finger only.
signal action(name: String)

enum Steering { SLIDER, TILT, BUTTONS }
const SLIDER_TRAVEL := 130.0
const TILT_FULL_LOCK := deg_to_rad(30)
const TILT_DEADZONE := deg_to_rad(1.5)
const ACTIONS := {"pause": "II", "camera": "CAM", "recover": "RESET", "reverse": "R"}
const INK := Color(0.93, 0.95, 0.9)
var mode := Steering.SLIDER
var steering := 0.0
var throttle := 0.0
var brake := 0.0
var reverse_on := false
var fingers: Dictionary = {} # Touch index -> {zone, start, at}.

func _ready() -> void:
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	resized.connect(queue_redraw)

func zones() -> Dictionary:
	var result := {
		"steer": Rect2(0, size.y - 230, 400, 230),
		"brake": Rect2(size.x - 330, size.y - 270, 155, 270),
		"throttle": Rect2(size.x - 160, size.y - 270, 160, 270),
	}
	var x := size.x - 340.0
	for name_value in ["reverse", "recover", "camera", "pause"]:
		result[name_value] = Rect2(x, 120, 76, 60)
		x += 88
	return result

func _input(event: InputEvent) -> void:
	if not is_visible_in_tree():
		return
	if event is InputEventScreenTouch:
		if event.pressed:
			var at: Vector2 = get_global_transform().affine_inverse() * event.position
			var areas := zones()
			for zone in areas:
				if areas[zone].has_point(at):
					if zone in ACTIONS:
						action.emit(zone)
					else:
						fingers[event.index] = {"zone": zone, "start": at, "at": at}
		else:
			fingers.erase(event.index)
		_update()
	elif event is InputEventScreenDrag and fingers.has(event.index):
		fingers[event.index].at = get_global_transform().affine_inverse() * event.position
		_update()

func _update() -> void:
	steering = 0.0
	throttle = 0.0
	brake = 0.0
	for finger in fingers.values():
		match finger.zone:
			"steer":
				if mode == Steering.SLIDER:
					steering = clampf((finger.at.x - finger.start.x) / SLIDER_TRAVEL, -1, 1)
				elif mode == Steering.BUTTONS:
					steering = -1.0 if finger.at.x < 200 else 1.0
			"throttle":
				throttle = _pedal(finger.at)
			"brake":
				brake = _pedal(finger.at)
	queue_redraw()

# Light press near the bottom, full travel near the top.
func _pedal(at: Vector2) -> float:
	return clampf((size.y - at.y) / 215.0, 0.15, 1.0)

static func tilt_steering(gravity: Vector3) -> float:
	if gravity.length() < 1.0:
		return 0.0
	var angle := asin(clampf(gravity.x / gravity.length(), -1, 1))
	return clampf(signf(angle) * maxf(0, absf(angle) - TILT_DEADZONE) / (TILT_FULL_LOCK - TILT_DEADZONE), -1, 1)

func _process(_delta: float) -> void:
	if mode == Steering.TILT:
		var gravity := Input.get_gravity()
		var next := tilt_steering(gravity if gravity != Vector3.ZERO else Input.get_accelerometer())
		if next != steering:
			steering = next
			queue_redraw()

func release() -> void:
	fingers.clear()
	_update()

func _draw() -> void:
	var areas := zones()
	for zone in areas:
		var area: Rect2 = areas[zone]
		if zone == "steer":
			_draw_steering(area)
			continue
		var active: bool = zone == "reverse" and reverse_on
		_panel(area, Color(0.8, 0.4, 0.22, 0.85) if active else Color(0.06, 0.13, 0.18, 0.55))
		if zone in ACTIONS:
			_text(ACTIONS[zone], area.get_center(), 18)
			continue
		var amount := throttle if zone == "throttle" else brake
		if amount > 0:
			var height := area.size.y * amount
			_panel(Rect2(area.position.x, area.end.y - height, area.size.x, height), Color(0.27, 0.55, 0.4, 0.8) if zone == "throttle" else Color(0.8, 0.35, 0.2, 0.8))
		_text(zone.to_upper(), Vector2(area.get_center().x, area.end.y - 34), 20)

func _draw_steering(area: Rect2) -> void:
	var middle := area.get_center()
	if mode == Steering.BUTTONS:
		for side in [-1, 1]:
			var half := Rect2(area.position.x + (204 if side > 0 else 0), area.position.y + 60, 196, 170)
			_panel(half, Color(0.27, 0.42, 0.55, 0.85) if steering == side else Color(0.06, 0.13, 0.18, 0.55))
			var c := half.get_center()
			draw_colored_polygon(PackedVector2Array([c + Vector2(26 * side, 0), c + Vector2(-16 * side, -26), c + Vector2(-16 * side, 26)]), INK)
		return
	var bar := Rect2(middle.x - 170, area.end.y - 90, 340, 56)
	_panel(bar, Color(0.06, 0.13, 0.18, 0.55))
	draw_circle(Vector2(middle.x + steering * 140, bar.get_center().y), 24, INK)
	_text("DRAG TO STEER" if mode == Steering.SLIDER else "TILT TO STEER", Vector2(middle.x, bar.position.y - 20), 16)

func _panel(area: Rect2, color: Color) -> void:
	var style := StyleBoxFlat.new()
	style.bg_color = color
	style.set_corner_radius_all(12)
	draw_style_box(style, area)

func _text(value: String, at: Vector2, font_size: int) -> void:
	var font := get_theme_default_font()
	var extent := font.get_string_size(value, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size)
	draw_string(font, at + Vector2(-extent.x / 2, font_size * 0.35), value, HORIZONTAL_ALIGNMENT_LEFT, -1, font_size, INK)
