class_name ApexCarVisual
extends Node3D

var wheel_nodes: Array[Node3D] = []

func _ready() -> void:
	ApexCircuit.box(self, Vector3(1.2,0.4,3.5), Vector3.ZERO, Color("ee8754"))
	ApexCircuit.box(self, Vector3(0.5,0.25,1.1), Vector3(0,0.25,0.4), Color("192d36"))
	ApexCircuit.box(self, Vector3(2.0,0.12,0.35), Vector3(0,0.3,1.55), Color("e2e9dc"))
	ApexCircuit.box(self, Vector3(2.0,0.1,0.3), Vector3(0,-0.1,-1.65), Color("e2e9dc"))
	for offset in ApexDynamics.OFFSETS:
		var pivot := Node3D.new()
		pivot.position = offset + Vector3(0,-0.375,0)
		add_child(pivot)
		wheel_nodes.append(pivot)
		var wheel := MeshInstance3D.new()
		var cylinder := CylinderMesh.new()
		cylinder.top_radius = 0.33
		cylinder.bottom_radius = 0.33
		cylinder.height = 0.32
		wheel.mesh = cylinder
		wheel.rotation.z = PI / 2
		var material := StandardMaterial3D.new()
		material.albedo_color = Color("141e24")
		wheel.material_override = material
		pivot.add_child(wheel)

func show_state(model: ApexDynamics) -> void:
	position = model.position
	basis = model.body_basis()
	for index in wheel_nodes.size():
		var node := wheel_nodes[index]
		if model.wheels.has(ApexDynamics.WHEEL_NAMES[index]):
			var state: Dictionary = model.wheels[ApexDynamics.WHEEL_NAMES[index]]
			node.position.y = -ApexSuspension.REST_M + state.compression_m
			node.rotation.y = -model.steering * 0.50 / (1 + model.speed_mps / 32) if index < 2 else 0.0
