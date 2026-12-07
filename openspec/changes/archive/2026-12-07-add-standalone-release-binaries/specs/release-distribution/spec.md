# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Verified release assets
A supported version-tag push SHALL trigger offline tests, Debian package construction, standalone binary construction across all 5 targets, and acceptance checks before publication. A successful run SHALL publish a GitHub release for the exact tagged commit containing `kobra-lan-cli_X.Y.Z-1_all.deb`, all 5 standalone archives, and one unified `SHA256SUMS`. Any failed check or missing digest-bound proof SHALL prevent publication.

#### Scenario: Successful tagged release
- **WHEN** all version, offline, archive-content, Debian (`debian13`, `ubuntu2404`), and standalone binary (`linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, `windows_amd64`) acceptance checks pass for `v0.8.0`
- **THEN** the release contains the checked `.deb`, all 5 standalone archives, one unified `SHA256SUMS` covering all 6 artifacts, and release notes identifying the source tag, commit, supported targets, and unsigned binary status

#### Scenario: Acceptance failure
- **WHEN** either supported Debian distribution or any of the 5 standalone binary targets fails acceptance or produces a mismatched digest proof
- **THEN** the workflow reports failure and does not publish the new release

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
