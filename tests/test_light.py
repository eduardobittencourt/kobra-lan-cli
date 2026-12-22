"""Offline unit tests for chamber light status and reversible single-shot on/off control."""
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from kobra_lan.config import ProtocolError
from kobra_lan.light import LightUncertain, light_status, parse_light_report, set_light
from kobra_lan.mqtt import MQTT, MQTTClosed, MQTTFailure
from _fs_helpers import make_private_dir
from kobra_lan.upload import device_lock
from test_client import config
from test_diagnostics import INFO


def qualified_config():
    cfg = config()
    cfg.printer_id = INFO["deviceId"]
    cfg.mqtt_port = 9883
    cfg.client_cert = "synthetic-cert"
    cfg.client_key = "synthetic-key"
    cfg.tls_sha256 = "0" * 64
    cfg.mqtt_username = "synthetic-user"
    cfg.mqtt_password = "synthetic-password"
    return cfg


def info_report(state="free", **overrides):
    return {"code": 200, "data": {**INFO, "state": state, **overrides}}


def light_report(lights=None, *, status=0, brightness=0, light_type=3, code=200):
    if lights is None:
        lights = [{"type": light_type, "status": status, "brightness": brightness}]
    return {"code": code, "data": {"lights": lights}}


class ParseLightReportTests(unittest.TestCase):
    def test_valid_chamber_light_and_empty_lights(self):
        self.assertEqual(
            parse_light_report({"lights": [{"type": 3, "status": 0, "brightness": 0}]}),
            {"present": True, "state": "off", "brightness": 0, "light_type": 3},
        )
        self.assertEqual(
            parse_light_report({"lights": [{"type": 3, "status": 1, "brightness": 100}]}),
            {"present": True, "state": "on", "brightness": 100, "light_type": 3},
        )
        self.assertEqual(
            parse_light_report({"lights": []}),
            {"present": False, "state": "unknown", "brightness": None, "light_type": None},
        )
        self.assertEqual(
            parse_light_report({"lights": [{"type": 1, "status": 1, "brightness": 50}]}),
            {"present": False, "state": "unknown", "brightness": None, "light_type": None},
        )

    def test_malformed_light_payloads_raise_protocol_error(self):
        bad_payloads = (
            None,
            {},
            {"lights": "bad"},
            {"lights": ["not-a-dict"]},
            {"lights": [{"type": 3, "status": 2, "brightness": 0}]},
            {"lights": [{"type": 3, "status": True, "brightness": 0}]},
            {"lights": [{"type": 3, "status": 0, "brightness": -1}]},
            {"lights": [{"type": 3, "status": 0, "brightness": 101}]},
            {"lights": [{"type": 3, "status": 0, "brightness": True}]},
            {"lights": [{"type": 0, "status": 0, "brightness": 0}]},
            {"lights": [{"type": "3", "status": 0, "brightness": 0}]},
        )
        for payload in bad_payloads:
            with self.subTest(payload=payload), self.assertRaises(ProtocolError):
                parse_light_report(payload)


class LightStatusTests(unittest.TestCase):
    def setUp(self):
        self.cfg = qualified_config()
        self.client = Mock(spec=MQTT)
        self.session = Mock()
        self.session.__enter__ = Mock(return_value=self.client)
        self.session.__exit__ = Mock(return_value=False)

    def test_light_status_reads_idle_and_printing_printers_without_writing_state(self):
        for printer_state, firmware, expected_validated, raw_status, brightness, expected_state in (
            ("free", "2.0.2.2", False, 0, 0, "off"),
            ("busy", "2.0.2.8", True, 1, 100, "on"),
            ("free", "2.0.3.0", False, 0, 0, "off"),
        ):
            with self.subTest(printer_state=printer_state, firmware=firmware, expected_state=expected_state):
                self.client.reset_mock()
                self.client.query.side_effect = [
                    info_report(state=printer_state, version=firmware),
                    light_report(status=raw_status, brightness=brightness),
                ]
                with patch("kobra_lan.light.MQTT", return_value=self.session) as mqtt_cls:
                    result = light_status(self.cfg)
                mqtt_cls.assert_called_once_with(self.cfg)
                self.assertEqual(result["device_digest"], hashlib.sha256(self.cfg.printer_id.encode()).hexdigest())
                self.assertEqual(result["model"], "Anycubic Kobra X")
                self.assertEqual(result["firmware"], firmware)
                self.assertEqual(result["printer_state"], printer_state)
                self.assertTrue(result["light_present"])
                self.assertEqual(result["light_state"], expected_state)
                self.assertEqual(result["brightness"], brightness)
                self.assertEqual(result["light_type"], 3)
                self.assertTrue(result["experimental"])
                self.assertIs(result["hardware_light_validated"], expected_validated)
                self.client.set_light_once.assert_not_called()

    def test_light_status_reports_empty_lights_cleanly(self):
        self.client.query.side_effect = [info_report(), light_report(lights=[])]
        with patch("kobra_lan.light.MQTT", return_value=self.session):
            result = light_status(self.cfg)
        self.assertFalse(result["light_present"])
        self.assertEqual(result["light_state"], "unknown")
        self.assertIsNone(result["brightness"])
        self.assertIsNone(result["light_type"])

    def test_light_status_rejects_unqualified_printer_or_malformed_schema(self):
        self.client.query.side_effect = [info_report(version="2.0.2.3")]
        with patch("kobra_lan.light.MQTT", return_value=self.session):
            with self.assertRaises(ProtocolError):
                light_status(self.cfg)
        self.assertEqual(self.client.query.call_count, 1)

        self.client.reset_mock()
        self.client.query.side_effect = [info_report(), {"code": 200, "data": {"lights": "bad"}}]
        with patch("kobra_lan.light.MQTT", return_value=self.session):
            with self.assertRaises(ProtocolError):
                light_status(self.cfg)

    def test_light_status_translates_closed_transport_to_connection_error(self):
        self.client.query.side_effect = MQTTClosed("status", "protocol_rejected", "MQTT connection closed")
        with patch("kobra_lan.light.MQTT", return_value=self.session):
            with self.assertRaises(ConnectionError):
                light_status(self.cfg)


class SetLightTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.state_dir = Path(self.tmp.name) / "state"
        self.cfg = qualified_config()
        self.client = Mock(spec=MQTT)
        self.session = Mock()
        self.session.__enter__ = Mock(return_value=self.client)
        self.session.__exit__ = Mock(return_value=False)

    def test_rejects_invalid_target_state_before_lock_or_network(self):
        with patch("kobra_lan.light.MQTT") as mqtt_cls:
            with self.assertRaises(ProtocolError):
                set_light(self.cfg, "toggle", self.state_dir)
        mqtt_cls.assert_not_called()
        self.assertFalse(self.state_dir.exists())

    def test_toggle_on_and_off_confirm_observed_state_preserving_local_files(self):
        device_digest = hashlib.sha256(self.cfg.printer_id.encode()).hexdigest()
        device_dir = make_private_dir(self.state_dir / device_digest[:16])
        sentinel = device_dir / "receipt.json"
        sentinel.write_text('{"preserved": true}', encoding="utf-8")

        for target, before_s, before_b, after_s, after_b, expected_status in (
            ("on", 0, 0, 1, 100, "light_observed_on"),
            ("off", 1, 100, 0, 0, "light_observed_off"),
        ):
            with self.subTest(target=target):
                self.client.reset_mock()
                self.client.query.side_effect = [
                    info_report(state="busy"),
                    light_report(status=before_s, brightness=before_b),
                    light_report(status=before_s, brightness=before_b),
                    light_report(status=after_s, brightness=after_b),
                ]
                self.client.set_light_once.return_value = {"code": 0, "msgid": "mid-1"}
                with patch("kobra_lan.light.MQTT", return_value=self.session), \
                        patch("kobra_lan.light.time.sleep") as sleep_mock:
                    result = set_light(self.cfg, target, self.state_dir)
                self.client.set_light_once.assert_called_once_with(after_s, after_b, light_type=3)
                sleep_mock.assert_called_once_with(1)
                self.assertEqual(result["action"], target)
                self.assertEqual(result["wire_action"], "control")
                self.assertEqual(result["status"], expected_status)
                self.assertEqual(result["light_state"], target)
                self.assertEqual(result["brightness"], after_b)
                self.assertTrue(result["experimental"])
                self.assertFalse(result["hardware_light_validated"])
                self.assertEqual(result["ack"], {"code": 0, "msgid": "mid-1"})
                self.assertEqual(sentinel.read_text(encoding="utf-8"), '{"preserved": true}')

    def test_preflight_noop_when_already_in_target_state_publishes_nothing(self):
        for target, status_val, brightness, expected_status in (
            ("on", 1, 100, "light_already_on"),
            ("off", 0, 0, "light_already_off"),
        ):
            with self.subTest(target=target):
                self.client.reset_mock()
                self.client.query.side_effect = [
                    info_report(),
                    light_report(status=status_val, brightness=brightness),
                ]
                with patch("kobra_lan.light.MQTT", return_value=self.session):
                    result = set_light(self.cfg, target, self.state_dir)
                self.assertEqual(result["action"], target)
                self.assertEqual(result["status"], expected_status)
                self.assertEqual(result["light_state"], target)
                self.client.set_light_once.assert_not_called()

    def test_post_ack_unconfirmed_returns_honest_status_without_retrying(self):
        self.client.query.side_effect = [
            info_report(),
            light_report(status=0, brightness=0),
            *[light_report(status=0, brightness=0) for _ in range(5)],
        ]
        self.client.set_light_once.return_value = {"code": 0, "msgid": "mid-unconfirmed"}
        with patch("kobra_lan.light.MQTT", return_value=self.session), \
                patch("kobra_lan.light.time.sleep") as sleep_mock:
            result = set_light(self.cfg, "on", self.state_dir)
        self.client.set_light_once.assert_called_once_with(1, 100, light_type=3)
        self.assertEqual(sleep_mock.call_count, 4)
        self.assertEqual(result["status"], "light_acknowledged_unconfirmed")
        self.assertEqual(result["light_state"], "off")
        self.assertEqual(result["ack"], {"code": 0, "msgid": "mid-unconfirmed"})

    def test_preflight_refusals_never_publish(self):
        cases = (
            ("unqualified_firmware", [info_report(version="2.0.2.3")]),
            ("missing_chamber_light", [info_report(), light_report(lights=[])]),
            ("malformed_light_report", [info_report(), {"code": 200, "data": {"lights": None}}]),
        )
        for label, responses in cases:
            with self.subTest(case=label):
                self.client.reset_mock()
                self.client.query.side_effect = responses
                with patch("kobra_lan.light.MQTT", return_value=self.session):
                    with self.assertRaises(ProtocolError) as ctx:
                        set_light(self.cfg, "on", self.state_dir)
                self.assertEqual(getattr(ctx.exception, "exit_code", 2), 2)
                self.client.set_light_once.assert_not_called()

    def test_rejection_timeout_disconnect_and_interrupt_raise_typed_uncertainty_without_retry(self):
        cases = (
            ("rejected_ack", MQTTFailure("light", "light_rejected", "Light control was rejected; do not retry automatically", 2), None, 2, "light_rejected"),
            ("malformed_ack_json", ProtocolError("Malformed MQTT light response"), None, 3, "light_uncertain_no_retry"),
            ("timeout_on_ack", MQTTFailure("light", "timeout", "MQTT response timeout", 3), None, 3, "light_uncertain_no_retry"),
            ("closed_on_ack", MQTTClosed("light", "protocol_rejected", "MQTT connection closed"), None, 3, "light_uncertain_no_retry"),
            ("interrupt_on_ack", KeyboardInterrupt(), None, 130, "light_uncertain_no_retry"),
            ("timeout_after_ack", {"code": 0, "msgid": "mid-2"}, MQTTFailure("status", "timeout", "timeout", 3), 3, "light_uncertain_no_retry"),
            ("malformed_report_after_ack", {"code": 0, "msgid": "mid-4"}, {"code": 200, "data": {"lights": None}}, 3, "light_uncertain_no_retry"),
            ("interrupt_after_ack", {"code": 0, "msgid": "mid-3"}, KeyboardInterrupt(), 130, "light_uncertain_no_retry"),
        )
        for label, set_outcome, poll_error, expected_exit, expected_status in cases:
            with self.subTest(case=label):
                self.client.reset_mock()
                if isinstance(set_outcome, BaseException):
                    self.client.query.side_effect = [info_report(), light_report(status=0, brightness=0)]
                    self.client.set_light_once.side_effect = set_outcome
                else:
                    self.client.query.side_effect = [info_report(), light_report(status=0, brightness=0), poll_error]
                    self.client.set_light_once.side_effect = None
                    self.client.set_light_once.return_value = set_outcome
                with patch("kobra_lan.light.MQTT", return_value=self.session):
                    with self.assertRaises(LightUncertain) as ctx:
                        set_light(self.cfg, "on", self.state_dir)
                self.assertEqual(ctx.exception.exit_code, expected_exit)
                self.assertEqual(ctx.exception.result["status"], expected_status)
                self.assertEqual(ctx.exception.result["action"], "on")
                if not isinstance(set_outcome, BaseException):
                    self.assertEqual(ctx.exception.result["ack"], set_outcome)
                self.client.set_light_once.assert_called_once()

    def test_set_light_enforces_shared_device_lock(self):
        device_digest = hashlib.sha256(self.cfg.printer_id.encode()).hexdigest()
        device_dir = self.state_dir / device_digest[:16]
        with device_lock(device_dir):
            with patch("kobra_lan.light.MQTT") as mqtt_cls:
                with self.assertRaises(ProtocolError):
                    set_light(self.cfg, "on", self.state_dir)
        mqtt_cls.assert_not_called()

    def test_experimental_readonly_light_status_and_blocked_toggle(self):
        exp_cfg = qualified_config()
        exp_cfg.type_id = 20025
        exp_cfg.printer_id = "SyntheticS1"
        exp_cfg.qualification_tier = "experimental_readonly"

        s1_info = {"code": 200, "data": {
            "model": "Anycubic Kobra S1",
            "version": "2.5.3.1",
            "state": "free",
            "deviceId": "SyntheticS1",
            "modelId": 20025,
        }}

        # 1. Preferred channel type=1 succeeds with hardware_light_validated=False.
        self.client.reset_mock()
        self.client.query.side_effect = [
            s1_info,
            light_report(lights=[{"type": 1, "status": 1, "brightness": 100}, {"type": 2, "status": 0, "brightness": 0}]),
        ]
        with patch("kobra_lan.light.MQTT", return_value=self.session):
            result = light_status(exp_cfg)
        self.assertEqual(result["qualification_tier"], "experimental_readonly")
        self.assertTrue(result["light_present"])
        self.assertEqual(result["light_state"], "on")
        self.assertEqual(result["brightness"], 100)
        self.assertEqual(result["light_type"], 1)
        self.assertFalse(result["hardware_light_validated"])

        # 2. Single-channel read-only fallback surfaces another valid type (e.g. type=2) when only one entry exists.
        self.client.reset_mock()
        self.client.query.side_effect = [
            s1_info,
            light_report(lights=[{"type": 2, "status": 1, "brightness": 75}]),
        ]
        with patch("kobra_lan.light.MQTT", return_value=self.session):
            fallback = light_status(exp_cfg)
        self.assertTrue(fallback["light_present"])
        self.assertEqual(fallback["light_type"], 2)
        self.assertEqual(fallback["brightness"], 75)
        self.assertFalse(fallback["hardware_light_validated"])

        # 3. Multiple non-preferred entries do not guess; reports present=False cleanly.
        self.client.reset_mock()
        self.client.query.side_effect = [
            s1_info,
            light_report(lights=[{"type": 2, "status": 1, "brightness": 75}, {"type": 4, "status": 0, "brightness": 0}]),
        ]
        with patch("kobra_lan.light.MQTT", return_value=self.session):
            ambiguous = light_status(exp_cfg)
        self.assertFalse(ambiguous["light_present"])
        self.assertIsNone(ambiguous["light_type"])

        # 4. light on and light off fail with ProtocolError BEFORE locking or opening MQTT.
        for action in ("on", "off"):
            with self.subTest(action=action), \
                    patch("kobra_lan.light.device_lock") as lock_fn, \
                    patch("kobra_lan.light.MQTT") as mqtt_cls:
                with self.assertRaisesRegex(ProtocolError, "qualified hardware"):
                    set_light(exp_cfg, action, self.state_dir)
                lock_fn.assert_not_called()
                mqtt_cls.assert_not_called()


if __name__ == "__main__":
    unittest.main()
