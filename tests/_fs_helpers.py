"""Cross-platform private filesystem and link helpers for offline unit tests."""
import os
from pathlib import Path
import subprocess

from kobra_lan import fs


def set_private(path, *, is_dir=False):
    fs.set_private_permissions(path, is_dir=is_dir)


def restore_private(path, *, is_dir=False):
    if os.path.lexists(path):
        fs.set_private_permissions(path, is_dir=is_dir)


def set_permissive(path, *, is_dir=False):
    if fs.IS_WINDOWS:
        fs._win_set_protected_dacl(path, is_dir=is_dir, extra_sids=("S-1-5-32-545",))
    else:
        Path(path).chmod(0o755 if is_dir else 0o644)


def make_private_dir(path):
    target = Path(path)
    target.mkdir(parents=True, mode=0o700, exist_ok=True)
    set_private(target, is_dir=True)
    return target


def write_private_text(path, text):
    target = Path(path)
    target.write_text(text, encoding="utf-8")
    set_private(target, is_dir=False)
    return target


def write_private_bytes(path, data):
    target = Path(path)
    target.write_bytes(data)
    set_private(target, is_dir=False)
    return target


def create_dir_link(link_path, target_path):
    link = Path(link_path)
    target = Path(target_path)
    if fs.IS_WINDOWS:
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
            capture_output=True,
            text=True,
            check=False,
        )
        if result.returncode != 0:
            raise OSError(f"mklink /J failed: {result.stderr or result.stdout}")
    else:
        link.symlink_to(target, target_is_directory=True)


def remove_dir_link(link_path):
    link = Path(link_path)
    if not (link.exists() or os.path.lexists(link)):
        return
    if fs.IS_WINDOWS:
        os.rmdir(link)
    else:
        link.unlink()


def is_dir_link(path):
    try:
        return fs.is_reparse_or_symlink(os.lstat(path))
    except OSError:
        return False


def create_file_symlink_or_none(link_path, target_path):
    """Create a file symlink; return False on unprivileged Windows hosts where symlinks are denied."""
    try:
        Path(link_path).symlink_to(target_path)
        return True
    except OSError:
        if fs.IS_WINDOWS:
            return False
        raise
