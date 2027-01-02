class_name ApexChaseCamera
extends Camera3D

# distance, height, look-ahead; onboard views are fixed to the body.
const CHASE := [[6.5, 2.6, 5.0], [9.5, 4.2, 4.0]]
const ONBOARD := [Vector3(0, 0.95, 0.75), Vector3(0, 0.35, -1.5)]
const NAMES := ["CHASE", "FAR", "ONBOARD", "NOSE"]
var view := 0
var heading := 0.0

func next_view() -> String:
	view = (view + 1) % NAMES.size()
	return NAMES[view]

func snap_to(model: ApexDynamics) -> void:
	heading = model.heading_rad
	follow(model, 0)

func follow(model: ApexDynamics, delta: float) -> void:
	# Exponential smoothing gives the same motion at any frame rate.
	heading = lerp_angle(heading, model.heading_rad, 1.0 - exp(-7.0 * delta))
	fov = lerpf(fov, 64.0 + minf(model.speed_mps, 80) * 0.18, 1.0 - exp(-4.0 * delta))
	if view >= CHASE.size():
		var body := Transform3D(model.body_basis(), model.position)
		global_transform = body * Transform3D(Basis.IDENTITY, ONBOARD[view - CHASE.size()])
		return
	var setup: Array = CHASE[view]
	var forward := Vector3(sin(heading), 0, -cos(heading))
	position = model.position - forward * (setup[0] + model.speed_mps * 0.02) + Vector3.UP * setup[1]
	look_at(model.position + forward * setup[2] + Vector3.UP * 0.7)
