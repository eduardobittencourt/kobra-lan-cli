# Design

## Context

See [proposal.md](proposal.md) for motivation and scope.

After Change 1 (`qualify-windows-platform`), the single Python codebase (`kobra_lan/`, depending only on `cryptography>=41`) runs and passes locked offline unit tests and outside-checkout wheel acceptance on Linux (`amd64`), macOS (`arm64`), and Windows (`amd64`). However, `.github/workflows/release.yml` and `scripts/publish_release.py` currently publish only `kobra-lan-cli_<VERSION>-1_all.deb` plus a single-entry `SHA256SUMS` backed by `debian13.json` and `ubuntu2404.json` proofs.

This change (Change 2 of 2, stacked on `qualify-windows-platform`) adds verified `--onefile` standalone release archives across all 5 desktop targets (`linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, `windows_amd64`) using native GitHub-hosted runners without adding runtime dependencies, rewriting the CLI in another language, or altering existing `.deb` or Python wheel contracts.

## Goals / Non-Goals

**Goals:**
- Provide one shared local/CI build entrypoint (`scripts/build_binary.py`) and one shared offline verifier (`scripts/accept_binary.py`) for standalone `--onefile` archives.
- Keep `project.dependencies` (`cryptography>=41`), `requirements-runtime.txt`, Debian `.deb` builds/acceptance, and Python wheel/sdist checks completely unchanged.
- Verify bundled `cryptography` (including `x509` and `serialization` dynamic imports used by `kobra_lan/diagnostics.py` and `kobra_lan/provisioning.py`) inside every built binary offline without touching real printers.
- Prove Linux `amd64` and `arm64` binaries run inside clean containers with **no system Python** and `--network none`, built against conservative Debian 12 glibc (`2.36`) for broad distro portability.
- Gate GitHub Release publication on all 7 digest-bound proofs (`debian13`, `ubuntu2404`, plus all 5 standalone targets) with one unified canonical `SHA256SUMS` covering all 6 published artifacts.

**Non-Goals:**
- Code signing, Apple notarization, or Windows EV code-signing certificates (unsigned binaries remain explicitly documented with Gatekeeper/SmartScreen guidance).
- External distribution registries or package managers (PyPI, Homebrew, winget, mise, hosted `apt`).
- Windows ARM64, musl/Alpine static binaries, or live hardware printing on newly added binary targets.

## Decisions

### 1. PyInstaller `--onefile` locked in a dedicated `packaging` dependency group

- **Decision**: Add `[dependency-groups]` `packaging = ["pyinstaller>=6.13,<7"]` in `pyproject.toml` and lock it in `uv.lock` alongside `dev`. Build jobs install PyInstaller using `uv sync --locked --python 3.12 --no-default-groups --group packaging --no-build --no-install-project` (or an exported hash-locked `requirements-packaging.txt` verified in CI).
- **Rationale**:
  - PyInstaller has mature built-in hooks for `cryptography` (Rust extension + `cffi`) across Linux, macOS, and Windows and builds in ~20–40 seconds per runner (vs. Nuitka's multi-minute C compilation and toolchain setup across 5 platforms).
  - Isolating PyInstaller in a non-default `packaging` group guarantees `project.dependencies` stays `["cryptography>=41"]`, `requirements-runtime.txt` (`uv export --locked --no-dev`) stays untouched, `tests/test_package_dependencies.py` stays green, and everyday `uv sync --locked` dev environments do not download PyInstaller.
- **Alternatives considered**:
  - Nuitka: **Rejected** — heavy C compiler matrix across 5 runners, slower CI feedback, and higher fragility with `cryptography`'s Rust/ABI3 wheels for negligible CLI runtime benefit.
  - PyInstaller `--onedir`: **Rejected** — user explicitly chose `--onefile` for single-executable convenience when placing `kobra-lan` on `PATH`.
  - PyApp / shiv / pex: **Rejected** — either requires system Python or downloads a Python runtime at first launch (violating offline/zero-network-on-install expectations).

### 2. Archive layout, target naming, and entry-point wrapper (`scripts/build_binary.py`)

- **Decision**: Define the authoritative 5-target registry in one shared module/constant (consumed by `scripts/build_binary.py`, `scripts/accept_binary.py`, and `scripts/publish_release.py`):
  - `linux_amd64` → `kobra-lan-cli_<VERSION>_linux_amd64.tar.gz` (binary `kobra-lan`)
  - `linux_arm64` → `kobra-lan-cli_<VERSION>_linux_arm64.tar.gz` (binary `kobra-lan`)
  - `macos_arm64` → `kobra-lan-cli_<VERSION>_macos_arm64.tar.gz` (binary `kobra-lan`)
  - `macos_x86_64` → `kobra-lan-cli_<VERSION>_macos_x86_64.tar.gz` (binary `kobra-lan`)
  - `windows_amd64` → `kobra-lan-cli_<VERSION>_windows_amd64.zip` (binary `kobra-lan.exe`)
- **Archive layout**: Each archive contains one top-level directory `kobra-lan-cli_<VERSION>_<target>/` with **exact allowlisted members**:
  1. `kobra-lan` (mode `0755`, POSIX) or `kobra-lan.exe` (Windows)
  2. `LICENSE` (exact bytes matching repo `LICENSE`, GPL-3.0-only)
  3. `NOTICE.md` (exact bytes matching repo `NOTICE.md`)
  Normalize tar/zip timestamps using `SOURCE_DATE_EPOCH` (falling back to commit timestamp) and deterministic member ordering.
- **PyInstaller entry script**: `scripts/build_binary.py` writes a temporary 2-line entry script inside its fresh staging directory (`from kobra_lan.cli import main; raise SystemExit(main())`) and invokes PyInstaller with `--onefile --clean --noconfirm --name kobra-lan --paths <stage>` plus explicit hidden imports for dynamic imports used at runtime (`cryptography`, `cryptography.x509`, `cryptography.exceptions`, `cryptography.hazmat.primitives.padding`, `cryptography.hazmat.primitives.serialization`, `cryptography.hazmat.primitives.ciphers`, `cryptography.hazmat.primitives.ciphers.algorithms`, `cryptography.hazmat.primitives.ciphers.modes`).
- **Rationale**: Using a tiny wrapper script keeps `kobra_lan` package imports relative-import safe without adding any new module to `kobra_lan/` (keeping `check_python.py` / `check_deb.py` `MODULES` unchanged). Wrapping the binary with `LICENSE` and `NOTICE.md` enforces GPL-3.0-only compliance and preserves POSIX executable bits across download.

### 3. Linux glibc baseline (`debian:12`) and Python-free acceptance

- **Decision**:
  - Build `linux_amd64` on `ubuntu-24.04` and `linux_arm64` on `ubuntu-24.04-arm` inside official `debian:12` containers (glibc `2.36`) with `uv`-managed Python `3.12` (so the frozen bootloader and Python shared library link against glibc `2.36`, ensuring runtime compatibility across Debian 12, Debian 13, Ubuntu 24.04, and newer Linux distros).
  - Run Linux acceptance (`scripts/accept_binary.py`) inside a clean `debian:12-slim` container (and/or run the extracted binary directly inside a minimal Python-free `--network none` container like `debian:12-slim` / `ubuntu:24.04` without `python3` installed) to prove zero system-Python dependency and zero network access.
  - Note on running `accept_binary.py` when the target container has no Python: the host runner (which has Python) verifies archive allowlist/checksums, extracts the archive into a mounted volume, runs the extracted `kobra-lan` binary inside a Python-free `--network none` container (`debian:12-slim` with no `python3` package) via `docker run` (or `accept_binary.py` invokes a configurable command prefix such as `--runner docker ...` or accepts a pre-extracted check mode), and writes the SHA-256-bound proof JSON! Even simpler: in `accept_binary.py`, support `--command-prefix` (optional) or let the Linux CI step extract and run the smoke probes inside `debian:12-slim` (`--network none`, asserting `! command -v python3`) AND run `accept_binary.py` to verify every probe + emit the digest-bound proof JSON. Having `accept_binary.py` directly wrap `docker run --rm --network none` (or accept `--docker-image debian:12-slim`) keeps the proof generation strictly inside `accept_binary.py`!
- **Rationale**: Building directly on `ubuntu-24.04` (glibc `2.39`) would break on Debian 12 (glibc `2.36`) and RHEL 9 / Rocky 9; building in `debian:12` avoids unnecessary glibc floor bumps while matching our Docker-in-CI pattern already used in `package-checks.yml`.

### 4. Offline acceptance probes and bundled `cryptography` verification (`scripts/accept_binary.py`)

- **Decision**: `scripts/accept_binary.py <archive> <version> --target <target> --report <proof.json>` performs:
  1. **Archive inspection (before extraction)**: Verify filename matches target/version, compute SHA-256 of the archive, reject symlinks, hardlinks, `..`, absolute paths, or extra members; verify exact set `{<stem>/<exe>, <stem>/LICENSE, <stem>/NOTICE.md}`, exact `LICENSE`/`NOTICE.md` bytes matching repository files, and `0o755` executable mode on POSIX.
  2. **Clean outside-checkout execution** (unset `PYTHONPATH`, isolated `HOME` + `USERPROFILE`, `cwd` outside repo):
     - `--version` equals `<version>`.
     - `--help` and subcommand `--help` (`printer pair`, `printer discover`, `doctor`, `slots list`, `light`, `camera`, `files`, `print`, `jobs`).
     - `gcode inspect` (text and `--json`, `schema_version == 1`).
     - `printer list` returns empty inventory and leaves the isolated empty home directory untouched.
     - `completion bash|zsh|fish` verified via `scripts/probe_completions.py:check_completion`.
     - Hostile-argument redaction (`files upload`, `files delete`, `printer discover --interface`, `print plan --slot-map`, `--json camera pipe` exit `2`, zero stderr, zero secret leak).
     - **Bundled `cryptography` verification via `doctor`**: Create a temporary private synthetic `config.json` + synthetic self-signed cert/key PEMs (using `kobra_lan.fs` or synthetic PEM fixtures in a separate temp dir, pointing to `127.0.0.1` on an unused localhost port), run `kobra-lan --json --config <cfg> doctor`, and assert:
       - check `configuration` (`checks[0]`) is `passed`,
       - check `dependencies` (`checks[1]`) is `passed` (proving `cryptography`, `cryptography.x509`, and `cryptography.hazmat.primitives.serialization` import cleanly inside the frozen `--onefile` binary!),
       - no secret leaks in stdout/stderr.
  3. **Digest-bound proof output**: Write `{"target": target, "archive": archive.name, "version": version, "sha256": digest, "passed": True}` to `--report`.
- **Rationale**: Exercises the actual frozen binary end-to-end (including the dynamic `importlib.import_module` calls in `diagnostics.py` that static PyInstaller analysis can otherwise miss!) without requiring network access or real printers.

### 5. CI matrix (`package-checks.yml`) and unified release publication (`release.yml` + `scripts/publish_release.py`)

- **Decision**:
  - In `.github/workflows/package-checks.yml`, add a `binary` job (`needs: unit`, `fail-fast: false`) with a 5-row matrix:
    - `{ target: linux_amd64, runner: ubuntu-24.04, mode: linux-docker }`
    - `{ target: linux_arm64, runner: ubuntu-24.04-arm, mode: linux-docker }`
    - `{ target: macos_arm64, runner: macos-latest, mode: native }`
    - `{ target: macos_x86_64, runner: macos-15-intel, mode: native }`
    - `{ target: windows_amd64, runner: windows-latest, mode: windows }`
  - Each matrix job builds its archive via `scripts/build_binary.py`, runs `scripts/accept_binary.py` (with `--docker-image debian:12-slim` for the two Linux targets to prove zero system Python + `--network none`), and uploads two artifacts:
    - `binary-${{ github.run_id }}-${{ github.run_attempt }}-${{ matrix.target }}` (the standalone archive)
    - `acceptance-${{ github.run_id }}-${{ github.run_attempt }}-${{ matrix.target }}` (`<target>.json` proof)
  - In `.github/workflows/release.yml`, `publish` downloads `candidate-*` (`.deb` + its local `SHA256SUMS`), `binary-${{ github.run_id }}-${{ github.run_attempt }}-*` into `candidate/`, and `acceptance-${{ github.run_id }}-${{ github.run_attempt }}-*` into `candidate/proofs/`.
  - Update `scripts/publish_release.py:candidate_files` to:
    1. Validate `kobra-lan-cli_<VERSION>-1_all.deb` against its local `SHA256SUMS` (if present from `build_deb.py`) and both `debian13.json` / `ubuntu2404.json` proofs.
    2. Validate all 5 standalone archives (`linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, `windows_amd64`) against their 5 `<target>.json` proofs (`target`, `archive`, `version`, `sha256`, `passed: True`).
    3. Assemble one unified canonical `SHA256SUMS` listing all 6 release artifacts sorted by filename (`<sha256>  <filename>\n`), upload all 6 artifacts + unified `SHA256SUMS` (7 assets total) to the unpublished draft, verify every uploaded asset byte-for-byte via download, and publish once.
    4. Update `release_notes()` footer to summarize Debian acceptance (`Debian 13 and Ubuntu 24.04, amd64`), standalone binary acceptance (`linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, `windows_amd64`), unsigned Gatekeeper/SmartScreen status, and absence of hosted apt/PyPI/Homebrew/winget channels.
- **Rationale**: Preserves every existing release safety invariant (draft-only mutation, no overwrite of public releases, tag/commit verification, byte-for-byte upload verification, digest-bound acceptance proofs) while scaling cleanly from 1 artifact to 6 artifacts.

## Risks / Trade-offs

- **[Risk] PyInstaller misses a dynamic import (`cryptography.x509` / `serialization` / `cffi` / `kobra_lan` submodule)** → **Mitigation**: Declare explicit hidden imports in `scripts/build_binary.py` and empirically verify `doctor`'s `dependencies` check inside `scripts/accept_binary.py` on all 5 CI runners.
- **[Risk] Unsigned macOS Gatekeeper / Windows SmartScreen or Defender false positives on `--onefile` executables** → **Mitigation**: Document clearly in `README.md`, `docs/releases.md`, and GitHub Release notes how to verify `SHA256SUMS` and handle macOS quarantine (`xattr -d com.apple.quarantine`) and Windows SmartScreen prompts; keep source/wheel/venv installation documented as a transparent alternative.
- **[Risk] `macos-15-intel` GitHub-hosted runner is scheduled for retirement in November 2027** → **Mitigation**: Document the runner lifecycle constraint in `docs/releases.md` / `docs/compatibility.md`; `macos_x86_64` is cleanly represented as one matrix entry and one target registry entry so future deprecation/replacement is isolated.
- **[Risk] Running 5 binary builds on every PR increases CI wall-clock time** → **Mitigation**: All 5 matrix jobs run in parallel after `unit` (~2–3 minutes each, similar to existing `macos`/`windows` jobs) and catch PyInstaller/packaging regressions on PRs rather than failing only at release tag time.
- **[Risk] `uv.lock` changes when adding the `packaging` group could accidentally alter `requirements-runtime.txt`** → **Mitigation**: Keep `package-checks.yml`'s `uv export --locked --no-dev --no-emit-project ... | diff -u requirements-runtime.txt -` gate unchanged and verify `requirements-runtime.txt` diff is zero.
- **[Risk] Linux `debian:12` build container needs `uv` / Python 3.12 + `binutils`/`objdump` for PyInstaller** → **Mitigation**: Install minimal build tools (`binutils`, `ca-certificates`, `curl` or mount `uv` binary from the runner) inside the disposable `debian:12` build container, and never include those tools in the Python-free `debian:12-slim` acceptance container.
