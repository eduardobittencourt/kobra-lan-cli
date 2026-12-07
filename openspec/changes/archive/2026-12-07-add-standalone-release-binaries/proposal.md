# Proposal

## Why

With native Linux, macOS, and Windows runtime support in place, users on macOS, Windows, and non-Debian Linux distributions still have to clone the repository, install Python `>=3.11`, and configure a virtual environment to run `kobra-lan`, while GitHub Releases publishes only a Debian `.deb`. Shipping verified `--onefile` standalone executables for Linux (`amd64` and `arm64`), macOS (`arm64` and `x86_64`), and Windows (`amd64`) directly on GitHub Releases gives users on all three major platforms a zero-Python download-and-run installation path without waiting for external registries or package managers (PyPI, Homebrew, winget).

## What Changes

- **Shared PyInstaller `--onefile` standalone binary builder (`scripts/build_binary.py`)**: Add one shared local/CI build entrypoint that packages the existing single Python implementation (`kobra_lan`) into a `--onefile` executable (`kobra-lan` on Linux/macOS, `kobra-lan.exe` on Windows) inside a clean allowlisted archive (`kobra-lan-cli_<VERSION>_<target>.tar.gz` on Linux/macOS, `.zip` on Windows) containing only the executable, `LICENSE`, and `NOTICE.md`, without adding PyInstaller to package runtime dependencies (`Requires-Dist` remains `cryptography>=41` only).
- **Locked packaging dependency group**: Add a dedicated `packaging` dependency group in `pyproject.toml` (locked in `uv.lock`) for PyInstaller so build tooling is hash-verified without polluting `requirements-runtime.txt`, wheel/sdist metadata, Debian packaging, or everyday `uv sync --locked` dev installs.
- **Offline standalone binary acceptance gate (`scripts/accept_binary.py`)**: Add an outside-checkout acceptance verifier that validates archive members (allowlist, no symlinks, no path traversal, matching `LICENSE` and `NOTICE.md`, executable mode on POSIX), runs the extracted standalone binary with an isolated home directory and unset `PYTHONPATH` (and inside a clean Python-free `--network none` Linux container for Linux targets), checks `--version`, `--help`, `gcode inspect` (text/`--json`), `printer list`, `completion bash|zsh|fish`, hostile-argument redaction, and `doctor` `dependencies` check against a synthetic local config (proving bundled `cryptography`/`x509`/`serialization` works offline), and emits a SHA-256-bound acceptance proof JSON.
- **5-target CI matrix and unified release publication**: Extend `.github/workflows/package-checks.yml` with a 5-target standalone binary build-and-acceptance matrix (`linux_amd64` on `ubuntu-24.04` in `debian:12`, `linux_arm64` on `ubuntu-24.04-arm` in `debian:12`, `macos_arm64` on `macos-latest`, `macos_x86_64` on `macos-15-intel`, and `windows_amd64` on `windows-latest`), and update `.github/workflows/release.yml` and `scripts/publish_release.py` so tagged releases publish the existing `.deb` plus all 5 standalone archives and one unified `SHA256SUMS` only after all 7 digest-bound acceptance proofs (`debian13`, `ubuntu2404`, and all 5 standalone targets) pass.
- **Release and compatibility documentation**: Update `README.md`, `docs/releases.md`, `docs/compatibility.md`, `docs/development.md`, `ROADMAP.md`, and `CHANGELOG.md` with download, checksum verification, extraction, and execution instructions across Linux (`amd64`/`arm64`), macOS (`arm64`/`x86_64`), and Windows (`amd64`), explicitly documenting unsigned Gatekeeper (macOS) and SmartScreen (Windows) behavior and keeping PyPI, Homebrew, winget, and hosted apt clearly marked as future channels.

## Capabilities

### New Capabilities

<!-- None: standalone binaries extend existing release-distribution and compatibility capabilities cleanly. -->

### Modified Capabilities

- `release-distribution`: Add standalone `--onefile` release archives for Linux (`amd64`, `arm64`), macOS (`arm64`, `x86_64`), and Windows (`amd64`) built via a shared local/CI entrypoint, require digest-bound offline acceptance proofs for all 5 standalone targets alongside Debian 13 / Ubuntu 24.04 before publishing unified `SHA256SUMS` and release assets, and document standalone binary installation including unsigned Gatekeeper/SmartScreen notices.
- `hardware-qualification`: Update the maintained compatibility matrix (`docs/compatibility.md`) to distinguish standalone binary offline CI acceptance across Linux (`amd64`/`arm64`), macOS (`arm64`/`x86_64`), and Windows (`amd64`) from live hardware observation and future package-manager distribution channels.

## Impact

- **Build & release scripts**: New `scripts/build_binary.py` and `scripts/accept_binary.py`; updates to `scripts/publish_release.py`. No new runtime modules in `kobra_lan/` (so Debian and Python wheel/sdist module allowlists remain intact).
- **Dependencies & lockfile**: Dedicated `[dependency-groups]` `packaging` group in `pyproject.toml` locked in `uv.lock`; `project.dependencies` (`cryptography>=41`) and `requirements-runtime.txt` remain completely unchanged.
- **CI & release workflows**: `.github/workflows/package-checks.yml` adds a 5-target `binary` build-and-acceptance matrix; `.github/workflows/release.yml` collects the `.deb`, all 5 standalone archives, and all 7 acceptance proofs before invoking `scripts/publish_release.py`.
- **Tests**: New `tests/test_binary_packaging.py` covering archive allowlist/symlink/license checks, target naming, and offline binary acceptance helpers, plus updated `tests/test_publish_release.py` covering multi-asset `SHA256SUMS` and all 7 digest-bound acceptance proofs.
- **Documentation**: `README.md`, `docs/releases.md`, `docs/compatibility.md`, `docs/development.md`, `ROADMAP.md`, and `CHANGELOG.md`.
- **Non-goals**: Code signing / Apple notarization / Windows EV certificates, PyPI/Homebrew/winget/mise/hosted-apt publication, Windows ARM64, static musl builds, and live printer hardware runs on newly added binary architectures (`linux_arm64`, `macos_x86_64`, `windows_amd64`).
