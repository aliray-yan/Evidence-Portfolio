class_name ApexTelemetryClient
extends Node

signal status_changed(message: String)
signal session_ready
signal session_completed
const MAX_QUEUE := 600
const SCHEMA_VERSION := "1.2"
const MAX_WIRE_BYTES := 60000
var endpoint := "http://127.0.0.1:8000"
var token := ""
var session_id := ""
var queue: Array[Dictionary] = []
var in_flight: Array[Dictionary] = []
var dropped := 0
var failures := 0
var last_ack := -1
var sequence := 0
var registered := false
var completed := false
var closing := false
var socket := WebSocketPeer.new()
var http := HTTPRequest.new()
var operation := ""
var retry_at := 0.0
var retry_delay := 0.5
var sent_at := 0.0
var heartbeat_at := 0.0
var message := "Not connected"

func _ready() -> void:
	http.timeout = 8.0
	add_child(http)
	http.request_completed.connect(_http_done)

func set_status(value: String) -> void:
	message = value
	status_changed.emit(value)

func auth_headers() -> PackedStringArray:
	var headers := PackedStringArray(["Content-Type: application/json"])
	if not token.is_empty():
		headers.append("Authorization: Bearer " + token)
	return headers

func test_connection(url: String, pairing_token: String) -> void:
	if not operation.is_empty() or registered:
		return
	endpoint = url.strip_edges().trim_suffix("/")
	token = pairing_token.strip_edges()
	operation = "test"
	if http.request(endpoint + "/api/v1/connection-test", auth_headers(), HTTPClient.METHOD_POST, "{}") != OK:
		operation = ""
		set_status("Invalid server URL")

func start_session(url: String, pairing_token: String) -> void:
	if not operation.is_empty() or registered or not session_id.is_empty():
		return
	endpoint = url.strip_edges().trim_suffix("/")
	token = pairing_token.strip_edges()
	if not (endpoint.begins_with("http://") or endpoint.begins_with("https://")):
		set_status("Use http://computer-ip:8000")
		return
	session_id = new_uuid()
	_register()

func _register() -> void:
	operation = "register"
	var payload := {"schema_version": SCHEMA_VERSION, "session_id": session_id, "vehicle_id": "apex-greybox-01", "producer_version": "0.3.0", "physics_model_version": "four-wheel-0.3", "track_id": "apex-loop-01"}
	if http.request(endpoint + "/api/v1/sessions", auth_headers(), HTTPClient.METHOD_POST, JSON.stringify(payload)) != OK:
		operation = ""
		_schedule_retry("Cannot register; check address")
	else:
		set_status("Registering session…")

func _http_done(result: int, response_code: int, _headers: PackedStringArray, body: PackedByteArray) -> void:
	var finished := operation
	operation = ""
	if result != HTTPRequest.RESULT_SUCCESS or response_code < 200 or response_code >= 300:
		_schedule_retry("Connection failed (%s). Check server, token and Wi-Fi." % response_code)
		return
	var data = JSON.parse_string(body.get_string_from_utf8())
	if not data is Dictionary:
		_schedule_retry("Invalid server response")
		return
	if finished == "test":
		set_status("Paired. Server ready; start a session." if data.get("pairing_required", false) else "Server reachable. Ready to start.")
	elif finished == "register":
		registered = true
		retry_delay = 0.5
		_connect_socket()
		session_ready.emit()
	elif finished == "complete":
		registered = false
		completed = true
		closing = false
		socket.close()
		set_status("Session saved. Reset to start another.")
		session_completed.emit()

func _connect_socket() -> void:
	sent_at = 0.0
	socket = WebSocketPeer.new()
	socket.inbound_buffer_size = 65536
	socket.outbound_buffer_size = 65536
	socket.max_queued_packets = 8
	socket.handshake_headers = auth_headers()
	var ws_url := endpoint.replace("https://", "wss://").replace("http://", "ws://") + "/api/v1/stream"
	if socket.connect_to_url(ws_url) != OK:
		_schedule_retry("Stream connection failed")
	else:
		set_status("Connecting telemetry…")

func _schedule_retry(reason: String) -> void:
	failures += 1
	retry_at = Time.get_ticks_msec() / 1000.0 + retry_delay
	retry_delay = minf(retry_delay * 2.0, 8.0)
	set_status(reason)

func enqueue(model: ApexDynamics) -> void:
	if not registered or closing:
		return
	var value := model.sample(sequence, queue.size(), dropped)
	if model.invalid or not finite_payload(value):
		set_status("Physics invalid; paused. End & save, then start a new session.")
		model.invalid = true
		return
	if queue.size() >= MAX_QUEUE:
		# Protect the unacknowledged prefix; discard the oldest unsent sample.
		queue.remove_at(in_flight.size())
		dropped += 1
	value.client_queue_depth = queue.size()
	value.client_dropped_samples = dropped
	queue.append(value)
	sequence += 1

static func finite_payload(value: Variant) -> bool:
	if value is float:
		return is_finite(value)
	if value is Dictionary:
		for child in value.values():
			if not finite_payload(child):
				return false
	if value is Array:
		for child in value:
			if not finite_payload(child):
				return false
	return true

func wire_payload(samples: Array[Dictionary]) -> String:
	return JSON.stringify({"schema_version": SCHEMA_VERSION, "type": "telemetry_batch", "session_id": session_id, "samples": samples})

func prepare_batch() -> String:
	in_flight.assign(queue.slice(0, mini(16, queue.size())))
	var encoded := wire_payload(in_flight)
	while encoded.to_utf8_buffer().size() > MAX_WIRE_BYTES and in_flight.size() > 1:
		in_flight.pop_back()
		encoded = wire_payload(in_flight)
	return encoded

func finish() -> void:
	if registered:
		closing = true
		set_status("Saving remaining telemetry…")

func reconnect(url: String, pairing_token: String) -> void:
	if not registered or not operation.is_empty():
		return
	endpoint = url.strip_edges().trim_suffix("/")
	token = pairing_token.strip_edges()
	socket.close()
	_connect_socket()

func _process(_delta: float) -> void:
	var now := Time.get_ticks_msec() / 1000.0
	if not registered:
		if not session_id.is_empty() and not completed and not closing and operation.is_empty() and now >= retry_at:
			_register()
		return
	socket.poll()
	var state := socket.get_ready_state()
	if state == WebSocketPeer.STATE_CLOSED:
		if now >= retry_at:
			_schedule_retry("Disconnected; buffered %s, dropped %s" % [queue.size(), dropped])
			_connect_socket()
		return
	if state != WebSocketPeer.STATE_OPEN:
		return
	while socket.get_available_packet_count() > 0:
		var response = JSON.parse_string(socket.get_packet().get_string_from_utf8())
		if not response is Dictionary:
			continue
		if response.get("type") == "ack" and response.get("session_id") == session_id and response.get("persistence") == "committed" and not in_flight.is_empty():
			var expected: int = in_flight[-1]["sequence"]
			if int(response.get("persisted_through_sequence", -1)) == expected:
				for index in in_flight.size():
					queue.pop_front()
				last_ack = expected
				in_flight.clear()
				retry_delay = 0.5
				set_status("LIVE • saved #%s • queue %s • dropped %s" % [last_ack, queue.size(), dropped])
		elif response.get("type") == "error":
			set_status("Server rejected batch: " + str(response.get("code", "unknown")))
			socket.close()
			_schedule_retry(message)
	if not in_flight.is_empty():
		if sent_at == 0.0:
			if socket.send_text(wire_payload(in_flight)) == OK:
				sent_at = now
		elif now - sent_at > 5.0:
			socket.close()
			_schedule_retry("Ack timeout; retrying unchanged batch")
		return
	if not queue.is_empty():
		var encoded := prepare_batch()
		if socket.send_text(encoded) == OK:
			sent_at = now
		else:
			in_flight.clear()
			socket.close()
			_schedule_retry("Send failed; queue retained")
	elif closing and operation.is_empty() and now >= retry_at:
		operation = "complete"
		if http.request(endpoint + "/api/v1/sessions/" + session_id + "/complete", auth_headers(), HTTPClient.METHOD_POST, "{}") != OK:
			operation = ""
			_schedule_retry("Cannot complete session; retrying")
	elif now - heartbeat_at > 5.0:
		socket.send_text('{"type":"ping"}')
		heartbeat_at = now

static func new_uuid() -> String:
	var bytes := Crypto.new().generate_random_bytes(16)
	bytes[6] = (bytes[6] & 15) | 64
	bytes[8] = (bytes[8] & 63) | 128
	var hex := bytes.hex_encode()
	return "%s-%s-%s-%s-%s" % [hex.substr(0,8), hex.substr(8,4), hex.substr(12,4), hex.substr(16,4), hex.substr(20,12)]
