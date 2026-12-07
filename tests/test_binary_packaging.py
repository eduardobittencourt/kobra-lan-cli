"""Offline unit tests for standalone binary target registry, packaging, and archive verification."""
import contextlib
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import patch
import zipfile

from kobra_lan import cli as kobra_cli
from scripts import accept_binary as accept_mod
from scripts import build_binary as build_mod
from scripts.accept_binary import accept_binary, extract_archive, inspect_archive, isolated_env, verify_proof
from scripts.binary_targets import (
    BINARY_TARGETS,
    TARGET_NAMES,
    detect_host_target,
    expected_proof,
    get_target,
)
from scripts.build_binary import (
    ENTRY_SCRIPT_NAME,
    HIDDEN_IMPORTS,
    build_binary,
    package_archive,
    pyinstaller_command,
    resolve_source_date_epoch,
    stage_sources,
)
from scripts.build_deb import MODULES
from scripts.release_version import ROOT, source_version


VERSION = "0.7.0"
EPOCH = 1700000000


class TargetRegistryTests(unittest.TestCase):
    def test_authoritative_five_targets_and_canonical_names(self):
        self.assertEqual(
            TARGET_NAMES,
            ("linux_amd64", "linux_arm64", "macos_arm64", "macos_x86_64", "windows_amd64"),
        )
        self.assertEqual(len(BINARY_TARGETS), 5)
        self.assertEqual(get_target("linux_amd64").archive_name(VERSION), "kobra-lan-cli_0.7.0_linux_amd64.tar.gz")
        self.assertEqual(get_target("linux_arm64").archive_name(VERSION), "kobra-lan-cli_0.7.0_linux_arm64.tar.gz")
        self.assertEqual(get_target("macos_arm64").archive_name(VERSION), "kobra-lan-cli_0.7.0_macos_arm64.tar.gz")
        self.assertEqual(get_target("macos_x86_64").archive_name(VERSION), "kobra-lan-cli_0.7.0_macos_x86_64.tar.gz")
        self.assertEqual(get_target("windows_amd64").archive_name(VERSION), "kobra-lan-cli_0.7.0_windows_amd64.zip")
        for target in BINARY_TARGETS:
            expected_exe = "kobra-lan.exe" if target.name == "windows_amd64" else "kobra-lan"
            self.assertEqual(target.executable, expected_exe)
            stem = target.stem(VERSION)
            self.assertEqual(
                set(target.expected_members(VERSION)),
                {f"{stem}/{expected_exe}", f"{stem}/LICENSE", f"{stem}/NOTICE.md"},
            )

    def test_unknown_target_rejected(self):
        with self.assertRaisesRegex(ValueError, "Unsupported standalone target"):
            get_target("windows_arm64")

    def test_detect_host_target_mappings(self):
        cases = [
            ("Linux", "x86_64", "linux_amd64"),
            ("Linux", "amd64", "linux_amd64"),
            ("Linux", "aarch64", "linux_arm64"),
            ("Linux", "arm64", "linux_arm64"),
            ("Darwin", "arm64", "macos_arm64"),
            ("Darwin", "x86_64", "macos_x86_64"),
            ("Windows", "AMD64", "windows_amd64"),
            ("Windows", "x86_64", "windows_amd64"),
        ]
        for system, machine, expected in cases:
            with self.subTest(system=system, machine=machine):
                self.assertEqual(detect_host_target(system, machine), expected)
        with self.assertRaisesRegex(ValueError, "Unsupported host platform"):
            detect_host_target("Windows", "ARM64")
        with self.assertRaisesRegex(ValueError, "Unsupported host platform"):
            detect_host_target("FreeBSD", "amd64")


class BuilderHelpersTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_resolve_source_date_epoch_priority_and_validation(self):
        self.assertEqual(resolve_source_date_epoch(explicit=12345), 12345)
        with patch.dict(os.environ, {"SOURCE_DATE_EPOCH": "67890"}, clear=False):
            self.assertEqual(resolve_source_date_epoch(), 67890)
        with self.assertRaisesRegex(ValueError, "non-negative"):
            resolve_source_date_epoch(explicit=-1)

    def test_stage_sources_copies_allowlisted_modules_and_entry_script(self):
        stage = self.root / "stage"
        entry = stage_sources(stage, root=ROOT)
        self.assertEqual(entry, stage / ENTRY_SCRIPT_NAME)
        self.assertIn("from kobra_lan.cli import main", entry.read_text(encoding="utf-8"))
        staged_modules = sorted(p.stem for p in (stage / "kobra_lan").glob("*.py"))
        self.assertEqual(staged_modules, sorted(MODULES))
        self.assertEqual((stage / "LICENSE").read_bytes(), (ROOT / "LICENSE").read_bytes())
        self.assertEqual((stage / "NOTICE.md").read_bytes(), (ROOT / "NOTICE.md").read_bytes())

    def test_pyinstaller_command_declares_onefile_and_dynamic_hidden_imports(self):
        cmd = pyinstaller_command(
            "/venv/bin/python",
            self.root / "_kobra_lan_entry.py",
            self.root / "stage",
            self.root / "dist",
            self.root / "build",
            self.root / "spec",
        )
        self.assertIn("--onefile", cmd)
        self.assertIn("--clean", cmd)
        self.assertIn("--noconfirm", cmd)
        for mod in HIDDEN_IMPORTS:
            self.assertIn(mod, cmd)
        self.assertIn("cryptography.x509", HIDDEN_IMPORTS)
        self.assertIn("cryptography.hazmat.primitives.serialization", HIDDEN_IMPORTS)

    def test_deterministic_tar_and_zip_packaging(self):
        fake_posix = self.root / "kobra-lan"
        fake_posix.write_bytes(b"#!/bin/sh\necho synthetic\n")
        fake_win = self.root / "kobra-lan.exe"
        fake_win.write_bytes(b"MZ-synthetic-exe")

        for target_name, binary in (("linux_amd64", fake_posix), ("windows_amd64", fake_win)):
            target = get_target(target_name)
            out1 = self.root / f"{target_name}-1"
            out2 = self.root / f"{target_name}-2"
            a1 = package_archive(binary, target, VERSION, out1, root=ROOT, epoch=EPOCH)
            a2 = package_archive(binary, target, VERSION, out2, root=ROOT, epoch=EPOCH)
            self.assertEqual(a1.read_bytes(), a2.read_bytes())
            digest, extracted = extract_archive(a1, target, VERSION, self.root / f"extract-{target_name}", root=ROOT)
            self.assertEqual(len(digest), 64)
            self.assertEqual(extracted.read_bytes(), binary.read_bytes())

    def test_package_archive_rejects_symlinked_binary(self):
        if os.name == "nt":
            self.skipTest("POSIX symlink fixture")
        real = self.root / "real"
        real.write_bytes(b"binary")
        link = self.root / "link"
        link.symlink_to(real)
        with self.assertRaisesRegex(ValueError, "symlink"):
            package_archive(link, get_target("linux_amd64"), VERSION, self.root / "out", root=ROOT, epoch=EPOCH)


class ArchiveInspectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.license_bytes = (ROOT / "LICENSE").read_bytes()
        self.notice_bytes = (ROOT / "NOTICE.md").read_bytes()
        self.linux_target = get_target("linux_amd64")
        self.win_target = get_target("windows_amd64")

    def _write_tar(self, name, members):
        path = self.root / name
        with tarfile.open(path, "w:gz") as archive:
            for member_name, payload, mode, kind, linkname in members:
                info = tarfile.TarInfo(name=member_name)
                info.type = kind
                info.mode = mode
                if linkname is not None:
                    info.linkname = linkname
                if payload is not None:
                    info.size = len(payload)
                    archive.addfile(info, io.BytesIO(payload))
                else:
                    archive.addfile(info)
        return path

    def _base_tar_members(self):
        stem = self.linux_target.stem(VERSION)
        return [
            (f"{stem}/LICENSE", self.license_bytes, 0o644, tarfile.REGTYPE, None),
            (f"{stem}/NOTICE.md", self.notice_bytes, 0o644, tarfile.REGTYPE, None),
            (f"{stem}/kobra-lan", b"ELF-synthetic", 0o755, tarfile.REGTYPE, None),
        ]

    def _write_zip(self, name, entries):
        path = self.root / name
        with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for member_name, payload, external_attr in entries:
                info = zipfile.ZipInfo(filename=member_name)
                info.external_attr = external_attr
                archive.writestr(info, payload)
        return path

    def _base_zip_entries(self):
        stem = self.win_target.stem(VERSION)
        return [
            (f"{stem}/LICENSE", self.license_bytes, 0),
            (f"{stem}/NOTICE.md", self.notice_bytes, 0),
            (f"{stem}/kobra-lan.exe", b"MZ-synthetic", 0),
        ]

    def test_tar_accepts_valid_and_rejects_violations(self):
        name = self.linux_target.archive_name(VERSION)
        stem = self.linux_target.stem(VERSION)
        valid = self._write_tar(name, self._base_tar_members())
        self.assertEqual(len(inspect_archive(valid, self.linux_target, VERSION, root=ROOT)), 64)

        wrong_name = self._write_tar("wrong.tar.gz", self._base_tar_members())
        with self.assertRaisesRegex(ValueError, "Expected archive filename"):
            inspect_archive(wrong_name, self.linux_target, VERSION, root=ROOT)

        cases = [
            ("extra", self._base_tar_members() + [(f"{stem}/config.json", b"{}", 0o644, tarfile.REGTYPE, None)]),
            ("missing", self._base_tar_members()[:2]),
            ("symlink", self._base_tar_members() + [(f"{stem}/link", None, 0o777, tarfile.SYMTYPE, "kobra-lan")]),
            ("hardlink", self._base_tar_members() + [(f"{stem}/hard", None, 0o644, tarfile.LNKTYPE, f"{stem}/LICENSE")]),
            ("traversal", self._base_tar_members() + [(f"{stem}/../escape", b"x", 0o644, tarfile.REGTYPE, None)]),
            ("absolute", self._base_tar_members() + [("/etc/passwd", b"x", 0o644, tarfile.REGTYPE, None)]),
            ("directory", self._base_tar_members() + [(stem, None, 0o755, tarfile.DIRTYPE, None)]),
            ("duplicate", self._base_tar_members() + [self._base_tar_members()[0]]),
            (
                "bad_license",
                [
                    (f"{stem}/LICENSE", b"tampered", 0o644, tarfile.REGTYPE, None),
                    *self._base_tar_members()[1:],
                ],
            ),
            (
                "empty_exe",
                [
                    *self._base_tar_members()[:2],
                    (f"{stem}/kobra-lan", b"", 0o755, tarfile.REGTYPE, None),
                ],
            ),
            (
                "exe_not_0755",
                [
                    *self._base_tar_members()[:2],
                    (f"{stem}/kobra-lan", b"ELF-synthetic", 0o644, tarfile.REGTYPE, None),
                ],
            ),
            (
                "license_wrong_mode",
                [
                    (f"{stem}/LICENSE", self.license_bytes, 0o755, tarfile.REGTYPE, None),
                    *self._base_tar_members()[1:],
                ],
            ),
        ]
        for label, members in cases:
            with self.subTest(case=label):
                archive = self._write_tar(name, members)
                with self.assertRaises(ValueError):
                    inspect_archive(archive, self.linux_target, VERSION, root=ROOT)

    def test_zip_accepts_valid_and_rejects_violations(self):
        name = self.win_target.archive_name(VERSION)
        stem = self.win_target.stem(VERSION)
        valid = self._write_zip(name, self._base_zip_entries())
        self.assertEqual(len(inspect_archive(valid, self.win_target, VERSION, root=ROOT)), 64)

        symlink_attr = (stat.S_IFLNK | 0o777) << 16
        cases = [
            ("extra", self._base_zip_entries() + [(f"{stem}/extra.txt", b"x", 0)]),
            ("missing", self._base_zip_entries()[:2]),
            ("symlink", self._base_zip_entries() + [(f"{stem}/link", b"target", symlink_attr)]),
            ("traversal", self._base_zip_entries() + [(f"{stem}/../escape", b"x", 0)]),
            ("backslash", self._base_zip_entries() + [(f"{stem}\\bad.txt", b"x", 0)]),
            ("directory", self._base_zip_entries() + [(f"{stem}/", b"", 0)]),
            (
                "bad_notice",
                [
                    self._base_zip_entries()[0],
                    (f"{stem}/NOTICE.md", b"wrong", 0),
                    self._base_zip_entries()[2],
                ],
            ),
            (
                "empty_exe",
                [
                    *self._base_zip_entries()[:2],
                    (f"{stem}/kobra-lan.exe", b"", 0),
                ],
            ),
        ]
        for label, entries in cases:
            with self.subTest(case=label):
                archive = self._write_zip(name, entries)
                with self.assertRaises(ValueError):
                    inspect_archive(archive, self.win_target, VERSION, root=ROOT)


class ProofAndIsolationTests(unittest.TestCase):
    def test_proof_schema_verification(self):
        target = get_target("macos_arm64")
        digest = "b" * 64
        proof = expected_proof(target, VERSION, digest)
        self.assertEqual(
            proof,
            {
                "target": "macos_arm64",
                "archive": "kobra-lan-cli_0.7.0_macos_arm64.tar.gz",
                "version": VERSION,
                "sha256": digest,
                "passed": True,
            },
        )
        verify_proof(proof, target, VERSION, digest)
        for bad in (
            {**proof, "passed": False},
            {**proof, "sha256": "c" * 64},
            {**proof, "target": "macos_x86_64"},
            {**proof, "archive": "other.tar.gz"},
            {**proof, "extra": 1},
        ):
            with self.assertRaisesRegex(ValueError, "proof mismatch"):
                verify_proof(bad, target, VERSION, digest)

    def test_isolated_env_strips_python_variables(self):
        env = isolated_env(
            Path("/isolated/home"),
            {
                "PATH": "/usr/bin",
                "PYTHONPATH": "/repo",
                "PYTHONHOME": "/python",
                "PYTHONSTARTUP": "/startup.py",
                "PYTHONUSERBASE": "/userbase",
                "VIRTUAL_ENV": "/venv",
            },
        )
        self.assertEqual(env["HOME"], str(Path("/isolated/home")))
        for key in ("PYTHONPATH", "PYTHONHOME", "PYTHONSTARTUP", "PYTHONUSERBASE", "VIRTUAL_ENV"):
            self.assertNotIn(key, env)

    def test_docker_image_rejected_for_non_linux_or_unlisted_image(self):
        with self.assertRaisesRegex(ValueError, "only supported for Linux"):
            accept_binary(
                Path("kobra-lan-cli_0.7.0_macos_arm64.tar.gz"),
                VERSION,
                target_name="macos_arm64",
                docker_image="debian:12-slim",
            )
        with self.assertRaisesRegex(ValueError, "Unsupported --docker-image"):
            accept_binary(
                Path("kobra-lan-cli_0.7.0_linux_amd64.tar.gz"),
                VERSION,
                target_name="linux_amd64",
                docker_image="--privileged",
            )

    def test_outside_workspace_and_temp_path_rejected(self):
        outside = Path("/etc/kobra-lan-cli_0.7.0_linux_amd64.tar.gz") if os.name != "nt" else Path("C:/Windows/System32/kobra.zip")
        with self.assertRaisesRegex(ValueError, "Refusing path outside workspace or temporary directory"):
            accept_binary(
                outside,
                VERSION,
                target_name="linux_amd64",
            )

    def test_report_aliasing_archive_rejected_before_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = get_target("linux_amd64")
            fake_bin = root / "kobra-lan"
            fake_bin.write_bytes(b"ELF-synthetic")
            archive = package_archive(fake_bin, target, VERSION, root / "dist", root=ROOT, epoch=EPOCH)
            original_bytes = archive.read_bytes()

            with self.assertRaisesRegex(ValueError, "aliases the input archive"):
                accept_binary(archive, VERSION, target_name="linux_amd64", report=archive)
            self.assertEqual(archive.read_bytes(), original_bytes)

            hardlink = root / "dist" / "alias-proof.json"
            os.link(archive, hardlink)
            with self.assertRaisesRegex(ValueError, "aliases the input archive"):
                accept_binary(archive, VERSION, target_name="linux_amd64", report=hardlink)
            self.assertEqual(archive.read_bytes(), original_bytes)

    def test_require_helper_enforces_checks_without_bare_assert(self):
        with self.assertRaisesRegex(ValueError, "synthetic probe failure"):
            accept_mod._require(False, "synthetic probe failure")


class EndToEndMockedFlowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.current_version = source_version()

    def _invoke_in_process_cli(self, cli_args, env):
        stdout, stderr = io.StringIO(), io.StringIO()
        with (
            patch.dict(os.environ, env, clear=True),
            patch("socket.create_connection", side_effect=ConnectionRefusedError("synthetic offline")),
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            try:
                rc = kobra_cli.main(list(cli_args))
            except SystemExit as exc:
                rc = exc.code if isinstance(exc.code, int) else 1
        return subprocess.CompletedProcess(cli_args, rc, stdout.getvalue(), stderr.getvalue())

    def test_build_binary_and_main_with_mocked_pyinstaller(self):
        def fake_run(cmd, **kwargs):
            dist_dir = Path(cmd[cmd.index("--distpath") + 1])
            dist_dir.mkdir(parents=True, exist_ok=True)
            (dist_dir / "kobra-lan").write_bytes(b"ELF-synthetic-onefile")
            return subprocess.CompletedProcess(cmd, 0)

        out_dir = self.root / "out"
        with (
            patch.object(build_mod, "detect_host_target", return_value="linux_amd64"),
            patch.object(build_mod.subprocess, "run", side_effect=fake_run),
        ):
            archive = build_binary(output=out_dir, target_name="linux_amd64", epoch=EPOCH)
            self.assertEqual(archive.name, f"kobra-lan-cli_{self.current_version}_linux_amd64.tar.gz")
            self.assertEqual(len(inspect_archive(archive, get_target("linux_amd64"), self.current_version, root=ROOT)), 64)

            cli_out = io.StringIO()
            with contextlib.redirect_stdout(cli_out):
                build_mod.main(
                    ["--output", str(self.root / "out2"), "--target", "linux_amd64", "--source-date-epoch", str(EPOCH)]
                )
            self.assertIn(f"kobra-lan-cli_{self.current_version}_linux_amd64.tar.gz", cli_out.getvalue())

            with self.assertRaisesRegex(ValueError, "does not match current host platform"):
                build_binary(output=out_dir, target_name="macos_arm64", epoch=EPOCH)

        def fake_missing(cmd, **kwargs):
            return subprocess.CompletedProcess(cmd, 0)

        with (
            patch.object(build_mod, "detect_host_target", return_value="linux_amd64"),
            patch.object(build_mod.subprocess, "run", side_effect=fake_missing),
            self.assertRaisesRegex(FileNotFoundError, "PyInstaller output missing"),
        ):
            build_binary(output=self.root / "out3", target_name="linux_amd64", epoch=EPOCH)

    def test_accept_binary_native_and_main_against_in_process_cli(self):
        target = get_target("linux_amd64")
        fake_bin = self.root / "kobra-lan"
        fake_bin.write_bytes(b"ELF-synthetic")
        archive = package_archive(fake_bin, target, self.current_version, self.root / "dist", root=ROOT, epoch=EPOCH)
        report = self.root / "proofs" / "linux_amd64.json"

        def fake_run(cmd, *, cwd=None, env=None, text=True, capture_output=True, **kwargs):
            return self._invoke_in_process_cli(cmd[1:], env)

        with patch.object(accept_mod.subprocess, "run", side_effect=fake_run):
            cli_out = io.StringIO()
            with contextlib.redirect_stdout(cli_out):
                accept_mod.main(
                    [str(archive), self.current_version, "--target", "linux_amd64", "--report", str(report)]
                )
        self.assertIn("Standalone binary acceptance passed: linux_amd64", cli_out.getvalue())
        proof = json.loads(report.read_text(encoding="utf-8"))
        verify_proof(proof, target, self.current_version, proof["sha256"])

    def test_accept_binary_docker_mode_verifies_python_free_network_none_and_container_paths(self):
        if os.name == "nt":
            self.skipTest("Docker POSIX uid/gid path mapping runs on POSIX")
        target = get_target("linux_amd64")
        fake_bin = self.root / "kobra-lan"
        fake_bin.write_bytes(b"ELF-synthetic")
        archive = package_archive(fake_bin, target, self.current_version, self.root / "dist-docker", root=ROOT, epoch=EPOCH)
        docker_invocations = []

        def fake_run(cmd, *, text=False, capture_output=False, check=False, **kwargs):
            docker_invocations.append(cmd)
            self.assertEqual(cmd[:4], ["docker", "run", "--rm", "--network"])
            self.assertEqual(cmd[4], "none")
            if cmd[-3:-1] == ["sh", "-ec"]:
                self.assertIn("! command -v python3", cmd[-1])
                return subprocess.CompletedProcess(cmd, 0, "", "")
            mount = cmd[cmd.index("-v") + 1]
            host_work = Path(mount.split(":/work", 1)[0])
            img_idx = cmd.index("debian:12-slim")
            container_exe = cmd[img_idx + 1]
            self.assertTrue(container_exe.startswith("/work/extract/"))
            raw_args = cmd[img_idx + 2:]

            def rewrite_path(value):
                if isinstance(value, str) and value.startswith("/work/"):
                    return str(host_work / value[len("/work/"):])
                return value

            mapped_args = [rewrite_path(arg) for arg in raw_args]
            # Rewrite doctor config's container paths temporarily when invoking in-process on host.
            if "--config" in mapped_args:
                cfg_path = Path(mapped_args[mapped_args.index("--config") + 1])
                cfg_data = json.loads(cfg_path.read_text(encoding="utf-8"))
                self.assertTrue(cfg_data["client_cert"].startswith("/work/doctor-fixture/"))
                self.assertTrue(cfg_data["client_key"].startswith("/work/doctor-fixture/"))
                cfg_data["client_cert"] = rewrite_path(cfg_data["client_cert"])
                cfg_data["client_key"] = rewrite_path(cfg_data["client_key"])
                cfg_path.write_text(json.dumps(cfg_data), encoding="utf-8")
                cfg_path.chmod(0o600)
            probe_env = isolated_env(host_work / "empty-home")
            return self._invoke_in_process_cli(mapped_args, probe_env)

        with patch.object(accept_mod.subprocess, "run", side_effect=fake_run):
            proof = accept_binary(
                archive,
                self.current_version,
                target_name="linux_amd64",
                docker_image="debian:12-slim",
            )
        self.assertTrue(proof["passed"])
        self.assertGreater(len(docker_invocations), 10)
