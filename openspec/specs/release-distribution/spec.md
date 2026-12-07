# release-distribution Specification

## Purpose

Provide versioned CLI releases that users can install independently of a source checkout, with verified Debian packages and preserved private operational data.

## Requirements

### Requirement: Consistent release version identity
The project SHALL derive runtime and package versions from one authoritative source, accept final SemVer X.Y.Z release versions, and require the release tag vX.Y.Z to match. The Debian version SHALL be X.Y.Z-1. Unsupported version forms SHALL fail before publication.

#### Scenario: Matching version
- **WHEN** version 0.3.0 is released from tag v0.3.0
- **THEN** the installed command reports 0.3.0 and the Debian package reports 0.3.0-1

#### Scenario: Invalid or mismatched version
- **WHEN** a release tag differs from the source version or includes a prerelease or build-metadata suffix
- **THEN** validation fails with an explanation and publishes no release assets

### Requirement: Documented compatibility policy
Release documentation SHALL define the public interface as commands, flags, JSON, exit statuses, configuration, and persistent state. During 0.x development incompatible changes SHALL increment MINOR and fixes SHALL increment PATCH; compatible features SHALL increment MINOR. Release notes SHALL disclose compatibility and migration changes without claiming stable printer support.

#### Scenario: Preparing a breaking preview release
- **WHEN** a release changes an existing command or receipt contract incompatibly during 0.x
- **THEN** its minor version increases and its release notes describe the change and migration

### Requirement: Independent Debian installation
Each supported release SHALL provide a kobra-lan-cli Architecture: all package exposing kobra-lan and declaring Python >=3.11 as a runtime dependency. The installed command SHALL run outside the checkout without a slicer, bridge, pip installation at runtime, or development files. Debian 13 and Ubuntu 24.04 SHALL pass package acceptance checks.

#### Scenario: Clean package install
- **WHEN** a user installs the release .deb through apt on a supported clean system
- **THEN** help, version, local inspection, and a missing-configuration diagnostic work without the source directory or network access to a printer

### Requirement: Preserve private data and operational safeguards
Package installation, upgrade, removal, and purge SHALL preserve user configuration and state under their existing home-directory paths. Packages SHALL exclude credentials, keys, G-code jobs, and receipts. Lifecycle hooks SHALL NOT contact printers, pair devices, initiate actions, or reset duplicate protection.

#### Scenario: Upgrade and removal
- **WHEN** the package is upgraded and later removed or purged with seeded user configuration and attempt markers
- **THEN** those user files and their permissions remain unchanged

### Requirement: Verified release assets
A supported version-tag push SHALL trigger offline tests, Debian package construction, standalone binary construction across all 5 targets, and acceptance checks before publication. A successful run SHALL publish a GitHub release for the exact tagged commit containing `kobra-lan-cli_X.Y.Z-1_all.deb`, all 5 standalone archives, and one unified `SHA256SUMS`. Any failed check or missing digest-bound proof SHALL prevent publication.

#### Scenario: Successful tagged release
- **WHEN** all version, offline, archive-content, Debian (`debian13`, `ubuntu2404`), and standalone binary (`linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, `windows_amd64`) acceptance checks pass for `v0.8.0`
- **THEN** the release contains the checked `.deb`, all 5 standalone archives, one unified `SHA256SUMS` covering all 6 artifacts, and release notes identifying the source tag, commit, supported targets, and unsigned binary status

#### Scenario: Acceptance failure
- **WHEN** either supported Debian distribution or any of the 5 standalone binary targets fails acceptance or produces a mismatched digest proof
- **THEN** the workflow reports failure and does not publish the new release

### Requirement: Safe release recovery
Published version contents SHALL NOT be overwritten by reruns. Release publication SHALL detect an already published version and fail without mutation. Failed runs with unpublished staging assets SHALL have a documented retry procedure. Local build and CI SHALL use the same packaging entry point.

#### Scenario: Rerun after publication
- **WHEN** a workflow is rerun for an already published version
- **THEN** it leaves the release and assets unchanged and explains that changed contents require a new version

### Requirement: Installation and release instructions
Documentation SHALL explain version selection, tag creation, local builds, release recovery, checksum verification, `.deb` install/upgrade/removal, standalone binary download/extraction on Linux/macOS/Windows (including unsigned Gatekeeper and SmartScreen notices), Python/wheel/venv installation, and PATH precedence. It SHALL distinguish downloadable `.deb` and standalone archives from future channels (PyPI, Homebrew, winget, hosted apt), keeping live setup migration separate.

#### Scenario: Existing checkout installation
- **WHEN** an operator follows package installation instructions with a user-local kobra-lan symlink already present
- **THEN** the instructions explain how to identify the selected executable and deliberately switch installations without deleting credentials or markers

#### Scenario: Standalone binary download and verification guidance
- **WHEN** a Linux, macOS, or Windows user consults the installation documentation for standalone release binaries
- **THEN** the documentation provides concrete `SHA256SUMS` verification, extraction, and execution steps for `linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, and `windows_amd64`, notes optional `ffmpeg` on `PATH` for `camera snapshot`, discloses expected macOS Gatekeeper and Windows SmartScreen prompts for unsigned binaries, and states that PyPI, Homebrew, winget, and hosted apt channels are not yet published

#### Scenario: macOS source or wheel installation guidance
- **WHEN** a macOS user consults the installation documentation for source or wheel installation
- **THEN** the documentation provides concrete Python `>=3.11` venv/wheel/source setup steps, notes optional `ffmpeg` for `camera snapshot`, and states that Homebrew and PyPI channels are not yet published

#### Scenario: Windows source or wheel installation guidance
- **WHEN** a Windows user consults the installation documentation for source or wheel installation
- **THEN** the documentation provides concrete Python `>=3.11` venv/wheel/source setup steps, notes default home-directory config/state locations and optional `ffmpeg` on `PATH` for `camera snapshot`, explains that Windows native support is offline-validated (live printer hardware runs from Windows remain untested), and states that PyPI and winget channels are not yet published

### Requirement: Qualified macOS Python installation and CI acceptance
The project SHALL qualify macOS (`arm64`) for Python `>=3.11` source and wheel/venv installs without altering Debian `.deb` contracts or claiming PyPI/Homebrew availability. macOS CI SHALL run locked offline unit tests, launcher syntax checks, native `zsh` completion checks, and outside-checkout archive/wheel acceptance. `./kobra-lan` SHALL resolve symlinks portably and use `python3` from `PATH` (fallback `/usr/bin/python3`).

#### Scenario: macOS CI offline unit and wheel installation acceptance
- **WHEN** the package-checks workflow runs on macOS (`arm64`)
- **THEN** the locked offline unit suite (including native `zsh` completion verification), `sh -n kobra-lan`, and outside-checkout sdist/wheel build and runtime-locked installation probes pass with zero network printer access

#### Scenario: Portable source checkout launcher on Linux and macOS
- **WHEN** `./kobra-lan` is invoked directly or through a symlink on macOS or Linux with Python `>=3.11` on `PATH`
- **THEN** it resolves the repository directory without GNU-only flags and executes `kobra_lan.cli` using the resolved `python3` interpreter while Debian's packaged `/usr/bin/kobra-lan` continues to target `/usr/bin/python3`

### Requirement: Qualified Windows Python installation and CI acceptance
The project SHALL qualify Windows (`amd64`) for Python `>=3.11` source and wheel/venv installs without altering Debian `.deb` or macOS contracts and without claiming standalone binary, PyPI, or winget availability yet. Windows CI SHALL run lint, locked offline unit tests (including Windows private-DACL, reparse-point, OS file-locking, and binary-output integrity checks), and outside-checkout archive/wheel acceptance against hash-locked `requirements-runtime.txt` (`win_amd64` wheels).

#### Scenario: Windows CI offline unit and wheel installation acceptance
- **WHEN** the package-checks workflow runs on Windows (`amd64`)
- **THEN** `ruff`, the locked offline unit suite, and outside-checkout sdist/wheel build and runtime-locked installation probes (`Scripts/python.exe` and `Scripts/kobra-lan.exe` with isolated `USERPROFILE`) pass with zero network printer access

#### Scenario: Binary image outputs remain intact on Windows
- **WHEN** `files preview` or `camera snapshot` writes PNG or JPEG output atomically on Windows
- **THEN** binary file handles prevent newline/EOF translation, reject symlinks and NTFS junctions in output parents or destinations (including with `--overwrite`), reject unexpected overwrite, and preserve exact image bytes

### Requirement: Standalone cross-platform release binaries
Each tagged release SHALL provide standalone `--onefile` binary archives for `linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, and `windows_amd64` built from the single Python implementation via one shared local/CI entrypoint. Each archive SHALL contain only the executable (`kobra-lan` or `kobra-lan.exe`), `LICENSE`, and `NOTICE.md`, run outside the checkout without requiring system Python, preserve private user data, and pass offline acceptance before publication.

#### Scenario: Clean standalone archive verification and execution
- **WHEN** a standalone release archive (`kobra-lan-cli_X.Y.Z_<target>.tar.gz` or `.zip`) is inspected and extracted into a clean directory outside the checkout with an isolated home directory and unset `PYTHONPATH`
- **THEN** archive validation accepts only the allowlisted executable, `LICENSE`, and `NOTICE.md` (rejecting symlinks and traversal), and the extracted executable passes `--version`, `--help`, `gcode inspect` (text and `--json`), `printer list`, `completion bash|zsh|fish`, hostile-argument redaction, and bundled `cryptography` import verification via offline `doctor` without contacting any printer

#### Scenario: Linux standalone binaries run without system Python
- **WHEN** the `linux_amd64` or `linux_arm64` standalone archive is extracted and executed inside a clean Linux container without `python3` installed and with networking disabled (`--network none`)
- **THEN** the standalone binary executes cleanly and writes no files into the isolated empty home directory

#### Scenario: Runtime package dependencies stay unchanged
- **WHEN** standalone binary build tooling is locked for packaging
- **THEN** the Python sdist/wheel `Requires-Dist`, `requirements-runtime.txt`, and Debian package `Depends` remain restricted to `cryptography>=41` and Python `>=3.11` with no build tool added as a runtime dependency
