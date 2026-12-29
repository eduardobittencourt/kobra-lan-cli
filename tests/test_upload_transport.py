"""Synthetic HTTP traffic only, with real http.client framing and durable reservations."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import socket
import struct
import tempfile
import unittest
from unittest.mock import patch

from kobra_lan import printer, upload
from kobra_lan.cli import main
from kobra_lan.config import ProtocolError
from test_client import FakeMQTT, GCODE, config

PRIVATE_DETAIL = "synthetic-private-detail"


def response(body, status=200):
    return f"HTTP/1.1 {status} Test\r\nContent-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode() + body


class Wire:
    def __init__(self, raw=b"", *, stall=None):
        self.raw = io.BytesIO(raw)
        self.writes = []
        self.timeouts = []
        self.stall = stall

    def setsockopt(self, *args):
        pass

    def settimeout(self, timeout):
        self.timeouts.append(timeout)

    def getsockopt(self, *args):
        raw = bytearray(232)
        struct.pack_into("=I", raw, 144, 417866)
        return bytes(raw)

    def sendall(self, data, flags=0):
        if self.stall == len(self.writes):
            raise TimeoutError(PRIVATE_DETAIL)
        self.writes.append(bytes(data))

    def recv_into(self, buf, *args):
        if self.stall == "read" and self.raw.tell() == len(self.raw.getvalue()):
            raise TimeoutError(PRIVATE_DETAIL)
        return self.raw.readinto(buf)

    def close(self):
        pass


class HTTPTests(unittest.TestCase):
    def test_info_get_once_checks_model_size_shape_and_status(self):
        for raw, valid in (
            (response(b'{"modelId":"20030"}'), True),
            (response(b'{"code":200,"data":{"modeId":20030}}'), True),
            (response(b'{"modelId":20030,"modeId":20025}'), False),
            (response(b'{"modelId":20030}', 302), False),
            (response(b'{"modelId":20030} ')[:-1], False),
            (response(b'{"modelId":20030}' + b' ' * 1048576), False),
            (response(b'{}'), False), (response(b'[]'), False), (response(b'invalid'), False),
        ):
            wire = Wire(raw)
            with patch("socket.create_connection", return_value=wire) as connect:
                if valid:
                    printer.check_http_service(config())
                else:
                    with self.assertRaises(ProtocolError):
                        printer.check_http_service(config())
                connect.assert_called_once()
                self.assertEqual(len(wire.writes), 1)
                self.assertTrue(wire.writes[0].startswith(b"GET /info HTTP/1.1"))
                self.assertLessEqual(max(wire.timeouts), 5)

    def test_single_streamed_post_matches_original_multipart_and_deadlines(self):
        wire = Wire(response(b'{"code":200}'))
        data = GCODE + b"X" * (2 * upload.BLOCK_SIZE)
        with patch("socket.create_connection", return_value=wire) as connect:
            status, result = upload.post_once(config(), "/synthetic", data, "test.gcode")
        connect.assert_called_once()
        self.assertEqual((status, result), (200, {"code": 200}))
        headers, *parts = wire.writes
        self.assertTrue(headers.startswith(b"POST /synthetic HTTP/1.1"))
        boundary = headers.split(b"boundary=")[1].split(b"\r\n")[0].decode()
        expected = upload.multipart(data, "test.gcode", boundary)
        self.assertEqual(b"".join(parts), expected)
        self.assertIn(f"Content-Length: {len(expected)}\r\n".encode(), headers)
        self.assertIn(f"X-File-Length: {len(data)}\r\n".encode(), headers)
        self.assertNotIn(b"Transfer-Encoding", headers)
        self.assertTrue(all(len(p) <= upload.BLOCK_SIZE for p in parts))
        self.assertIn(upload.WRITE_TIMEOUT, wire.timeouts)
        self.assertIn(upload.RESPONSE_TIMEOUT, wire.timeouts)

    def test_deadline_caps_even_a_slow_trickle(self):
        wire = Wire(response(b'{"modelId":20030}'))
        with patch("socket.create_connection", return_value=wire), \
                patch("time.monotonic", side_effect=[0, 1, 4, 5]):
            with self.assertRaises(TimeoutError):
                printer.check_http_service(config())
        self.assertEqual(wire.timeouts, [1])


class AttemptTests(unittest.TestCase):
    def setUp(self):
        # The receipt path returned by the CLI may contain /private on macOS.
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory(prefix="private-")))
        self.file = self.root / "test.gcode"
        self.file.write_bytes(GCODE)
        self.sha = hashlib.sha256(GCODE).hexdigest()
        FakeMQTT.posted = False
        FakeMQTT.listing = []
        FakeMQTT.before["state"] = "free"
        self.sessions = self.enterContext(patch("kobra_lan.upload.MQTT", side_effect=FakeMQTT))
        self.get = Wire(response(b'{"modelId":20030}'))

    def run_cli(self, wire, *, quiet=False):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch("kobra_lan.cli.Registry") as registry, \
                patch("socket.create_connection", side_effect=[self.get, wire]) as connect, \
                contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            registry.return_value.access.return_value.__enter__.return_value = (config(), {})
            code = main(["--json", "--state-dir", str(self.root / "state"), "files", "upload",
                         str(self.file), "--name", FakeMQTT.name, "--sha256", self.sha, "--execute"]
                        + (["--quiet"] if quiet else []))
        self.assertNotIn(PRIVATE_DETAIL, stdout.getvalue() + stderr.getvalue())
        self.assertNotIn("testtoken", stdout.getvalue() + stderr.getvalue())
        return code, json.loads(stdout.getvalue()), stderr.getvalue(), connect.call_count

    def test_interrupt_during_health_probe_does_not_create_attempt(self):
        self.get = KeyboardInterrupt()
        code, report, _, calls = self.run_cli(Wire())
        self.assertEqual((code, calls), (130, 1))
        self.assertEqual(report["error"]["code"], "interrupted")
        self.assertFalse(list(self.root.rglob("*.attempt")))
        self.sessions.assert_not_called()

    def test_health_failure_never_reserves_or_posts(self):
        self.get = Wire(stall="read")
        code, report, _, calls = self.run_cli(Wire())
        self.assertEqual((code, calls), (3, 1))
        self.assertIn("No POST", report["error"]["message"])
        self.assertFalse(list(self.root.rglob("*.attempt")))
        self.assertFalse(list(self.root.rglob("*.json")))
        self.sessions.assert_not_called()

    def test_verified_uses_new_pinned_session_and_safe_progress(self):
        def accept(*args, **kwargs):
            if self.sessions.call_count == 2:
                FakeMQTT.posted = True
            return FakeMQTT(*args, **kwargs)
        self.sessions.side_effect = accept
        body = {"code": 200, "status": PRIVATE_DETAIL, "data": {PRIVATE_DETAIL: True}}
        wire = Wire(response(json.dumps(body).encode()))
        code, report, stderr, calls = self.run_cli(wire)
        self.assertEqual((code, calls, self.sessions.call_count), (0, 2, 2))
        self.assertIn("Sending G-code", stderr)
        self.assertIn("new MQTT session", stderr)
        self.assertFalse(report["result"]["remote_byte_hash_verified"])
        self.assertFalse(report["result"]["starts_print"])
        self.assertEqual(sum(w.startswith(b"POST ") for w in wire.writes), 1)

    def assert_uncertain(self, wire, phase, reason, written, *, exit_code=2):
        code, report, stderr, calls = self.run_cli(wire, quiet=True)
        self.assertEqual((code, calls, stderr), (exit_code, 2, ""))
        evidence = report["result"]
        self.assertEqual(evidence["status"], "uncertain_no_retry")
        self.assertEqual((evidence["phase"], evidence["reason"]), (phase, reason))
        self.assertEqual(evidence["bytes_written_locally"], written)
        receipt = next(self.root.rglob("*.json")).read_text()
        self.assertNotIn("testtoken", receipt)
        self.assertNotIn(PRIVATE_DETAIL, receipt)
        self.assertEqual(json.loads(receipt)["phase"], phase)
        self.assertEqual(len(list(self.root.rglob("*.attempt"))), 1)
        self.assertEqual(self.run_cli(wire)[3], 0)
        return evidence

    def test_send_timeout_reports_only_complete_blocks(self):
        self.file.write_bytes(GCODE + b"X" * upload.BLOCK_SIZE)
        self.sha = hashlib.sha256(self.file.read_bytes()).hexdigest()
        # Keep the real platform for filesystem checks, including macOS /var aliases.
        with patch.object(upload, "sys", platform="linux"), patch.object(socket, "TCP_INFO", 11, create=True):
            evidence = self.assert_uncertain(Wire(stall=3), "http_send", "timeout", upload.BLOCK_SIZE)
        self.assertEqual(evidence["tcp"], {"unsent_bytes": 417866, "peer_window_bytes": 0})

    def test_header_timeout_after_local_writes(self):
        self.assert_uncertain(Wire(stall="read"), "http_response_headers", "timeout", len(GCODE))

    def test_response_body_timeout(self):
        evidence = self.assert_uncertain(Wire(response(b'{"code":200}')[:-3], stall="read"),
                                         "http_response_body", "timeout", len(GCODE))
        self.assertEqual(evidence["http_status"], 200)

    def test_http_error_is_recorded_without_server_text(self):
        wire = Wire(response(PRIVATE_DETAIL.encode(), 507))
        evidence = self.assert_uncertain(wire, "http_response_headers", "failed", len(GCODE))
        self.assertEqual(evidence["http_status"], 507)

    def test_application_error_preserves_only_numeric_code(self):
        wire = Wire(response(json.dumps({"code": 10106, "reason": PRIVATE_DETAIL}).encode()))
        evidence = self.assert_uncertain(wire, "http_result", "failed", len(GCODE))
        self.assertEqual(evidence["printer_code"], 10106)

    def test_missing_listing_after_success_remains_uncertain(self):
        evidence = self.assert_uncertain(Wire(response(b'{"code":200}')), "mqtt_listing", "failed", len(GCODE))
        self.assertEqual(evidence["http_status"], 200)
        self.assertEqual(self.sessions.call_count, 2)

    def test_verification_failure_does_not_replay(self):
        self.sessions.side_effect = [FakeMQTT(config(), guarded=True), TimeoutError(PRIVATE_DETAIL)]
        evidence = self.assert_uncertain(Wire(response(b'{"code":200}')), "mqtt_connect", "timeout", len(GCODE))
        self.assertEqual(evidence["http_status"], 200)
        self.assertEqual(self.sessions.call_count, 2)

    def test_interrupt_after_reservation_is_durable(self):
        self.assert_uncertain(KeyboardInterrupt(), "http_connect", "interrupted", 0, exit_code=130)
