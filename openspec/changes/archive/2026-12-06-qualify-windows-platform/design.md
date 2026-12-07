# Design

## Context

See [proposal.md](proposal.md) for motivation and scope.

All runtime code in `kobra_lan/` is pure Python with one external dependency (`cryptography>=41`), and both `uv.lock` and `requirements-runtime.txt` already include SHA-256 hashes for `win_amd64` wheels of `cryptography==50.0.2`, `cffi==2.1.1`, and `pycparser==3.12`. Running natively on Windows (`win32`, Python `>=3.11`) is currently blocked by six concrete POSIX assumptions in runtime modules, scripts, and tests:

1. **Direct `import fcntl` and `fcntl.flock` calls**: `kobra_lan/profiles.py` (shared/exclusive registry lock) and `kobra_lan/upload.py` (exclusive `.device.lock`) import `fcntl` unconditionally at module import time.
2. **POSIX `dir_fd`, `O_NOFOLLOW`, `O_DIRECTORY`, `O_NONBLOCK`, `os.geteuid`, `os.fchmod`, and directory `os.fsync`**: Used across `kobra_lan/profiles.py`, `kobra_lan/pairing.py`, `kobra_lan/upload.py`, `kobra_lan/start.py`, `kobra_lan/jobs.py`, and `kobra_lan/camera.py` to enforce symlink-free traversal, private `0700`/`0600` ownership/permissions, atomic JSON/binary writes, and no-replace hardlink publication.
3. **Missing `os.O_BINARY` on low-level `os.open()` calls**: On Windows, `os.open()` defaults to text mode (`\n` ↔ `\r\n` and `0x1A` EOF translation), which would corrupt PNG/JPEG bytes written by `kobra_lan/camera.py:write_png_output_atomic` (shared with `kobra_lan/previews.py`) and `kobra_lan/camera.py:camera_snapshot`.
4. **Path separator and case sensitivity assumptions**: `kobra_lan/profiles.py:register` stores `str(Path(filename).relative_to(parent))` in `owned_files` and validates it against the forward-slash regex in `_owned_name()`; `_explicit()` compares paths without Windows case normalization.
5. **POSIX-only test and probe assumptions**: `scripts/check_python.py` and `tests/test_runtime_install.py` hardcode `venv/bin/python` and `venv/bin/kobra-lan`, isolate `HOME` without `USERPROFILE`, and `scripts/probe_pairing.py` / `scripts/probe_profiles.py` execute `runpy.run_path(str(args.command))`, which fails on Windows `.exe` console-script wrappers. Many unit tests assume `chmod(0o700)`/`chmod(0o600)` enforces access bits or invoke `./kobra-lan` directly via `/bin/sh`.
6. **No Windows CI gate**: `.github/workflows/package-checks.yml` currently runs offline tests and outside-checkout Python archive checks only on Linux (`ubuntu-24.04` / `debian:13`) and macOS (`macos-latest`).

This change (Change 1 of 2) establishes native Windows (`amd64`, Python `>=3.11`) support and offline CI acceptance. The planned follow-up change (Change 2) will add standalone release binaries across Linux (`amd64`/`arm64`), macOS (`arm64`/`x86_64`), and Windows (`amd64`).

## Goals / Non-Goals

**Goals:**
- Provide one internal cross-platform private filesystem and locking layer (`kobra_lan/fs.py`) with **zero** new third-party dependencies and **zero** weakening of existing Linux/macOS POSIX security guarantees.
- Enforce real, testable Windows security equivalents (protected current-user/token-owner DACLs, symlink and NTFS junction refusal via `FILE_ATTRIBUTE_REPARSE_POINT`, non-blocking shared/exclusive `LockFileEx`, atomic NTFS `os.link`/`os.replace`, and `os.O_BINARY` binary I/O).
- Pass the full offline `unittest` suite, `ruff`, and `scripts/check_python.py` outside-checkout wheel acceptance on `windows-latest` (`amd64`, Python `3.12`) in `.github/workflows/package-checks.yml`.
- Keep all wire protocols, JSON schemas, exit codes, qualification predicates, and Debian/macOS contracts unchanged.

**Non-Goals:**
- Standalone bundled executables (`.exe` / macOS `arm64`+`x86_64` / Linux `amd64`+`arm64`) — deferred to Change 2.
- PowerShell completion script generation (`completion bash|zsh|fish` remains unchanged; native shell execution tests continue to skip cleanly when those shells are absent on Windows).
- Windows ARM64, PyPI, Homebrew, winget, or live printer hardware runs from Windows.
- Changing MQTT/HTTP wire headers (including slicer-emulation `X-BBL-OS-Type: linux` / `X-BBL-OS-Version: Debian` in `kobra_lan/upload.py`).

## Decisions

### 1. Internal `kobra_lan/fs.py` abstraction with intact POSIX path and native Win32 path

- **Decision**: Introduce `kobra_lan/fs.py` (added to `MODULES` in `scripts/check_python.py`, which `scripts/check_deb.py` imports) exposing a small `DirectoryHandle` abstraction and operations:
  - `open_directory(path, create=False, require_private=True)` → returns a `DirectoryHandle` (context-manageable, explicit `.close()`).
  - `open_relative_directory(parent_handle, name, create=False, require_private=True)`
  - `check_private_dir(handle)` / `check_private_file(handle_or_path)`
  - `stat_entry(handle, name)` (no-follow, raises `FileNotFoundError` if absent)
  - `open_file_read(handle, name, require_private=True)`
  - `create_private_file(handle, name, binary=False)` (exclusive `O_CREAT | O_EXCL | O_BINARY`)
  - `replace_entry(handle, src_name, dst_name)` / `link_entry(src_handle, src_name, dst_handle, dst_name)` (no-replace)
  - `unlink_entry(handle, name)` / `rmdir_entry(handle, name)` / `listdir_entries(handle)` / `sync_directory(handle)`
  - `same_directory(handle_a, handle_b)` / `same_entry(handle_a, name_a, handle_b, name_b)`
  - `acquire_file_lock(handle, name, *, exclusive=True, create=True, timeout=0.0, require_private=True)` → context manager returning lock state or raising `BlockingIOError` / `ProfileLocalError` / `ProtocolError` according to caller contract.
  - `open_output_parent_nofollow(parent, label, error_cls)` + `write_binary_atomic(...)` for `camera.py` / `previews.py` using `O_BINARY`.
- **POSIX implementation (`os.name != "nt"`)**: Preserves the exact current behavior verbatim (`O_RDONLY | O_DIRECTORY | O_NOFOLLOW`, `dir_fd`, `os.fstat`, `st_uid == os.geteuid()`, `stat.S_IMODE == 0o700/0o600`, `os.fchmod`, `os.fsync`, `os.link(..., src_dir_fd=..., dst_dir_fd=...)`, `fcntl.flock`, and `normalize_darwin_system_alias` on `darwin`). `DirectoryHandle.fileno()` returns the underlying `int` fd on POSIX so existing POSIX unit tests and callers remain cleanly compatible.
- **Rationale**: Keeping POSIX code path direct avoids regressing any subtle `dir_fd` race protections or `test_profiles.py`/`test_pairing.py` expectations, while giving Windows one cohesive, auditable module instead of scattering `if sys.platform == "win32"` branches across 8 files.
- **Alternatives considered**:
  - Adding a third-party dependency like `pywin32` or `portalocker`: **Rejected** — violates the single-dependency (`cryptography>=41`) packaging contract, complicates `requirements-runtime.txt` / Debian packaging, and still wouldn't cover NTFS reparse points or DACL inspection cleanly.
  - Using `icacls.exe` subprocesses for Windows permissions: **Rejected** — slow, locale-dependent output parsing, subprocess surface area, and fragile compared to direct Win32 `advapi32.dll` `ctypes` calls.

### 2. Native Windows security primitives (`ctypes` Win32 APIs, stdlib only)

- **Decision**: On `os.name == "nt"`, implement the three core security controls directly via Python stdlib + `ctypes`:
  1. **Symlink & NTFS junction refusal**: Walk every path component from `Path(os.path.abspath(path)).anchor` using `os.lstat`. Reject any component where `stat.S_ISLNK(st.st_mode)` or `bool(st.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)` is true (covering both file/directory symlinks and NTFS junctions/mount points). While a `DirectoryHandle` is open on Windows, hold an open Win32 directory handle (`CreateFileW` with `FILE_LIST_DIRECTORY`, `FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE`, `OPEN_EXISTING`, `FILE_FLAG_BACKUP_SEMANTICS | FILE_FLAG_OPEN_REPARSE_POINT`) so `GetFileInformationByHandle` verifies volume serial number + file index (`same_directory` / `ensure_directory_bound`) and detects reparse points without following them.
  2. **Private user-owned DACLs (equivalent to POSIX `0700`/`0600`)**:
     - Query the current process token (`OpenProcessToken` + `GetTokenInformation`) for both `TokenUser` (the logged-in user SID) and `TokenOwner` (the default owner SID assigned to objects created by this process — critical on elevated Windows CI runners like `windows-latest`, where `runneradmin` is in `BUILTIN\Administrators` and newly created files are owned by `TokenOwner`).
     - When creating managed private directories or files, apply a **protected DACL** (`SetNamedSecurityInfoW` with `DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION`) containing a single `ACCESS_ALLOWED_ACE` granting full control (`FILE_ALL_ACCESS`) only to the allowed owner/user SID(s) (`TokenUser`, plus `TokenOwner` if distinct) and stripping all inherited ACEs (`Users`, `Everyone`, `Authenticated Users`, etc.).
     - When validating existing private directories or files (`require_private=True`), inspect owner and DACL via `GetNamedSecurityInfoW` (`OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION`): require owner SID in `{TokenUser, TokenOwner}`, require a non-null DACL, and reject any `ACCESS_ALLOWED_ACE` whose trustee SID is outside the strictly permitted private set (`TokenUser`, `TokenOwner`, and optionally `NT AUTHORITY\SYSTEM` `S-1-5-18` only if inherited before private hardening — never `Everyone` `S-1-1-0`, `BUILTIN\Users` `S-1-5-32-545`, `Authenticated Users` `S-1-5-11`, or any other user SID). Wait: for files/directories created by Kobra LAN itself, the protected DACL contains only `{TokenUser, TokenOwner}` (and our validation allows `{TokenUser, TokenOwner, NT AUTHORITY\SYSTEM}` while explicitly rejecting `Everyone`, `Users`, `Authenticated Users`, `BUILTIN\Administrators` unless it is the process's `TokenOwner`, and all other user/group SIDs). That matches POSIX's security boundary (where root/SYSTEM always has implicit OS access, while no other user or group has access).
  3. **Non-blocking shared/exclusive OS locking (`LockFileEx` / `UnlockFileEx`)**:
     - Call `kernel32.LockFileEx` on `msvcrt.get_osfhandle(fd)` for a 1-byte lock region (`offset=0, length=1`) with `LOCKFILE_FAIL_IMMEDIATELY | (LOCKFILE_EXCLUSIVE_LOCK if exclusive else 0)`.
     - Translate `ERROR_LOCK_VIOLATION` (33) to `BlockingIOError` so `Registry.lock` timeout/retry and `device_lock` fail-fast semantics behave identically to POSIX `fcntl.flock`.
     - Unlock via `UnlockFileEx` before closing `fd`.
  4. **Atomic replacement and no-replace publication**:
     - Ensure all file descriptors to temporary files are closed before `os.replace(tmp, dst)` or `os.link(tmp, dst)` (Windows forbids replacing/unlinking open handles without `FILE_SHARE_DELETE`).
     - Use `os.O_BINARY` on all binary `os.open()` calls (PNG previews, camera snapshots, secret PEM writes) so Windows CRT never rewrites `\n` bytes.
     - Skip `os.fsync` on directory handles on Windows (file `os.fsync(fd)` still runs before closing temporary files; Windows does not support `fsync` on directory handles).
     - Use `(st.st_dev, st.st_ino)` via `os.stat(..., follow_symlinks=False)` for `_candidate_is_published()` and `st_nlink == 1` checks on NTFS (Python 3.11+ populates `st_dev`, `st_ino`, and `st_nlink` on Windows NTFS).
- **Rationale**: Uses zero third-party packages, provides genuine Windows filesystem security (not a stubbed `pass` on Windows), and avoids subtle CI failures on elevated `windows-latest` runners.
- **Alternatives considered**:
  - Skipping permission checks on Windows (`if os.name == "nt": return`): **Rejected** — violates the project's core private-credential invariant and would allow world-readable PEMs/configs on shared Windows hosts.
  - Using `msvcrt.locking`: **Rejected** — lacks shared reader locks (`LOCK_SH`) needed by `Registry.lock(exclusive=False)`.

### 3. Home-relative default paths and canonical `owned_files` normalization

- **Decision**:
  - Keep `Path.home() / '.config/kobra-lan'` (profiles) and `Path.home() / '.local/share/kobra-lan/uploads'` (state) as the default roots on Windows, macOS, and Linux.
  - In `kobra_lan/profiles.py:register`, store `Path(filename).relative_to(parent).as_posix()` in `owned_files` so entries always match `_owned_name()` (`r'\.pair-[0-9a-f]{32}/(client\.crt|client\.key|candidate\.json)'`) across OSes, and resolve them via `root / Path(*relative.split('/'))`.
  - In `kobra_lan/profiles.py:_explicit`, compare paths using `os.path.normcase` on Windows so `C:\...` vs `c:\...` resolves managed profile paths consistently.
  - Keep `kobra_lan/discovery.py` UDP multicast socket cross-platform (explicit `sock.bind((interface or "", 0))` before `sendto`/`recvfrom` if needed so Windows Winsock never raises `WSAEINVAL`).
- **Rationale**: Preserves one documented home-directory contract across all three OSes and avoids breaking existing scripts/docs/specs (`printer-profiles`, `release-distribution`).
- **Alternatives considered**:
  - Switching Windows defaults to `%APPDATA%` / `%LOCALAPPDATA%`: **Rejected** — introduces divergent path specs across platforms and complicates cross-platform tooling/docs without a compelling user benefit when `--config` and `--state-dir` already allow overrides.

### 4. Cross-platform packaging probes, tests, and `windows-latest` CI gate

- **Decision**:
  - Update `scripts/check_python.py` and `tests/test_runtime_install.py` with a small helper resolving venv executables (`Scripts/python.exe` and `Scripts/kobra-lan.exe` on `win32`; `bin/python` and `bin/kobra-lan` on POSIX) and isolating home environments with both `HOME` and `USERPROFILE` (clearing `HOMEDRIVE`/`HOMEPATH` in isolated probe envs on Windows so `Path.home()` deterministically targets the temp dir).
  - Update `scripts/probe_pairing.py` and `scripts/probe_profiles.py` to set `USERPROFILE` alongside `HOME`, create private test state dirs via `kobra_lan.fs`, and on Windows invoke `kobra_lan.cli.main()` directly (after verifying `args.command.is_file()` and `kobra_lan` imports from `site-packages`/`dist-packages`) because Windows `.exe` console wrappers cannot be executed via `runpy.run_path`.
  - Add a shared test helper in `tests/` (or import `kobra_lan.fs` helpers) for creating private test directories/files so existing unit tests don't rely on POSIX `chmod(0o600)` to satisfy Windows DACL checks; skip only genuinely POSIX-only tests on Windows (e.g., `./kobra-lan` `/bin/sh` launcher tests, POSIX `0o700`/`0o600` mode-bit-specific assertions, Darwin `/var` alias tests), and add dedicated Windows unit tests covering protected DACLs, permissive-ACL rejection, symlink/NTFS-junction refusal, `LockFileEx` contention, and `O_BINARY` PNG/JPEG preservation.
  - Add an unprivileged `windows` job on `windows-latest` (`amd64`, Python `3.12`) to `.github/workflows/package-checks.yml` (mirroring the `macos` job):
    1. `uv python install 3.12` and `uv sync --locked --python 3.12 --no-build --no-install-project`
    2. `.venv\Scripts\ruff.exe check kobra_lan scripts tests`
    3. `.venv\Scripts\python.exe -m unittest discover -s tests -v`
    4. Outside-checkout Python archive/wheel acceptance via `scripts/check_python.py build/python-acceptance --wheelhouse build/runtime-wheels` using `requirements-runtime.txt`.
- **Rationale**: Gives continuous, unprivileged, fork-safe Windows `amd64` CI verification using the exact same locked runtime hashes and acceptance gates as Linux and macOS, while keeping `release.yml` automatically gated on all three OSes.

## Risks / Trade-offs

- **[Risk] Windows elevated runner (`runneradmin` in `Administrators`) causes owner-SID mismatch in DACL checks** → **Mitigation**: Query both `TokenUser` and `TokenOwner` from the current process token (`OpenProcessToken` / `GetTokenInformation`) and validate on real `windows-latest` CI rather than relying solely on Linux unit tests.
- **[Risk] `ctypes` Win32 security structs differ in alignment between 64-bit (`amd64`) and 32-bit Python** → **Mitigation**: Declare explicit `ctypes.wintypes` / `c_void_p` / `c_size_t` `argtypes` and `restype` for every `kernel32` and `advapi32` function, free Win32-allocated buffers with `LocalFree`, and avoid raw pointer truncation.
- **[Risk] Unprivileged Windows users cannot create symlinks without Developer Mode, making symlink tests skip or fail** → **Mitigation**: Test NTFS directory junctions (which unprivileged Windows users CAN create via `cmd /c mklink /J` or Win32 `FSCTL_SET_REPARSE_POINT` without SeCreateSymbolicLinkPrivilege!) so reparse-point refusal is genuinely exercised on Windows CI even without symlink privileges; also test file symlinks when privilege permits.
- **[Risk] Open file handles during `os.replace` / `os.unlink` / `TemporaryDirectory` cleanup on Windows cause `PermissionError`** → **Mitigation**: Close all file descriptors and `DirectoryHandle` handles deterministically in `try...finally` blocks before rename/unlink/rmdir, and verify full suite cleanup on `windows-latest` CI.
- **[Risk] Adding `kobra_lan/fs.py` drifts out of packaging allowlists** → **Mitigation**: Add `kobra_lan/fs.py` to `MODULES` in `scripts/check_python.py` (shared with `scripts/check_deb.py`) and verify via offline tests and CI package checks.
- **[Risk] Readers assume Windows offline CI qualification implies standalone `.exe` downloads or live Windows printer testing** → **Mitigation**: Explicitly document offline-validated vs hardware-observed status in `docs/compatibility.md`, `docs/releases.md`, `README.md`, and `ROADMAP.md`, and reserve standalone release binaries (Linux `amd64`/`arm64`, macOS `arm64`/`x86_64`, Windows `amd64`) for the planned Change 2.
