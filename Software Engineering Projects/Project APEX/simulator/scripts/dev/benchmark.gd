class_name ApexBenchmark
extends Node

# Measures real frame times over a fixed autopilot drive. Results stay local; nothing is streamed.
signal finished(summary: String)

const WARMUP_S := 3.0
const MEASURE_S := 25.0
const REQUEST_PATH := "user://run-benchmark"
const REPORT_PATH := "user://benchmark.json"
var model: ApexDynamics
var frames: Array[float] = []
var physics: Array[float] = []
var gpu: Array[float] = []
var started_us := 0
var previous_us := 0
var vsync := DisplayServer.VSYNC_ENABLED

func _ready() -> void:
	vsync = DisplayServer.window_get_vsync_mode()
	DisplayServer.window_set_vsync_mode(DisplayServer.VSYNC_DISABLED)
	RenderingServer.viewport_set_measure_render_time(get_viewport().get_viewport_rid(), true)
	started_us = Time.get_ticks_usec()
	previous_us = started_us

func _process(_delta: float) -> void:
	var now := Time.get_ticks_usec()
	var elapsed := (now - started_us) / 1e6
	if elapsed > WARMUP_S:
		frames.append((now - previous_us) / 1000.0)
		physics.append(model.physics_step_ms)
		gpu.append(RenderingServer.viewport_get_measured_render_time_gpu(get_viewport().get_viewport_rid()))
	previous_us = now
	if elapsed > WARMUP_S + MEASURE_S:
		_finish()

static func percentile(values: Array[float], fraction: float) -> float:
	var ordered := values.duplicate()
	ordered.sort()
	return ordered[mini(ordered.size() - 1, int(ordered.size() * fraction))]

func _finish() -> void:
	set_process(false)
	DisplayServer.window_set_vsync_mode(vsync)
	RenderingServer.viewport_set_measure_render_time(get_viewport().get_viewport_rid(), false)
	var size := get_viewport().get_visible_rect().size
	var report := {
		"renderer": RenderingServer.get_current_rendering_method(), "driver": RenderingServer.get_current_rendering_driver_name(),
		"gpu": RenderingServer.get_video_adapter_name(), "os": OS.get_name(), "window": [DisplayServer.window_get_size().x, DisplayServer.window_get_size().y], "viewport": [size.x, size.y],
		"physics_engine": ProjectSettings.get_setting("physics/3d/physics_engine"), "frames": frames.size(),
		"frame_ms_median": percentile(frames, 0.5), "frame_ms_p95": percentile(frames, 0.95), "frame_ms_p99": percentile(frames, 0.99), "frame_ms_max": percentile(frames, 1.0),
		# Zero means the driver does not report GPU timing, not that rendering was free.
		"gpu_ms_median": percentile(gpu, 0.5), "physics_ms_median": percentile(physics, 0.5), "physics_ms_p95": percentile(physics, 0.95),
		"draw_calls": Performance.get_monitor(Performance.RENDER_TOTAL_DRAW_CALLS_IN_FRAME), "primitives": Performance.get_monitor(Performance.RENDER_TOTAL_PRIMITIVES_IN_FRAME),
		"distance_ok": model.laps.valid and not model.invalid
	}
	FileAccess.open(REPORT_PATH, FileAccess.WRITE).store_string(JSON.stringify(report, "  "))
	print("APEX_BENCHMARK=" + JSON.stringify(report))
	finished.emit("Benchmark (%s): median %.1f ms, p95 %.1f ms, p99 %.1f ms. Go back to the menu to continue." % [report.renderer, report.frame_ms_median, report.frame_ms_p95, report.frame_ms_p99])
