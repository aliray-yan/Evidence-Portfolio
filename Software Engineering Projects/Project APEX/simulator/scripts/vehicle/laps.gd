class_name ApexLaps
extends RefCounted

var previous := 0.0
var initialized := false
var next_gate := 1
var valid := true
var completed := 0
var lap_start_us := 0
var sector_start_us := 0
var last_lap_us := 0
var last_sector_us := 0
var last_lap_valid := false
var lap_event_count := 0
var sector_event_count := 0
var offtrack_event_count := 0
var was_offtrack := false

func step(progress: float, length: float, on_track: bool, time_us: int, max_distance: float) -> void:
	if not on_track and not was_offtrack:
		offtrack_event_count += 1
	was_offtrack = not on_track
	if not on_track:
		valid = false
	if not initialized:
		previous = progress
		initialized = true
		# Starting away from the line cannot award a partial first lap.
		valid = valid and progress < 3.0
		return
	var movement := wrapf(progress - previous, -length / 2, length / 2)
	if absf(movement) > max_distance or movement < -0.25:
		valid = false
		if absf(movement) > max_distance:
			next_gate = 1
		previous = progress
		return
	if movement > 0:
		for gate in [1, 2]:
			var crossing: float = length * gate / 3.0
			if next_gate == gate and previous < crossing and progress >= crossing:
				last_sector_us = time_us - sector_start_us
				sector_start_us = time_us
				sector_event_count += 1
				next_gate += 1
		if previous > length * 0.9 and progress < length * 0.1:
			if next_gate == 3:
				completed += 1
				lap_event_count += 1
				last_lap_us = time_us - lap_start_us
				last_lap_valid = valid
				last_sector_us = time_us - sector_start_us
				sector_event_count += 1
			lap_start_us = time_us
			sector_start_us = time_us
			next_gate = 1
			valid = on_track
	previous = progress
