"""Shared local/CI standalone --onefile binary builder.

Stages allowlisted kobra_lan sources in a fresh temporary workspace, builds a
standalone PyInstaller --onefile executable with explicit hidden imports for
dynamic cryptography modules, and packages only the allowlisted archive members
(<stem>/<exe>, <stem>/LICENSE, <stem>/NOTICE.md) with normalized timestamps.
"""
import argparse
from datetime import datetime, timezone
import gzip
import hashlib
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import zipfile

try:
    from .binary_targets import (
        ARCHIVE_LICENSE_FILES,
        BINARY_TARGETS,
        BinaryTarget,
        TARGET_NAMES,
        detect_host_target,
        get_target,
    )
    from .build_deb import MODULES
    from .release_version import ROOT, source_version
except ImportError:
    from binary_targets import (
        ARCHIVE_LICENSE_FILES,
        BINARY_TARGETS,
        BinaryTarget,
        TARGET_NAMES,
        detect_host_target,
        get_target,
    )
    from build_deb import MODULES
    from release_version import ROOT, source_version


HIDDEN_IMPORTS = (
    "cryptography",
    "cryptography.x509",
    "cryptography.exceptions",
    "cryptography.hazmat.primitives.padding",
    "cryptography.hazmat.primitives.serialization",
    "cryptography.hazmat.primitives.ciphers",
    "cryptography.hazmat.primitives.ciphers.algorithms",
    "cryptography.hazmat.primitives.ciphers.modes",
)

ENTRY_SCRIPT_NAME = "_kobra_lan_entry.py"
ENTRY_SCRIPT_SOURCE = "from kobra_lan.cli import main\nraise SystemExit(main())\n"
ZIP_MIN_EPOCH = int(datetime(1980, 1, 1, tzinfo=timezone.utc).timestamp())


def resolve_source_date_epoch(root: Path = ROOT, explicit: int | None = None) -> int:
    """Resolve a deterministic Unix timestamp from argument, env, or HEAD commit."""
    if explicit is not None:
        epoch = int(explicit)
    elif (env_value := os.environ.get("SOURCE_DATE_EPOCH")) is not None:
        epoch = int(env_value.strip())
    else:
        raw = subprocess.check_output(
            ["git", "-C", str(root), "show", "-s", "--format=%ct", "HEAD"],
            text=True,
        ).strip()
        epoch = int(raw)
    if epoch < 0:
        raise ValueError(f"SOURCE_DATE_EPOCH must be non-negative; got {epoch}")
    return epoch


def _copy_regular_file(source: Path, destination: Path, *, mode: int = 0o644) -> None:
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"Refusing non-regular file or symlink in staging: {source}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, destination)
    if os.name != "nt":
        destination.chmod(mode)


def stage_sources(stage: Path, root: Path = ROOT) -> Path:
    """Copy allowlisted kobra_lan modules and license files into a clean staging directory."""
    stage.mkdir(parents=True, exist_ok=False)
    for module in MODULES:
        rel = Path("kobra_lan") / f"{module}.py"
        _copy_regular_file(root / rel, stage / rel, mode=0o644)
    for doc in ARCHIVE_LICENSE_FILES:
        _copy_regular_file(root / doc, stage / doc, mode=0o644)
    entry_script = stage / ENTRY_SCRIPT_NAME
    entry_script.write_text(ENTRY_SCRIPT_SOURCE, encoding="utf-8")
    if os.name != "nt":
        entry_script.chmod(0o644)
    return entry_script


def pyinstaller_command(
    python: Path | str,
    entry_script: Path,
    stage: Path,
    distpath: Path,
    workpath: Path,
    specpath: Path,
) -> list[str]:
    """Construct the PyInstaller --onefile command with explicit dynamic hidden imports."""
    command = [
        str(python),
        "-m",
        "PyInstaller",
        "--onefile",
        "--clean",
        "--noconfirm",
        "--name",
        "kobra-lan",
        "--paths",
        str(stage),
        "--distpath",
        str(distpath),
        "--workpath",
        str(workpath),
        "--specpath",
        str(specpath),
    ]
    for hidden in HIDDEN_IMPORTS:
        command.extend(["--hidden-import", hidden])
    command.append(str(entry_script))
    return command


def _zip_datetime(epoch: int) -> tuple[int, int, int, int, int, int]:
    clamped = max(epoch, ZIP_MIN_EPOCH)
    dt = datetime.fromtimestamp(clamped, timezone.utc)
    return (dt.year, dt.month, dt.day, dt.hour, dt.minute, dt.second)


def _write_tar_gz(archive_path: Path, entries: list[tuple[str, bytes, int]], epoch: int) -> None:
    with (
        archive_path.open("wb") as raw,
        gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=epoch) as gz,
        tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as archive,
    ):
        for member_name, payload, mode in entries:
            info = tarfile.TarInfo(name=member_name)
            info.size = len(payload)
            info.mode = mode
            info.mtime = epoch
            info.uid = 0
            info.gid = 0
            info.uname = ""
            info.gname = ""
            archive.addfile(info, _BytesReader(payload))


def _write_zip(
    archive_path: Path,
    entries: list[tuple[str, bytes, int]],
    target: BinaryTarget,
    epoch: int,
) -> None:
    dt_tuple = _zip_datetime(epoch)
    with zipfile.ZipFile(archive_path, mode="w", compression=zipfile.ZIP_DEFLATED) as archive:
        for member_name, payload, mode in entries:
            info = zipfile.ZipInfo(filename=member_name, date_time=dt_tuple)
            info.compress_type = zipfile.ZIP_DEFLATED
            if target.is_posix:
                info.create_system = 3
                info.external_attr = (stat.S_IFREG | mode) << 16
            else:
                info.create_system = 0
                info.external_attr = 0
            archive.writestr(info, payload)


def package_archive(
    binary_path: Path,
    target: BinaryTarget,
    version: str,
    output: Path,
    *,
    root: Path = ROOT,
    epoch: int,
) -> Path:
    """Package only <stem>/<exe>, <stem>/LICENSE, and <stem>/NOTICE.md deterministically."""
    if binary_path.is_symlink() or not binary_path.is_file():
        raise ValueError(f"Built binary must be a regular file, not a symlink: {binary_path}")
    stem = target.stem(version)
    entries: list[tuple[str, bytes, int]] = []
    for doc in ARCHIVE_LICENSE_FILES:
        doc_path = root / doc
        if doc_path.is_symlink() or not doc_path.is_file():
            raise ValueError(f"License file must be a regular file: {doc_path}")
        entries.append((f"{stem}/{doc}", doc_path.read_bytes(), 0o644))
    entries.append((f"{stem}/{target.executable}", binary_path.read_bytes(), 0o755))
    entries.sort(key=lambda item: item[0])

    output.mkdir(parents=True, exist_ok=True)
    archive_path = output / target.archive_name(version)
    if target.archive_ext == ".tar.gz":
        _write_tar_gz(archive_path, entries, epoch)
    elif target.archive_ext == ".zip":
        _write_zip(archive_path, entries, target, epoch)
    else:
        raise ValueError(f"Unsupported archive extension: {target.archive_ext}")
    return archive_path


class _BytesReader:
    """Minimal read-only file-like object over immutable bytes for tarfile.addfile."""

    def __init__(self, data: bytes):
        self._data = data
        self._pos = 0

    def read(self, size: int = -1) -> bytes:
        if size < 0:
            chunk = self._data[self._pos:]
            self._pos = len(self._data)
            return chunk
        chunk = self._data[self._pos:self._pos + size]
        self._pos += len(chunk)
        return chunk


def build_binary(
    *,
    output: Path,
    target_name: str | None = None,
    tag: str | None = None,
    python: Path | str = sys.executable,
    root: Path = ROOT,
    epoch: int | None = None,
    keep_work: bool = False,
) -> Path:
    """Build and archive a standalone --onefile binary for the current host target."""
    host_target = detect_host_target()
    resolved_name = host_target if target_name is None else target_name
    target = get_target(resolved_name)
    if target.name != host_target:
        raise ValueError(
            f"Target {target.name!r} does not match current host platform {host_target!r}; "
            "PyInstaller builds native executables only"
        )
    version = source_version(root=root, tag=tag)
    resolved_epoch = resolve_source_date_epoch(root=root, explicit=epoch)
    output_dir = output.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    work_ctx = (
        tempfile.TemporaryDirectory(prefix=f"work-{target.name}-", dir=output_dir)
        if not keep_work
        else None
    )
    try:
        work_root = Path(work_ctx.name) if work_ctx is not None else (output_dir / f"work-{target.name}")
        stage = work_root / "stage"
        pyi_root = work_root / "pyinstaller"
        distpath = pyi_root / "dist"
        workpath = pyi_root / "build"
        specpath = pyi_root / "spec"
        entry_script = stage_sources(stage, root=root)
        env = dict(os.environ, SOURCE_DATE_EPOCH=str(resolved_epoch), PYTHONHASHSEED="0")
        env.pop("PYTHONPATH", None)
        command = pyinstaller_command(python, entry_script, stage, distpath, workpath, specpath)
        subprocess.run(command, cwd=work_root, env=env, check=True)
        binary_path = distpath / target.executable
        if not binary_path.is_file():
            raise FileNotFoundError(f"Expected PyInstaller output missing: {binary_path}")
        if target.is_posix:
            binary_path.chmod(0o755)
        return package_archive(binary_path, target, version, output_dir, root=root, epoch=resolved_epoch)
    finally:
        if work_ctx is not None:
            work_ctx.cleanup()


def main(argv: list[str] | None = None) -> None:
    """CLI entrypoint for local and CI standalone binary builds."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="Directory to write the built archive into")
    parser.add_argument("--target", choices=TARGET_NAMES, default=None, help="Target platform (defaults to current host)")
    parser.add_argument("--tag", default=None, help="Optional release tag vX.Y.Z to verify against source version")
    parser.add_argument("--source-date-epoch", type=int, default=None,
                        help="Override SOURCE_DATE_EPOCH for deterministic archive timestamps")
    parser.add_argument("--keep-work", action="store_true", help="Retain temporary staging and PyInstaller build files")
    args = parser.parse_args(argv)
    archive = build_binary(
        output=args.output,
        target_name=args.target,
        tag=args.tag,
        python=sys.executable,
        epoch=args.source_date_epoch,
        keep_work=args.keep_work,
    )
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    print(f"{digest}  {archive}")


__all__ = [
    "ARCHIVE_LICENSE_FILES",
    "BINARY_TARGETS",
    "BinaryTarget",
    "HIDDEN_IMPORTS",
    "TARGET_NAMES",
    "build_binary",
    "detect_host_target",
    "get_target",
    "package_archive",
    "pyinstaller_command",
    "resolve_source_date_epoch",
    "stage_sources",
]

if __name__ == "__main__":
    main()
