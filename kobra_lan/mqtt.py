"""Bounded synchronous MQTT 3.1.1 subset. No reconnect or replay of commands.

Protocol reference: KX-Bridge f0ce700fbcc9b3aed54f1a142b4e0318bc11638e.
This implementation contains no imported Bridge modules.
"""
import hashlib
import hmac
import json
import re
import select
import socket
import ssl
import struct
import time
import uuid

from .config import ProtocolError, validate_filename

MAX_PACKET = 4 * 1024 * 1024
DEFAULT_CLOCK_SKEW_MS = 5000
MAX_CLOCK_SAMPLE_RTT_MS = 500
CLOCK_MARGIN_MS = 100
BASE = "anycubic/anycubicCloud/v1"
RESPONSE_SUFFIX = "/response"
CONTROL_ACTIONS = frozenset({"pause", "resume", "stop"})
TASKID_RE = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
VIDEO_CAPTURE_REJECTED = "Video capture command was rejected; do not retry automatically"


def validate_delete_filename(value):
    filename = validate_filename(value)
    if not filename.strip("."):
        raise ProtocolError("Filename must contain a character other than a dot")
    return filename


def string(value):
    data = value.encode()
    if len(data) > 65535:
        raise ProtocolError("MQTT string too large")
    return struct.pack("!H", len(data)) + data


def packet(header, body):
    remaining = len(body)
    result = bytearray([header])
    while True:
        byte = remaining % 128
        remaining //= 128
        result.append(byte | (128 if remaining else 0))
        if not remaining:
            break
    return bytes(result) + body


class MQTTFailure(ProtocolError):
    """Typed diagnostic category retaining the operational ProtocolError contract."""
    def __init__(self, stage, code, message, exit_code=2):
        super().__init__(message)
        self.stage, self.code, self.exit_code = stage, code, exit_code


class MQTTIOFailure(OSError):
    def __init__(self, stage, *, timed_out=False):
        super().__init__("MQTT network operation failed; no automatic retry")
        self.stage = stage
        self.timed_out = timed_out


class MQTTClosed(MQTTFailure):
    """Peer closed the transport before the next packet was complete."""


def mqtt_failure_exit_code(error):
    if isinstance(error, (MQTTClosed, OSError)):
        return 3
    if isinstance(error, MQTTFailure) and (error.exit_code == 3 or error.code == "timeout"):
        return 3
    return 2


class MQTT:
    def __init__(self, config, timeout=12, deadline=None, observer=None, *, guarded=False):
        self.config = config
        self.timeout = timeout
        self.sock = None
        self.deadline = deadline
        self.observer = observer
        self.guarded = guarded
        self.clock_offset_ms = None
        self.query_rtt_ms = None
        self._clock_bounds = None
        self._last_stamps = {}
        self.stage = 'status'
        self.stage_deadline = None
        self._rx_buffer = bytearray()
        self._pending_packet = None

    def begin_stage(self, stage):
        self.stage = stage
        self.stage_deadline = self.limit()

    def limit(self):
        end = time.monotonic() + self.timeout
        return min(end, self.deadline) if self.deadline is not None else end

    def remaining(self, deadline=None):
        target = deadline if deadline is not None else (self.stage_deadline or self.limit())
        remaining = target - time.monotonic()
        if remaining <= 0:
            raise self._timeout()
        return remaining

    def _timeout(self):
        return MQTTFailure(self.stage, 'timeout', 'MQTT response timeout (command was not retried)', 3)

    def passed(self, stage):
        if self.observer is not None:
            self.observer(stage)

    def __enter__(self):
        self._clock_bounds = None
        self._last_stamps.clear()
        cfg = self.config
        raw = None
        self.begin_stage('tls_pin')
        try:
            ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            # Pin DER before MQTT credentials. No CA/hostname substitution.
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            ctx.load_cert_chain(cfg.client_cert, cfg.client_key)
            raw = socket.create_connection((cfg.host, cfg.mqtt_port), self.remaining())
            raw.settimeout(self.remaining())
            self.sock = ctx.wrap_socket(raw, server_hostname=cfg.host)
            digest = hashlib.sha256(self.sock.getpeercert(binary_form=True)).hexdigest()
            if not hmac.compare_digest(digest, cfg.tls_sha256.lower()):
                raise MQTTFailure('tls_pin', 'pin_mismatch', 'Printer TLS fingerprint changed; credentials were not sent')
            self.passed('tls_pin')
            self.begin_stage('mqtt_auth')
            self.sock.settimeout(self.remaining())
            client_id = 'kobra-lan-' + uuid.uuid4().hex[:16]
            connect = b'\x00\x04MQTT\x04\xc2\x00\x3c'
            connect += string(client_id) + string(cfg.mqtt_username) + string(cfg.mqtt_password)
            self.sock.sendall(packet(0x10, connect))
            header, body = self.receive(self.stage_deadline)
            if header != 0x20 or body != b'\x00\x00':
                raise MQTTFailure('mqtt_auth', 'authentication_rejected', 'MQTT authentication rejected')
            topic = f'{BASE}/printer/+/{cfg.type_id}/{cfg.printer_id}/#'
            self.sock.settimeout(self.remaining())
            self.sock.sendall(packet(0x82, b'\x00\x01' + string(topic) + b'\x00'))
            while True:
                header, body = self.receive(self.stage_deadline)
                if header == 0x90:
                    if body != b'\x00\x01\x00':
                        raise MQTTFailure('mqtt_auth', 'subscription_rejected', 'MQTT subscription rejected')
                    break
            self.passed('mqtt_auth')
            self.stage = 'status'
            self.stage_deadline = None
            return self
        except BaseException as error:
            self._abort(error, raw)
            raise

    def _abort(self, error, raw):
        """Close transport before translating an operational failure."""
        if self.sock:
            self.sock.close()
        elif raw is not None:
            raw.close()
        if isinstance(error, OSError):
            raise MQTTIOFailure(self.stage, timed_out=isinstance(error, TimeoutError)) from None
        if isinstance(error, ProtocolError) and not isinstance(error, MQTTFailure):
            raise MQTTFailure(self.stage, 'protocol_rejected', str(error)) from None

    def __exit__(self, *args):
        if self.sock:
            try:
                if self.deadline is None:
                    self.sock.sendall(b"\xe0\x00")
                elif (left := self.deadline - time.monotonic()) > 0:
                    self.sock.settimeout(min(self.timeout, left))
                    self.sock.sendall(b"\xe0\x00")
            except OSError:
                pass
            finally:
                self.sock.close()

    def _ensure_buffered(self, count, deadline):
        while len(self._rx_buffer) < count:
            left = deadline - time.monotonic()
            if left <= 0:
                raise self._timeout()
            self.sock.settimeout(left)
            part = self.sock.recv(count - len(self._rx_buffer))
            if not part:
                raise MQTTClosed(self.stage, 'protocol_rejected', 'MQTT connection closed')
            self._rx_buffer.extend(part)

    def receive(self, deadline):
        if self._pending_packet is not None:
            pending = self._pending_packet
            self._pending_packet = None
            return pending
        self._ensure_buffered(1, deadline)
        header = self._rx_buffer[0]
        size = 0
        multiplier = 1
        pos = 1
        for _ in range(4):
            self._ensure_buffered(pos + 1, deadline)
            byte = self._rx_buffer[pos]
            pos += 1
            size += (byte & 127) * multiplier
            if not byte & 128:
                if size > MAX_PACKET:
                    raise ProtocolError("MQTT packet exceeds size limit")
                total = pos + size
                self._ensure_buffered(total, deadline)
                body = bytes(self._rx_buffer[pos:total])
                del self._rx_buffer[:total]
                return header, body
            multiplier *= 128
        raise ProtocolError("Malformed MQTT length")

    @staticmethod
    def _validate_query_args(kind, action, max_backward_skew_ms, min_timestamp):
        allowed = {("info", "query"), ("print", "query"), ("status", "query"),
                   ("peripherie", "query"), ("light", "query"), ("multiColorBox", "getInfo"),
                   ("file", "fileDetails"), ("file", "listLocal")}
        if (kind, action) not in allowed:
            raise ProtocolError("Unqualified MQTT command")
        if type(max_backward_skew_ms) is not int or max_backward_skew_ms < 0:
            raise ProtocolError("Invalid MQTT freshness skew bound")
        if min_timestamp is not None and type(min_timestamp) not in (int, float):
            raise ProtocolError("Invalid MQTT minimum timestamp")

    def _decode_query_publish(self, header, body, deadline, require_fresh):
        if header >> 4 != 3:
            return None
        topic, data = self._publish_fields(header, body, deadline=deadline)
        retained = bool(header & 1)
        if require_fresh and retained:
            return None
        try:
            result = json.loads(data)
        except (ValueError, UnicodeDecodeError, RecursionError):
            return None
        return (topic, result, retained) if isinstance(result, dict) else None

    def _query_reports(self, kind, msgid, require_fresh, on_message):
        """Yield matching reports together with the ACK state at arrival."""
        deadline = self.stage_deadline
        acknowledged = False
        while True:
            header, body = self.receive(deadline)
            message = self._decode_query_publish(header, body, deadline, require_fresh)
            if message is None:
                continue
            topic, result, retained = message
            if on_message is not None and not retained:
                on_message(topic, result)
            # FW 2.0.2.2 sends a correlated ACK before a report with its own msgid.
            if topic.endswith(RESPONSE_SUFFIX) and result.get("msgid") == msgid:
                self._validate_query_ack(result)
                acknowledged = True
                continue
            if (topic.endswith(f"/{kind}/report") and result.get("type") == kind
                    and isinstance(result.get("data"), dict)):
                yield result, acknowledged

    @staticmethod
    def _validate_query_ack(result):
        code = result.get("code")
        if type(code) is not int or code != 0:
            raise ProtocolError("MQTT query rejected")

    @staticmethod
    def _is_fresh_report(result, msgid, sent_timestamp, require_fresh,
                         max_backward_skew_ms, min_timestamp, acknowledged):
        correlated = result.get("msgid") == msgid
        if correlated and not require_fresh:
            return True
        if not (correlated or acknowledged):
            return False
        stamp = result.get("timestamp")
        if type(stamp) not in (int, float):
            return False
        lower = sent_timestamp - max_backward_skew_ms
        upper = int(time.time() * 1000) + DEFAULT_CLOCK_SKEW_MS
        return lower <= stamp <= upper and (min_timestamp is None or stamp > min_timestamp)

    def _wait_readable(self, end):
        remaining = end - time.monotonic()
        if remaining <= 0:
            return False
        if self._pending_packet is not None or getattr(self.sock, "pending", lambda: 0)() > 0:
            return True
        ready, _, _ = select.select([self.sock], [], [], remaining)
        return bool(ready)

    def _read_next_push(self, end):
        try:
            header, body = self.receive(end)
        except TimeoutError:
            return True, None
        except MQTTFailure as error:
            if error.code == "timeout":
                return True, None
            raise
        # A complete packet is already off the wire; bound any QoS 1 PUBACK by the
        # active session/I/O limit rather than the previous query's stage_deadline or
        # an expiring poll-sleep tail. A sendall TimeoutError intentionally aborts the
        # connection because partial write state cannot be recovered safely.
        ack_deadline = self.limit()
        try:
            return False, self._decode_query_publish(header, body, ack_deadline, require_fresh=True)
        except MQTTFailure as error:
            if error.code == "timeout":
                self._pending_packet = (header, body)
                return True, None
            raise

    def drain_messages(self, duration, *, on_message):
        """Passively wait up to duration seconds, delivering non-retained push JSON to on_message."""
        if duration <= 0:
            return
        if on_message is None or not isinstance(self.sock, socket.socket):
            time.sleep(duration)
            return
        end = time.monotonic() + duration
        if self.deadline is not None:
            end = min(end, self.deadline)
        while self._wait_readable(end):
            timed_out, message = self._read_next_push(end)
            if timed_out:
                break
            if message is not None and not message[2]:
                on_message(message[0], message[1])

    def query(self, kind, action="query", data=None, *, require_fresh=True,
              max_backward_skew_ms=DEFAULT_CLOCK_SKEW_MS, min_timestamp=None,
              on_message=None):
        # Keep this public method strictly read-only.
        self._validate_query_args(kind, action, max_backward_skew_ms, min_timestamp)
        if self.guarded and self._clock_bounds is None:
            # Use the first read for timing only. It must never authorize a write.
            sample = self._query("info", "query", None, True, DEFAULT_CLOCK_SKEW_MS, None, None)
            if (self.query_rtt_ms > MAX_CLOCK_SAMPLE_RTT_MS
                    or type(sample.get("code", 200)) is not int or sample.get("code", 200) not in (0, 200)):
                raise ProtocolError("Could not establish a reliable printer clock sample")
            margin = self.query_rtt_ms / 2 + CLOCK_MARGIN_MS
            self._clock_bounds = (self.clock_offset_ms - margin, self.clock_offset_ms + margin)
        return self._query(kind, action, data, require_fresh or self.guarded,
                           max_backward_skew_ms, min_timestamp, on_message)

    def _in_clock_window(self, stamp, sent, now):
        if self._clock_bounds is None:
            return sent <= stamp <= now + DEFAULT_CLOCK_SKEW_MS
        low, high = self._clock_bounds
        return (sent + max(low, -DEFAULT_CLOCK_SKEW_MS) <= stamp
                <= now + min(high, DEFAULT_CLOCK_SKEW_MS))

    def _query(self, kind, action, data, require_fresh, max_backward_skew_ms, min_timestamp, on_message):
        key = (kind, action)
        if self.guarded and key in self._last_stamps:
            last = self._last_stamps[key]
            min_timestamp = last if min_timestamp is None else max(last, min_timestamp)
        self.begin_stage('status')
        msgid = str(uuid.uuid4())
        started = time.monotonic()
        sent_timestamp = int(time.time() * 1000)
        payload = {"type": kind, "action": action, "msgid": msgid,
                   "timestamp": sent_timestamp, "data": data}
        topic = f"{BASE}/slicer/printer/{self.config.type_id}/{self.config.printer_id}/{kind}"
        self.sock.settimeout(self.remaining())
        self.sock.sendall(packet(0x30, string(topic) + json.dumps(payload, separators=(",", ":")).encode()))
        for result, acknowledged in self._query_reports(kind, msgid, require_fresh, on_message):
            if not self._is_fresh_report(result, msgid, sent_timestamp, require_fresh,
                                         max_backward_skew_ms, min_timestamp, acknowledged):
                continue
            if require_fresh and not self._record_timing(key, result, sent_timestamp, started):
                continue
            return result

    def _record_timing(self, key, result, sent, started):
        stamp = result["timestamp"]
        if self.guarded:
            kind, action = key
            if kind == "file" and result.get("action") != action:
                return False
            if self._clock_bounds is not None and not self._in_clock_window(stamp, sent, int(time.time() * 1000)):
                return False
            self._last_stamps[key] = stamp
        self.query_rtt_ms = round((time.monotonic() - started) * 1000)
        self.clock_offset_ms = round(stamp - sent - self.query_rtt_ms / 2)
        return True

    def start_once(self, payload):
        """One MQTT start publish, one correlated ACK wait; never reconnect/replay.

        Call only after the application has durably reserved this start attempt.
        ACK means accepted by the broker/device, not proof of physical printing.
        """
        msgid = str(uuid.uuid4())
        message = {"type": "print", "action": "start", "msgid": msgid,
                   "timestamp": int(time.time() * 1000), "data": payload}
        topic = f"{BASE}/slicer/printer/{self.config.type_id}/{self.config.printer_id}/print"
        self.sock.sendall(packet(0x30, string(topic) + json.dumps(message, separators=(",", ":")).encode()))
        deadline = time.monotonic() + self.timeout
        while True:
            header, body = self.receive(deadline)
            if header != 0x30 or len(body) < 2:
                continue
            size = struct.unpack("!H", body[:2])[0]
            topic = body[2:2 + size].decode()
            try:
                response = json.loads(body[2 + size:])
            except (ValueError, UnicodeDecodeError):
                continue
            if isinstance(response, dict) and topic.endswith(RESPONSE_SUFFIX) and response.get("msgid") == msgid:
                if response.get("code") != 0:
                    raise ProtocolError("Start was rejected; do not retry automatically")
                return {"code": 0, "msgid": msgid}

    def control_once(self, action, taskid="-1"):
        """One MQTT print control publish, one correlated ACK wait; never reconnect/replay.

        Allowed actions are strictly pause, resume, and stop. ACK means accepted by the
        broker/device, not proof of physical state transition.
        """
        if action not in CONTROL_ACTIONS:
            raise ProtocolError("Unqualified MQTT print control action")
        if not isinstance(taskid, str) or TASKID_RE.fullmatch(taskid) is None:
            raise ProtocolError("Invalid print control taskid")
        self.begin_stage('control')
        msgid = str(uuid.uuid4())
        message = {
            "type": "print",
            "action": action,
            "msgid": msgid,
            "timestamp": int(time.time() * 1000),
            "data": {"taskid": taskid},
        }
        topic = f"{BASE}/slicer/printer/{self.config.type_id}/{self.config.printer_id}/print"
        self.sock.settimeout(self.remaining())
        self.sock.sendall(packet(0x30, string(topic) + json.dumps(message, separators=(",", ":")).encode()))
        deadline = self.stage_deadline
        while True:
            header, body = self.receive(deadline)
            if header >> 4 != 3:
                continue
            response_topic, data = self._publish_fields(header, body)
            try:
                response = json.loads(data)
            except (ValueError, UnicodeDecodeError):
                if response_topic.endswith(RESPONSE_SUFFIX):
                    raise ProtocolError("Malformed MQTT control response") from None
                continue
            if not isinstance(response, dict):
                if response_topic.endswith(RESPONSE_SUFFIX):
                    raise ProtocolError("Malformed MQTT control response")
                continue
            if response_topic.endswith(RESPONSE_SUFFIX) and response.get("msgid") == msgid:
                code = response.get("code")
                if type(code) is not int or code != 0:
                    raise ProtocolError("Print control was rejected; do not retry automatically")
                return {"code": 0, "msgid": msgid}

    def _publish_fields(self, header, body, deadline=None):
        if len(body) < 2:
            raise ProtocolError("Malformed MQTT publish")
        length = struct.unpack("!H", body[:2])[0]
        offset = 2 + length
        if offset > len(body):
            raise ProtocolError("Malformed MQTT topic")
        try:
            topic = body[2:offset].decode()
        except UnicodeDecodeError:
            raise ProtocolError("Malformed MQTT topic") from None
        qos = (header >> 1) & 3
        if qos not in (0, 1):
            raise ProtocolError("Unsupported MQTT QoS")
        if qos == 1:
            pid = body[offset:offset + 2]
            if len(pid) != 2:
                raise ProtocolError("Malformed MQTT packet identifier")
            offset += 2
            self.sock.settimeout(self.remaining(deadline))
            self.sock.sendall(packet(0x40, pid))
        return topic, body[offset:]

    def delete_file_once(self, filename, *, on_ack=None, on_report=None):
        """Send one storage deletion request and wait for both ACK and report."""
        filename = validate_delete_filename(filename)
        self.begin_stage("file_delete")
        msgid = str(uuid.uuid4())
        sent_timestamp = int(time.time() * 1000)
        message = {
            "type": "file",
            "action": "deleteBatch",
            "msgid": msgid,
            "timestamp": sent_timestamp,
            "data": {"root": "local", "files": [{"path": "/", "filename": filename}]},
        }
        topic = f"{BASE}/slicer/printer/{self.config.type_id}/{self.config.printer_id}/file"
        self.sock.settimeout(self.remaining())
        self.sock.sendall(packet(0x30, string(topic) + json.dumps(message, separators=(",", ":")).encode()))
        ack = report = None
        while ack is None or report is None:
            header, body = self.receive(self.stage_deadline)
            if header >> 4 != 3:
                continue
            response_topic, data = self._publish_fields(header, body)
            if header & 1:
                continue
            is_ack = response_topic.endswith(RESPONSE_SUFFIX)
            if not is_ack and not response_topic.endswith("/file/report"):
                continue
            try:
                result = json.loads(data)
            except (ValueError, RecursionError):
                raise ProtocolError("Malformed MQTT file deletion response") from None
            if not isinstance(result, dict):
                raise ProtocolError("Malformed MQTT file deletion response")
            correlated = result.get("msgid") == msgid
            if is_ack:
                if not correlated:
                    continue
                code = result.get("code")
                if type(code) is not int or code != 0:
                    raise ProtocolError("File deletion was rejected; do not retry automatically")
                if ack is None:
                    ack = {"code": 0, "msgid": msgid}
                    if on_ack is not None:
                        on_ack(ack)
                continue
            if result.get("type") != "file" or result.get("action") != "deleteBatch":
                continue
            stamp = result.get("timestamp")
            fresh = (type(stamp) in (int, float)
                     and self._in_clock_window(stamp, sent_timestamp, int(time.time() * 1000)))
            if not correlated and not (ack is not None and fresh):
                continue
            code = result.get("code", 0)
            if result.get("state") != "success" or type(code) is not int or code not in (0, 200):
                raise ProtocolError("File deletion was rejected; do not retry automatically")
            report = {"action": "deleteBatch", "state": "success"}
            if "code" in result:
                report["code"] = code
            if on_report is not None:
                on_report(report)
        return {"ack": ack, "report": report}

    def _receive_video_packet(self):
        header, body = self.receive(self.stage_deadline)
        if header >> 4 != 3:
            return None
        response_topic, data = self._publish_fields(header, body)
        if header & 1:
            return None
        is_ack = response_topic.endswith(RESPONSE_SUFFIX)
        if not is_ack and not response_topic.endswith("/video/report"):
            return None
        try:
            result = json.loads(data)
        except (ValueError, RecursionError):
            raise ProtocolError("Malformed MQTT video response") from None
        if not isinstance(result, dict):
            raise ProtocolError("Malformed MQTT video response")
        return is_ack, result

    def _consume_video_ack(self, result, msgid, ack):
        if result.get("msgid") != msgid:
            return ack
        code = result.get("code")
        if type(code) is not int or code != 0:
            raise ProtocolError(VIDEO_CAPTURE_REJECTED)
        return ack or {"code": 0, "msgid": msgid}

    def _consume_video_report(
        self, result, action, terminal_state, intermediate_states, states, ack, msgid, sent_timestamp
    ):
        if result.get("type") != "video" or result.get("action") != action:
            return None
        correlated = result.get("msgid") == msgid
        stamp = result.get("timestamp")
        fresh = (
            type(stamp) in (int, float)
            and self._in_clock_window(stamp, sent_timestamp, int(time.time() * 1000))
        )
        if not correlated and not (ack is not None and fresh):
            return None
        code = result.get("code", 0)
        state = result.get("state")
        if type(code) is not int or code not in (0, 200) or not isinstance(state, str):
            raise ProtocolError(VIDEO_CAPTURE_REJECTED)
        if state in intermediate_states:
            states.append(state)
            return None
        if state != terminal_state:
            raise ProtocolError(VIDEO_CAPTURE_REJECTED)
        states.append(state)
        report = {"action": action, "state": terminal_state, "states": states}
        if "code" in result:
            report["code"] = code
        return report

    def _video_capture_once(self, action, terminal_state, intermediate_states=frozenset()):
        self.begin_stage("camera")
        msgid = str(uuid.uuid4())
        sent_timestamp = int(time.time() * 1000)
        message = {
            "type": "video",
            "action": action,
            "msgid": msgid,
            "timestamp": sent_timestamp,
            "data": None,
        }
        topic = f"{BASE}/slicer/printer/{self.config.type_id}/{self.config.printer_id}/video"
        self.sock.settimeout(self.remaining())
        self.sock.sendall(packet(0x30, string(topic) + json.dumps(message, separators=(",", ":")).encode()))
        ack = report = None
        states = []
        while ack is None or report is None:
            received = self._receive_video_packet()
            if received is None:
                continue
            is_ack, result = received
            if is_ack:
                ack = self._consume_video_ack(result, msgid, ack)
            elif report is None:
                report = self._consume_video_report(
                    result, action, terminal_state, intermediate_states, states, ack, msgid, sent_timestamp
                )
        return {"ack": ack, "report": report}

    def start_video_capture_once(self):
        """Send one video/startCapture request and wait for ACK and pushStarted."""
        return self._video_capture_once(
            "startCapture",
            "pushStarted",
            intermediate_states=frozenset({"initSuccess", "joinSuccess"}),
        )

    def stop_video_capture_once(self):
        """Send one video/stopCapture request and wait for ACK and pushStopped."""
        return self._video_capture_once("stopCapture", "pushStopped")

    def set_light_once(self, status, brightness, *, light_type=3):
        """One MQTT chamber light publish, one correlated ACK wait; never reconnect/replay.

        Uses the Kobra X FW 2.0.2.2 light/control wire action. ACK means accepted by the
        broker/device, not proof of physical LED state transition.
        """
        if type(status) is not int or status not in (0, 1):
            raise ProtocolError("Invalid light status value")
        if type(brightness) is not int or not (0 <= brightness <= 100):
            raise ProtocolError("Invalid light brightness value")
        if type(light_type) is not int or not (1 <= light_type <= 16):
            raise ProtocolError("Invalid light type value")
        self.begin_stage("light")
        msgid = str(uuid.uuid4())
        message = {
            "type": "light",
            "action": "control",
            "msgid": msgid,
            "timestamp": int(time.time() * 1000),
            "data": {
                "type": light_type,
                "status": status,
                "brightness": brightness,
            },
        }
        topic = f"{BASE}/slicer/printer/{self.config.type_id}/{self.config.printer_id}/light"
        self.sock.settimeout(self.remaining())
        self.sock.sendall(packet(0x30, string(topic) + json.dumps(message, separators=(",", ":")).encode()))
        deadline = self.stage_deadline
        while True:
            header, body = self.receive(deadline)
            if header >> 4 != 3:
                continue
            response_topic, data = self._publish_fields(header, body)
            if header & 1:
                continue
            if not response_topic.endswith(RESPONSE_SUFFIX):
                continue
            try:
                response = json.loads(data)
            except (ValueError, UnicodeDecodeError, RecursionError):
                raise ProtocolError("Malformed MQTT light response") from None
            if not isinstance(response, dict):
                raise ProtocolError("Malformed MQTT light response")
            if response.get("msgid") == msgid:
                code = response.get("code")
                if type(code) is not int:
                    raise ProtocolError("Malformed MQTT light response")
                if code != 0:
                    raise MQTTFailure(
                        "light",
                        "light_rejected",
                        "Light control was rejected; do not retry automatically",
                        exit_code=2,
                    )
                return {"code": 0, "msgid": msgid}
