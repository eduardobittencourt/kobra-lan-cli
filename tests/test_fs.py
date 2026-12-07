import errno
import os
from pathlib import Path
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from kobra_lan import fs


def _create_windows_junction(link_path, target_path):
    result = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link_path), str(target_path)],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode != 0:
        raise OSError(f"mklink /J failed: {result.stderr or result.stdout}")


class FilesystemAbstractionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_private_directory_and_file_creation_and_json_roundtrip(self):
        managed = self.root / "managed" / "nested"
        with fs.open_directory(managed, create=True, require_private=True) as handle:
            self.assertEqual(handle.path, fs.normalize_darwin_system_alias(managed))
            if fs.IS_WINDOWS:
                self.assertTrue(fs.is_dacl_protected(managed))
                self.assertTrue(fs._win_is_private_acl(managed))
                with self.assertRaises(OSError):
                    handle.fileno()
            else:
                self.assertIsInstance(handle.fileno(), int)
                self.assertEqual(stat.S_IMODE(managed.stat().st_mode), 0o700)

            fs.atomic_write_json(handle, "state.json", {"ok": True, "n": 42}, trailing_newline=True)
            data = fs.read_json_file(handle, "state.json")
            self.assertEqual(data, {"ok": True, "n": 42})
            self.assertEqual(fs.listdir_entries(handle), ["state.json"])

            state_path = managed / "state.json"
            if fs.IS_WINDOWS:
                self.assertTrue(fs.is_dacl_protected(state_path))
                self.assertTrue(fs._win_is_private_acl(state_path))
            else:
                self.assertEqual(stat.S_IMODE(state_path.stat().st_mode), 0o600)

            st = fs.stat_entry(handle, "state.json")
            self.assertTrue(fs.is_private_regular_entry(handle, "state.json", st, require_single_link=True))

    def test_open_relative_directory_and_remove_entries(self):
        base = self.root / "base"
        with fs.open_directory(base, create=True, require_private=True) as parent:
            with fs.open_relative_directory(parent, "child", create=True, require_private=True) as child:
                fs.write_bytes_private_exclusive(child, "secret.pem", b"line1\nline2\x1a\r\n")
                self.assertEqual((base / "child" / "secret.pem").read_bytes(), b"line1\nline2\x1a\r\n")
                fs.unlink_entry(child, "secret.pem")
            fs.rmdir_entry(parent, "child")
            self.assertFalse((base / "child").exists())

    def test_permissive_permissions_rejected(self):
        managed = self.root / "perm"
        with fs.open_directory(managed, create=True, require_private=True) as handle:
            fs.atomic_write_json(handle, "config.json", {"k": "v"})

        file_path = managed / "config.json"
        if fs.IS_WINDOWS:
            fs._win_set_protected_dacl(file_path, is_dir=False, extra_sids=("S-1-5-32-545",))
        else:
            file_path.chmod(0o644)

        with fs.open_directory(managed, require_private=True) as handle:
            with self.assertRaises(fs.PrivateStorageError):
                fs.read_json_file(handle, "config.json")
            st = fs.stat_entry(handle, "config.json")
            self.assertFalse(fs.is_private_regular_entry(handle, "config.json", st))

        if fs.IS_WINDOWS:
            fs._win_set_protected_dacl(managed, is_dir=True, extra_sids=("S-1-1-0",))
        else:
            managed.chmod(0o755)

        with self.assertRaises(fs.PrivateStorageError):
            fs.open_directory(managed, require_private=True)

        # Restore private DACL/mode so TemporaryDirectory cleanup is always clean.
        fs.set_private_permissions(managed, is_dir=True)
        fs.set_private_permissions(file_path, is_dir=False)

    def test_symlink_or_junction_rejected(self):
        real_dir = self.root / "real"
        with fs.open_directory(real_dir, create=True, require_private=True) as handle:
            fs.atomic_write_json(handle, "target.json", {"x": 1})

        link_dir = self.root / "linkdir"
        if fs.IS_WINDOWS:
            _create_windows_junction(link_dir, real_dir)
        else:
            link_dir.symlink_to(real_dir)

        try:
            self.assertTrue(fs.is_reparse_or_symlink(os.lstat(link_dir)))
            with self.assertRaises(OSError):
                fs.open_directory(link_dir, create=False, require_private=False)
            with fs.open_directory(self.root, create=False, require_private=False) as root_handle:
                with self.assertRaises(OSError):
                    fs.open_relative_directory(root_handle, "linkdir", create=False, require_private=False)
            with self.assertRaises(ValueError):
                fs.open_output_parent_nofollow(link_dir, "Test", ValueError)
        finally:
            if link_dir.exists() or os.path.lexists(link_dir):
                if fs.IS_WINDOWS:
                    os.rmdir(link_dir)
                else:
                    link_dir.unlink()

    def test_file_symlink_rejected_when_supported(self):
        managed = self.root / "symfile"
        with fs.open_directory(managed, create=True, require_private=True) as handle:
            fs.atomic_write_json(handle, "real.json", {"a": 1})
            link_file = managed / "link.json"
            try:
                link_file.symlink_to(managed / "real.json")
            except OSError:
                if fs.IS_WINDOWS:
                    self.skipTest("Unprivileged Windows account cannot create file symlinks")
                raise
            with self.assertRaises(OSError) as read_ctx:
                fs.open_file_read(handle, "link.json", require_private=False)
            self.assertEqual(read_ctx.exception.errno, errno.ELOOP)
            with patch.object(fs.os, "open", wraps=fs.os.open) as open_spy:
                with self.assertRaises(OSError) as lock_ctx:
                    with fs.acquire_file_lock(handle, "link.json", exclusive=True, create=False):
                        pass
            self.assertEqual(lock_ctx.exception.errno, errno.ELOOP)
            if fs.IS_WINDOWS:
                open_spy.assert_not_called()

    @unittest.skipUnless(fs.IS_WINDOWS, "Windows protected DACL enforcement test")
    def test_windows_unprotected_dacl_rejected_and_new_files_protected_at_creation(self):
        # Creating a private file in a non-private parent passes a protected DACL to CreateFileW.
        shared = self.root / "shared_parent"
        shared.mkdir()
        fs._win_set_protected_dacl(shared, is_dir=True, extra_sids=("S-1-5-32-545",))
        real_create_file = fs._kernel32.CreateFileW
        observed_protected = []

        def spy_create_file(path, access, share, sec_attr, disposition, flags, template):
            self.assertIsNotNone(sec_attr)
            sd_ptr = sec_attr._obj.lpSecurityDescriptor
            self.assertTrue(sd_ptr)
            control = fs.wintypes.WORD(0)
            revision = fs.wintypes.DWORD(0)
            self.assertTrue(
                fs._advapi32.GetSecurityDescriptorControl(
                    fs.ctypes.c_void_p(sd_ptr),
                    fs.ctypes.byref(control),
                    fs.ctypes.byref(revision),
                )
            )
            observed_protected.append(bool(control.value & fs._SE_DACL_PROTECTED))
            return real_create_file(path, access, share, sec_attr, disposition, flags, template)

        renamed = self.root / "shared_renamed"
        with fs.open_directory(shared, create=False, require_private=False) as parent:
            # While DirectoryHandle is held, NTFS blocks renaming the pinned directory.
            with self.assertRaises(OSError):
                shared.rename(renamed)
            with patch.object(fs._kernel32, "CreateFileW", side_effect=spy_create_file):
                fd = fs.create_private_file(parent, "secret.bin", binary=True, private=True)
            os.close(fd)
        self.assertEqual(observed_protected, [True])
        secret_path = shared / "secret.bin"
        self.assertTrue(fs.is_dacl_protected(secret_path))
        self.assertTrue(fs._win_is_private_acl(secret_path))

        # An unprotected DACL with only allowed owner/user/SYSTEM trustees is rejected on the protection bit alone.
        private_parent = self.root / "private_parent"
        private_parent.mkdir()
        fs.set_private_permissions(private_parent, is_dir=True)
        unprotected_dir = private_parent / "unprotected_dir"
        unprotected_dir.mkdir()
        fs.set_private_permissions(unprotected_dir, is_dir=True)
        # Clear SE_DACL_PROTECTED while inheriting only private_parent's owner-only ACEs.
        dacl_ptr = fs.ctypes.c_void_p()
        sd_ptr = fs.ctypes.c_void_p()
        err = fs._advapi32.GetNamedSecurityInfoW(
            os.fspath(unprotected_dir),
            fs._SE_FILE_OBJECT,
            fs._DACL_SECURITY_INFORMATION,
            None,
            None,
            fs.ctypes.byref(dacl_ptr),
            None,
            fs.ctypes.byref(sd_ptr),
        )
        self.assertEqual(err, 0)
        try:
            err = fs._advapi32.SetNamedSecurityInfoW(
                os.fspath(unprotected_dir),
                fs._SE_FILE_OBJECT,
                fs._DACL_SECURITY_INFORMATION | 0x20000000,
                None,
                None,
                dacl_ptr,
                None,
            )
            self.assertEqual(err, 0)
        finally:
            if sd_ptr.value:
                fs._kernel32.LocalFree(sd_ptr)
        user_sid, owner_sid = fs._win_current_user_and_owner_sids()
        allowed_owners = {user_sid, owner_sid}
        allowed_trustees = {user_sid, owner_sid, fs._SYSTEM_SID}
        obj_owner, protected, allowed_sids, has_unknown, has_null_dacl = fs._win_inspect_security(
            unprotected_dir
        )
        self.assertFalse(protected)
        self.assertFalse(has_unknown)
        self.assertFalse(has_null_dacl)
        self.assertIn(obj_owner, allowed_owners)
        self.assertTrue(allowed_sids)
        self.assertTrue(all(sid in allowed_trustees for sid in allowed_sids))
        with self.assertRaises(fs.PrivateStorageError):
            fs.open_directory(unprotected_dir, create=False, require_private=True)
        self.assertFalse(fs.is_dacl_protected(unprotected_dir))

    def test_shared_and_exclusive_nonblocking_locks(self):
        lock_dir = self.root / "locks"
        with fs.open_directory(lock_dir, create=True, require_private=True) as handle:
            with self.assertRaises(FileNotFoundError):
                with fs.acquire_file_lock(handle, ".test.lock", exclusive=False, create=False):
                    pass

            # Exclusive lock blocks second exclusive and shared locks.
            with fs.acquire_file_lock(handle, ".test.lock", exclusive=True, create=True):
                with self.assertRaises(BlockingIOError):
                    with fs.acquire_file_lock(handle, ".test.lock", exclusive=True, create=True, timeout=0.0):
                        pass
                busy = RuntimeError("busy")
                with self.assertRaises(RuntimeError):
                    with fs.acquire_file_lock(
                        handle,
                        ".test.lock",
                        exclusive=False,
                        create=False,
                        timeout=0.0,
                        busy_error=busy,
                    ):
                        pass

            # Two shared locks succeed simultaneously and block an exclusive lock.
            with fs.acquire_file_lock(handle, ".test.lock", exclusive=False, create=False):
                with fs.acquire_file_lock(handle, ".test.lock", exclusive=False, create=False):
                    with self.assertRaises(BlockingIOError):
                        with fs.acquire_file_lock(handle, ".test.lock", exclusive=True, create=True, timeout=0.0):
                            pass

            # Single-link enforcement rejects hardlinked lock files.
            fs.link_entry(handle, ".test.lock", handle, ".test.lock.extra")
            with self.assertRaises(fs.PrivateStorageError):
                with fs.acquire_file_lock(
                    handle, ".test.lock", exclusive=True, create=True, require_single_link=True
                ):
                    pass
            fs.unlink_entry(handle, ".test.lock.extra")

            # After removing the extra hardlink, exclusive lock succeeds again.
            with fs.acquire_file_lock(
                handle, ".test.lock", exclusive=True, create=True, require_single_link=True
            ):
                pass

    def test_no_replace_hardlink_publication_and_same_directory(self):
        parent_path = self.root / "pub"
        with fs.open_directory(parent_path, create=True, require_private=True) as parent:
            with fs.open_relative_directory(parent, ".stage", create=True, require_private=True) as stage:
                fs.write_bytes_private_exclusive(stage, "candidate.json", b'{"ok":true}')
                fs.link_entry(stage, "candidate.json", parent, "config.json")
                self.assertTrue(fs.same_entry(stage, "candidate.json", parent, "config.json"))
                with self.assertRaises(FileExistsError):
                    fs.link_entry(stage, "candidate.json", parent, "config.json")
                fs.unlink_entry(stage, "candidate.json")
            self.assertEqual((parent_path / "config.json").read_bytes(), b'{"ok":true}')

            with fs.open_directory(parent_path, create=False, require_private=True) as second:
                self.assertTrue(fs.same_directory(parent, second))

            other_path = self.root / "other"
            with fs.open_directory(other_path, create=True, require_private=True) as other:
                self.assertFalse(fs.same_directory(parent, other))

    def test_write_binary_atomic_preserves_exact_bytes_including_lf_and_ctrl_z(self):
        payload = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\n\x1a\x00\xff\xfe\r\n"
        out_dir = self.root / "bin"
        with fs.open_directory(out_dir, create=True, require_private=True) as handle:
            fs.write_binary_atomic(
                handle,
                "preview.png",
                payload,
                overwrite=False,
                suffix=".png",
                exists_error=FileExistsError("exists"),
            )
            self.assertEqual((out_dir / "preview.png").read_bytes(), payload)

            exists_err = FileExistsError("exists")
            with self.assertRaises(FileExistsError):
                fs.write_binary_atomic(
                    handle,
                    "preview.png",
                    b"other",
                    overwrite=False,
                    suffix=".png",
                    exists_error=exists_err,
                )
            self.assertEqual((out_dir / "preview.png").read_bytes(), payload)

            updated = b"\x89PNG\r\n\x1a\nupdated\n\x1a\n"
            fs.write_binary_atomic(handle, "preview.png", updated, overwrite=True, suffix=".png")
            self.assertEqual((out_dir / "preview.png").read_bytes(), updated)

    def test_normalize_darwin_system_alias_only_on_darwin(self):
        with patch.object(fs.sys, "platform", "linux"):
            self.assertEqual(fs.normalize_darwin_system_alias("/var/folders/test"), Path(os.path.abspath("/var/folders/test")))


if __name__ == "__main__":
    unittest.main()
