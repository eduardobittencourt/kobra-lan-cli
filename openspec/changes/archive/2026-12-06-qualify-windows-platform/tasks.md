# Tasks

## 1. Cross-Platform Filesystem and Locking Layer (`kobra_lan/fs.py`)

- [x] 1.1 Create `kobra_lan/fs.py` implementing the `DirectoryHandle` abstraction, POSIX (`dir_fd`, `O_NOFOLLOW`, `O_DIRECTORY`, `0700`/`0600`, `os.geteuid`, `fcntl.flock`, and `normalize_darwin_system_alias`) and Windows (`FILE_ATTRIBUTE_REPARSE_POINT` symlink/junction refusal, `ctypes` Win32 `TokenUser`/`TokenOwner` protected DACLs via `SetNamedSecurityInfoW`/`GetNamedSecurityInfoW`, non-blocking shared/exclusive `LockFileEx`/`UnlockFileEx`, `O_BINARY`, and NTFS `os.link`/`os.replace`), add `kobra_lan/fs.py` to `MODULES` in `scripts/check_python.py`, and verify `uv run --locked ruff check kobra_lan scripts tests` passes.
- [x] 1.2 Add dedicated unit tests in `tests/test_fs.py` covering POSIX and Windows security semantics (private directory/file creation, permissive-mode/DACL refusal, symlink and NTFS directory-junction refusal, shared/exclusive non-blocking lock contention, atomic replace/no-replace hardlink publication, and `O_BINARY` exact-byte preservation including `\n` and `0x1A`), and verify `uv run --locked python -m unittest tests.test_fs -v` passes.

## 2. Runtime Module Migration to Cross-Platform Primitives

- [x] 2.1 Refactor `kobra_lan/profiles.py` and `kobra_lan/pairing.py` to use `kobra_lan/fs.py` (removing direct `import fcntl` and POSIX-only `dir_fd`/`os.geteuid`/`os.fchmod` calls), persist canonical forward-slash `owned_files` paths (`as_posix()`), case-normalize explicit managed-config checks on Windows, update `tests/test_profiles.py` and `tests/test_pairing.py` with cross-platform private-fixture helpers and `owned_files`/case-comparison assertions, and verify `uv run --locked python -m unittest tests.test_profiles tests.test_pairing -v` passes.
- [x] 2.2 Refactor `kobra_lan/upload.py`, `kobra_lan/start.py`, `kobra_lan/jobs.py`, `kobra_lan/watch.py`, `kobra_lan/control.py`, `kobra_lan/delete_file.py`, and `kobra_lan/light.py` (wherever device locks, `open_directory`, `dir_fd`, or atomic JSON writes are used) to consume `kobra_lan/fs.py`, update their test fixtures for cross-platform private directory/file creation, and verify `uv run --locked python -m unittest tests.test_client tests.test_start tests.test_jobs tests.test_watch tests.test_control tests.test_delete_file tests.test_light -v` passes.
- [x] 2.3 Refactor `kobra_lan/camera.py` (shared with `kobra_lan/previews.py`) to use `kobra_lan/fs.py` with `O_BINARY` for atomic PNG/JPEG output and no-follow parent traversal, verify `kobra_lan/discovery.py` UDP multicast socket binding works cleanly on Windows (binding explicitly before `sendto`/`recvfrom` if required), update `tests/test_camera.py`, `tests/test_previews.py`, and `tests/test_discovery.py` with cross-platform binary/reparse-point assertions, and verify `uv run --locked python -m unittest tests.test_camera tests.test_previews tests.test_discovery -v` passes.

## 3. Cross-Platform Packaging Probes, CI Gate, and Documentation

- [x] 3.1 Update `scripts/check_python.py`, `scripts/probe_pairing.py`, `scripts/probe_profiles.py`, `tests/test_runtime_install.py`, `tests/test_cli.py`, `tests/test_qualification.py`, and `tests/test_completions.py` for Windows compatibility (`Scripts/python.exe` and `Scripts/kobra-lan.exe` resolution, `USERPROFILE` + `HOME` isolation, Windows `.exe`-safe in-process probe invocation, and clean gating of POSIX-only shell-launcher/mode-bit tests), and verify `uv run --locked python -m unittest tests.test_runtime_install tests.test_cli tests.test_qualification tests.test_completions tests.test_package_dependencies -v` passes.
- [x] 3.2 Add an unprivileged `windows` job (`windows-latest`, `amd64`, Python `3.12`) to `.github/workflows/package-checks.yml` running `uv sync --locked --python 3.12`, `ruff`, the full offline `unittest` suite, and `scripts/check_python.py build/python-acceptance --wheelhouse build/runtime-wheels` against `requirements-runtime.txt`, and verify YAML syntax and workflow consistency across `unit`, `build`, `acceptance`, `macos`, and `windows`.
- [x] 3.3 Update `docs/compatibility.md`, `docs/releases.md`, `docs/development.md`, `README.md`, `ROADMAP.md`, and `CHANGELOG.md` to document Windows (`amd64`, Python `>=3.11`) source/wheel/venv installation, home-directory defaults, offline CI validation status, untested live Windows hardware boundary, and planned follow-up standalone release binaries (Linux `amd64`/`arm64`, macOS `arm64`/`x86_64`, Windows `amd64`), and verify `uv run --locked python -m unittest tests.test_debian_docs -v` passes.

## 4. End-to-End Offline Validation

- [x] 4.1 Run the full local offline validation gates (`uv run --locked ruff check kobra_lan scripts tests`, `sh -n kobra-lan`, and `uv run --locked python -m unittest discover -s tests -v`), confirming zero regressions on Linux and synchronized packaging allowlists.

## Workflow follow-up

- Open a PR and verify the new `windows` job passes on `windows-latest` alongside existing `unit`, `build`, `acceptance` (Debian 13 / Ubuntu 24.04), `macos`, and `CodeQL` checks before merging.
- Archive the change once merged and verified, then propose Change 2 (`add-standalone-release-binaries`) for standalone executables across Linux (`amd64`/`arm64`), macOS (`arm64`/`x86_64`), and Windows (`amd64`).
