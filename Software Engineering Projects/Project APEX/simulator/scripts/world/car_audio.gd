class_name ApexCarAudio
extends Node

# Every sound is synthesized here and driven by model state; no recordings are used.
const RATE := 22050
const ENGINE_RPM := [3000.0, 7000.0, 12000.0] # Pitch each engine layer was built at.
var engine: Array[AudioStreamPlayer] = []
var squeal := AudioStreamPlayer.new()
var rumble := AudioStreamPlayer.new()
var wind := AudioStreamPlayer.new()
var impact := AudioStreamPlayer.new()
var heard_collisions := 0
var enabled := true

func _ready() -> void:
	for rpm in ENGINE_RPM:
		engine.append(_player(AudioStreamPlayer.new(), engine_loop(rpm)))
	_player(squeal, noise_loop(900, 2600))
	_player(rumble, noise_loop(35, 160))
	_player(wind, noise_loop(200, 1100))
	impact.stream = thump()
	add_child(impact)

func _player(player: AudioStreamPlayer, stream: AudioStreamWAV) -> AudioStreamPlayer:
	player.stream = stream
	player.volume_db = -80
	add_child(player)
	return player

func update(model: ApexDynamics, active: bool) -> void:
	active = active and enabled
	if model.collision_events != heard_collisions:
		heard_collisions = model.collision_events
		if active:
			impact.volume_db = linear_to_db(clampf(model.last_collision_mps / 15.0, 0.1, 1))
			impact.play()
	for player in engine + [squeal, rumble, wind]:
		if player.playing != active:
			player.playing = active
	if not active:
		return
	var load_level := 0.35 + 0.5 * model.throttle
	for index in engine.size():
		engine[index].pitch_scale = model.rpm / ENGINE_RPM[index]
		engine[index].volume_db = linear_to_db(maxf(0.0001, load_level * layer_weight(model.rpm, index) * 0.7))
	var levels := surface_levels(model)
	_blend(squeal, levels.x * 0.5)
	squeal.pitch_scale = 0.9 + 0.25 * levels.x
	_blend(rumble, levels.y)
	_blend(wind, clampf(pow(model.speed_mps / 80.0, 2), 0, 1) * 0.45)

func _blend(player: AudioStreamPlayer, level: float) -> void:
	player.volume_db = linear_to_db(maxf(0.0001, lerpf(db_to_linear(player.volume_db), level, 0.25)))

# Crossfades neighbouring layers so each is heard near its own pitch.
static func layer_weight(rpm: float, index: int) -> float:
	if index > 0 and rpm < ENGINE_RPM[index]:
		return clampf(inverse_lerp(ENGINE_RPM[index - 1], ENGINE_RPM[index], rpm), 0, 1)
	if index < ENGINE_RPM.size() - 1 and rpm > ENGINE_RPM[index]:
		return clampf(1.0 - inverse_lerp(ENGINE_RPM[index], ENGINE_RPM[index + 1], rpm), 0, 1)
	return 1.0

# x: tyre squeal from sliding on hard ground. y: rumble from curbs and grass.
static func surface_levels(model: ApexDynamics) -> Vector2:
	var result := Vector2.ZERO
	for wheel in model.wheels.values():
		if not wheel.contact:
			continue
		if wheel.surface == "grass" or wheel.surface == "curb":
			result.y += 0.25 * clampf(model.speed_mps / 20.0, 0, 1)
		if wheel.surface != "grass" and model.speed_mps > 3:
			var slide := maxf(absf(wheel.slip_angle_rad) / 0.25, absf(wheel.slip_ratio) / 0.35)
			result.x = maxf(result.x, clampf(slide - 0.5, 0, 1) * clampf(wheel.normal_load_n / 1800.0, 0, 1))
	return result

static func _wav(samples: PackedFloat32Array, looped: bool) -> AudioStreamWAV:
	var peak := 0.001
	for value in samples:
		peak = maxf(peak, absf(value))
	var data := PackedByteArray()
	data.resize(samples.size() * 2)
	for index in samples.size():
		data.encode_s16(index * 2, int(samples[index] / peak * 29000))
	var stream := AudioStreamWAV.new()
	stream.format = AudioStreamWAV.FORMAT_16_BITS
	stream.mix_rate = RATE
	stream.data = data
	if looped:
		stream.loop_mode = AudioStreamWAV.LOOP_FORWARD
		stream.loop_end = samples.size()
	return stream

# Six-cylinder four-stroke: three firings per crank turn, with weaker half-order tones for roughness.
static func engine_loop(rpm: float) -> AudioStreamWAV:
	var cycle_hz := rpm / 120.0
	var cycles := maxi(4, roundi(cycle_hz * 0.3))
	var length := roundi(cycles * RATE / cycle_hz)
	var samples := PackedFloat32Array()
	samples.resize(length)
	for order in range(1, 73):
		var hz := order * cycle_hz
		if hz > RATE * 0.42:
			break
		var strength := (1.0 if order % 6 == 0 else (0.3 if order % 3 == 0 else 0.1)) / pow(1.0 + hz / 700.0, 1.1)
		var phase := fmod(order * order * 0.7, TAU)
		var step := TAU * order * cycles / length
		for index in length:
			samples[index] += strength * sin(step * index + phase)
	for index in length:
		samples[index] = tanh(samples[index] * 0.9)
	return _wav(samples, true)

# Band-limited noise built from whole-number cycles, so the loop has no click.
static func noise_loop(low_hz: float, high_hz: float) -> AudioStreamWAV:
	var random := RandomNumberGenerator.new()
	random.seed = 7
	var length := RATE
	var samples := PackedFloat32Array()
	samples.resize(length)
	for tone in 48:
		var step := TAU * roundi(random.randf_range(low_hz, high_hz)) / length
		var phase := random.randf() * TAU
		for index in length:
			samples[index] += sin(step * index + phase)
	return _wav(samples, true)

static func thump() -> AudioStreamWAV:
	var random := RandomNumberGenerator.new()
	random.seed = 3
	var samples := PackedFloat32Array()
	samples.resize(RATE / 2)
	for index in samples.size():
		var time := float(index) / RATE
		samples[index] = (sin(TAU * (55 + 60 * exp(-time * 30)) * time) + random.randf_range(-0.7, 0.7) * exp(-time * 25)) * exp(-time * 11)
	return _wav(samples, false)
