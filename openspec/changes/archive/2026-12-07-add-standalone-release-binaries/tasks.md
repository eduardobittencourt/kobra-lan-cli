# Tasks

## 1. Locked Packaging Dependency Group and Shared Target Registry

- [x] 1.1 Add a dedicated `[dependency-groups]` `packaging = ["pyinstaller>=6.13,<7"]` group in `pyproject.toml`, update `uv.lock`, and verify `uv export --locked --no-dev --no-emit-project --no-header --no-annotate --format requirements-txt | diff -u requirements-runtime.txt -` produces zero diff and `uv run --locked python -m unittest tests.test_package_dependencies -v` passes.
- [x] 1.2 Create `scripts/binary_targets.py` (or export the shared target registry from `scripts/build_binary.py`) defining the 5 authoritative standalone targets (`linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, `windows_amd64`), archive extensions (`.tar.gz` / `.zip`), executable basenames (`kobra-lan` / `kobra-lan.exe`), and canonical filenames, and verify `uv run --locked ruff check kobra_lan scripts tests` passes.

## 2. Standalone `--onefile` Builder and Offline Acceptance Verifier

- [x] 2.1 Implement `scripts/build_binary.py` to stage allowlisted `kobra_lan` sources plus a 2-line CLI wrapper entrypoint, invoke PyInstaller `--onefile` with explicit hidden imports for dynamic `cryptography` modules (`cryptography`, `x509`, `exceptions`, `padding`, `serialization`, `ciphers`), package only `<stem>/<exe>`, `<stem>/LICENSE`, and `<stem>/NOTICE.md` with normalized timestamps and `0755` POSIX mode, and verify building a local Linux `amd64` archive succeeds in a disposable build directory (`build/binary-local`).
- [x] 2.2 Implement `scripts/accept_binary.py` to validate archive members before extraction (allowlist, no symlinks/hardlinks/`..`, matching `LICENSE` and `NOTICE.md` bytes, POSIX executable mode), execute the extracted standalone binary outside the checkout with unset `PYTHONPATH` and isolated `HOME`/`USERPROFILE` (including optional `--docker-image` mode with `--network none` and a Python-free container assertion for Linux targets) across `--version`, `--help`, subcommand `--help`, `gcode inspect` (text/`--json`), `printer list` (zero writes in empty home), `completion bash|zsh|fish`, hostile-argument redaction, and offline `doctor` against a synthetic private config verifying `checks[0]` (`configuration`) and `checks[1]` (`dependencies` / bundled `cryptography`) pass, and emit the SHA-256-bound proof JSON; verify against the local Linux `amd64` archive.
- [x] 2.3 Add `tests/test_binary_packaging.py` covering target naming, archive allowlist/symlink/traversal/license/mode-bit rejection, deterministic packaging helpers, and proof-schema validation, and verify `uv run --locked python -m unittest tests.test_binary_packaging -v` passes.

## 3. Unified Release Publication and CI Matrix Integration

- [x] 3.1 Update `scripts/publish_release.py` to validate all 6 release artifacts (`kobra-lan-cli_<VERSION>-1_all.deb` plus all 5 standalone archives) against all 7 digest-bound acceptance proofs (`debian13`, `ubuntu2404`, `linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, `windows_amd64`), assemble one unified canonically sorted `SHA256SUMS`, upload and byte-compare all 7 assets via draft release, update the release-notes footer (targets + unsigned Gatekeeper/SmartScreen notice), update `tests/test_publish_release.py` to cover multi-asset verification and missing/mismatched standalone proofs, and verify `uv run --locked python -m unittest tests.test_publish_release -v` passes.
- [x] 3.2 Update `.github/workflows/package-checks.yml` with the 5-target `binary` build-and-acceptance matrix (`linux_amd64` on `ubuntu-24.04` in `debian:12`, `linux_arm64` on `ubuntu-24.04-arm` in `debian:12`, `macos_arm64` on `macos-latest`, `macos_x86_64` on `macos-15-intel`, `windows_amd64` on `windows-latest`, with Python-free `debian:12-slim` `--network none` acceptance for Linux targets) and update `.github/workflows/release.yml` so `publish` downloads the `.deb`, all 5 standalone archives, and all 7 acceptance proofs; verify workflow YAML syntax and pinned action SHAs.

## 4. Documentation and Compatibility Matrix

- [x] 4.1 Update `README.md`, `docs/releases.md`, `docs/compatibility.md`, `docs/development.md`, `ROADMAP.md`, and `CHANGELOG.md` to document standalone binary downloads, `SHA256SUMS` verification, extraction, execution, unsigned macOS Gatekeeper (`xattr -d com.apple.quarantine`) and Windows SmartScreen notices, local `scripts/build_binary.py` / `scripts/accept_binary.py` usage, the `macos-15-intel` runner retirement horizon, and honest offline-CI vs live-hardware boundaries while keeping PyPI/Homebrew/winget/hosted-apt marked as future channels; verify `uv run --locked python -m unittest tests.test_debian_docs -v` passes.

## 5. End-to-End Offline Validation

- [x] 5.1 Run full local offline validation gates (`uv run --locked ruff check kobra_lan scripts tests`, `sh -n kobra-lan`, `uv export --locked --no-dev --no-emit-project --no-header --no-annotate --format requirements-txt | diff -u requirements-runtime.txt -`, and `uv run --locked python -m unittest discover -s tests -v`), confirming zero regressions across runtime, packaging, and documentation checks.

## Workflow follow-up

- Rebase onto `main` once PR #41 (`qualify-windows-platform`) merges (or open as a stacked PR targeting `qualify-windows-platform` until PR #41 merges) and verify all 5 `binary` matrix targets pass on GitHub Actions alongside `unit`, `build`, `acceptance` (`debian13`/`ubuntu2404`), `macos`, `windows`, `CodeQL`, and `Sonar CI`.
- Archive the change once merged and verified; cutting the next version tag (e.g., `v0.8.0`) remains a separate authorized maintainer action.
