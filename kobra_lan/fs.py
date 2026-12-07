"""Cross-platform private filesystem traversal, ACL/mode enforcement, locking, and atomic I/O."""
from contextlib import contextmanager
import ctypes
import errno
import io
import json
import os
from pathlib import Path
import stat
import sys
import time
import uuid

IS_WINDOWS = os.name == "nt"

if IS_WINDOWS:
    from ctypes import wintypes
    import msvcrt
else:
    import fcntl

O_BINARY = getattr(os, "O_BINARY", 0)
O_CLOEXEC = getattr(os, "O_CLOEXEC", 0)
O_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
O_DIRECTORY = getattr(os, "O_DIRECTORY", 0)
O_NONBLOCK = getattr(os, "O_NONBLOCK", 0)

DIRECTORY_FLAGS = 0 if IS_WINDOWS else (os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
DARWIN_SYSTEM_ROOT_ALIASES = frozenset(("var", "tmp"))
DEFAULT_PRIVATE_MESSAGE = "Managed storage must be user-owned with directories 0700 and files 0600"
DEFAULT_WINDOWS_PRIVATE_MESSAGE = (
    "Managed storage must be owned by the current user with protected private permissions"
)
_SYMLINK_ERROR_MESSAGE = "Symbolic links and NTFS reparse points are not allowed"
_NOT_A_DIRECTORY_MESSAGE = "Not a directory"


class PrivateStorageError(OSError):
    """Raised when managed storage violates private ownership, permission, or reparse-point checks."""


def _validate_entry_name(name):
    if (
        not isinstance(name, str)
        or not name
        or name in (".", "..")
        or any(ch in name for ch in ("/", "\\", "\x00"))
    ):
        raise ValueError("Invalid directory entry name")
    return name


def is_reparse_or_symlink(info):
    """Return True if an os.stat_result represents a symlink or Windows NTFS reparse point."""
    if stat.S_ISLNK(info.st_mode):
        return True
    if IS_WINDOWS:
        reparse_flag = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
        return bool(getattr(info, "st_file_attributes", 0) & reparse_flag)
    return False


def normalize_darwin_system_alias(path):
    """Canonicalize only verified root-owned macOS /var and /tmp system aliases."""
    normalized = Path(os.path.abspath(path))
    if sys.platform != "darwin":
        return normalized
    parts = normalized.parts
    if len(parts) < 2 or parts[1] not in DARWIN_SYSTEM_ROOT_ALIASES:
        return normalized
    alias = parts[1]
    alias_path = os.path.join("/", alias)
    try:
        info = os.lstat(alias_path)
    except OSError:
        return normalized
    if not stat.S_ISLNK(info.st_mode) or info.st_uid != 0:
        return normalized
    try:
        target = os.readlink(alias_path)
    except OSError:
        return normalized
    expected = (os.path.join("private", alias), os.path.join("/", "private", alias))
    if target not in expected:
        return normalized
    return Path("/", "private", alias, *parts[2:])


if IS_WINDOWS:
    _ERROR_SUCCESS = 0
    _ERROR_LOCK_VIOLATION = 33
    _INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    _FILE_LIST_DIRECTORY = 0x0001
    _FILE_READ_ATTRIBUTES = 0x0080
    _FILE_SHARE_READ = 0x00000001
    _FILE_SHARE_WRITE = 0x00000002
    _FILE_SHARE_DELETE = 0x00000004
    _OPEN_EXISTING = 3
    _FILE_FLAG_BACKUP_SEMANTICS = 0x02000000
    _FILE_FLAG_OPEN_REPARSE_POINT = 0x00200000
    _FILE_ATTRIBUTE_DIRECTORY = 0x0010
    _FILE_ATTRIBUTE_REPARSE_POINT = 0x0400

    _LOCKFILE_FAIL_IMMEDIATELY = 0x00000001
    _LOCKFILE_EXCLUSIVE_LOCK = 0x00000002

    _TOKEN_QUERY = 0x0008
    _TOKEN_USER_CLASS = 1
    _TOKEN_OWNER_CLASS = 4

    _SE_FILE_OBJECT = 1
    _OWNER_SECURITY_INFORMATION = 0x00000001
    _DACL_SECURITY_INFORMATION = 0x00000004
    _PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000
    _SE_DACL_PROTECTED = 0x1000

    _SET_ACCESS = 2
    _NO_INHERITANCE = 0x0
    _SUB_CONTAINERS_AND_OBJECTS_INHERIT = 0x3
    _TRUSTEE_IS_SID = 0
    _TRUSTEE_IS_UNKNOWN = 0
    _FILE_ALL_ACCESS = 0x001F01FF

    _ACL_SIZE_INFORMATION_CLASS = 2
    _ACCESS_ALLOWED_ACE_TYPE = 0
    _ACCESS_DENIED_ACE_TYPE = 1
    _SYSTEM_SID = "S-1-5-18"
    _GENERIC_READ = 0x80000000
    _GENERIC_WRITE = 0x40000000
    _CREATE_NEW = 1
    _FILE_ATTRIBUTE_NORMAL = 0x00000080
    _SDDL_REVISION_1 = 1
    _THREAD_TERMINATE = 0x0001

    class _SecurityAttributes(ctypes.Structure):
        _fields_ = [
            ("nLength", wintypes.DWORD),
            ("lpSecurityDescriptor", ctypes.c_void_p),
            ("bInheritHandle", wintypes.BOOL),
        ]

    class _FILETIME(ctypes.Structure):
        _fields_ = [
            ("dwLowDateTime", wintypes.DWORD),
            ("dwHighDateTime", wintypes.DWORD),
        ]

    class _ByHandleFileInformation(ctypes.Structure):
        _fields_ = [
            ("dwFileAttributes", wintypes.DWORD),
            ("ftCreationTime", _FILETIME),
            ("ftLastAccessTime", _FILETIME),
            ("ftLastWriteTime", _FILETIME),
            ("dwVolumeSerialNumber", wintypes.DWORD),
            ("nFileSizeHigh", wintypes.DWORD),
            ("nFileSizeLow", wintypes.DWORD),
            ("nNumberOfLinks", wintypes.DWORD),
            ("nFileIndexHigh", wintypes.DWORD),
            ("nFileIndexLow", wintypes.DWORD),
        ]

    class _OVERLAPPED(ctypes.Structure):
        _fields_ = [
            ("Internal", ctypes.c_void_p),
            ("InternalHigh", ctypes.c_void_p),
            ("Offset", wintypes.DWORD),
            ("OffsetHigh", wintypes.DWORD),
            ("hEvent", wintypes.HANDLE),
        ]

    class _SidAndAttributes(ctypes.Structure):
        _fields_ = [
            ("Sid", ctypes.c_void_p),
            ("Attributes", wintypes.DWORD),
        ]

    class _TokenUser(ctypes.Structure):
        _fields_ = [("User", _SidAndAttributes)]

    class _TokenOwner(ctypes.Structure):
        _fields_ = [("Owner", ctypes.c_void_p)]

    class _TrusteeW(ctypes.Structure):
        _fields_ = [
            ("pMultipleTrustee", ctypes.c_void_p),
            ("MultipleTrusteeOperation", wintypes.DWORD),
            ("TrusteeForm", wintypes.DWORD),
            ("TrusteeType", wintypes.DWORD),
            ("ptstrName", ctypes.c_void_p),
        ]

    class _ExplicitAccessW(ctypes.Structure):
        _fields_ = [
            ("grfAccessPermissions", wintypes.DWORD),
            ("grfAccessMode", wintypes.DWORD),
            ("grfInheritance", wintypes.DWORD),
            ("Trustee", _TrusteeW),
        ]

    class _AclSizeInformation(ctypes.Structure):
        _fields_ = [
            ("AceCount", wintypes.DWORD),
            ("AclBytesInUse", wintypes.DWORD),
            ("AclBytesFree", wintypes.DWORD),
        ]

    class _AceHeader(ctypes.Structure):
        _fields_ = [
            ("AceType", ctypes.c_ubyte),
            ("AceFlags", ctypes.c_ubyte),
            ("AceSize", wintypes.WORD),
        ]

    class _AccessAllowedAce(ctypes.Structure):
        _fields_ = [
            ("Header", _AceHeader),
            ("Mask", wintypes.DWORD),
            ("SidStart", wintypes.DWORD),
        ]

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)

    _kernel32.GetCurrentProcess.argtypes = []
    _kernel32.GetCurrentProcess.restype = wintypes.HANDLE

    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL

    _kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    _kernel32.LocalFree.restype = ctypes.c_void_p

    _kernel32.CreateFileW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    _kernel32.CreateFileW.restype = ctypes.c_void_p

    _kernel32.GetFileInformationByHandle.argtypes = [
        wintypes.HANDLE,
        ctypes.POINTER(_ByHandleFileInformation),
    ]
    _kernel32.GetFileInformationByHandle.restype = wintypes.BOOL

    _kernel32.LockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_OVERLAPPED),
    ]
    _kernel32.LockFileEx.restype = wintypes.BOOL

    _kernel32.UnlockFileEx.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(_OVERLAPPED),
    ]
    _kernel32.UnlockFileEx.restype = wintypes.BOOL

    _kernel32.WriteFile.argtypes = [
        wintypes.HANDLE,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    _kernel32.WriteFile.restype = wintypes.BOOL

    _kernel32.OpenThread.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenThread.restype = wintypes.HANDLE

    _kernel32.CancelSynchronousIo.argtypes = [wintypes.HANDLE]
    _kernel32.CancelSynchronousIo.restype = wintypes.BOOL

    _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(wintypes.ULONG),
    ]
    _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype = wintypes.BOOL

    _advapi32.OpenProcessToken.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
    ]
    _advapi32.OpenProcessToken.restype = wintypes.BOOL

    _advapi32.GetTokenInformation.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
    ]
    _advapi32.GetTokenInformation.restype = wintypes.BOOL

    _advapi32.ConvertSidToStringSidW.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _advapi32.ConvertSidToStringSidW.restype = wintypes.BOOL

    _advapi32.ConvertStringSidToSidW.argtypes = [
        wintypes.LPCWSTR,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _advapi32.ConvertStringSidToSidW.restype = wintypes.BOOL

    _advapi32.SetEntriesInAclW.argtypes = [
        wintypes.ULONG,
        ctypes.POINTER(_ExplicitAccessW),
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _advapi32.SetEntriesInAclW.restype = wintypes.DWORD

    _advapi32.SetNamedSecurityInfoW.argtypes = [
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
        ctypes.c_void_p,
    ]
    _advapi32.SetNamedSecurityInfoW.restype = wintypes.DWORD

    _advapi32.GetNamedSecurityInfoW.argtypes = [
        wintypes.LPWSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _advapi32.GetNamedSecurityInfoW.restype = wintypes.DWORD

    _advapi32.GetSecurityDescriptorControl.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(wintypes.WORD),
        ctypes.POINTER(wintypes.DWORD),
    ]
    _advapi32.GetSecurityDescriptorControl.restype = wintypes.BOOL

    _advapi32.GetAclInformation.argtypes = [
        ctypes.c_void_p,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
    ]
    _advapi32.GetAclInformation.restype = wintypes.BOOL

    _advapi32.GetAce.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    _advapi32.GetAce.restype = wintypes.BOOL

    def _win_sid_to_string(sid_ptr):
        str_ptr = ctypes.c_void_p()
        if not _advapi32.ConvertSidToStringSidW(sid_ptr, ctypes.byref(str_ptr)):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            return ctypes.wstring_at(str_ptr.value)
        finally:
            if str_ptr.value:
                _kernel32.LocalFree(str_ptr)

    def _win_query_token_info(token_handle, info_class):
        needed = wintypes.DWORD(0)
        _advapi32.GetTokenInformation(token_handle, info_class, None, 0, ctypes.byref(needed))
        if needed.value == 0:
            raise ctypes.WinError(ctypes.get_last_error())
        buf = ctypes.create_string_buffer(needed.value)
        if not _advapi32.GetTokenInformation(
            token_handle, info_class, buf, needed.value, ctypes.byref(needed)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return buf

    def _win_current_user_and_owner_sids():
        """Return (token_user_sid, token_owner_sid) string SIDs for the current process."""
        token = wintypes.HANDLE()
        if not _advapi32.OpenProcessToken(
            _kernel32.GetCurrentProcess(), _TOKEN_QUERY, ctypes.byref(token)
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            user_buf = _win_query_token_info(token, _TOKEN_USER_CLASS)
            user_struct = ctypes.cast(user_buf, ctypes.POINTER(_TokenUser)).contents
            user_sid = _win_sid_to_string(user_struct.User.Sid)

            owner_buf = _win_query_token_info(token, _TOKEN_OWNER_CLASS)
            owner_struct = ctypes.cast(owner_buf, ctypes.POINTER(_TokenOwner)).contents
            owner_sid = _win_sid_to_string(owner_struct.Owner)
            return user_sid, owner_sid
        finally:
            _kernel32.CloseHandle(token)

    def _win_set_protected_dacl(path, *, is_dir=False, extra_sids=()):
        """Apply a protected DACL granting full control only to current user/owner SIDs (and any extra_sids)."""
        user_sid, owner_sid = _win_current_user_and_owner_sids()
        sid_strings = []
        for sid in (user_sid, owner_sid, *extra_sids):
            if sid and sid not in sid_strings:
                sid_strings.append(sid)

        inheritance = _SUB_CONTAINERS_AND_OBJECTS_INHERIT if is_dir else _NO_INHERITANCE
        sid_ptrs = []
        new_acl = ctypes.c_void_p()
        try:
            entries = (_ExplicitAccessW * len(sid_strings))()
            for index, sid_str in enumerate(sid_strings):
                sid_ptr = ctypes.c_void_p()
                if not _advapi32.ConvertStringSidToSidW(sid_str, ctypes.byref(sid_ptr)):
                    raise ctypes.WinError(ctypes.get_last_error())
                sid_ptrs.append(sid_ptr)
                ea = entries[index]
                ea.grfAccessPermissions = _FILE_ALL_ACCESS
                ea.grfAccessMode = _SET_ACCESS
                ea.grfInheritance = inheritance
                ea.Trustee.pMultipleTrustee = None
                ea.Trustee.MultipleTrusteeOperation = 0
                ea.Trustee.TrusteeForm = _TRUSTEE_IS_SID
                ea.Trustee.TrusteeType = _TRUSTEE_IS_UNKNOWN
                ea.Trustee.ptstrName = sid_ptr.value

            err = _advapi32.SetEntriesInAclW(
                len(sid_strings), entries, None, ctypes.byref(new_acl)
            )
            if err != _ERROR_SUCCESS:
                raise ctypes.WinError(err)

            err = _advapi32.SetNamedSecurityInfoW(
                os.fspath(path),
                _SE_FILE_OBJECT,
                _DACL_SECURITY_INFORMATION | _PROTECTED_DACL_SECURITY_INFORMATION,
                None,
                None,
                new_acl,
                None,
            )
            if err != _ERROR_SUCCESS:
                raise ctypes.WinError(err)
        finally:
            if new_acl.value:
                _kernel32.LocalFree(new_acl)
            for sid_ptr in sid_ptrs:
                if sid_ptr.value:
                    _kernel32.LocalFree(sid_ptr)

    def _win_inspect_security(path):
        """Return (owner_sid, is_dacl_protected, allowed_sids, has_unknown_allow_ace, has_null_dacl)."""
        owner_ptr = ctypes.c_void_p()
        dacl_ptr = ctypes.c_void_p()
        sd_ptr = ctypes.c_void_p()
        err = _advapi32.GetNamedSecurityInfoW(
            os.fspath(path),
            _SE_FILE_OBJECT,
            _OWNER_SECURITY_INFORMATION | _DACL_SECURITY_INFORMATION,
            ctypes.byref(owner_ptr),
            None,
            ctypes.byref(dacl_ptr),
            None,
            ctypes.byref(sd_ptr),
        )
        if err != _ERROR_SUCCESS:
            raise ctypes.WinError(err)
        try:
            if not owner_ptr.value:
                return None, False, (), True, True
            owner_sid = _win_sid_to_string(owner_ptr.value)

            control = wintypes.WORD(0)
            revision = wintypes.DWORD(0)
            if not _advapi32.GetSecurityDescriptorControl(
                sd_ptr, ctypes.byref(control), ctypes.byref(revision)
            ):
                raise ctypes.WinError(ctypes.get_last_error())
            dacl_protected = bool(control.value & _SE_DACL_PROTECTED)

            if not dacl_ptr.value:
                return owner_sid, dacl_protected, (), True, True

            size_info = _AclSizeInformation()
            if not _advapi32.GetAclInformation(
                dacl_ptr,
                ctypes.byref(size_info),
                ctypes.sizeof(size_info),
                _ACL_SIZE_INFORMATION_CLASS,
            ):
                raise ctypes.WinError(ctypes.get_last_error())

            allowed_sids = []
            has_unknown_allow_ace = False
            sid_offset = _AccessAllowedAce.SidStart.offset
            for index in range(size_info.AceCount):
                ace_ptr = ctypes.c_void_p()
                if not _advapi32.GetAce(dacl_ptr, index, ctypes.byref(ace_ptr)):
                    raise ctypes.WinError(ctypes.get_last_error())
                header = ctypes.cast(ace_ptr, ctypes.POINTER(_AceHeader)).contents
                if header.AceType == _ACCESS_ALLOWED_ACE_TYPE:
                    trustee_sid = _win_sid_to_string(ctypes.c_void_p(ace_ptr.value + sid_offset))
                    allowed_sids.append(trustee_sid)
                elif header.AceType == _ACCESS_DENIED_ACE_TYPE:
                    continue
                else:
                    has_unknown_allow_ace = True
            return owner_sid, dacl_protected, tuple(allowed_sids), has_unknown_allow_ace, False
        finally:
            if sd_ptr.value:
                _kernel32.LocalFree(sd_ptr)

    def _win_is_private_acl(path):
        """Return True iff owner is current user/owner and DACL is protected and permits only current user/owner/SYSTEM."""
        user_sid, owner_sid = _win_current_user_and_owner_sids()
        allowed_owners = {user_sid, owner_sid}
        allowed_trustees = {user_sid, owner_sid, _SYSTEM_SID}
        obj_owner, protected, allowed_sids, has_unknown, has_null_dacl = _win_inspect_security(path)
        if not protected or has_null_dacl or has_unknown or obj_owner not in allowed_owners:
            return False
        if not allowed_sids:
            return False
        if not any(sid in allowed_owners for sid in allowed_sids):
            return False
        return all(sid in allowed_trustees for sid in allowed_sids)

    def is_dacl_protected(path):
        """Return True if path has a protected Windows DACL (Windows-only diagnostic helper)."""
        _, protected, _, _, has_null_dacl = _win_inspect_security(path)
        return protected and not has_null_dacl

    def _win_open_dir_handle(path):
        # Omit FILE_SHARE_DELETE so NTFS blocks renaming or deleting the held
        # directory (or its ancestors) while this DirectoryHandle remains open.
        handle = _kernel32.CreateFileW(
            os.fspath(path),
            _FILE_LIST_DIRECTORY | _FILE_READ_ATTRIBUTES,
            _FILE_SHARE_READ | _FILE_SHARE_WRITE,
            None,
            _OPEN_EXISTING,
            _FILE_FLAG_BACKUP_SEMANTICS | _FILE_FLAG_OPEN_REPARSE_POINT,
            None,
        )
        if handle is None or handle == _INVALID_HANDLE_VALUE:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            info = _ByHandleFileInformation()
            if not _kernel32.GetFileInformationByHandle(handle, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            if info.dwFileAttributes & _FILE_ATTRIBUTE_REPARSE_POINT:
                raise OSError(errno.ELOOP, _SYMLINK_ERROR_MESSAGE, os.fspath(path))
            if not (info.dwFileAttributes & _FILE_ATTRIBUTE_DIRECTORY):
                raise NotADirectoryError(errno.ENOTDIR, _NOT_A_DIRECTORY_MESSAGE, os.fspath(path))
            identity = (
                info.dwVolumeSerialNumber,
                (info.nFileIndexHigh << 32) | info.nFileIndexLow,
            )
            return handle, identity
        except BaseException:
            _kernel32.CloseHandle(handle)
            raise

    def _win_file_info_for_fd(fd):
        osf = msvcrt.get_osfhandle(fd)
        info = _ByHandleFileInformation()
        if not _kernel32.GetFileInformationByHandle(wintypes.HANDLE(osf), ctypes.byref(info)):
            raise ctypes.WinError(ctypes.get_last_error())
        return info

    def _win_lock_fd(fd, *, exclusive):
        osf = msvcrt.get_osfhandle(fd)
        flags = _LOCKFILE_FAIL_IMMEDIATELY | (_LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0)
        overlapped = _OVERLAPPED()
        if not _kernel32.LockFileEx(
            wintypes.HANDLE(osf), flags, 0, 1, 0, ctypes.byref(overlapped)
        ):
            err = ctypes.get_last_error()
            if err == _ERROR_LOCK_VIOLATION:
                raise BlockingIOError(errno.EAGAIN, "Resource temporarily unavailable")
            raise ctypes.WinError(err)

    def _win_unlock_fd(fd):
        osf = msvcrt.get_osfhandle(fd)
        overlapped = _OVERLAPPED()
        _kernel32.UnlockFileEx(wintypes.HANDLE(osf), 0, 1, 0, ctypes.byref(overlapped))

    def _win_build_private_sd(*, is_dir=False):
        """Build a self-relative SECURITY_DESCRIPTOR with a protected owner-only DACL via SDDL."""
        user_sid, owner_sid = _win_current_user_and_owner_sids()
        sids = [user_sid]
        if owner_sid and owner_sid != user_sid:
            sids.append(owner_sid)
        ace_flags = "OICI" if is_dir else ""
        aces = "".join(f"(A;{ace_flags};FA;;;{sid})" for sid in sids)
        sd_ptr = ctypes.c_void_p()
        if not _advapi32.ConvertStringSecurityDescriptorToSecurityDescriptorW(
            f"D:P{aces}", _SDDL_REVISION_1, ctypes.byref(sd_ptr), None
        ):
            raise ctypes.WinError(ctypes.get_last_error())
        return sd_ptr

    def _win_create_new_file_fd(file_path, *, read_write=False, private=True):
        """Atomically create a new regular file on Windows with a protected DACL from creation."""
        sd_ptr = _win_build_private_sd(is_dir=False) if private else None
        try:
            sec_attr_ref = None
            if sd_ptr is not None:
                sec_attr = _SecurityAttributes(
                    ctypes.sizeof(_SecurityAttributes), sd_ptr.value, False
                )
                sec_attr_ref = ctypes.byref(sec_attr)
            access = (_GENERIC_READ | _GENERIC_WRITE) if read_write else _GENERIC_WRITE
            handle = _kernel32.CreateFileW(
                os.fspath(file_path),
                access,
                _FILE_SHARE_READ | _FILE_SHARE_WRITE | _FILE_SHARE_DELETE,
                sec_attr_ref,
                _CREATE_NEW,
                _FILE_ATTRIBUTE_NORMAL | _FILE_FLAG_OPEN_REPARSE_POINT,
                None,
            )
            if handle is None or handle == _INVALID_HANDLE_VALUE:
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            if sd_ptr is not None and sd_ptr.value:
                _kernel32.LocalFree(sd_ptr)
        try:
            return msvcrt.open_osfhandle(handle, 0)
        except BaseException:
            _kernel32.CloseHandle(handle)
            raise

    def win_write_fd(fd, data):
        """Write bytes via Win32 WriteFile; return (bytes_written, win_error_code)."""
        osf = msvcrt.get_osfhandle(fd)
        raw = bytes(data)
        buf = ctypes.create_string_buffer(raw, len(raw))
        written = wintypes.DWORD(0)
        if _kernel32.WriteFile(wintypes.HANDLE(osf), buf, len(raw), ctypes.byref(written), None):
            return written.value, 0
        return written.value, ctypes.get_last_error()

    def cancel_synchronous_io(native_thread_id):
        """Cancel pending synchronous Win32 I/O on the target thread."""
        thread_handle = _kernel32.OpenThread(_THREAD_TERMINATE, False, native_thread_id)
        if not thread_handle:
            return False
        try:
            return bool(_kernel32.CancelSynchronousIo(thread_handle))
        finally:
            _kernel32.CloseHandle(thread_handle)


class DirectoryHandle:
    """Cross-platform pinned directory reference (fd on POSIX, Win32 directory handle on Windows)."""

    def __init__(self, path, *, fd=None, win_handle=None, win_identity=None):
        self.path = Path(path)
        self._fd = fd
        self._win_handle = win_handle
        self._win_identity = win_identity
        self._closed = False

    @property
    def closed(self):
        return self._closed

    def fileno(self):
        if self._closed:
            raise OSError(errno.EBADF, "Bad file descriptor")
        if self._fd is None:
            raise io.UnsupportedOperation("DirectoryHandle has no POSIX file descriptor on Windows")
        return self._fd

    def identity(self):
        if self._closed:
            raise OSError(errno.EBADF, "Bad file descriptor")
        if IS_WINDOWS:
            info = _ByHandleFileInformation()
            if not _kernel32.GetFileInformationByHandle(self._win_handle, ctypes.byref(info)):
                raise ctypes.WinError(ctypes.get_last_error())
            return (
                info.dwVolumeSerialNumber,
                (info.nFileIndexHigh << 32) | info.nFileIndexLow,
            )
        current = os.fstat(self._fd)
        return (current.st_dev, current.st_ino)

    def entry_path(self, name):
        safe = _validate_entry_name(name)
        return self.path / safe

    def close(self):
        if self._closed:
            return
        self._closed = True
        if self._fd is not None:
            fd = self._fd
            self._fd = None
            os.close(fd)
        if self._win_handle is not None:
            handle = self._win_handle
            self._win_handle = None
            _kernel32.CloseHandle(handle)

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        self.close()


def _as_handle(handle):
    if isinstance(handle, DirectoryHandle):
        return handle
    raise TypeError("Expected a DirectoryHandle")


def set_private_permissions(path, *, is_dir=False):
    """Enforce private user-only permissions on a file or directory."""
    if IS_WINDOWS:
        _win_set_protected_dacl(path, is_dir=is_dir)
    else:
        os.chmod(path, 0o700 if is_dir else 0o600)


def check_private_dir(handle, *, error_cls=PrivateStorageError, message=None):
    """Verify that an open DirectoryHandle points to a private user-owned directory."""
    handle = _as_handle(handle)
    if IS_WINDOWS:
        msg = message or DEFAULT_WINDOWS_PRIVATE_MESSAGE
        st = os.lstat(handle.path)
        if is_reparse_or_symlink(st) or not stat.S_ISDIR(st.st_mode):
            raise error_cls(msg)
        current_handle, current_id = _win_open_dir_handle(handle.path)
        _kernel32.CloseHandle(current_handle)
        if current_id != handle.identity():
            raise error_cls(msg)
        if not _win_is_private_acl(handle.path):
            raise error_cls(msg)
        return
    msg = message or DEFAULT_PRIVATE_MESSAGE
    current = os.fstat(handle.fileno())
    if current.st_uid != os.geteuid() or not stat.S_ISDIR(current.st_mode) or stat.S_IMODE(current.st_mode) != 0o700:
        raise error_cls(msg)


def _check_private_file_windows(fd, path, error_cls, message, require_single_link):
    msg = message or DEFAULT_WINDOWS_PRIVATE_MESSAGE
    if path is None:
        raise ValueError("Windows private file validation requires the file path")
    st = os.lstat(path)
    if is_reparse_or_symlink(st) or not stat.S_ISREG(st.st_mode):
        raise error_cls(msg)
    info = _win_file_info_for_fd(fd)
    if info.dwFileAttributes & (_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY):
        raise error_cls(msg)
    if require_single_link and info.nNumberOfLinks != 1:
        raise error_cls(msg)
    fd_st = os.fstat(fd)
    if (st.st_dev, st.st_ino) != (fd_st.st_dev, fd_st.st_ino) or not _win_is_private_acl(path):
        raise error_cls(msg)


def _check_private_file_posix(fd, error_cls, message, require_single_link):
    msg = message or DEFAULT_PRIVATE_MESSAGE
    current = os.fstat(fd)
    if (
        current.st_uid != os.geteuid()
        or not stat.S_ISREG(current.st_mode)
        or stat.S_IMODE(current.st_mode) != 0o600
        or (require_single_link and current.st_nlink != 1)
    ):
        raise error_cls(msg)


def check_private_file(
    fd,
    *,
    path=None,
    error_cls=PrivateStorageError,
    message=None,
    require_single_link=False,
):
    """Verify that an open file descriptor refers to a private user-owned regular file."""
    if IS_WINDOWS:
        _check_private_file_windows(fd, path, error_cls, message, require_single_link)
        return
    _check_private_file_posix(fd, error_cls, message, require_single_link)


def check_private_file_path(path, *, error_cls=PrivateStorageError, message=None):
    """Validate private permissions for an existing config or PEM file path across platforms."""
    target = Path(path)
    if IS_WINDOWS:
        msg = message or DEFAULT_WINDOWS_PRIVATE_MESSAGE
        st = os.lstat(target)
        if is_reparse_or_symlink(st) or not stat.S_ISREG(st.st_mode):
            raise error_cls(msg)
        if not _win_is_private_acl(target):
            raise error_cls(msg)
        return
    msg = message or DEFAULT_PRIVATE_MESSAGE
    if stat.S_IMODE(target.stat().st_mode) & 0o077:
        raise error_cls(msg)


def is_private_regular_entry(handle, name, current_stat, *, require_single_link=False):
    """Return True if an already-statted entry in handle is a private user-owned regular file."""
    if not stat.S_ISREG(current_stat.st_mode) or is_reparse_or_symlink(current_stat):
        return False
    if require_single_link and current_stat.st_nlink != 1:
        return False
    if IS_WINDOWS:
        try:
            return _win_is_private_acl(handle.entry_path(name))
        except OSError:
            return False
    return current_stat.st_uid == os.geteuid() and stat.S_IMODE(current_stat.st_mode) == 0o600


def _validate_windows_dir_stat(path, info):
    if is_reparse_or_symlink(info):
        raise OSError(errno.ELOOP, _SYMLINK_ERROR_MESSAGE, str(path))
    if not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(errno.ENOTDIR, _NOT_A_DIRECTORY_MESSAGE, str(path))


def _ensure_windows_dir_component(current, create):
    try:
        info = os.lstat(current)
    except FileNotFoundError:
        if not create:
            raise
        try:
            os.mkdir(current)
        except FileExistsError:
            pass
        else:
            set_private_permissions(current, is_dir=True)
        info = os.lstat(current)
    _validate_windows_dir_stat(current, info)


def _open_directory_windows(normalized, create, require_private, error_cls):
    current = Path(normalized.anchor)
    for component in normalized.parts[1:]:
        current = current / component
        _ensure_windows_dir_component(current, create)
    win_handle, win_identity = _win_open_dir_handle(current)
    handle = DirectoryHandle(current, win_handle=win_handle, win_identity=win_identity)
    try:
        if require_private:
            check_private_dir(handle, error_cls=error_cls)
        return handle
    except BaseException:
        handle.close()
        raise


def _open_posix_dir_component(fd, component, create):
    try:
        return os.open(component, DIRECTORY_FLAGS, dir_fd=fd)
    except FileNotFoundError:
        if not create:
            raise
        try:
            os.mkdir(component, 0o700, dir_fd=fd)
            os.fsync(fd)
        except FileExistsError:
            pass
        return os.open(component, DIRECTORY_FLAGS, dir_fd=fd)


def _open_directory_posix(normalized, create, require_private, error_cls):
    fd = os.open("/", DIRECTORY_FLAGS)
    try:
        for component in normalized.parts[1:]:
            child = _open_posix_dir_component(fd, component, create)
            os.close(fd)
            fd = child
        handle = DirectoryHandle(normalized, fd=fd)
    except BaseException:
        os.close(fd)
        raise
    try:
        if require_private:
            check_private_dir(handle, error_cls=error_cls)
        return handle
    except BaseException:
        handle.close()
        raise


def open_directory(path, create=False, require_private=True, *, error_cls=PrivateStorageError):
    """Walk every component without following symlinks or NTFS reparse points."""
    normalized = normalize_darwin_system_alias(path)
    if IS_WINDOWS:
        return _open_directory_windows(normalized, create, require_private, error_cls)
    return _open_directory_posix(normalized, create, require_private, error_cls)


def open_relative_directory(
    parent_handle,
    name,
    create=False,
    require_private=True,
    *,
    error_cls=PrivateStorageError,
):
    """Open or create a single child directory below parent_handle without following links."""
    parent_handle = _as_handle(parent_handle)
    safe = _validate_entry_name(name)
    child_path = parent_handle.path / safe
    if IS_WINDOWS:
        if create:
            os.mkdir(child_path)
            set_private_permissions(child_path, is_dir=True)
        _validate_windows_dir_stat(child_path, os.lstat(child_path))
        win_handle, win_identity = _win_open_dir_handle(child_path)
        handle = DirectoryHandle(child_path, win_handle=win_handle, win_identity=win_identity)
        try:
            if require_private:
                check_private_dir(handle, error_cls=error_cls)
            return handle
        except BaseException:
            handle.close()
            raise

    parent_fd = parent_handle.fileno()
    if create:
        os.mkdir(safe, 0o700, dir_fd=parent_fd)
    child_fd = os.open(safe, DIRECTORY_FLAGS, dir_fd=parent_fd)
    handle = DirectoryHandle(child_path, fd=child_fd)
    try:
        if create:
            # Explicit modes also work with unusually restrictive umasks.
            os.fchmod(child_fd, 0o700)
        if require_private:
            check_private_dir(handle, error_cls=error_cls)
        return handle
    except BaseException:
        handle.close()
        raise


def _output_parent_error(label, error_cls):
    return error_cls(f"{label} output parent directory is not an accessible non-symlink directory")


def _open_output_parent_windows(parent, label, error_cls):
    try:
        current = Path.cwd()
        for component in parent.parts:
            if component == ".":
                continue
            current = current / _validate_entry_name(component)
            info = os.lstat(current)
            if is_reparse_or_symlink(info) or not stat.S_ISDIR(info.st_mode):
                raise OSError("Invalid relative directory component")
        win_handle, win_identity = _win_open_dir_handle(current)
        return DirectoryHandle(current, win_handle=win_handle, win_identity=win_identity)
    except (OSError, ValueError):
        raise _output_parent_error(label, error_cls) from None


def _open_output_parent_posix(parent, label, error_cls):
    fd = os.open(".", DIRECTORY_FLAGS)
    current = Path.cwd()
    try:
        for component in parent.parts:
            if component == ".":
                continue
            safe_part = os.path.basename(component)
            if not safe_part or safe_part != component or safe_part == "..":
                raise OSError("Invalid relative directory component")
            child = os.open(safe_part, DIRECTORY_FLAGS, dir_fd=fd)
            os.close(fd)
            fd = child
            current = current / safe_part
        return DirectoryHandle(current, fd=fd)
    except OSError:
        os.close(fd)
        raise _output_parent_error(label, error_cls) from None


def open_output_parent_nofollow(parent, label, error_cls):
    """Open an existing output parent directory without following symlinks or reparse points."""
    parent = Path(parent)
    if ".." in parent.parts:
        raise error_cls(f"{label} --output must not contain parent-directory traversal ('..')")
    if parent.is_absolute():
        try:
            return open_directory(parent, create=False, require_private=False)
        except OSError:
            raise _output_parent_error(label, error_cls) from None
    if IS_WINDOWS:
        return _open_output_parent_windows(parent, label, error_cls)
    return _open_output_parent_posix(parent, label, error_cls)


def stat_entry(handle, name):
    """No-follow stat of a single entry inside handle."""
    handle = _as_handle(handle)
    safe = _validate_entry_name(name)
    if IS_WINDOWS:
        return os.lstat(handle.path / safe)
    return os.stat(safe, dir_fd=handle.fileno(), follow_symlinks=False)


def _open_file_read_windows(file_path, require_private, error_cls, message):
    st = os.lstat(file_path)
    if is_reparse_or_symlink(st):
        raise OSError(errno.ELOOP, _SYMLINK_ERROR_MESSAGE, str(file_path))
    if not stat.S_ISREG(st.st_mode):
        raise error_cls(message or DEFAULT_WINDOWS_PRIVATE_MESSAGE)
    fd = os.open(file_path, os.O_RDONLY | O_BINARY | O_CLOEXEC)
    try:
        if require_private:
            check_private_file(fd, path=file_path, error_cls=error_cls, message=message)
        else:
            info = _win_file_info_for_fd(fd)
            if info.dwFileAttributes & (_FILE_ATTRIBUTE_REPARSE_POINT | _FILE_ATTRIBUTE_DIRECTORY):
                raise OSError(errno.ELOOP, "Invalid file target", str(file_path))
        return fd
    except BaseException:
        os.close(fd)
        raise


def open_file_read(
    handle,
    name,
    *,
    require_private=True,
    error_cls=PrivateStorageError,
    message=None,
):
    """Open an existing regular file for reading without following symlinks/reparse points."""
    handle = _as_handle(handle)
    safe = _validate_entry_name(name)
    if IS_WINDOWS:
        return _open_file_read_windows(handle.path / safe, require_private, error_cls, message)

    fd = os.open(safe, os.O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC, dir_fd=handle.fileno())
    try:
        if require_private:
            check_private_file(fd, error_cls=error_cls, message=message)
        return fd
    except BaseException:
        os.close(fd)
        raise


def read_json_file(handle, name, *, max_bytes=1024 * 1024, require_private=True, error_cls=PrivateStorageError):
    """Read and parse a bounded private JSON file relative to handle."""
    file_fd = open_file_read(handle, name, require_private=require_private, error_cls=error_cls)
    try:
        with os.fdopen(file_fd, "r", encoding="utf-8") as stream:
            file_fd = None
            raw = stream.read(max_bytes + 1)
            if len(raw) > max_bytes:
                raise ValueError("JSON file exceeds bounded size limit")
            return json.loads(raw)
    finally:
        if file_fd is not None:
            os.close(file_fd)


def _create_private_file_windows(file_path, *, read_write, private):
    return _win_create_new_file_fd(file_path, read_write=read_write, private=private)


def create_private_file(handle, name, *, binary=False, read_write=False, private=True):
    """Exclusively create a new regular file in handle with private permissions and O_BINARY."""
    handle = _as_handle(handle)
    safe = _validate_entry_name(name)
    if IS_WINDOWS:
        return _create_private_file_windows(handle.path / safe, read_write=read_write, private=private)
    access = os.O_RDWR if read_write else os.O_WRONLY
    flags = access | os.O_CREAT | os.O_EXCL | O_NOFOLLOW | O_CLOEXEC | (O_BINARY if binary else 0)
    fd = os.open(safe, flags, 0o600, dir_fd=handle.fileno())
    if private:
        try:
            os.fchmod(fd, 0o600)
        except BaseException:
            os.close(fd)
            raise
    return fd


def _write_all_fd(fd, data):
    view = memoryview(data)
    while view:
        written = os.write(fd, view)
        if written <= 0:
            raise OSError("Short write while saving output")
        view = view[written:]


def write_bytes_private_exclusive(handle, name, content, *, fsync_file=True):
    """Exclusively create, write, fsync, and close a private binary file in handle."""
    fd = create_private_file(handle, name, binary=True, private=True)
    with os.fdopen(fd, "wb") as stream:
        stream.write(content)
        stream.flush()
        if fsync_file:
            os.fsync(stream.fileno())


def replace_entry(handle, src_name, dst_name):
    """Atomically replace dst_name with src_name inside handle."""
    handle = _as_handle(handle)
    safe_src = _validate_entry_name(src_name)
    safe_dst = _validate_entry_name(dst_name)
    if IS_WINDOWS:
        os.replace(handle.path / safe_src, handle.path / safe_dst)
    else:
        os.replace(safe_src, safe_dst, src_dir_fd=handle.fileno(), dst_dir_fd=handle.fileno())


def link_entry(src_handle, src_name, dst_handle, dst_name):
    """Publish a hardlink from src_handle/src_name to dst_handle/dst_name without replacing dst."""
    src_handle = _as_handle(src_handle)
    dst_handle = _as_handle(dst_handle)
    safe_src = _validate_entry_name(src_name)
    safe_dst = _validate_entry_name(dst_name)
    if IS_WINDOWS:
        src_path = src_handle.path / safe_src
        st = os.lstat(src_path)
        if is_reparse_or_symlink(st):
            raise OSError(errno.ELOOP, "Cannot hardlink a symlink or reparse point", str(src_path))
        os.link(src_path, dst_handle.path / safe_dst)
    else:
        os.link(
            safe_src,
            safe_dst,
            src_dir_fd=src_handle.fileno(),
            dst_dir_fd=dst_handle.fileno(),
            follow_symlinks=False,
        )


def unlink_entry(handle, name):
    """Remove a single file entry inside handle."""
    handle = _as_handle(handle)
    safe = _validate_entry_name(name)
    if IS_WINDOWS:
        os.unlink(handle.path / safe)
    else:
        os.unlink(safe, dir_fd=handle.fileno())


def mkdir_entry(handle, name, *, private=True):
    """Create a single child directory inside handle."""
    handle = _as_handle(handle)
    safe = _validate_entry_name(name)
    if IS_WINDOWS:
        target = handle.path / safe
        os.mkdir(target)
        if private:
            set_private_permissions(target, is_dir=True)
    else:
        os.mkdir(safe, 0o700 if private else 0o755, dir_fd=handle.fileno())


def rmdir_entry(handle, name):
    """Remove an empty child directory inside handle."""
    handle = _as_handle(handle)
    safe = _validate_entry_name(name)
    if IS_WINDOWS:
        os.rmdir(handle.path / safe)
    else:
        os.rmdir(safe, dir_fd=handle.fileno())


def listdir_entries(handle):
    """List entry names inside handle."""
    handle = _as_handle(handle)
    if IS_WINDOWS:
        return os.listdir(handle.path)
    return os.listdir(handle.fileno())


def sync_directory(handle):
    """Flush directory metadata on POSIX; no-op on Windows where directory fsync is unsupported."""
    handle = _as_handle(handle)
    if not IS_WINDOWS:
        os.fsync(handle.fileno())


def same_directory(handle_a, handle_b):
    """Return True iff two open DirectoryHandles point to the same underlying directory."""
    return _as_handle(handle_a).identity() == _as_handle(handle_b).identity()


def same_entry(handle_a, name_a, handle_b, name_b):
    """Return True iff two entries refer to the same underlying non-symlink file."""
    st_a = stat_entry(handle_a, name_a)
    st_b = stat_entry(handle_b, name_b)
    if is_reparse_or_symlink(st_a) or is_reparse_or_symlink(st_b):
        return False
    return (st_a.st_dev, st_a.st_ino) == (st_b.st_dev, st_b.st_ino)


def atomic_write_json(
    handle,
    name,
    data,
    *,
    indent=None,
    ensure_ascii=True,
    trailing_newline=False,
    temp_name=None,
    before_replace=None,
):
    """Atomically write a private JSON file inside handle and sync directory metadata."""
    handle = _as_handle(handle)
    safe = _validate_entry_name(name)
    tmp = temp_name or f"{safe}.{uuid.uuid4().hex}.tmp"
    fd = create_private_file(handle, tmp, binary=False, private=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, indent=indent, ensure_ascii=ensure_ascii)
            if trailing_newline:
                stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        if before_replace is not None:
            before_replace()
        replace_entry(handle, tmp, safe)
        sync_directory(handle)
    finally:
        try:
            unlink_entry(handle, tmp)
        except FileNotFoundError:
            pass


def write_binary_atomic(
    parent_handle,
    dest_name,
    data,
    *,
    overwrite=False,
    temp_prefix=".kobra-lan-tmp-",
    suffix="",
    exists_error=None,
    before_replace=None,
):
    """Write raw binary bytes atomically into parent_handle using O_BINARY."""
    parent_handle = _as_handle(parent_handle)
    safe_dest = _validate_entry_name(dest_name)
    tmp_fd = None
    tmp_name = None
    try:
        candidate = f"{temp_prefix}{uuid.uuid4().hex}{suffix}"
        tmp_fd = create_private_file(parent_handle, candidate, binary=True, private=True)
        tmp_name = candidate
        _write_all_fd(tmp_fd, data)
        os.fsync(tmp_fd)
        os.close(tmp_fd)
        tmp_fd = None
        if overwrite:
            if before_replace is not None:
                before_replace()
            replace_entry(parent_handle, tmp_name, safe_dest)
            tmp_name = None
        else:
            try:
                link_entry(parent_handle, tmp_name, parent_handle, safe_dest)
            except FileExistsError:
                if exists_error is not None:
                    raise exists_error from None
                raise
            unlink_entry(parent_handle, tmp_name)
            tmp_name = None
        sync_directory(parent_handle)
    finally:
        if tmp_fd is not None:
            os.close(tmp_fd)
        if tmp_name is not None:
            try:
                unlink_entry(parent_handle, tmp_name)
            except OSError:
                pass


def _open_existing_win_lock_fd(lock_path, error_cls, private_message):
    st = os.lstat(lock_path)
    if is_reparse_or_symlink(st):
        raise OSError(errno.ELOOP, _SYMLINK_ERROR_MESSAGE, str(lock_path))
    if not stat.S_ISREG(st.st_mode):
        raise error_cls(private_message or DEFAULT_WINDOWS_PRIVATE_MESSAGE)
    return os.open(lock_path, os.O_RDWR | O_BINARY | O_CLOEXEC)


def _open_lock_fd_windows(
    lock_path,
    *,
    create,
    require_private,
    require_single_link,
    error_cls,
    private_message,
):
    if create:
        try:
            lock_fd = _win_create_new_file_fd(lock_path, read_write=True, private=True)
        except FileExistsError:
            lock_fd = _open_existing_win_lock_fd(lock_path, error_cls, private_message)
    else:
        lock_fd = _open_existing_win_lock_fd(lock_path, error_cls, private_message)
    if require_private:
        try:
            check_private_file(
                lock_fd,
                path=lock_path,
                error_cls=error_cls,
                message=private_message,
                require_single_link=require_single_link,
            )
        except BaseException:
            os.close(lock_fd)
            raise
    return lock_fd


def _open_lock_fd_posix(
    handle,
    safe,
    *,
    create,
    require_private,
    require_single_link,
    error_cls,
    private_message,
):
    flags = os.O_RDWR | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC | (os.O_CREAT if create else 0)
    lock_fd = os.open(safe, flags, 0o600, dir_fd=handle.fileno())
    if require_private:
        try:
            check_private_file(
                lock_fd,
                error_cls=error_cls,
                message=private_message,
                require_single_link=require_single_link,
            )
        except BaseException:
            os.close(lock_fd)
            raise
    return lock_fd


def _lock_fd_once(lock_fd, exclusive):
    if IS_WINDOWS:
        _win_lock_fd(lock_fd, exclusive=exclusive)
        return
    mode = fcntl.LOCK_EX if exclusive else fcntl.LOCK_SH
    fcntl.flock(lock_fd, mode | fcntl.LOCK_NB)


def _lock_fd_with_timeout(lock_fd, exclusive, timeout, busy_error):
    end = time.monotonic() + max(0.0, timeout)
    while True:
        try:
            _lock_fd_once(lock_fd, exclusive)
            return
        except BlockingIOError:
            if time.monotonic() >= end:
                if busy_error is not None:
                    raise busy_error from None
                raise
            time.sleep(min(0.02, max(0.0, end - time.monotonic())))


def _release_lock_fd(lock_fd, locked):
    if IS_WINDOWS and locked:
        try:
            _win_unlock_fd(lock_fd)
        except OSError:
            pass
    os.close(lock_fd)


@contextmanager
def acquire_file_lock(
    handle,
    name,
    *,
    exclusive=True,
    create=True,
    timeout=0.0,
    require_private=True,
    require_single_link=False,
    error_cls=PrivateStorageError,
    private_message=None,
    busy_error=None,
):
    """Acquire a non-blocking shared or exclusive OS file lock inside handle."""
    handle = _as_handle(handle)
    safe = _validate_entry_name(name)
    if IS_WINDOWS:
        lock_fd = _open_lock_fd_windows(
            handle.path / safe,
            create=create,
            require_private=require_private,
            require_single_link=require_single_link,
            error_cls=error_cls,
            private_message=private_message,
        )
    else:
        lock_fd = _open_lock_fd_posix(
            handle,
            safe,
            create=create,
            require_private=require_private,
            require_single_link=require_single_link,
            error_cls=error_cls,
            private_message=private_message,
        )
    locked = False
    try:
        _lock_fd_with_timeout(lock_fd, exclusive, timeout, busy_error)
        locked = True
        yield lock_fd
    finally:
        _release_lock_fd(lock_fd, locked)
