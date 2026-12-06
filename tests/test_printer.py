"""Offline unit tests for enriched sanitized status telemetry in kobra_lan/printer.py."""
import contextlib
import io
import json
import unittest
from unittest.mock import Mock, patch

from kobra_lan.cli import main
from kobra_lan.config import ProtocolError
from kobra_lan.mqtt import MQTT, MQTTClosed, MQTTFailure
from kobra_lan.printer import (
    safe_file_details,
    sanitize_fans,
    sanitize_network,
    sanitize_peripherals,
    sanitize_print_speed,
    sanitize_storage,
    sanitize_temp,
    sanitized,
    snapshot,
)
from test_client import config


def active_info_payload():
    return {
        "printerName": "Anycubic Kobra X",
        "model": "Anycubic Kobra X",
        "version": "2.0.2.2",
        "state": "busy",
        "fan_speed_pct": 80,
        "aux_fan_speed_pct": 40,
        "print_speed_mode": 2,
        "storage_total": 4096,
        "storage_used": 1024.5,
        "wifi_signal": -58,
        "temp": {
            "curr_nozzle_temp": 220,
            "target_nozzle_temp": 220,
            "curr_hotbed_temp": 60,
            "target_hotbed_temp": 60,
        },
        "urls": {
            "fileUploadurl": "http://192.0.2.10:18910/gcode_upload?s=SECRET_UPLOAD",
            "rtspUrl": "http://192.0.2.10:18088/live/SECRET_STREAM",
        },
        "project": {
            "filename": "benchy.gcode",
            "state": "printing",
            "progress": 42,
            "curr_layer": 50,
            "total_layers": 120,
            "remain_time": 18,
            "print_time": 14,
            "supplies_usage": 12.75,
            "task_id": "-1",
            "file_root_path": "/data/secret/path",
        },
        "last_project": {
            "filename": "",
            "state": "",
            "progress": 0,
            "curr_layer": 0,
            "total_layers": 0,
            "remain_time": 0,
            "print_time": 0,
            "supplies_usage": 0.0,
            "task_id": 0,
        },
    }


def idle_info_payload():
    return {
        "printerName": "Anycubic Kobra X",
        "model": "Anycubic Kobra X",
        "version": "2.0.2.2",
        "state": "free",
        "fan_speed_pct": 0,
        "aux_fan_speed_pct": 0,
        "print_speed_mode": 2,
        "temp": {
            "curr_nozzle_temp": 31,
            "target_nozzle_temp": 0,
            "curr_hotbed_temp": 28,
            "target_hotbed_temp": 0,
        },
        "project": None,
        "last_project": {},
    }


class PrinterTelemetryTests(unittest.TestCase):
    def setUp(self):
        self.cfg = config()
        self.client = Mock(spec=MQTT)
        self.session = Mock()
        self.session.__enter__ = Mock(return_value=self.client)
        self.session.__exit__ = Mock(return_value=False)
        self.identity = {
            "deviceName": "Anycubic Kobra X",
            "modelName": "Anycubic Kobra X",
            "modelId": "20030",
        }

    def test_snapshot_active_print_surfaces_allowlisted_telemetry_and_hides_secrets(self):
        self.client.query.side_effect = [
            {"code": 200, "data": active_info_payload()},
            {"code": 200, "data": {"lights": [{"type": 3, "status": 1, "brightness": 100}]}},
            {
                "code": 200,
                "data": {
                    "camera": 1,
                    "multiColorBox": 1,
                    "udisk": 0,
                    "mount_path": "/data/timelapse",
                    "usb_path": "/mnt/usb0",
                    "ret_code": 0,
                },
            },
        ]
        with patch("kobra_lan.printer.MQTT", return_value=self.session) as mqtt_cls, \
                patch("kobra_lan.printer.public_info", return_value=self.identity):
            result = snapshot(self.cfg)
        mqtt_cls.assert_called_once_with(self.cfg)
        self.assertEqual(result["identity"], self.identity)
        self.assertEqual(result["info"]["state"], "busy")
        self.assertEqual(result["fans"], {"part_pct": 80, "aux_pct": 40})
        self.assertEqual(result["print_speed"], {"mode": 2, "label": "standard"})
        self.assertEqual(result["light"], {"present": True, "state": "on", "brightness": 100, "light_type": 3})
        self.assertEqual(
            result["peripherals"],
            {"camera_present": True, "multi_color_box_present": True, "usb_disk_present": False},
        )
        self.assertEqual(result["storage"], {"total_mb": 4096, "used_mb": 1024.5})
        self.assertEqual(result["network"], {"wifi_signal_dbm": -58})
        self.assertEqual(result["print"]["remain_time"], 18)
        self.assertEqual(result["print"]["print_time"], 14)
        self.assertEqual(result["print"]["supplies_usage"], 12.75)
        serialized = json.dumps(result)
        for forbidden in ("SECRET_UPLOAD", "SECRET_STREAM", "/data/timelapse", "/mnt/usb0", "/data/secret/path"):
            self.assertNotIn(forbidden, serialized)

    def test_snapshot_idle_printer_preserves_null_print_and_idle_telemetry(self):
        self.client.query.side_effect = [
            {"code": 200, "data": idle_info_payload()},
            {"code": 200, "data": {"lights": [{"type": 3, "status": 0, "brightness": 0}]}},
            {"code": 200, "data": {"camera": 1, "multiColorBox": 1, "udisk": 1}},
        ]
        with patch("kobra_lan.printer.MQTT", return_value=self.session), \
                patch("kobra_lan.printer.public_info", return_value=self.identity):
            result = snapshot(self.cfg)
        self.assertIsNone(result["print"])
        self.assertEqual(result["last_print"], {})
        self.assertEqual(result["fans"], {"part_pct": 0, "aux_pct": 0})
        self.assertEqual(result["print_speed"], {"mode": 2, "label": "standard"})
        self.assertEqual(result["light"], {"present": True, "state": "off", "brightness": 0, "light_type": 3})
        self.assertEqual(
            result["peripherals"],
            {"camera_present": True, "multi_color_box_present": True, "usb_disk_present": True},
        )
        self.assertEqual(result["storage"], {"total_mb": None, "used_mb": None})
        self.assertEqual(result["network"], {"wifi_signal_dbm": None})
        self.assertEqual(self.client.query.call_count, 3)

    def test_snapshot_secondary_queries_degrade_safely_without_breaking_status(self):
        # Light query rejected, peripherie still queried and succeeds.
        self.client.query.side_effect = [
            {"code": 200, "data": idle_info_payload()},
            ProtocolError("MQTT query rejected"),
            {"code": 200, "data": {"camera": 1, "multiColorBox": 0, "udisk": 0}},
        ]
        with patch("kobra_lan.printer.MQTT", return_value=self.session), \
                patch("kobra_lan.printer.public_info", return_value=self.identity):
            result = snapshot(self.cfg)
        self.assertEqual(result["light"], {"present": None, "state": "unknown", "brightness": None, "light_type": None})
        self.assertEqual(
            result["peripherals"],
            {"camera_present": True, "multi_color_box_present": False, "usb_disk_present": False},
        )

        # Transport timeout or close on light skips peripherie to avoid stalling status.
        for err in (
            MQTTFailure("status", "timeout", "MQTT response timeout", 3),
            MQTTClosed("status", "protocol_rejected", "MQTT connection closed"),
        ):
            with self.subTest(err=type(err).__name__):
                self.client.reset_mock()
                self.client.query.side_effect = [{"code": 200, "data": idle_info_payload()}, err]
                with patch("kobra_lan.printer.MQTT", return_value=self.session), \
                        patch("kobra_lan.printer.public_info", return_value=self.identity):
                    result = snapshot(self.cfg)
                self.assertEqual(self.client.query.call_count, 2)
                self.assertEqual(
                    result["light"], {"present": None, "state": "unknown", "brightness": None, "light_type": None}
                )
                self.assertEqual(
                    result["peripherals"],
                    {"camera_present": None, "multi_color_box_present": None, "usb_disk_present": None},
                )

    def test_hostile_and_out_of_bounds_telemetry_values_are_rejected_or_sanitized(self):
        self.assertEqual(sanitize_fans({"fan_speed_pct": True, "aux_fan_speed_pct": 101}), {"part_pct": None, "aux_pct": None})
        self.assertEqual(sanitize_fans({"fan_speed_pct": -1, "aux_fan_speed_pct": "50"}), {"part_pct": None, "aux_pct": None})
        self.assertEqual(sanitize_print_speed({"print_speed_mode": 1}), {"mode": 1, "label": "quiet"})
        self.assertEqual(sanitize_print_speed({"print_speed_mode": 3}), {"mode": 3, "label": "sport"})
        self.assertEqual(sanitize_print_speed({"print_speed_mode": 9}), {"mode": 9, "label": "other"})
        self.assertEqual(sanitize_print_speed({"print_speed_mode": True}), {"mode": None, "label": None})
        self.assertEqual(sanitize_print_speed({"print_speed_mode": -1}), {"mode": None, "label": None})
        self.assertEqual(
            sanitize_peripherals({"camera": True, "multiColorBox": 2, "udisk": "1", "mount_path": "/secret"}),
            {"camera_present": None, "multi_color_box_present": None, "usb_disk_present": None},
        )
        self.assertEqual(sanitize_storage({"storage_total": 4096, "storage_used": 512.25}),
                         {"total_mb": 4096, "used_mb": 512.25})
        self.assertEqual(sanitize_storage({"storage_total": 0, "storage_used": 0.0}),
                         {"total_mb": 0, "used_mb": 0.0})
        for bad_storage in (
            None,
            "not-a-dict",
            {"storage_total": True, "storage_used": False},
            {"storage_total": -1, "storage_used": -0.5},
            {"storage_total": float("nan"), "storage_used": float("inf")},
            {"storage_total": 10_000_001, "storage_used": "500"},
        ):
            with self.subTest(bad_storage=bad_storage):
                self.assertEqual(sanitize_storage(bad_storage), {"total_mb": None, "used_mb": None})
        self.assertEqual(sanitize_network({"wifi_signal": -120}), {"wifi_signal_dbm": -120})
        self.assertEqual(sanitize_network({"wifi_signal": 0}), {"wifi_signal_dbm": 0})
        self.assertEqual(sanitize_network({"wifi_signal": -62}), {"wifi_signal_dbm": -62})
        for bad_net in (
            None,
            "not-a-dict",
            {"wifi_signal": True},
            {"wifi_signal": False},
            {"wifi_signal": -121},
            {"wifi_signal": 1},
            {"wifi_signal": -55.5},
            {"wifi_signal": "-55"},
        ):
            with self.subTest(bad_net=bad_net):
                self.assertEqual(sanitize_network(bad_net), {"wifi_signal_dbm": None})
        self.assertEqual(
            sanitize_temp({
                "curr_nozzle_temp": True,
                "target_nozzle_temp": float("nan"),
                "curr_hotbed_temp": 60,
                "target_hotbed_temp": 999,
                "extra": "https://example.test/?token=SECRET",
            }),
            {"curr_hotbed_temp": 60},
        )
        hostile_project = {
            "filename": "\x1b[31mhttps://example.test/?token=SECRET_TOKEN",
            "progress": True,
            "curr_layer": -1,
            "total_layers": "100",
            "remain_time": True,
            "print_time": -5,
            "supplies_usage": float("inf"),
            "task_id": "https://evil.test/?token=SECRET",
            "unknown_secret": "SECRET_RAW",
        }
        cleaned = sanitized(hostile_project)
        self.assertNotIn("progress", cleaned)
        self.assertNotIn("curr_layer", cleaned)
        self.assertNotIn("total_layers", cleaned)
        self.assertNotIn("remain_time", cleaned)
        self.assertNotIn("print_time", cleaned)
        self.assertNotIn("supplies_usage", cleaned)
        self.assertNotIn("task_id", cleaned)
        self.assertNotIn("unknown_secret", cleaned)
        self.assertNotIn("filename", cleaned)
        for path_name in ("/data/private/jobs/sample.gcode", "C:\\private\\sample.gcode", "../escape.gcode"):
            with self.subTest(path_name=path_name):
                self.assertNotIn("filename", sanitized({"filename": path_name}))
        self.assertEqual(sanitized({"filename": "sample.gcode"})["filename"], "sample.gcode")
        self.assertEqual(sanitized({"filename": ""})["filename"], "")

    def test_status_cli_renders_enriched_telemetry_equivalently_in_text_and_json(self):
        self.client.query.side_effect = [
            {"code": 200, "data": active_info_payload()},
            {"code": 200, "data": {"lights": [{"type": 3, "status": 1, "brightness": 100}]}},
            {"code": 200, "data": {"camera": 1, "multiColorBox": 1, "udisk": 0}},
        ]
        with patch("kobra_lan.printer.MQTT", return_value=self.session), \
                patch("kobra_lan.printer.public_info", return_value=self.identity):
            snap = snapshot(self.cfg)

        for mode in ([], ["--json"]):
            out, err = io.StringIO(), io.StringIO()
            with patch("kobra_lan.cli.Registry") as registry, \
                    patch("kobra_lan.cli.snapshot", return_value=snap), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                registry.return_value.access.return_value.__enter__.return_value = (self.cfg, {})
                self.assertEqual(main([*mode, "status"]), 0)
            self.assertEqual(err.getvalue(), "")
            if mode:
                envelope = json.loads(out.getvalue())
                self.assertTrue(envelope["ok"])
                self.assertEqual(envelope["schema_version"], 1)
                self.assertEqual(envelope["result"]["fans"], {"part_pct": 80, "aux_pct": 40})
                self.assertEqual(envelope["result"]["print_speed"], {"mode": 2, "label": "standard"})
                self.assertEqual(envelope["result"]["light"]["state"], "on")
                self.assertEqual(envelope["result"]["peripherals"]["usb_disk_present"], False)
                self.assertEqual(envelope["result"]["storage"], {"total_mb": 4096, "used_mb": 1024.5})
                self.assertEqual(envelope["result"]["network"], {"wifi_signal_dbm": -58})
                self.assertEqual(envelope["result"]["print"]["remain_time"], 18)
            else:
                text = out.getvalue()
                self.assertIn("Part pct: 80", text)
                self.assertIn("Label: standard", text)
                self.assertIn("Remain time: 18", text)
                self.assertIn("Usb disk present: no", text)
                self.assertIn("Total mb: 4096", text)
                self.assertIn("Wifi signal dbm: -58", text)

    def test_safe_file_details_reports_preview_presence_without_base64_leak(self):
        secret_png = "iVBORw0KGgoAAAANSUhEUg_SECRET_PNG"
        secret_thumb = "iVBORw0KGgoAAAANSUhEUg_SECRET_THUMB"
        cleaned = safe_file_details({
            "filename": "benchy.gcode",
            "file_details": {
                "file_size": 12345,
                "layer_count": 100,
                "printer_model": "Anycubic Kobra X",
                "png_image": secret_png,
                "thumbnail": secret_thumb,
                "svg_image": "<svg>SECRET_SVG</svg>",
            },
        })
        self.assertEqual(cleaned["filename"], "benchy.gcode")
        self.assertEqual(cleaned["file_size"], 12345)
        self.assertEqual(cleaned["previews"], {"preview_present": True, "thumbnail_present": True})
        serialized = json.dumps(cleaned)
        for forbidden in (secret_png, secret_thumb, "SECRET_SVG", "png_image", "thumbnail\"", "svg_image"):
            self.assertNotIn(forbidden, serialized)

        empty = safe_file_details({
            "filename": "plain.gcode",
            "file_details": {"png_image": "   ", "thumbnail": "", "file_size": 50},
        })
        self.assertEqual(empty["previews"], {"preview_present": False, "thumbnail_present": False})

        mixed = safe_file_details({
            "filename": "half.gcode",
            "file_details": {"png_image": None, "thumbnail": 12345},
        })
        self.assertEqual(mixed["previews"], {"preview_present": False, "thumbnail_present": False})

    def test_snapshot_honors_experimental_model_chamber_light_and_single_fallback(self):
        exp_cfg = config()
        exp_cfg.type_id = 20025
        exp_cfg.printer_id = "SyntheticS1"
        exp_cfg.qualification_tier = "experimental_readonly"

        s1_info = {
            "printerName": "Anycubic Kobra S1",
            "model": "Anycubic Kobra S1",
            "version": "2.5.3.1",
            "state": "free",
            "project": None,
            "last_project": {},
        }
        s1_identity = {"deviceName": "Anycubic Kobra S1", "modelName": "Anycubic Kobra S1", "modelId": "20025"}

        # Preferred type=1 on Kobra S1.
        self.client.query.side_effect = [
            {"code": 200, "data": s1_info},
            {"code": 200, "data": {"lights": [{"type": 1, "status": 1, "brightness": 100}]}},
            {"code": 200, "data": {"camera": 1, "multiColorBox": 1, "udisk": 0}},
        ]
        with patch("kobra_lan.printer.MQTT", return_value=self.session), \
                patch("kobra_lan.printer.public_info", return_value=s1_identity):
            result = snapshot(exp_cfg)
        self.assertEqual(result["qualification_tier"], "experimental_readonly")
        self.assertEqual(result["light"], {"present": True, "state": "on", "brightness": 100, "light_type": 1})

        # Single-channel read-only fallback on Kobra S1 when firmware uses type=2.
        self.client.query.side_effect = [
            {"code": 200, "data": s1_info},
            {"code": 200, "data": {"lights": [{"type": 2, "status": 0, "brightness": 0}]}},
            {"code": 200, "data": {"camera": 1, "multiColorBox": 0, "udisk": 0}},
        ]
        with patch("kobra_lan.printer.MQTT", return_value=self.session), \
                patch("kobra_lan.printer.public_info", return_value=s1_identity):
            fallback = snapshot(exp_cfg)
        self.assertEqual(fallback["light"], {"present": True, "state": "off", "brightness": 0, "light_type": 2})

        # Contradicting model, modelId, or deviceId on experimental_readonly profile raises ProtocolError before optional telemetry.
        for bad_override in (
            {"model": "Anycubic Kobra 3"},
            {"modelId": 20024},
            {"deviceId": "OtherDevice"},
        ):
            with self.subTest(bad_override=bad_override):
                self.client.reset_mock()
                self.client.query.side_effect = [{"code": 200, "data": {**s1_info, **bad_override}}]
                with patch("kobra_lan.printer.MQTT", return_value=self.session), \
                        patch("kobra_lan.printer.public_info") as pub_info:
                    with self.assertRaises(ProtocolError):
                        snapshot(exp_cfg)
                pub_info.assert_not_called()
                self.assertEqual(self.client.query.call_count, 1)


if __name__ == "__main__":
    unittest.main()
