class_name ApexCircuit
extends Node3D

# Rays look for ground on layer 1; the chassis looks for barriers on layer 2.
const GROUND_LAYER := 1
const BARRIER_LAYER := 2
const BARRIER_OFFSET_M := 11.0
var poses: Array[Transform3D] = []
var colors: Array[Color] = []

func build(points: Array[Vector3]) -> void:
	var light := DirectionalLight3D.new()
	light.rotation_degrees = Vector3(-55, -35, 0)
	light.light_energy = 1.2
	add_child(light)
	var environment := WorldEnvironment.new()
	environment.environment = Environment.new()
	environment.environment.background_mode = Environment.BG_COLOR
	environment.environment.background_color = Color("8198a2")
	environment.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	environment.environment.ambient_light_color = Color("b4c6d0")
	environment.environment.ambient_light_energy = 0.65
	add_child(environment)
	box(self, Vector3(2000, 0.2, 2000), Vector3(0,-0.1,0), Color("304b3c"))
	_collider(Vector3(2000, 0.2, 2000), Transform3D(Basis.IDENTITY, Vector3(0,-0.1,0)), "grass")
	for index in points.size():
		var a := points[index]
		var b := points[(index + 1) % points.size()]
		var middle := (a + b) / 2.0
		var length := a.distance_to(b)
		_collider(Vector3(12, 0.12, length + 0.7), _piece(Vector3(12, 0.12, length + 0.7), middle + Vector3(0,-0.04,0), b - a, Color("434b51")), "asphalt")
		var side := (b-a).normalized().cross(Vector3.UP) * 6.6
		for sign_value in [-1, 1]:
			var curb := Vector3(0.6, 0.16, length + 0.5)
			_collider(curb, _piece(curb, middle + side * sign_value + Vector3(0,0.02,0), b - a, Color("e3e8e0") if index % 2 == 0 else Color("e37950")), "curb")
	_barriers(points)
	# Start/finish stripe and forward arrows make the lap direction visible.
	_piece(Vector3(12, 0.01, 0.6), points[0] + Vector3(0,0.03,0), points[1] - points[0], Color("f5eacf"))
	for index in range(0, points.size(), 8):
		var tangent := (points[(index+1)% points.size()] - points[index]).normalized()
		for sign_value in [-1, 1]:
			_piece(Vector3(0.15,0.01,1.6), points[index] + Vector3(0,0.03,0), tangent.rotated(Vector3.UP, sign_value * 0.6), Color("d0d5bb"))
	_draw_pieces()

func _barriers(points: Array[Vector3]) -> void:
	var body := StaticBody3D.new()
	body.collision_layer = BARRIER_LAYER
	body.collision_mask = 0
	add_child(body)
	for side in [-1, 1]:
		var line: Array[Vector3] = []
		for index in points.size():
			var tangent := points[(index + 1) % points.size()] - points[index - 1]
			line.append(points[index] + tangent.normalized().cross(Vector3.UP) * BARRIER_OFFSET_M * side)
		for index in line.size():
			var a := line[index]
			var b := line[(index + 1) % line.size()]
			var shape := BoxShape3D.new()
			shape.size = Vector3(0.6, 1.0, a.distance_to(b) + 0.1)
			var collision := CollisionShape3D.new()
			collision.shape = shape
			collision.transform = _piece(shape.size, (a + b) / 2 + Vector3(0, 0.5, 0), b - a, Color("c9d0cb") if index % 4 < 2 else Color("8f9a97"))
			body.add_child(collision)

# Queues one box of the circuit and returns its unscaled pose.
func _piece(size: Vector3, at: Vector3, direction: Vector3, color: Color) -> Transform3D:
	var pose := Transform3D(Basis.looking_at(direction), at)
	poses.append(pose.scaled_local(size))
	colors.append(color)
	return pose

# One draw call for the whole circuit; separate pieces cost a phone far more.
func _draw_pieces() -> void:
	var mesh := BoxMesh.new()
	var material := StandardMaterial3D.new()
	material.vertex_color_use_as_albedo = true
	material.vertex_color_is_srgb = true
	mesh.material = material
	var pieces := MultiMesh.new()
	pieces.transform_format = MultiMesh.TRANSFORM_3D
	pieces.use_colors = true
	pieces.mesh = mesh
	pieces.instance_count = poses.size()
	for index in poses.size():
		pieces.set_instance_transform(index, poses[index])
		pieces.set_instance_color(index, colors[index])
	var visual := MultiMeshInstance3D.new()
	visual.multimesh = pieces
	add_child(visual)

func _collider(size: Vector3, pose: Transform3D, surface: String) -> void:
	var body := StaticBody3D.new()
	body.set_meta("surface", surface)
	body.transform = pose
	add_child(body)
	var collision := CollisionShape3D.new()
	var shape := BoxShape3D.new()
	shape.size = size
	collision.shape = shape
	body.add_child(collision)

static func box(parent: Node3D, size: Vector3, at: Vector3, color: Color) -> MeshInstance3D:
	var instance := MeshInstance3D.new()
	var mesh := BoxMesh.new()
	mesh.size = size
	instance.mesh = mesh
	var material := StandardMaterial3D.new()
	material.albedo_color = color
	instance.material_override = material
	instance.position = at
	parent.add_child(instance)
	return instance
