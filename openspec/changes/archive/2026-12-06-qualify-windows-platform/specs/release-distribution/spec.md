# Spec Delta

## ADDED Requirements

### Requirement: Qualified Windows Python installation and CI acceptance
The project SHALL qualify Windows (`amd64`) for Python `>=3.11` source and wheel/venv installs without altering Debian `.deb` or macOS contracts and without claiming standalone binary, PyPI, or winget availability yet. Windows CI SHALL run lint, locked offline unit tests (including Windows private-DACL, reparse-point, OS file-locking, and binary-output integrity checks), and outside-checkout archive/wheel acceptance against hash-locked `requirements-runtime.txt` (`win_amd64` wheels).

#### Scenario: Windows CI offline unit and wheel installation acceptance
- **WHEN** the package-checks workflow runs on Windows (`amd64`)
- **THEN** `ruff`, the locked offline unit suite, and outside-checkout sdist/wheel build and runtime-locked installation probes (`Scripts/python.exe` and `Scripts/kobra-lan.exe` with isolated `USERPROFILE`) pass with zero network printer access

#### Scenario: Binary image outputs remain intact on Windows
- **WHEN** `files preview` or `camera snapshot` writes PNG or JPEG output atomically on Windows
- **THEN** binary file handles prevent newline/EOF translation, reject symlinks/reparse points and unexpected overwrite, and preserve exact image bytes

## MODIFIED Requirements

### Requirement: Installation and release instructions
Documentation SHALL explain version selection, tag creation, local builds, release recovery, checksum verification, `.deb` install/upgrade/removal, macOS `arm64` Python/wheel/venv installation, Windows `amd64` Python/wheel/venv installation, and development-symlink PATH precedence. It SHALL distinguish downloadable `.deb` assets, local macOS and Windows Python installs, and future channels (standalone executables, PyPI, Homebrew, winget, hosted apt), keeping live setup migration separate.

#### Scenario: Existing checkout installation
- **WHEN** an operator follows package installation instructions with a user-local kobra-lan symlink already present
- **THEN** the instructions explain how to identify the selected executable and deliberately switch installations without deleting credentials or markers

#### Scenario: macOS source or wheel installation guidance
- **WHEN** a macOS user consults the installation documentation
- **THEN** the documentation provides concrete Python `>=3.11` venv/wheel/source setup steps, notes optional `ffmpeg` for `camera snapshot`, and states that standalone executables, Homebrew, and PyPI channels are not yet published

#### Scenario: Windows source or wheel installation guidance
- **WHEN** a Windows user consults the installation documentation
- **THEN** the documentation provides concrete Python `>=3.11` venv/wheel/source setup steps, notes default home-directory config/state locations and optional `ffmpeg` on `PATH` for `camera snapshot`, explains that Windows native support is offline-validated (live printer hardware runs from Windows remain untested), and states that standalone `.exe` release binaries, PyPI, and winget channels are not yet published
