"""Offline checks for the public command tree and presentation boundary."""
import contextlib
import io
import unittest
from unittest.mock import patch

from kobra_lan.cli import ArgumentFailure, build_parser, main


class CommandTreeTests(unittest.TestCase):
    def test_print_plan_and_start_help_expose_only_slot_map(self):
        for command in ("plan", "start"):
            out = io.StringIO()
            with self.subTest(command=command), contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as caught:
                main(["print", command, "--help"])
            self.assertEqual(caught.exception.code, 0)
            self.assertIn("--slot-map PAINT_INDEX=SLOT", out.getvalue())
            self.assertNotIn("--slot", out.getvalue().split())

    def test_every_leaf_has_help_without_operations(self):
        leaves = [("printer", c) for c in ("discover", "pair", "list", "info", "use", "remove")]
        leaves += [("slots", "list")]
        leaves += [("light", c) for c in ("status", "on", "off")]
        leaves += [("camera", c) for c in ("status", "snapshot", "pipe")]
        leaves += [("files", c) for c in ("list", "info", "preview", "upload", "delete")]
        leaves += [("gcode", "inspect"), ("print", "plan"), ("print", "start"), ("print", "watch"),
                   ("print", "pause"), ("print", "resume"), ("print", "cancel")]
        leaves += [("jobs", "list"), ("jobs", "info")]
        leaves += [(c,) for c in ("status", "doctor", "completion")]
        for leaf in leaves:
            with self.subTest(leaf=leaf), patch("kobra_lan.cli.Registry") as registry:
                with contextlib.redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as exit:
                    main([*leaf, "--help"])
                self.assertEqual(exit.exception.code, 0)
                registry.assert_not_called()

    def test_removed_commands_and_missing_groups_fail_before_access(self):
        for argv in (["file", "x"], ["upload", "x"], ["inspect", "x"], ["start", "x"],
                     ["slots"], ["light"], ["camera"], ["files"], ["printer"], ["gcode"], ["print"], ["jobs"],
                     ["status", "--printer", "bench"], ["--print", "bench", "status"]):
            with self.subTest(argv=argv), patch("kobra_lan.cli.Registry") as registry:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(main(argv), 2)
                registry.assert_not_called()

    def test_root_options_before_commands(self):
        args = build_parser().parse_args(["--printer", "bench", "--state-dir", "state", "files", "list"])
        self.assertEqual(args.selected_printer, "bench")
        self.assertEqual(str(args.state_dir), "state")
        self.assertEqual(args.files_command, "list")

    def test_execution_options_cannot_be_abbreviated(self):
        parser = build_parser()
        for argv in (["files", "upload", "a.gcode", "--sha256", "0" * 64, "--exec"],
                     ["files", "upload", "a.gcode", "--execute", "--sha", "0" * 64],
                     ["files", "delete", "a.gcode", "--exec"],
                     ["print", "pause", "--exec"],
                     ["print", "cancel", "--execute", "--file", "a.gcode"]):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(ArgumentFailure):
                parser.parse_args(argv)

    def test_delete_help_exposes_idle_requirement_preservation_and_uncertainty(self):
        for argv, phrases in (
            (["files"], ("preview", "delete", "read-only", "idle printer", "--execute")),
            (["files", "preview"], ("Read-only", "--active", "--kind", "--output PATH", "--overwrite",
                                    "no external image binaries",
                                    "hardware_preview_validated: true on 2.0.2.8, 2.0.3.0; false on 2.0.2.2")),
            (["files", "delete"], ("idle printer", "no active job", "local receipts and markers",
                                   "files list", "Do not resend blindly", "hardware_delete_validated: true", "--execute")),
            (["camera"], ("status", "snapshot", "pipe", "startCapture", "--no-start-capture")),
            (["light"], ("status", "on", "off", "read-only", "reversible", "--execute")),
            (["light", "status"], ("Read-only", "light/query", "hardware_light_validated: true on 2.0.2.8; false on 2.0.2.2, 2.0.3.0")),
            (["light", "on"], ("reversible", "Omits --execute", "hardware_light_validated: true on 2.0.2.8; false on 2.0.2.2, 2.0.3.0")),
            (["light", "off"], ("reversible", "Omits --execute", "hardware_light_validated: true on 2.0.2.8; false on 2.0.2.2, 2.0.3.0")),
            (["camera", "status"], ("Read-only", "18088", "hardware_camera_validated: true")),
            (["camera", "snapshot"], ("--output PATH", "--timeout SECONDS", "--overwrite", "--no-start-capture", "ffmpeg")),
            (["camera", "pipe"], ("--timeout SECONDS", "--max-bytes BYTES", "--no-start-capture", "--json")),
            (["printer"], ("discover", "pair", "list", "info", "use", "remove", "read-only")),
            (["printer", "discover"], ("ac:3dprinter:fdm", "--timeout SECONDS", "--interface IPv4",
                                       "unauthenticated", "hardware_discovery_validated: true", "printer pair")),
            (["print", "watch"], ("--timeout SECONDS", "--quiet", "stderr")),
        ):
            with self.subTest(argv=argv), patch("kobra_lan.cli.Registry") as registry:
                out = io.StringIO()
                with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as caught:
                    main([*argv, "--help"])
                self.assertEqual(caught.exception.code, 0)
                normalized = " ".join(out.getvalue().split())
                for phrase in phrases:
                    self.assertIn(phrase, normalized)
                registry.assert_not_called()


class OutputTests(unittest.TestCase):
    def test_both_formats_keep_safe_partial_evidence_and_empty_results(self):
        import json
        from kobra_lan.cli_output import emit
        result = {"records": [], "missing": None, "default": None, "experimental": True,
                  "status": "start_uncertain_no_retry", "sha256": "a" * 64,
                  "remote_byte_hash_verified": False,
                  "checks": [{"stage": "tls_pin", "status": "failed"}]}
        for mode in (False, True):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                emit(mode, result, code="diagnostic_failed", message="Inspect checks")
            text = out.getvalue()
            self.assertIn("a" * 64, text)
            self.assertIn("start_uncertain_no_retry", text)
            self.assertIn("tls_pin", text)
            if mode:
                report = json.loads(text)
                self.assertEqual(report["schema_version"], 1)
                self.assertFalse(report["ok"])
                self.assertEqual({k: v for k, v in report["result"].items() if k != "qualification"}, result)
            else:
                self.assertIn("Records: none", text)
                self.assertIn("Missing: unknown", text)
                self.assertIn("Default: none", text)
                self.assertIn("firmware 2.0.2.2", text)

    def test_success_and_failures_exit_in_both_formats(self):
        import json
        from kobra_lan.config import ProtocolError
        from kobra_lan.mqtt import MQTTFailure
        for mode in ([], ["--json"]):
            for effect, expected in ((None, 0), (ProtocolError("Validation failed"), 2),
                                     (OSError("private contents"), 3),
                                     (MQTTFailure("status", "timeout", "MQTT response timeout", 3), 3)):
                out, err = io.StringIO(), io.StringIO()
                with patch("kobra_lan.cli.Registry") as registry, patch("kobra_lan.cli.snapshot") as snapshot:
                    registry.return_value.access.return_value.__enter__.return_value = (object(), {})
                    snapshot.return_value = {"state": "free"}
                    snapshot.side_effect = effect
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        self.assertEqual(main([*mode, "status"]), expected)
                    snapshot.assert_called_once()
                self.assertEqual(err.getvalue(), "")
                self.assertNotIn("private contents", out.getvalue())
                if mode:
                    report = json.loads(out.getvalue())
                    self.assertEqual(report["ok"], expected == 0)
                    self.assertEqual(report["schema_version"], 1)
                else:
                    self.assertIn("Qualified:", out.getvalue())

    def test_device_terminal_controls_and_urls_are_not_rendered(self):
        from kobra_lan.cli_output import emit
        for mode in (False, True):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                emit(mode, {"printerName": "\x1b[31mhttps://example.test/?token=synthetic-secret"})
            self.assertNotIn("synthetic-secret", out.getvalue())
            self.assertNotIn("\x1b", out.getvalue())


class SafeArgumentTests(unittest.TestCase):
    def test_hostile_inputs_never_echo_or_open_access(self):
        import json
        secret = "https://example.test/?token=SYNTHETIC_PRIVATE\x1b[31m"
        cases = [[secret], ["slots", secret], ["light", secret], ["light", "on", "--execute"],
                 ["light", "status", secret], ["camera", secret], ["files", secret], ["printer", "pair"],
                 ["printer", "discover", "--timeout", "0"],
                 ["printer", "discover", "--timeout", "16"],
                 ["printer", "discover", "--timeout", secret],
                 ["printer", "discover", "--interface", secret],
                 ["printer", "discover", "--interface", "not-an-ip"],
                 ["printer", "discover", "--interface", "192.0.2.010"],
                 ["printer", "discover", secret],
                 ["camera", "snapshot"],
                 ["camera", "snapshot", "--output", "frame.bmp"],
                 ["camera", "snapshot", "--output", "frame.jpg", "--timeout", "0"],
                 ["camera", "snapshot", "--output", "frame.jpg", "--timeout", "61"],
                 ["camera", "snapshot", "--output", "frame.jpg", "--timeout", secret],
                 ["files", "preview"],
                 ["files", "preview", "--output", "out.png"],
                 ["files", "preview", "a.gcode", "--active", "--output", "out.png"],
                 ["files", "preview", "a.gcode", "--kind", secret, "--output", "out.png"],
                 ["files", "preview", "a.gcode", "--output", "out.jpg"],
                 ["files", "preview", secret, "--output", "out.png"],
                 ["files", "preview", "--active", "--output", "out.png", secret],
                 ["files", "upload", secret],
                 ["files", "upload", secret, "--execute", "--sha256", secret],
                 ["files", "delete", secret],
                 ["files", "delete", secret, "--execute"],
                 ["files", "delete", "../a.gcode", "--execute"],
                 ["files", "delete", "has\\separator", "--execute"],
                 ["files", "delete", "control\ncharacter", "--execute"],
                 ["files", "delete", "a" * 256, "--execute"],
                 ["files", "delete", "...", "--execute"],
                 ["files", "delete", "", "--execute"],
                 ["print", "start", secret, "--name", "a.gcode", "--slot-map", "0=1",
                  "--auto-leveling", "on", "--vibration-compensation", "off",
                  "--flow-calibration", "off", "--execute", "--plan-sha256", secret],
                 ["jobs", "list", "--kind", secret],
                 ["jobs", "list", "--limit", secret],
                 ["jobs", "list", "--limit", "0"],
                 ["jobs", "list", "--limit", "501"],
                 ["jobs", "info", secret],
                 ["print", "pause"],
                 ["print", "resume"],
                 ["print", "cancel"],
                 ["print", "pause", "--filename", secret],
                 ["print", "pause", "--execute", "--filename", secret],
                 ["print", "resume", "--execute", "--filename", ""],
                 ["print", "cancel", "--execute", "--filename", "../escape.gcode"]]
        for mode in ([], ["--json"]):
            for case in cases:
                with self.subTest(case=case, mode=mode), patch("kobra_lan.cli.Registry") as registry:
                    out, err = io.StringIO(), io.StringIO()
                    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        self.assertEqual(main([*mode, *case]), 2)
                    registry.assert_not_called()
                    self.assertNotIn("SYNTHETIC_PRIVATE", out.getvalue() + err.getvalue())
                    self.assertEqual(err.getvalue(), "")
                    if mode:
                        self.assertEqual(json.loads(out.getvalue())["error"]["code"], "invalid_arguments")

    def test_root_json_does_not_consume_option_values_or_operands(self):
        from kobra_lan.cli import root_json
        self.assertFalse(root_json(["--config", "--json", "status"]))
        self.assertFalse(root_json(["files", "info", "--json"]))
        self.assertTrue(root_json(["--config=unused", "--printer", "bench", "--json", "unknown"]))

    def test_invalid_slot_mapping_never_echoes_or_opens_access(self):
        import json
        secret = "https://example.test/?token=SYNTHETIC_SLOT_VALUE\x1b[31m"
        cases = [[], ["--slot", secret], ["--slot-map", "0=1", "--slot", secret],
                 ["--slot-map", "0=1", "--slot-map", "00=2"], ["--slot-map"]]
        cases += [["--slot-map", value] for value in
                  (secret, "0=" + secret, "missing", "x=1", "0=x", "1=5", "1=01", "-1=2",
                   "1=2\n", "1 =2", "+1=2", "１=2", "1=２")]
        common = ["a.gcode", "--name", "a.gcode", "--auto-leveling", "on",
                  "--vibration-compensation", "off", "--flow-calibration", "off"]
        for command in ("plan", "start"):
            execution = ["--execute", "--plan-sha256", "a" * 64] if command == "start" else []
            for mode in ([], ["--json"]):
                for case in cases:
                    out, err = io.StringIO(), io.StringIO()
                    with self.subTest(command=command, mode=mode, case=case), \
                            patch("kobra_lan.cli.Registry") as registry, contextlib.redirect_stdout(out), \
                            contextlib.redirect_stderr(err):
                        self.assertEqual(main([*mode, "print", command, *common, *execution, *case]), 2)
                        registry.assert_not_called()
                        self.assertEqual(err.getvalue(), "")
                        rendered = out.getvalue()
                        self.assertNotIn("SYNTHETIC_SLOT_VALUE", rendered)
                        self.assertIn("--slot-map", rendered)
                        if mode:
                            report = json.loads(rendered)
                            self.assertEqual(set(report), {"schema_version", "ok", "error"})
                            self.assertEqual(report["schema_version"], 1)
                            self.assertFalse(report["ok"])
                            self.assertEqual(report["error"]["code"], "invalid_arguments")
                        else:
                            self.assertEqual(rendered.count("Error (invalid_arguments):"), 1)

    def test_missing_execution_controls_direct_to_review_commands(self):
        for mode in ([], ["--json"]):
            out = io.StringIO()
            with patch("kobra_lan.cli.Registry") as registry, contextlib.redirect_stdout(out):
                self.assertEqual(main([*mode, "files", "delete", "a.gcode"]), 2)
            self.assertIn("kobra-lan files list", out.getvalue())
            self.assertIn("--execute", out.getvalue())
            registry.assert_not_called()

        for argv, guidance in ((['files', 'upload', 'a.gcode'], 'gcode inspect'),
                               (['print', 'start', 'a.gcode'], 'print plan'),
                               (['print', 'pause'], '--execute'),
                               (['print', 'resume'], '--execute'),
                               (['print', 'cancel'], '--execute')):
            out = io.StringIO()
            with patch('kobra_lan.cli.Registry') as registry, contextlib.redirect_stdout(out):
                self.assertEqual(main(argv), 2)
            registry.assert_not_called()
            self.assertIn(guidance, out.getvalue())

    def test_print_control_outcomes_render_cleanly_in_text_and_json_modes(self):
        import json
        from kobra_lan.control import ControlUncertain
        confirmed = {
            "action": "pause",
            "wire_action": "pause",
            "device_digest": "a" * 64,
            "model": "Anycubic Kobra X",
            "firmware": "2.0.2.2",
            "status": "control_observed_paused",
            "dry_run": False,
            "experimental": True,
            "hardware_control_validated": True,
            "taskid": "-1",
            "before": {"state": "busy"},
            "before_project": {"state": "printing", "filename": "sample.gcode"},
            "ack": {"code": 0, "msgid": "mid-1"},
            "after": {"state": "busy"},
            "project": {"state": "paused", "filename": "sample.gcode"},
        }
        unconfirmed = {**confirmed, "status": "control_acknowledged_not_confirmed",
                       "project": {"state": "pausing", "filename": "sample.gcode"}}
        uncertain_io = {**confirmed, "status": "control_uncertain_no_retry"}
        cases = (
            (["print", "pause", "--execute"], confirmed, None, 0, None, "control_observed_paused"),
            (["print", "resume", "--execute", "--filename", "sample.gcode"], unconfirmed, None, 0, None,
             "control_acknowledged_not_confirmed"),
            (["print", "cancel", "--execute"], None, ControlUncertain(uncertain_io, exit_code=3), 3,
             "operation_failed", "control_uncertain_no_retry"),
            (["print", "cancel", "--execute"], None, ControlUncertain(uncertain_io, exit_code=2), 2,
             "validation_failed", "control_uncertain_no_retry"),
            (["print", "cancel", "--execute"], None, ControlUncertain(uncertain_io, exit_code=130), 130,
             "interrupted", "control_uncertain_no_retry"),
        )
        for argv, ret, exc, expected_exit, expected_code, expected_status in cases:
            for mode in ([], ["--json"]):
                with self.subTest(argv=argv, mode=mode, expected_status=expected_status):
                    out, err = io.StringIO(), io.StringIO()
                    with patch("kobra_lan.cli.Registry") as registry, \
                            patch("kobra_lan.cli.control_print", return_value=ret, side_effect=exc) as ctrl, \
                            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        registry.return_value.access.return_value.__enter__.return_value = (object(), {})
                        self.assertEqual(main([*mode, *argv]), expected_exit)
                    ctrl.assert_called_once()
                    self.assertEqual(err.getvalue(), "")
                    rendered = out.getvalue()
                    self.assertIn(expected_status, rendered)
                    if mode:
                        envelope = json.loads(rendered)
                        self.assertEqual(envelope["schema_version"], 1)
                        self.assertEqual(envelope["ok"], expected_exit == 0)
                        self.assertEqual(envelope["result"]["status"], expected_status)
                        self.assertTrue(envelope["result"]["experimental"])
                        self.assertTrue(envelope["result"]["hardware_control_validated"])
                        if expected_code is not None:
                            self.assertEqual(envelope["error"]["code"], expected_code)
                    else:
                        self.assertIn("Experimental: yes", rendered)
                        self.assertIn("Hardware control validated: yes", rendered)
                        if expected_code is not None:
                            self.assertIn(f"Error ({expected_code}):", rendered)


class CameraCliTests(unittest.TestCase):
    def test_camera_pipe_rejects_global_json_before_target_lookup(self):
        import json
        out, err = io.StringIO(), io.StringIO()
        with patch("kobra_lan.cli.Registry") as registry, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(main(["--json", "camera", "pipe"]), 2)
        registry.assert_not_called()
        self.assertEqual(err.getvalue(), "")
        envelope = json.loads(out.getvalue())
        self.assertEqual(envelope["schema_version"], 1)
        self.assertFalse(envelope["ok"])
        self.assertEqual(envelope["error"]["code"], "invalid_arguments")

    def test_camera_pipe_routes_errors_and_interrupt_to_stderr_only(self):
        from kobra_lan.camera import CameraOperationError

        # Bad args without --json -> stderr only, empty stdout, exit 2.
        out, err = io.StringIO(), io.StringIO()
        with patch("kobra_lan.cli.Registry") as registry, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            self.assertEqual(main(["camera", "pipe", "--timeout", "0"]), 2)
        registry.assert_not_called()
        self.assertEqual(out.getvalue(), "")
        self.assertIn("Error (invalid_arguments):", err.getvalue())

        # Operational error -> stderr only, empty stdout, exit 3.
        out, err = io.StringIO(), io.StringIO()
        out.buffer = io.BytesIO()
        with patch("kobra_lan.cli.Registry") as registry, \
                patch("kobra_lan.cli.camera_pipe", side_effect=CameraOperationError("stream unavailable")), \
                patch("kobra_lan.cli.sys.stdout", out), contextlib.redirect_stderr(err):
            registry.return_value.access.return_value.__enter__.return_value = (object(), {})
            self.assertEqual(main(["camera", "pipe"]), 3)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("Error (operation_failed): stream unavailable", err.getvalue())

        # KeyboardInterrupt -> stderr notice, exit 130.
        out, err = io.StringIO(), io.StringIO()
        out.buffer = io.BytesIO()
        with patch("kobra_lan.cli.Registry") as registry, \
                patch("kobra_lan.cli.camera_pipe", side_effect=KeyboardInterrupt()), \
                patch("kobra_lan.cli.sys.stdout", out), contextlib.redirect_stderr(err):
            registry.return_value.access.return_value.__enter__.return_value = (object(), {})
            self.assertEqual(main(["camera", "pipe"]), 130)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("interrupted", err.getvalue().lower())

        # Success / broken pipe -> exit 0, no text envelope on stdout.
        out, err = io.StringIO(), io.StringIO()
        out.buffer = io.BytesIO()
        with patch("kobra_lan.cli.Registry") as registry, \
                patch("kobra_lan.cli.camera_pipe", return_value={"bytes_written": 16, "broken_pipe": True}) as pipe_fn, \
                patch("kobra_lan.cli.sys.stdout", out), contextlib.redirect_stderr(err):
            registry.return_value.access.return_value.__enter__.return_value = (object(), {})
            self.assertEqual(main(["camera", "pipe", "--max-bytes", "65536", "--no-start-capture"]), 0)
        pipe_fn.assert_called_once()
        self.assertEqual(pipe_fn.call_args.kwargs["max_bytes"], 65536)
        self.assertFalse(pipe_fn.call_args.kwargs["allow_start_capture"])
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(err.getvalue(), "")

    def test_camera_status_and_snapshot_render_in_text_and_json_and_precheck_ffmpeg(self):
        import json
        import tempfile
        from pathlib import Path

        status_payload = {
            "device_digest": "a" * 64,
            "model": "Anycubic Kobra X",
            "firmware": "2.0.2.2",
            "printer_state": "free",
            "camera_present": True,
            "timelapse_supported": True,
            "stream_url_announced": True,
            "stream_protocol": "http-flv",
            "stream_port": 18088,
            "experimental": True,
            "hardware_camera_validated": True,
        }
        for mode in ([], ["--json"]):
            out, err = io.StringIO(), io.StringIO()
            with patch("kobra_lan.cli.Registry") as registry, \
                    patch("kobra_lan.cli.camera_status", return_value=status_payload) as status_fn, \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                registry.return_value.access.return_value.__enter__.return_value = (object(), {})
                self.assertEqual(main([*mode, "camera", "status"]), 0)
            status_fn.assert_called_once()
            self.assertEqual(err.getvalue(), "")
            if mode:
                report = json.loads(out.getvalue())
                self.assertTrue(report["ok"])
                self.assertEqual(report["result"]["stream_port"], 18088)
                self.assertTrue(report["result"]["hardware_camera_validated"])
            else:
                self.assertIn("Camera present: yes", out.getvalue())
                self.assertIn("Hardware camera validated: yes", out.getvalue())

        # Missing ffmpeg on camera snapshot exits 3 before Registry lookup.
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "bed.jpg"
            for mode in ([], ["--json"]):
                out, err = io.StringIO(), io.StringIO()
                with patch("kobra_lan.cli.Registry") as registry, \
                        patch("kobra_lan.camera.shutil.which", return_value=None), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(main([*mode, "camera", "snapshot", "--output", str(target)]), 3)
                registry.assert_not_called()
                self.assertEqual(err.getvalue(), "")
                if mode:
                    report = json.loads(out.getvalue())
                    self.assertEqual(report["error"]["code"], "operation_failed")
                    self.assertIn("ffmpeg", report["error"]["message"])
                else:
                    self.assertIn("Error (operation_failed):", out.getvalue())
                    self.assertIn("ffmpeg", out.getvalue())


class PrinterDiscoverCliTests(unittest.TestCase):
    def test_discover_rejects_global_target_selectors_before_network(self):
        import json
        for flag_args in (["--printer", "bench"], ["--config", "/tmp/unused.json"]):
            for mode in ([], ["--json"]):
                out, err = io.StringIO(), io.StringIO()
                with self.subTest(flag_args=flag_args, mode=mode), \
                        patch("kobra_lan.cli.Registry") as registry, \
                        patch("kobra_lan.cli.discover_printers") as discover_fn, \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    self.assertEqual(main([*mode, *flag_args, "printer", "discover"]), 2)
                registry.assert_not_called()
                discover_fn.assert_not_called()
                self.assertEqual(err.getvalue(), "")
                if mode:
                    report = json.loads(out.getvalue())
                    self.assertFalse(report["ok"])
                    self.assertEqual(report["error"]["code"], "validation_failed")
                else:
                    self.assertIn("Error (validation_failed):", out.getvalue())

    def test_discover_success_socket_error_and_interrupt_in_both_formats(self):
        import json
        from kobra_lan.discovery import DiscoveryError

        sample_result = {
            "protocol": "ssdp",
            "search_target": "ac:3dprinter:fdm",
            "timeout_seconds": 3,
            "interface": "192.0.2.5",
            "hardware_discovery_validated": True,
            "unauthenticated_lan_advertisement": True,
            "firmware_verified": False,
            "printers": [
                {
                    "host": "192.0.2.10",
                    "port": 18910,
                    "model_id": 20030,
                    "model_name": "Anycubic Kobra X",
                    "device_name": "Anycubic Kobra X",
                    "mac": "02:00:00:00:00:01",
                    "ctrl_type": "lan",
                    "qualified_model": True,
                    "firmware_verified": False,
                    "unauthenticated": True,
                }
            ],
            "limitations": ["Same-subnet multicast only."],
        }

        for mode in ([], ["--json"]):
            out, err = io.StringIO(), io.StringIO()
            with patch("kobra_lan.cli.Registry") as registry, \
                    patch("kobra_lan.cli.discover_printers", return_value=sample_result) as discover_fn, \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(
                    main([*mode, "printer", "discover", "--timeout", "3", "--interface", "192.0.2.5"]),
                    0,
                )
            registry.assert_not_called()
            discover_fn.assert_called_once_with(timeout=3, interface="192.0.2.5")
            self.assertEqual(err.getvalue(), "")
            if mode:
                report = json.loads(out.getvalue())
                self.assertTrue(report["ok"])
                self.assertEqual(report["result"]["printers"][0]["model_id"], 20030)
                self.assertTrue(report["result"]["hardware_discovery_validated"])
                self.assertFalse(report["result"]["firmware_verified"])
            else:
                self.assertIn("192.0.2.10", out.getvalue())
                self.assertIn("Hardware discovery validated: yes", out.getvalue())
                self.assertIn("Firmware verified: no", out.getvalue())

        # Socket error -> exit 3, operation_failed
        for mode in ([], ["--json"]):
            out, err = io.StringIO(), io.StringIO()
            with patch("kobra_lan.cli.Registry") as registry, \
                    patch("kobra_lan.cli.discover_printers", side_effect=DiscoveryError("Discovery: local UDP multicast socket operation failed")), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(main([*mode, "printer", "discover"]), 3)
            registry.assert_not_called()
            self.assertEqual(err.getvalue(), "")
            if mode:
                report = json.loads(out.getvalue())
                self.assertFalse(report["ok"])
                self.assertEqual(report["error"]["code"], "operation_failed")
            else:
                self.assertIn("Error (operation_failed):", out.getvalue())

        # KeyboardInterrupt -> exit 130, interrupted
        for mode in ([], ["--json"]):
            out, err = io.StringIO(), io.StringIO()
            with patch("kobra_lan.cli.Registry") as registry, \
                    patch("kobra_lan.cli.discover_printers", side_effect=KeyboardInterrupt()), \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                self.assertEqual(main([*mode, "printer", "discover"]), 130)
            registry.assert_not_called()
            self.assertEqual(err.getvalue(), "")
            if mode:
                report = json.loads(out.getvalue())
                self.assertFalse(report["ok"])
                self.assertEqual(report["error"]["code"], "interrupted")
            else:
                self.assertIn("Error (interrupted):", out.getvalue())

    def test_print_plan_renders_updated_hardware_start_validated_flag(self):
        import json
        fake_cfg = object()
        @contextlib.contextmanager
        def fake_access(_config, _name):
            yield fake_cfg, None

        for validated, expected_text in ((True, "Hardware start validated: yes"), (False, "Hardware start validated: no")):
            plan_result = {
                "file_sha256": "a" * 64,
                "device_digest": "b" * 64,
                "model": "Anycubic Kobra X",
                "firmware": "2.0.2.2",
                "payload": {
                    "filename": "chip.gcode",
                    "ams_settings": {"use_ams": True, "ams_box_mapping": []},
                    "task_settings": {"auto_leveling": 0, "vibration_compensation": 1, "flow_calibration": 0},
                },
                "plan_sha256": "c" * 64,
                "dry_run": True,
                "experimental": True,
                "hardware_start_validated": validated,
                "slot_mapping": [
                    {
                        "paint_index": 0,
                        "slot": 2,
                        "ams_index": 1,
                        "gcode_material_type": "PLA",
                        "gcode_color_hex": "#FF0000",
                        "slot_material_type": "PLA High Speed",
                        "slot_color_hex": "#009639",
                    }
                ],
                "multicolor": False,
                "upload_performed": False,
            }
            for mode in ([], ["--json"]):
                out, err = io.StringIO(), io.StringIO()
                with patch("kobra_lan.cli.Registry") as registry_cls, \
                        patch("kobra_lan.cli.start", return_value=plan_result), \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    registry_cls.return_value.access.side_effect = fake_access
                    rc = main([
                        *mode, "--printer", "bench", "print", "plan", "chip.gcode",
                        "--name", "chip.gcode", "--slot-map", "0=2", "--auto-leveling", "off",
                        "--vibration-compensation", "on", "--flow-calibration", "off",
                    ])
                self.assertEqual(rc, 0)
                self.assertEqual(err.getvalue(), "")
                if mode:
                    report = json.loads(out.getvalue())
                    self.assertTrue(report["ok"])
                    self.assertIs(report["result"]["hardware_start_validated"], validated)
                else:
                    self.assertIn(expected_text, out.getvalue())

    def test_light_commands_dispatch_and_render_in_text_and_json_modes(self):
        import json
        from kobra_lan.light import LightUncertain

        status_result = {
            "device_digest": "a" * 64,
            "model": "Anycubic Kobra X",
            "firmware": "2.0.2.2",
            "printer_state": "free",
            "light_present": True,
            "light_state": "off",
            "brightness": 0,
            "light_type": 3,
            "experimental": True,
            "hardware_light_validated": False,
        }
        on_result = {
            "action": "on",
            "wire_action": "control",
            "device_digest": "a" * 64,
            "model": "Anycubic Kobra X",
            "firmware": "2.0.2.2",
            "printer_state": "busy",
            "light_present": True,
            "light_state": "on",
            "brightness": 100,
            "light_type": 3,
            "status": "light_observed_on",
            "experimental": True,
            "hardware_light_validated": False,
            "before": {"state": "off", "brightness": 0, "light_type": 3},
            "ack": {"code": 0, "msgid": "mid-1"},
            "after": {"state": "on", "brightness": 100, "light_type": 3},
        }
        uncertain = {**on_result, "status": "light_uncertain_no_retry"}

        for mode in ([], ["--json"]):
            out, err = io.StringIO(), io.StringIO()
            with patch("kobra_lan.cli.Registry") as registry, \
                    patch("kobra_lan.cli.light_status", return_value=status_result) as status_fn, \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                registry.return_value.access.return_value.__enter__.return_value = (object(), {})
                self.assertEqual(main([*mode, "light", "status"]), 0)
            status_fn.assert_called_once()
            self.assertEqual(err.getvalue(), "")
            if mode:
                report = json.loads(out.getvalue())
                self.assertTrue(report["ok"])
                self.assertEqual(report["result"]["light_state"], "off")
                self.assertFalse(report["result"]["hardware_light_validated"])
            else:
                self.assertIn("Light state: off", out.getvalue())
                self.assertIn("Hardware light validated: no", out.getvalue())

        cases = (
            (["light", "on"], on_result, None, 0, None, "light_observed_on"),
            (["light", "off"], {**on_result, "action": "off", "status": "light_already_off", "light_state": "off"},
             None, 0, None, "light_already_off"),
            (["light", "on"], None, LightUncertain(uncertain, exit_code=3), 3, "operation_failed",
             "light_uncertain_no_retry"),
            (["light", "on"], None, LightUncertain({**uncertain, "status": "light_rejected"}, exit_code=2), 2,
             "validation_failed", "light_rejected"),
            (["light", "off"], None, LightUncertain(uncertain, exit_code=130), 130, "interrupted",
             "light_uncertain_no_retry"),
        )
        for argv, ret, exc, expected_exit, expected_code, expected_status in cases:
            for mode in ([], ["--json"]):
                with self.subTest(argv=argv, mode=mode, expected_status=expected_status):
                    out, err = io.StringIO(), io.StringIO()
                    with patch("kobra_lan.cli.Registry") as registry, \
                            patch("kobra_lan.cli.set_light", return_value=ret, side_effect=exc) as set_fn, \
                            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        registry.return_value.access.return_value.__enter__.return_value = (object(), {})
                        self.assertEqual(main([*mode, *argv]), expected_exit)
                    set_fn.assert_called_once()
                    self.assertEqual(err.getvalue(), "")
                    if mode:
                        report = json.loads(out.getvalue())
                        self.assertEqual(report["ok"], expected_exit == 0)
                        if expected_code is not None:
                            self.assertEqual(report["error"]["code"], expected_code)
                        self.assertEqual(report["result"]["status"], expected_status)
                    else:
                        self.assertIn(expected_status, out.getvalue())

        # Bare `light` gives contextual guidance without touching Registry.
        out = io.StringIO()
        with patch("kobra_lan.cli.Registry") as registry, contextlib.redirect_stdout(out):
            self.assertEqual(main(["light"]), 2)
        registry.assert_not_called()
        self.assertIn("choose status, on, or off", out.getvalue())

    def test_files_preview_renders_text_and_json_and_refuses_existing_before_registry(self):
        import json
        import tempfile
        from pathlib import Path
        from _fs_helpers import create_file_symlink_or_none
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            out_path = root / "preview.png"
            existing = root / "existing.png"
            existing.write_bytes(b"original")
            link = root / "link.png"
            bad_paths = [existing]
            if create_file_symlink_or_none(link, existing):
                bad_paths.append(link)

            for bad_path in bad_paths:
                for mode in ([], ["--json"]):
                    out, err = io.StringIO(), io.StringIO()
                    with self.subTest(bad_path=bad_path.name, mode=mode), \
                            patch("kobra_lan.cli.Registry") as registry, \
                            contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                        self.assertEqual(main([*mode, "files", "preview", "benchy.gcode", "--output", str(bad_path)]), 2)
                    registry.assert_not_called()
                    self.assertEqual(err.getvalue(), "")
                    if mode:
                        self.assertEqual(json.loads(out.getvalue())["error"]["code"], "invalid_arguments")

            fake_result = {
                "filename": "benchy.gcode",
                "source": "active",
                "kind": "thumbnail",
                "image_field": "thumbnail",
                "output_path": str(out_path),
                "format": "png",
                "width": 260,
                "height": 260,
                "bytes": 4096,
                "sha256": "b" * 64,
                "model": "Anycubic Kobra X",
                "firmware": "2.0.2.8",
                "experimental": True,
                "hardware_preview_validated": True,
            }
            for mode in ([], ["--json"]):
                out, err = io.StringIO(), io.StringIO()
                with self.subTest(mode=mode), \
                        patch("kobra_lan.cli.Registry") as registry, \
                        patch("kobra_lan.cli.file_preview", return_value=fake_result) as preview_fn, \
                        contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                    registry.return_value.access.return_value.__enter__.return_value = (object(), {})
                    self.assertEqual(
                        main([*mode, "files", "preview", "--active", "--kind", "thumbnail", "--output", str(out_path)]),
                        0,
                    )
                preview_fn.assert_called_once()
                self.assertEqual(err.getvalue(), "")
                if mode:
                    report = json.loads(out.getvalue())
                    self.assertTrue(report["ok"])
                    self.assertEqual(report["schema_version"], 1)
                    self.assertEqual({k: report["result"][k] for k in fake_result}, fake_result)
                    self.assertIn("qualification", report["result"])
                else:
                    text = out.getvalue()
                    self.assertIn("Filename: benchy.gcode", text)
                    self.assertIn("Image field: thumbnail", text)
                    self.assertIn("Hardware preview validated: yes", text)

    def test_status_renders_degraded_storage_and_network_without_state_access(self):
        import json
        idle_snapshot = {
            "identity": {"deviceName": "Anycubic Kobra X", "modelId": "20030"},
            "info": {"model": "Anycubic Kobra X", "version": "2.0.2.8", "state": "free"},
            "fans": {"part_pct": 0, "aux_pct": 0},
            "print_speed": {"mode": 2, "label": "standard"},
            "light": {"present": True, "state": "off", "brightness": 0, "light_type": 3},
            "peripherals": {"camera_present": True, "multi_color_box_present": True, "usb_disk_present": False},
            "storage": {"total_mb": None, "used_mb": None},
            "network": {"wifi_signal_dbm": None},
            "print": None,
            "last_print": {},
        }
        for mode in ([], ["--json"]):
            out, err = io.StringIO(), io.StringIO()
            with self.subTest(mode=mode), \
                    patch("kobra_lan.cli.Registry") as registry, \
                    patch("kobra_lan.cli.snapshot", return_value=idle_snapshot) as snap_fn, \
                    contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
                registry.return_value.access.return_value.__enter__.return_value = (object(), {})
                self.assertEqual(main([*mode, "--state-dir", "/nonexistent/forbidden", "status"]), 0)
            snap_fn.assert_called_once()
            self.assertEqual(err.getvalue(), "")
            if mode:
                report = json.loads(out.getvalue())
                self.assertTrue(report["ok"])
                self.assertEqual(report["result"]["storage"], {"total_mb": None, "used_mb": None})
                self.assertEqual(report["result"]["network"], {"wifi_signal_dbm": None})
            else:
                text = out.getvalue()
                self.assertIn("Storage:", text)
                self.assertIn("Total mb: unknown", text)
                self.assertIn("Wifi signal dbm: unknown", text)


class NamedOnlySetupTests(unittest.TestCase):
    def test_no_name_pairing_fails_before_registry_or_provisioning(self):
        for mode in ([], ['--json']):
            with patch('kobra_lan.cli.Registry') as registry, \
                    patch('kobra_lan.pairing.provision') as provision, \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main([*mode, 'printer', 'pair', '--host', '192.0.2.10']), 2)
            registry.assert_not_called()
            provision.assert_not_called()

    def test_fresh_inventory_is_read_only_and_ignores_root_config(self):
        import tempfile
        from pathlib import Path
        from kobra_lan.profiles import Registry
        from kobra_lan.config import ProtocolError
        from _fs_helpers import make_private_dir
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)/'private'
            registry = Registry(root)
            self.assertEqual(registry.inventory(), {'profiles': [], 'default': None})
            self.assertFalse(root.exists())
            make_private_dir(root)
            (root/'config.json').write_text('synthetic invalid config that must never be read')
            with patch('kobra_lan.profiles.Config.load') as load:
                self.assertEqual(registry.inventory(), {'profiles': [], 'default': None})
                self.assertRaises(ProtocolError, registry.resolve)
            load.assert_not_called()
            self.assertEqual([p.name for p in root.iterdir()], ['config.json'])

    def test_old_default_strings_are_rejected_without_translation(self):
        import json
        import tempfile
        from pathlib import Path
        from kobra_lan.profiles import Registry, ProfileLocalError
        from _fs_helpers import make_private_dir, write_private_text
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)/'private'
            make_private_dir(root)
            registry = Registry(root)
            for default in ('legacy-fallback', 'require-explicit'):
                content = json.dumps({'version': 1, 'profiles': {}, 'default': default})
                path = write_private_text(root/'profiles.json', content)
                self.assertRaises(ProfileLocalError, registry.read)
                self.assertEqual(path.read_text(encoding='utf-8'), content)


class ExperimentalReadonlyMutationGateTests(unittest.TestCase):
    def test_all_mutating_commands_exit_2_without_sockets_locks_or_state_writes(self):
        import hashlib
        import json
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from kobra_lan.config import ProtocolError
        from kobra_lan.control import control_print
        from kobra_lan.delete_file import delete_file
        from kobra_lan.light import set_light
        from kobra_lan.start import build_plan, start
        from kobra_lan.upload import execute

        exp_cfg = SimpleNamespace(
            host="192.0.2.25",
            http_port=18910,
            mqtt_port=9883,
            printer_id="SyntheticS1",
            type_id=20025,
            qualification_tier="experimental_readonly",
        )
        gcode_bytes = (
            b"; HEADER_BLOCK_START\n; generated by AnycubicSlicerNext 2.0.0.6\n"
            b"; total layer number: 10\n"
            b'; paint_info = [{"paint_index":0,"material_type":"PLA High Speed","paint_color":[255,255,255]}]\n'
            b"T0\nG1 X1 Y1 E0.1\n; printer_model = Anycubic Kobra X\n"
        )
        gcode_sha = hashlib.sha256(gcode_bytes).hexdigest()

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gcode = root / "sample.gcode"
            gcode.write_bytes(gcode_bytes)
            state_dir = root / "state"

            # 1. Direct module-level checks ensure zero locks, MQTT, or state writes.
            with patch("kobra_lan.upload.device_lock") as upload_lock, \
                    patch("kobra_lan.upload.MQTT") as upload_mqtt, \
                    patch("kobra_lan.delete_file.device_lock") as del_lock, \
                    patch("kobra_lan.delete_file.MQTT") as del_mqtt, \
                    patch("kobra_lan.start.device_lock") as start_lock, \
                    patch("kobra_lan.start.MQTT") as start_mqtt, \
                    patch("kobra_lan.control.device_lock") as ctrl_lock, \
                    patch("kobra_lan.control.MQTT") as ctrl_mqtt, \
                    patch("kobra_lan.light.device_lock") as light_lock, \
                    patch("kobra_lan.light.MQTT") as light_mqtt:
                self.assertRaisesRegex(
                    ProtocolError, "qualified hardware",
                    execute, exp_cfg, gcode, gcode_sha, state_dir, "sample.gcode",
                )
                self.assertRaisesRegex(
                    ProtocolError, "qualified hardware",
                    delete_file, exp_cfg, "sample.gcode", state_dir,
                )
                self.assertRaisesRegex(
                    ProtocolError, "qualified hardware",
                    build_plan, exp_cfg, None, gcode, "sample.gcode", {0: 1}, True, False, False,
                )
                self.assertRaisesRegex(
                    ProtocolError, "qualified hardware",
                    start, exp_cfg, gcode, "sample.gcode", {0: 1}, True, False, False, state_dir, False,
                )
                self.assertRaisesRegex(
                    ProtocolError, "qualified hardware",
                    start, exp_cfg, gcode, "sample.gcode", {0: 1}, True, False, False, state_dir, True, "a" * 64,
                )
                for action in ("pause", "resume", "cancel"):
                    self.assertRaisesRegex(
                        ProtocolError, "qualified hardware",
                        control_print, exp_cfg, action, state_dir,
                    )
                for action in ("on", "off"):
                    self.assertRaisesRegex(
                        ProtocolError, "qualified hardware",
                        set_light, exp_cfg, action, state_dir,
                    )
                for mock_obj in (
                    upload_lock, upload_mqtt, del_lock, del_mqtt,
                    start_lock, start_mqtt, ctrl_lock, ctrl_mqtt,
                    light_lock, light_mqtt,
                ):
                    mock_obj.assert_not_called()
            self.assertFalse(state_dir.exists())

            # 2. CLI-level checks across all 9 mutating commands assert exit 2 (validation_failed) and zero side effects.
            cli_cases = (
                ["light", "on"],
                ["light", "off"],
                ["files", "upload", str(gcode), "--name", "sample.gcode", "--sha256", gcode_sha, "--execute"],
                ["files", "delete", "sample.gcode", "--execute"],
                ["print", "plan", str(gcode), "--name", "sample.gcode", "--slot-map", "0=1",
                 "--auto-leveling", "on", "--vibration-compensation", "off", "--flow-calibration", "off"],
                ["print", "start", str(gcode), "--name", "sample.gcode", "--slot-map", "0=1",
                 "--auto-leveling", "on", "--vibration-compensation", "off", "--flow-calibration", "off",
                 "--plan-sha256", "a" * 64, "--execute"],
                ["print", "pause", "--execute"],
                ["print", "resume", "--execute"],
                ["print", "cancel", "--execute"],
            )
            for cmd in cli_cases:
                with self.subTest(cmd=cmd):
                    out = io.StringIO()
                    with patch("kobra_lan.cli.Registry") as reg, \
                            patch("socket.create_connection", side_effect=AssertionError("must not open sockets")), \
                            contextlib.redirect_stdout(out):
                        reg.return_value.access.return_value.__enter__.return_value = (exp_cfg, {})
                        code = main(["--json", "--state-dir", str(state_dir), *cmd])
                    self.assertEqual(code, 2, out.getvalue())
                    report = json.loads(out.getvalue())
                    self.assertFalse(report["ok"])
                    self.assertEqual(report["error"]["code"], "validation_failed")
                    self.assertIn("qualified hardware", report["error"]["message"])
            self.assertFalse(state_dir.exists())
