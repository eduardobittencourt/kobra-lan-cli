"""Build an sdist, build its wheel, check every member and install outside checkout.

Requires the build frontend and venv/ensurepip. Output must be a new directory.
"""
import argparse
import json
from email.parser import BytesParser
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import venv
import zipfile

from probe_completions import check_completion
from release_version import ROOT, source_version

RUNTIME_REQUIREMENT = "cryptography>=41"
ENTRY_POINTS_FILE = "entry_points.txt"
RUNTIME_LOCK = ROOT / "requirements-runtime.txt"
SYNTHETIC_HOSTILE_URL = "https://example.test/?token=SYNTHETIC_PRIVATE"

MODULES = {f"kobra_lan/{name}.py" for name in
           ("__init__", "camera", "cli", "cli_output", "completions", "config", "control", "delete_file", "discovery",
            "filaments", "fs", "jobs", "light", "mqtt", "previews", "printer", "qualification", "start", "upload",
            "provisioning", "pairing", "profiles", "diagnostics", "watch")}
DOCS = {
    "README.md", "LICENSE", "NOTICE.md", "CHANGELOG.md", "ROADMAP.md", "CONTRIBUTING.md",
    "AGENTS.md", "SECURITY.md", "CODE_OF_CONDUCT.md", "docs/README.md", "docs/compatibility.md", "docs/pairing.md",
    "docs/usage.md", "docs/development.md", "docs/releases.md", "docs/pairing-security-review.md",
    "docs/maintenance.md",
}
EGG_FILES = {"PKG-INFO", "SOURCES.txt", "dependency_links.txt", ENTRY_POINTS_FILE, "top_level.txt", "requires.txt"}


def check_sdist(path, version):
    """Check every source-archive member and exact dependency metadata before extraction."""
    with tarfile.open(path) as archive:
        files = set()
        for member in archive.getmembers():
            parts = PurePosixPath(member.name).parts
            assert parts[0] in {f"kobra_lan_cli-{version}", f"kobra-lan-cli-{version}"}
            assert ".." not in parts and not member.issym() and not member.islnk(), member.name
            if member.isfile():
                files.add("/".join(parts[1:]))
        allowed = MODULES | DOCS | {"MANIFEST.in", "pyproject.toml", "setup.cfg", "PKG-INFO"}
        allowed |= {f"kobra_lan_cli.egg-info/{name}" for name in EGG_FILES}
        assert files <= allowed, files - allowed
        assert MODULES | DOCS | {"pyproject.toml"} <= files
        requirements = archive.extractfile(f"{parts[0]}/kobra_lan_cli.egg-info/requires.txt").read().decode()
        assert requirements.strip() == RUNTIME_REQUIREMENT, requirements
        metadata = BytesParser().parsebytes(archive.extractfile(f"{parts[0]}/PKG-INFO").read())
        assert metadata.get_all("Requires-Dist") == [RUNTIME_REQUIREMENT]
        archive.extractall(path.parent / "source", filter="data")
    return path.parent / "source" / parts[0]


def check_wheel(path, version):
    """Check wheel contents, application identity and the exact runtime requirement."""
    prefix = f"kobra_lan_cli-{version}.dist-info/"
    with zipfile.ZipFile(path) as archive:
        files = set(archive.namelist())
        metadata_files = {"METADATA", "WHEEL", ENTRY_POINTS_FILE, "top_level.txt", "RECORD",
                          "LICENSE", "NOTICE.md", "licenses/LICENSE", "licenses/NOTICE.md"}
        assert files <= MODULES | {prefix + name for name in metadata_files}, files
        assert MODULES <= files
        metadata = BytesParser().parsebytes(archive.read(prefix + "METADATA"))
        assert metadata["Name"] == "kobra-lan-cli" and metadata["Version"] == version
        assert metadata["Requires-Python"] == ">=3.11"
        assert metadata["License-Expression"] == "GPL-3.0-only"
        assert metadata.get_all("Requires-Dist") == [RUNTIME_REQUIREMENT]
        assert "kobra-lan = kobra_lan.cli:main" in archive.read(prefix + ENTRY_POINTS_FILE).decode()


def venv_executable(venv_dir, name):
    """Resolve an executable inside a virtual environment on POSIX or Windows."""
    if os.name == "nt":
        return venv_dir / "Scripts" / f"{name}.exe"
    return venv_dir / "bin" / name


def isolated_home_env(base_env, home_dir):
    """Build an environment whose Path.home() resolves strictly to home_dir across OSes."""
    home_str = str(home_dir)
    env = dict(base_env, HOME=home_str)
    if os.name == "nt":
        env["USERPROFILE"] = home_str
        env.pop("HOMEDRIVE", None)
        env.pop("HOMEPATH", None)
    return env


def install_runtime(python, output, wheelhouse, env, requirements=RUNTIME_LOCK):
    """Install the hash-verified locked wheel closure without executing sdists."""
    if wheelhouse is None:
        wheelhouse = output / "runtime-wheels"
        wheelhouse.mkdir()
        subprocess.run([str(python), "-m", "pip", "download", "--require-hashes",
                        "--only-binary=:all:", "--requirement", str(requirements),
                        "--dest", str(wheelhouse)], check=True, env=env)
    subprocess.run([str(python), "-m", "pip", "install", "--no-index",
                    "--find-links", str(wheelhouse.resolve()), "--require-hashes",
                    "--only-binary=:all:", "--requirement", str(requirements)], check=True, env=env)


def main():
    """Build from source archives and verify an independent installed command."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--wheelhouse", type=Path,
                        help="Locked runtime wheel closure; hashes are checked against requirements-runtime.txt")
    args = parser.parse_args()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    version = source_version()
    env = dict(os.environ)
    env.pop("PYTHONPATH", None)
    subprocess.run([sys.executable, "-m", "build", "--sdist", "--outdir", str(output), str(ROOT)], check=True, env=env)
    source = check_sdist(next(output.glob("*.tar.gz")), version)
    subprocess.run([sys.executable, "-m", "build", "--wheel", "--outdir", str(output), str(source)], check=True, env=env)
    wheel = next(output.glob("*.whl"))
    check_wheel(wheel, version)
    venv.EnvBuilder(with_pip=True).create(output / "venv")
    python = venv_executable(output / "venv", "python")
    # Provision runtime requirements during build preparation, before offline probes.
    install_runtime(python, output, args.wheelhouse, env)
    subprocess.run([str(python), "-m", "pip", "install", "--no-deps", "--no-index", str(wheel)], check=True, env=env)
    outside = output / "outside"
    outside.mkdir()
    command = venv_executable(output / "venv", "kobra-lan")
    assert subprocess.check_output([str(command), "--version"], cwd=outside, env=env, text=True).strip() == version
    assert subprocess.check_output([str(python), "-c", "import importlib.metadata as m; print(m.version('kobra-lan-cli'))"],
                                   cwd=outside, env=env, text=True).strip() == version
    subprocess.run([str(command), "--help"], cwd=outside, env=env, check=True, stdout=subprocess.DEVNULL)
    subprocess.run([str(command), "printer", "pair", "--help"], cwd=outside, env=env, check=True, stdout=subprocess.DEVNULL)
    subprocess.run([str(python), str(ROOT / "scripts/probe_pairing.py"), "--command", str(command)],
                   cwd=outside, env=env, check=True)
    subprocess.run([str(command), "doctor", "--help"], cwd=outside, env=env, check=True, stdout=subprocess.DEVNULL)
    subprocess.run([str(python), str(ROOT / "scripts/probe_profiles.py"), "--command", str(command)],
                   cwd=outside, env=env, check=True)
    gcode = outside / "synthetic.gcode"
    gcode.write_bytes(b'; generated by AnycubicSlicerNext 2.0.0.3\n; total layer number: 1\n; printer_model = Anycubic Kobra X\n')
    for mode in ([], ["--json"]):
        text = subprocess.check_output([str(command), *mode, "gcode", "inspect", str(gcode)], cwd=outside, env=env, text=True)
        if mode:
            assert json.loads(text)["schema_version"] == 1
        else:
            assert "Sha256:" in text
        failure = subprocess.run([str(command), *mode, "files", "upload", SYNTHETIC_HOSTILE_URL],
                                 cwd=outside, env=env, text=True, capture_output=True)
        assert failure.returncode == 2 and not failure.stderr
        assert "SYNTHETIC_PRIVATE" not in failure.stdout
        if mode:
            assert json.loads(failure.stdout)["error"]["code"] == "invalid_arguments"
    empty_home = outside / "empty-home"
    empty_home.mkdir()
    probe_env = isolated_home_env(env, empty_home)
    printer_help = subprocess.check_output([str(command), "printer", "--help"],
                                           cwd=outside, env=probe_env, text=True)
    assert "discover" in printer_help
    discover_help = subprocess.check_output([str(command), "printer", "discover", "--help"],
                                            cwd=outside, env=probe_env, text=True)
    assert all(flag in discover_help for flag in ("--timeout", "--interface", "ac:3dprinter:fdm"))
    for mode in ([], ["--json"]):
        failure = subprocess.run([str(command), *mode, "printer", "discover", "--interface", SYNTHETIC_HOSTILE_URL],
                                 cwd=outside, env=probe_env, text=True, capture_output=True)
        assert failure.returncode == 2 and not failure.stderr
        assert "SYNTHETIC_PRIVATE" not in failure.stdout
        if mode:
            assert json.loads(failure.stdout)["error"]["code"] == "invalid_arguments"
    slots_help = subprocess.check_output([str(command), "slots", "--help"],
                                         cwd=outside, env=probe_env, text=True)
    assert "list" in slots_help
    slots_list_help = subprocess.check_output([str(command), "slots", "list", "--help"],
                                              cwd=outside, env=probe_env, text=True)
    assert "onboard" in slots_list_help.lower()
    light_help = subprocess.check_output([str(command), "light", "--help"],
                                         cwd=outside, env=probe_env, text=True)
    assert all(word in light_help for word in ("status", "on", "off"))
    for action in ("status", "on", "off"):
        light_action_help = subprocess.check_output([str(command), "light", action, "--help"],
                                                    cwd=outside, env=probe_env, text=True)
        assert "hardware_light_validated" in light_action_help
    bare_light = subprocess.run([str(command), "light"], cwd=outside, env=probe_env, text=True, capture_output=True)
    assert bare_light.returncode == 2 and not bare_light.stderr and "status, on, or off" in bare_light.stdout
    camera_help = subprocess.check_output([str(command), "camera", "--help"],
                                          cwd=outside, env=probe_env, text=True)
    assert all(word in camera_help for word in ("status", "snapshot", "pipe"))
    camera_snap_help = subprocess.check_output([str(command), "camera", "snapshot", "--help"],
                                               cwd=outside, env=probe_env, text=True)
    assert all(flag in camera_snap_help for flag in ("--output", "--timeout", "--overwrite", "--no-start-capture"))
    camera_pipe_help = subprocess.check_output([str(command), "camera", "pipe", "--help"],
                                               cwd=outside, env=probe_env, text=True)
    assert all(flag in camera_pipe_help for flag in ("--timeout", "--max-bytes", "--no-start-capture"))
    pipe_json_fail = subprocess.run([str(command), "--json", "camera", "pipe"],
                                    cwd=outside, env=probe_env, text=True, capture_output=True)
    assert pipe_json_fail.returncode == 2 and not pipe_json_fail.stderr
    assert json.loads(pipe_json_fail.stdout)["error"]["code"] == "invalid_arguments"
    files_help = subprocess.check_output([str(command), "files", "--help"],
                                         cwd=outside, env=probe_env, text=True)
    assert "preview" in files_help and "delete" in files_help
    preview_help = subprocess.check_output([str(command), "files", "preview", "--help"],
                                           cwd=outside, env=probe_env, text=True)
    assert all(flag in preview_help for flag in ("--active", "--kind", "--output", "--overwrite",
                                                 "hardware_preview_validated"))
    for mode in ([], ["--json"]):
        failure = subprocess.run([str(command), *mode, "files", "preview", "--output", "out.png"],
                                 cwd=outside, env=probe_env, text=True, capture_output=True)
        assert failure.returncode == 2 and not failure.stderr
        if mode:
            assert json.loads(failure.stdout)["error"]["code"] == "invalid_arguments"
    delete_help = subprocess.check_output([str(command), "files", "delete", "--help"],
                                          cwd=outside, env=probe_env, text=True)
    assert "--execute" in delete_help and "idle printer" in " ".join(delete_help.split())
    for mode in ([], ["--json"]):
        failure = subprocess.run([str(command), *mode, "files", "delete", SYNTHETIC_HOSTILE_URL],
                                 cwd=outside, env=probe_env, text=True, capture_output=True)
        assert failure.returncode == 2 and not failure.stderr
        assert "SYNTHETIC_PRIVATE" not in failure.stdout
        assert "files list" in failure.stdout and "--execute" in failure.stdout
        if mode:
            assert json.loads(failure.stdout)["error"]["code"] == "invalid_arguments"
    print_help = subprocess.check_output([str(command), "print", "--help"],
                                         cwd=outside, env=probe_env, text=True)
    assert all(word in print_help for word in ("watch", "pause", "resume", "cancel"))
    help_text = subprocess.check_output([str(command), "print", "watch", "--help"],
                                        cwd=outside, env=probe_env, text=True)
    assert "--timeout SECONDS" in help_text
    for action in ("plan", "start"):
        help_text = subprocess.check_output([str(command), "print", action, "--help"],
                                            cwd=outside, env=probe_env, text=True)
        assert "--reprint-from PREVIOUS_ATTEMPT_ID" in help_text
        assert "--slot-map PAINT_INDEX=SLOT" in help_text and "--slot" not in help_text.split()
        execution = ["--execute", "--plan-sha256", "a" * 64] if action == "start" else []
        for mode in ([], ["--json"]):
            failure = subprocess.run(
                [str(command), *mode, "print", action, str(gcode), "--name", "synthetic.gcode",
                 "--slot-map", SYNTHETIC_HOSTILE_URL,
                 "--auto-leveling", "on", "--vibration-compensation", "off", "--flow-calibration", "off", *execution],
                cwd=outside, env=probe_env, text=True, capture_output=True,
            )
            assert failure.returncode == 2 and not failure.stderr
            assert "SYNTHETIC_PRIVATE" not in failure.stdout and "--slot-map" in failure.stdout
            if mode:
                assert json.loads(failure.stdout)["error"]["code"] == "invalid_arguments"
            else:
                assert failure.stdout.count("Error (invalid_arguments):") == 1
    for action in ("pause", "resume", "cancel"):
        help_text = subprocess.check_output([str(command), "print", action, "--help"],
                                            cwd=outside, env=probe_env, text=True)
        assert "--execute" in help_text and "--filename" in help_text
    jobs_help = subprocess.check_output([str(command), "jobs", "--help"],
                                        cwd=outside, env=probe_env, text=True)
    assert "list" in jobs_help and "info" in jobs_help
    jobs_list_help = subprocess.check_output([str(command), "jobs", "list", "--help"],
                                             cwd=outside, env=probe_env, text=True)
    assert "--kind" in jobs_list_help and "--limit" in jobs_list_help
    jobs_info_help = subprocess.check_output([str(command), "jobs", "info", "--help"],
                                             cwd=outside, env=probe_env, text=True)
    assert "RECORD_ID" in jobs_info_help
    for shell in ("bash", "zsh", "fish"):
        completion = subprocess.check_output([str(command), "completion", shell],
                                             cwd=outside, env=probe_env, text=True)
        check_completion(completion, shell)
    assert not list(empty_home.iterdir())
    print(f"Python archives and independent installation verified: {version}")


if __name__ == "__main__":
    main()
