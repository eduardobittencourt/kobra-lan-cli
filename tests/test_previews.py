"""Offline unit tests for read-only stored and active file PNG preview extraction."""
import base64
import hashlib
import os
from pathlib import Path
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from kobra_lan import previews
from kobra_lan.camera import PNG_MAGIC
from kobra_lan.config import ProtocolError
from _fs_helpers import create_dir_link, create_file_symlink_or_none, remove_dir_link


def _png_chunk(chunk_type, payload):
    crc = zlib.crc32(chunk_type + payload) & 0xFFFFFFFF
    return struct.pack("!I", len(payload)) + chunk_type + payload + struct.pack("!I", crc)


def make_png(width=512, height=512, fill=0):
    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes([fill]) * (width * 3)
    idat = zlib.compress(row * height)
    return PNG_MAGIC + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")


def make_config():
    return SimpleNamespace(
        host="127.0.0.1",
        http_port=18910,
        mqtt_port=9883,
        printer_id="SyntheticDevice01",
        type_id=20030,
    )


def make_info(*, model="Anycubic Kobra X", version="2.0.2.8", state="free", project=None):
    info = {
        "model": model,
        "version": version,
        "state": state,
        "deviceId": "SyntheticDevice01",
        "modelId": 20030,
    }
    if project is not None:
        info["project"] = project
    return info


class FakePreviewMQTT:
    info_data = None
    details_by_name = {}
    calls = []
    sessions = 0

    def __init__(self, config, timeout=12, deadline=None, observer=None):
        self.config = config
        FakePreviewMQTT.sessions += 1

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def query(self, kind, action="query", data=None, *, require_fresh=False):
        FakePreviewMQTT.calls.append((kind, action, data, require_fresh))
        if kind == "info":
            return {"code": 200, "data": FakePreviewMQTT.info_data}
        if kind == "file" and action == "fileDetails":
            name = data["filename"]
            return {"code": 200, "data": FakePreviewMQTT.details_by_name[name]}
        raise AssertionError(f"Unexpected query {(kind, action, data)}")


class StoredFilePreviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        FakePreviewMQTT.calls = []
        FakePreviewMQTT.sessions = 0
        self.png_preview = make_png(16, 12, fill=0x11)
        self.png_thumb = make_png(8, 8, fill=0x22)
        self.b64_preview = base64.b64encode(self.png_preview).decode("ascii")
        self.b64_thumb = base64.b64encode(self.png_thumb).decode("ascii")
        FakePreviewMQTT.info_data = make_info(version="2.0.2.8", state="free")
        FakePreviewMQTT.details_by_name = {
            "benchy.gcode": {
                "filename": "benchy.gcode",
                "file_details": {
                    "png_image": self.b64_preview,
                    "thumbnail": self.b64_thumb,
                    "svg_image": "<svg>ignored</svg>",
                },
            }
        }

    def tearDown(self):
        self.tmp.cleanup()

    def test_named_preview_extracts_png_image_over_one_mqtt_session(self):
        out = self.root / "benchy.png"
        with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
            result = previews.file_preview(make_config(), filename="benchy.gcode", output_path=out)

        self.assertEqual(FakePreviewMQTT.sessions, 1)
        self.assertEqual(
            FakePreviewMQTT.calls,
            [
                ("info", "query", None, True),
                ("file", "fileDetails", {"root": "local", "filename": "benchy.gcode"}, False),
            ],
        )
        self.assertEqual(out.read_bytes(), self.png_preview)
        self.assertEqual(
            result,
            {
                "filename": "benchy.gcode",
                "source": "named",
                "kind": "preview",
                "image_field": "png_image",
                "output_path": str(out),
                "format": "png",
                "width": 16,
                "height": 12,
                "bytes": len(self.png_preview),
                "sha256": hashlib.sha256(self.png_preview).hexdigest(),
                "model": "Anycubic Kobra X",
                "firmware": "2.0.2.8",
                "experimental": True,
                "hardware_preview_validated": True,
            },
        )
        self.assertEqual(list(self.root.glob(".kobra-lan-preview-*")), [])

    def test_thumbnail_kind_extracts_thumbnail_strictly_and_tracks_firmware_validation(self):
        for firmware, expected_validated in (("2.0.2.2", False), ("2.0.3.0", True)):
            with self.subTest(firmware=firmware):
                FakePreviewMQTT.info_data = make_info(version=firmware, state="free")
                out = self.root / f"thumb-{firmware}.png"
                with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
                    result = previews.file_preview(
                        make_config(),
                        filename="benchy.gcode",
                        kind="thumbnail",
                        output_path=out,
                    )
                self.assertEqual(out.read_bytes(), self.png_thumb)
                self.assertEqual(result["kind"], "thumbnail")
                self.assertEqual(result["image_field"], "thumbnail")
                self.assertEqual((result["width"], result["height"]), (8, 8))
                self.assertEqual(result["firmware"], firmware)
                self.assertIs(result["hardware_preview_validated"], expected_validated)

    def test_preview_falls_back_to_thumbnail_when_png_image_empty_but_thumbnail_kind_does_not(self):
        FakePreviewMQTT.details_by_name["fallback.gcode"] = {
            "filename": "fallback.gcode",
            "file_details": {"png_image": "", "thumbnail": self.b64_thumb},
        }
        out = self.root / "fallback.png"
        with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
            result = previews.file_preview(make_config(), filename="fallback.gcode", kind="preview", output_path=out)
        self.assertEqual(out.read_bytes(), self.png_thumb)
        self.assertEqual(result["kind"], "preview")
        self.assertEqual(result["image_field"], "thumbnail")

        FakePreviewMQTT.details_by_name["preview_only.gcode"] = {
            "filename": "preview_only.gcode",
            "file_details": {"png_image": self.b64_preview, "thumbnail": ""},
        }
        thumb_out = self.root / "missing_thumb.png"
        cfg = make_config()
        with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
            with self.assertRaises(ProtocolError) as caught:
                previews.file_preview(
                    cfg,
                    filename="preview_only.gcode",
                    kind="thumbnail",
                    output_path=thumb_out,
                )
        self.assertIn("thumbnail", str(caught.exception))
        self.assertFalse(thumb_out.exists())

    def test_active_mode_resolves_project_filename_and_refuses_idle_or_unsafe(self):
        FakePreviewMQTT.info_data = make_info(
            version="2.0.2.8",
            state="printing",
            project={"filename": "benchy.gcode", "progress": 42},
        )
        out = self.root / "active.png"
        with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
            result = previews.file_preview(make_config(), active=True, output_path=out)
        self.assertEqual(FakePreviewMQTT.sessions, 1)
        self.assertEqual(result["source"], "active")
        self.assertEqual(result["filename"], "benchy.gcode")
        self.assertEqual(out.read_bytes(), self.png_preview)

        cfg = make_config()
        for label, bad_info in (
            ("idle", make_info(state="free", project=None)),
            ("missing project", make_info(state="printing", project=None)),
            ("empty filename", make_info(state="printing", project={"filename": ""})),
            ("traversal filename", make_info(state="printing", project={"filename": "../secret.gcode"})),
        ):
            with self.subTest(label=label):
                FakePreviewMQTT.info_data = bad_info
                idle_out = self.root / f"idle-{label.replace(' ', '_')}.png"
                with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
                    with self.assertRaises(ProtocolError):
                        previews.file_preview(cfg, active=True, output_path=idle_out)
                self.assertFalse(idle_out.exists())

    def test_pre_network_validation_rejects_selectors_extensions_existing_and_symlinks(self):
        existing = self.root / "existing.png"
        existing.write_bytes(b"keep-me")
        link_file = self.root / "link.png"
        link_file_created = create_file_symlink_or_none(link_file, existing)
        subdir = self.root / "real_dir"
        subdir.mkdir()
        nested = subdir / "nested"
        nested.mkdir()
        link_dir = self.root / "link_dir"
        create_dir_link(link_dir, subdir)
        self.addCleanup(remove_dir_link, link_dir)
        dir_as_png = self.root / "dir.png"
        dir_as_png.mkdir()

        cases = [
            ("neither selector", dict(filename=None, active=False, output_path=self.root / "a.png")),
            ("both selectors", dict(filename="benchy.gcode", active=True, output_path=self.root / "a.png")),
            ("bad filename", dict(filename="../bad.gcode", active=False, output_path=self.root / "a.png")),
            ("bad kind", dict(filename="benchy.gcode", kind="svg", output_path=self.root / "a.png")),
            ("non-png suffix", dict(filename="benchy.gcode", output_path=self.root / "out.jpg")),
            ("missing parent", dict(filename="benchy.gcode", output_path=self.root / "missing" / "out.png")),
            ("directory dest", dict(filename="benchy.gcode", output_path=dir_as_png)),
            ("existing without overwrite", dict(filename="benchy.gcode", output_path=existing, overwrite=False)),
            ("symlink parent", dict(filename="benchy.gcode", output_path=link_dir / "out.png")),
            ("symlink ancestor", dict(filename="benchy.gcode", output_path=link_dir / "nested" / "out.png")),
            ("absolute dotdot via symlink", dict(filename="benchy.gcode", output_path=Path(str(link_dir) + "/../real_dir/out.png"))),
            ("absolute dotdot", dict(filename="benchy.gcode", output_path=Path(str(nested) + "/../out.png"))),
        ]
        if link_file_created:
            cases.extend([
                ("symlink dest without overwrite", dict(filename="benchy.gcode", output_path=link_file, overwrite=False)),
                ("symlink dest with overwrite", dict(filename="benchy.gcode", output_path=link_file, overwrite=True)),
            ])
        cfg = make_config()
        for label, kwargs in cases:
            with self.subTest(label=label), patch("kobra_lan.previews.MQTT") as mqtt_mock:
                with self.assertRaises(previews.PreviewArgumentError):
                    previews.file_preview(cfg, **kwargs)
                mqtt_mock.assert_not_called()
        self.assertEqual(existing.read_bytes(), b"keep-me")

        # Overwriting an existing regular file succeeds atomically.
        with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
            previews.file_preview(make_config(), filename="benchy.gcode", output_path=existing, overwrite=True)
        self.assertEqual(existing.read_bytes(), self.png_preview)

        # Relative output paths walk components from cwd without following symlinks.
        orig_cwd = Path.cwd()
        try:
            import os
            os.chdir(self.root)
            with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
                rel_res = previews.file_preview(
                    cfg, filename="benchy.gcode", output_path=Path("real_dir/nested/rel.png")
                )
            self.assertEqual((self.root / "real_dir/nested/rel.png").read_bytes(), self.png_preview)
            self.assertEqual(rel_res["output_path"], str(Path("real_dir/nested/rel.png")))
            for bad_rel in (Path("link_dir/nested/rel.png"), Path("real_dir/../real_dir/rel.png")):
                with self.subTest(bad_rel=str(bad_rel)), patch("kobra_lan.previews.MQTT") as mqtt_mock:
                    with self.assertRaises(previews.PreviewArgumentError):
                        previews.file_preview(cfg, filename="benchy.gcode", output_path=bad_rel)
                    mqtt_mock.assert_not_called()
        finally:
            os.chdir(orig_cwd)

    def test_empty_corrupt_oversized_and_unqualified_payloads_fail_without_leak(self):
        bad_crc_png = bytearray(self.png_preview)
        bad_crc_png[-1] ^= 0xFF
        secret_b64_marker = "SECRETBASE64MARKER" + ("A" * 40)
        too_wide_ihdr = struct.pack("!IIBBBBB", 5000, 1, 8, 2, 0, 0, 0)
        too_wide_png = (
            PNG_MAGIC
            + _png_chunk(b"IHDR", too_wide_ihdr)
            + _png_chunk(b"IDAT", zlib.compress(b"\x00" + b"\x00" * 15000))
            + _png_chunk(b"IEND", b"")
        )
        payload_cases = (
            ("empty both", {"png_image": "", "thumbnail": ""}),
            ("non-string field", {"png_image": 12345}),
            ("invalid base64", {"png_image": f"!!!{secret_b64_marker}!!!"}),
            ("not a png", {"png_image": base64.b64encode(b"NOT_A_PNG_" + secret_b64_marker.encode()).decode()}),
            ("corrupt crc", {"png_image": base64.b64encode(bytes(bad_crc_png)).decode()}),
            ("too wide", {"png_image": base64.b64encode(too_wide_png).decode()}),
            ("oversized b64", {"png_image": "A" * (previews.MAX_PREVIEW_B64_CHARS + 4)}),
        )
        cfg = make_config()
        for label, file_details in payload_cases:
            with self.subTest(label=label):
                FakePreviewMQTT.details_by_name["bad.gcode"] = {
                    "filename": "bad.gcode",
                    "file_details": file_details,
                }
                out = self.root / f"bad-{label.replace(' ', '_')}.png"
                with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
                    with self.assertRaises(ProtocolError) as caught:
                        previews.file_preview(cfg, filename="bad.gcode", output_path=out)
                self.assertNotIn(secret_b64_marker, str(caught.exception))
                self.assertFalse(out.exists())

        # Unqualified firmware or model is rejected before fileDetails query.
        FakePreviewMQTT.calls = []
        FakePreviewMQTT.info_data = make_info(version="9.9.9.9")
        out = self.root / "unqualified.png"
        with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
            with self.assertRaises(ProtocolError):
                previews.file_preview(cfg, filename="benchy.gcode", output_path=out)
        self.assertEqual(FakePreviewMQTT.calls, [("info", "query", None, True)])
        self.assertFalse(out.exists())

    def test_indexed_color_png_requires_valid_plte_before_idat(self):
        ihdr = struct.pack("!IIBBBBB", 1, 1, 8, 3, 0, 0, 0)
        idat = zlib.compress(b"\x00\x00")
        no_plte = PNG_MAGIC + _png_chunk(b"IHDR", ihdr) + _png_chunk(b"IDAT", idat) + _png_chunk(b"IEND", b"")
        plte_after_idat = (
            PNG_MAGIC
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"IDAT", idat)
            + _png_chunk(b"PLTE", b"\x00\x00\x00")
            + _png_chunk(b"IEND", b"")
        )
        bad_plte_len = (
            PNG_MAGIC
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"PLTE", b"\x00\x00")
            + _png_chunk(b"IDAT", idat)
            + _png_chunk(b"IEND", b"")
        )
        valid_indexed = (
            PNG_MAGIC
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"PLTE", b"\x10\x20\x30")
            + _png_chunk(b"IDAT", idat)
            + _png_chunk(b"IEND", b"")
        )
        rgb_ihdr = struct.pack("!IIBBBBB", 1, 1, 8, 2, 0, 0, 0)
        rgb_idat = zlib.compress(b"\x00\x00\x00\x00")
        dup_ihdr = (
            PNG_MAGIC
            + _png_chunk(b"IHDR", rgb_ihdr)
            + _png_chunk(b"IHDR", rgb_ihdr)
            + _png_chunk(b"IDAT", rgb_idat)
            + _png_chunk(b"IEND", b"")
        )
        unknown_critical = (
            PNG_MAGIC
            + _png_chunk(b"IHDR", rgb_ihdr)
            + _png_chunk(b"ABCD", b"")
            + _png_chunk(b"IDAT", rgb_idat)
            + _png_chunk(b"IEND", b"")
        )
        valid_ancillary = (
            PNG_MAGIC
            + _png_chunk(b"IHDR", rgb_ihdr)
            + _png_chunk(b"tEXt", b"Comment\x00ok")
            + _png_chunk(b"IDAT", rgb_idat)
            + _png_chunk(b"IEND", b"")
        )
        cfg = make_config()
        for label, raw_png in (
            ("missing_plte", no_plte),
            ("plte_after_idat", plte_after_idat),
            ("bad_plte_len", bad_plte_len),
            ("duplicate_ihdr", dup_ihdr),
            ("unknown_critical", unknown_critical),
        ):
            with self.subTest(label=label):
                FakePreviewMQTT.details_by_name["idx.gcode"] = {
                    "filename": "idx.gcode",
                    "file_details": {"png_image": base64.b64encode(raw_png).decode("ascii")},
                }
                out = self.root / f"{label}.png"
                with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
                    with self.assertRaises(ProtocolError):
                        previews.file_preview(cfg, filename="idx.gcode", output_path=out)
                self.assertFalse(out.exists())

        for label, raw_png in (("valid_indexed", valid_indexed), ("valid_ancillary", valid_ancillary)):
            with self.subTest(label=label):
                FakePreviewMQTT.details_by_name["idx.gcode"] = {
                    "filename": "idx.gcode",
                    "file_details": {"png_image": base64.b64encode(raw_png).decode("ascii")},
                }
                good_out = self.root / f"{label}.png"
                with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
                    result = previews.file_preview(cfg, filename="idx.gcode", output_path=good_out)
                self.assertEqual((result["width"], result["height"]), (1, 1))
                self.assertEqual(good_out.read_bytes(), raw_png)

    def test_fifo_destination_and_mid_request_directory_swap_are_rejected(self):
        cfg = make_config()
        if hasattr(os, "mkfifo"):
            fifo_path = self.root / "pipe.png"
            os.mkfifo(fifo_path)
            for overwrite in (False, True):
                with self.subTest(overwrite=overwrite), patch("kobra_lan.previews.MQTT") as mqtt_mock:
                    with self.assertRaises(previews.PreviewArgumentError):
                        previews.file_preview(cfg, filename="benchy.gcode", output_path=fifo_path, overwrite=overwrite)
                    mqtt_mock.assert_not_called()
            self.assertTrue(fifo_path.exists())

        # Swap the validated output directory with a symlink/junction during the MQTT request.
        export_dir = self.root / "export"
        export_dir.mkdir()
        moved_dir = self.root / "moved"
        victim_dir = self.root / "victim"
        victim_dir.mkdir()
        out = export_dir / "result.png"

        class SwappingMQTT(FakePreviewMQTT):
            def query(self, kind, action="query", data=None, *, require_fresh=False):
                resp = super().query(kind, action=action, data=data, require_fresh=require_fresh)
                if kind == "file" and action == "fileDetails":
                    export_dir.rename(moved_dir)
                    create_dir_link(export_dir, victim_dir)
                return resp

        self.addCleanup(remove_dir_link, export_dir)
        with patch("kobra_lan.previews.MQTT", SwappingMQTT):
            with self.assertRaises(previews.PreviewArgumentError):
                previews.file_preview(cfg, filename="benchy.gcode", output_path=out, overwrite=True)
        self.assertEqual(list(victim_dir.iterdir()), [])
        self.assertEqual(list(moved_dir.iterdir()), [])

    def test_experimental_readonly_files_preview_list_and_info_succeed(self):
        import contextlib
        import io
        import json
        from kobra_lan.cli import main

        exp_cfg = make_config()
        exp_cfg.type_id = 20025
        exp_cfg.printer_id = "SyntheticS1"
        exp_cfg.qualification_tier = "experimental_readonly"

        FakePreviewMQTT.info_data = {
            "model": "Anycubic Kobra S1",
            "version": "2.5.3.1",
            "state": "free",
            "deviceId": "SyntheticS1",
            "modelId": 20025,
        }
        out = self.root / "s1-preview.png"
        with patch("kobra_lan.previews.MQTT", FakePreviewMQTT):
            result = previews.file_preview(exp_cfg, filename="benchy.gcode", output_path=out)
        self.assertEqual(result["model"], "Anycubic Kobra S1")
        self.assertEqual(result["firmware"], "2.5.3.1")
        self.assertFalse(result["hardware_preview_validated"])
        self.assertEqual(out.read_bytes(), self.png_preview)

        # CLI files list and files info work read-only on experimental_readonly profiles.
        class ReadOnlyFilesMQTT:
            def __init__(self, cfg):
                self.cfg = cfg
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def query(self, kind, action="query", data=None):
                if (kind, action) == ("file", "listLocal"):
                    return {"code": 200, "data": {"records": [{"filename": "benchy.gcode", "size": 1234, "is_dir": False}]}}
                if (kind, action) == ("file", "fileDetails"):
                    return {"code": 200, "data": {
                        "filename": "benchy.gcode",
                        "file_details": {
                            "file_size": 1234,
                            "printer_model": "Anycubic Kobra S1",
                            "png_image": base64.b64encode(self.png_bytes).decode("ascii"),
                        },
                    }}
                raise AssertionError(f"Unexpected query {(kind, action)}")

        ReadOnlyFilesMQTT.png_bytes = self.png_preview
        for argv, expected_key in (
            (["--json", "files", "list"], "records"),
            (["--json", "files", "info", "benchy.gcode"], "previews"),
        ):
            stdout = io.StringIO()
            with patch("kobra_lan.cli.Registry") as reg, \
                    patch("kobra_lan.cli.MQTT", ReadOnlyFilesMQTT), \
                    contextlib.redirect_stdout(stdout):
                reg.return_value.access.return_value.__enter__.return_value = (exp_cfg, {})
                self.assertEqual(main(argv), 0)
            payload = json.loads(stdout.getvalue())
            self.assertTrue(payload["ok"])
            self.assertIn(expected_key, payload["result"])


if __name__ == "__main__":
    unittest.main()
