class_name ApexTrack
extends RefCounted

var points: Array[Vector3] = []
var cumulative: Array[float] = [0.0]
var length_m := 0.0

func _init() -> void:
	for index in 128:
		var angle := index * TAU / 128.0
		var shape := 1.0 + 0.12 * sin(angle * 3.0)
		points.append(Vector3(cos(angle) * 70 * shape, 0, sin(angle) * 100 * shape))
	for index in points.size():
		length_m += points[index].distance_to(points[(index + 1) % points.size()])
		cumulative.append(length_m)

# Centreline position at a distance from the start line.
func point_at(distance: float) -> Vector3:
	var wanted := fposmod(distance, length_m)
	for index in points.size():
		if cumulative[index + 1] >= wanted:
			var fraction := (wanted - cumulative[index]) / (cumulative[index + 1] - cumulative[index])
			return points[index].lerp(points[(index + 1) % points.size()], fraction)
	return points[0]

func project(at: Vector3) -> Dictionary:
	var nearest := INF
	var progress := 0.0
	var tangent := Vector3.FORWARD
	var flat := Vector3(at.x, 0, at.z)
	for index in points.size():
		var a := points[index]
		var segment := points[(index + 1) % points.size()] - a
		var fraction := clampf((flat - a).dot(segment) / segment.length_squared(), 0, 1)
		var distance := flat.distance_to(a + segment * fraction)
		if distance < nearest:
			nearest = distance
			progress = cumulative[index] + segment.length() * fraction
			tangent = segment.normalized()
	return {"progress_m": progress, "distance_m": nearest, "tangent": tangent, "on_track": nearest <= 6.0}

# Analytical counterpart used ONLY by deterministic tests. Gameplay supplies engine ray hits.
func test_contact(origin: Vector3, reach: float) -> Dictionary:
	var distance: float = project(origin).distance_m
	var surface := "asphalt" if distance <= 6.0 else ("curb" if distance >= 6.3 and distance <= 6.9 else "grass")
	var height := 0.02 if surface == "asphalt" else (0.10 if surface == "curb" else 0.0)
	if origin.y < height or origin.y - height > reach:
		return {}
	return {"position": Vector3(origin.x, height, origin.z), "normal": Vector3.UP, "surface": surface}
