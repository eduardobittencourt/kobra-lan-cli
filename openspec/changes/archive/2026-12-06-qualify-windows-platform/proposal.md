# Proposal

## Why

Kobra LAN CLI currently works only on POSIX platforms (Linux `amd64` and macOS `arm64`), failing immediately on native Windows (`win32`) because private profile management, pairing publication, device locking, and atomic output helpers directly import `fcntl` and rely on POSIX-only primitives (`dir_fd`, `O_NOFOLLOW`, `O_DIRECTORY`, `os.geteuid`, `0700`/`0600` mode bits, and text-default `os.open` without `O_BINARY`). Enabling native Windows (`amd64`, Python `>=3.11`) support now removes the last platform portability blocker across the three major desktop operating systems and unblocks the planned follow-up change for standalone release binaries across Linux (`amd64`/`arm64`), macOS (`arm64`/`x86_64`), and Windows (`amd64`) without weakening any existing Linux or macOS security invariants.

## What Changes

- **Cross-platform private filesystem and locking abstraction (`kobra_lan/fs.py`)**: Extract directory traversal, private ownership/permission enforcement, non-blocking shared/exclusive file locking, atomic JSON/binary writes, and no-replace hardlink publication behind one internal module (`kobra_lan/fs.py`), keeping the existing POSIX (`dir_fd`/`O_NOFOLLOW`/`fcntl.flock`/`0700`/`0600` + Darwin `/var`/`/tmp` alias) implementation unchanged on Linux and macOS while implementing native Windows (`win32`) equivalents using Python's standard library (`ctypes` Win32 `LockFileEx`/`UnlockFileEx` and protected current-user/token-owner DACLs, `FILE_ATTRIBUTE_REPARSE_POINT` symlink and NTFS junction refusal, `os.O_BINARY` for binary writes, and NTFS `os.link`/`os.replace` atomic publication).
- **Windows path and socket compatibility in runtime modules**: Keep home-relative default config and state paths (`~/.config/kobra-lan`, `~/.local/share/kobra-lan/uploads`) resolved via `Path.home()`, normalize managed `owned_files` relative paths in `kobra_lan/profiles.py` to POSIX separators (`as_posix()`) with case-normalized explicit-config checks on Windows, preserve binary integrity in `kobra_lan/camera.py` and `kobra_lan/previews.py` with `O_BINARY`, and verify UDP multicast SSDP socket binding in `kobra_lan/discovery.py` on Windows.
- **Cross-platform packaging probes and test portability**: Update `scripts/check_python.py`, `scripts/probe_pairing.py`, `scripts/probe_profiles.py`, `tests/test_runtime_install.py`, and POSIX-assuming test fixtures so outside-checkout wheel acceptance and the full offline test suite run natively on Windows (`Scripts/python.exe`, `Scripts/kobra-lan.exe`, `USERPROFILE` home isolation, and Windows ACL/reparse-point/locking security tests), while synchronizing `kobra_lan/fs.py` in the Python and Debian packaging allowlists.
- **Windows CI acceptance gate**: Add an unprivileged `windows` job on `windows-latest` (`amd64`, Python `3.12`) to `.github/workflows/package-checks.yml` running `ruff`, the locked offline `unittest` suite, and `scripts/check_python.py` outside-checkout wheel acceptance against the already hash-locked `win_amd64` wheels in `requirements-runtime.txt`.
- **Documentation and compatibility matrix updates**: Update `docs/compatibility.md`, `docs/releases.md`, `docs/development.md`, `README.md`, `ROADMAP.md`, and `CHANGELOG.md` to document Windows (`amd64`, Python `>=3.11`) source/wheel/venv installation and offline CI validation while recording live Windows LAN hardware testing, standalone executables, and package-manager channels (PyPI, Homebrew, winget) as separate/future work.

## Capabilities

### New Capabilities

<!-- None: all behavioral updates extend existing capabilities cleanly. -->

### Modified Capabilities

- `printer-profiles`: Extend private crash-safe profile management to define native Windows (`win32`) security equivalents alongside POSIX (`0700`/`0600` + `O_NOFOLLOW`): reparse-point refusal (symlinks and NTFS junctions), protected current-user/token-owner DACLs, non-blocking shared/exclusive OS locks (`LockFileEx`), canonical POSIX-style `owned_files` paths, and consistent home-relative default paths via `Path.home()`.
- `printer-pairing`: Extend private compatible configuration persistence so Windows (`win32`) pairing stages and publishes private PEMs and configs with protected current-user/token-owner DACLs and atomic no-replace publication (`os.link`) without weakening POSIX `0700`/`0600` guarantees.
- `release-distribution`: Add Windows (`amd64`, Python `>=3.11` source/wheel/venv installation) as an offline-validated CI acceptance target alongside Debian 13 / Ubuntu 24.04 (`amd64`) and macOS (`arm64`), with cross-platform outside-checkout wheel probes and documented Windows installation steps, while keeping standalone binaries and registry/package-manager channels out of scope for this change.
- `hardware-qualification`: Update the maintained compatibility matrix (`docs/compatibility.md`) to distinguish Windows (`amd64`) implemented and offline-validated (CI + wheel acceptance) status from untested live Windows LAN hardware runs and future standalone executables, and keep `kobra_lan/fs.py` synchronized with packaging allowlists.

## Impact

- **Runtime code**: New internal module `kobra_lan/fs.py`; updates to `kobra_lan/profiles.py`, `kobra_lan/pairing.py`, `kobra_lan/upload.py`, `kobra_lan/start.py`, `kobra_lan/jobs.py`, `kobra_lan/camera.py`, `kobra_lan/discovery.py`, and `kobra_lan/watch.py` (only where storage/locking/binary-open primitives are called). Zero new third-party runtime dependencies (`cryptography>=41` only) and zero changes to MQTT/HTTP wire protocols, JSON schemas, exit codes, or hardware-qualification predicates.
- **Scripts & packaging allowlists**: `scripts/check_python.py` (add `kobra_lan/fs.py` to `MODULES`, cross-platform venv paths and `USERPROFILE` isolation; `scripts/check_deb.py` inherits `MODULES` automatically), `scripts/probe_pairing.py`, and `scripts/probe_profiles.py`.
- **Tests**: Cross-platform fixture helpers across `tests/` (preserving every existing POSIX test on Linux/macOS) plus dedicated Windows security tests covering DACL enforcement, reparse-point/junction refusal, `LockFileEx` contention, and binary `O_BINARY` image integrity.
- **CI workflows**: `.github/workflows/package-checks.yml` adds a `windows` (`windows-latest`, `amd64`) offline unit + Python archive/wheel acceptance job without altering existing Linux, Debian `.deb`, macOS, or Sonar coverage jobs.
- **Documentation**: `docs/compatibility.md`, `docs/releases.md`, `docs/development.md`, `README.md`, `ROADMAP.md`, and `CHANGELOG.md`.
- **Non-goals (follow-up Change 2)**: Standalone executables / bundled release binaries (planned next for Linux `amd64`/`arm64`, macOS `arm64`/`x86_64`, and Windows `amd64`), PowerShell completion generation, Windows ARM64, PyPI/Homebrew/winget publication, and live printer hardware verification from Windows.
