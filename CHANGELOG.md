# Changelog

## Unreleased

- Add a ninth doctor stage, `http_info`, and a per-session MQTT clock estimate.
  Reads tolerate bounded clock skew. Guarded sessions sample the clock separately
  and reject stale or repeated reports before acting.
- Probe HTTP before reserving uploads, stream one fixed-length POST with
  bounded waits and optional `--quiet`, and verify over a new pinned session.
  Uncertain attempts retain phase and byte counts without replay.

## 0.8.0

- Experimental release for testing and feedback; the CLI and JSON automation
  interface remain under active development. Breaking changes are expected
  during 0.x and are documented per version.
- Distribute a downloadable `.deb` (Debian 13 and Ubuntu 24.04, `amd64`), five
  unsigned standalone `--onefile` binary archives (`linux_amd64`,
  `linux_arm64`, `macos_arm64`, `macos_x86_64`, `windows_amd64`), and one
  unified `SHA256SUMS` through GitHub Releases. Runtime dependencies remain
  Python >=3.11 and `cryptography>=41` (standalone archives bundle their own
  runtime without requiring system Python); Debian keeps optional
  `Suggests: ffmpeg` for `camera snapshot`. macOS (`arm64`, Python `>=3.11`)
  and Windows (`amd64`, Python `>=3.11`) are also validated in CI for source
  checkout and local wheel/venv installs against hash-locked
  `requirements-runtime.txt` wheels. PyPI, `mise`, Homebrew, `winget`, and a
  hosted apt repository remain unpublished.
- No breaking CLI, JSON, configuration, or local-state changes relative to
  0.7.0. Existing private profiles (defaulting cleanly to
  `qualification_tier: "qualified"` when omitted), credentials, upload
  receipts/markers, canonical attempt-keyed start receipts/markers, watch
  observations, and shared `--state-dir` `.device.lock` leases remain
  compatible in place without migration.
- Add standalone `--onefile` cross-platform release binaries and unified
  multi-asset release publication across Linux (`amd64`, `arm64`), macOS
  (`arm64`, `x86_64`), and Windows (`amd64`) without changing runtime package
  dependencies:
  - Isolate PyInstaller in a dedicated non-default `[dependency-groups]`
    `packaging` group in `pyproject.toml` locked in `uv.lock`, keeping
    `project.dependencies` (`cryptography>=41`), `requirements-runtime.txt`,
    Python sdist/wheel `Requires-Dist`, and Debian `Depends` unchanged.
  - Add `scripts/binary_targets.py`, `scripts/build_binary.py`, and
    `scripts/accept_binary.py` to stage allowlisted `kobra_lan` sources, build
    PyInstaller `--onefile` executables with explicit hidden imports for
    dynamic `cryptography` modules, package deterministic archives containing
    only `<stem>/<exe>`, `<stem>/LICENSE`, and `<stem>/NOTICE.md`, verify
    archive safety/licenses/mode bits and offline outside-checkout execution
    (including bundled `cryptography` verification via offline `doctor` and
    Python-free `debian:12-slim` `--network none` verification on Linux), and
    emit SHA-256-bound acceptance proofs.
  - Extend `.github/workflows/package-checks.yml` with the 5-target `binary`
    build-and-acceptance matrix (`linux_amd64` on `ubuntu-24.04` in `debian:12`,
    `linux_arm64` on `ubuntu-24.04-arm` in `debian:12`, `macos_arm64` on
    `macos-latest`, `macos_x86_64` on `macos-15-intel`, and `windows_amd64` on
    `windows-latest`), and update `.github/workflows/release.yml` and
    `scripts/publish_release.py` to gate publication on all 7 digest-bound
    proofs (`debian13`, `ubuntu2404`, and all 5 standalone targets) and publish
    all 6 release artifacts plus one unified canonically sorted `SHA256SUMS`
    with unsigned macOS Gatekeeper / Windows SmartScreen release-note notices.
  - Add offline unit tests in `tests/test_binary_packaging.py`, expand
    `tests/test_publish_release.py` for multi-asset publication and standalone
    proof verification, and update `README.md`, `docs/releases.md`,
    `docs/compatibility.md`, `docs/development.md`, and `ROADMAP.md`.
- Qualify native Windows (`amd64`, Python `>=3.11`) for offline CI and
  source/wheel/venv installation without weakening Linux or macOS security
  invariants or adding third-party runtime dependencies:
  - Add internal `kobra_lan/fs.py` (added to the Python and Debian packaging
    `MODULES` allowlist) unifying private directory traversal, ownership and
    permission checks, non-blocking shared/exclusive OS locking, atomic
    JSON/binary writes, and no-replace hardlink publication while preserving the
    existing POSIX (`dir_fd`/`O_NOFOLLOW`/`fcntl.flock`/`0700`/`0600` + Darwin
    `/var`/`/tmp` alias) path unchanged and implementing native Windows (`win32`)
    equivalents via stdlib `ctypes` (`TokenUser`/`TokenOwner` protected DACLs
    via `SetNamedSecurityInfoW`/`GetNamedSecurityInfoW`, symlink and NTFS
    reparse-point/junction refusal, `LockFileEx`/`UnlockFileEx`, `O_BINARY`, and
    NTFS `os.link`/`os.replace`).
  - Migrate `kobra_lan/profiles.py`, `kobra_lan/pairing.py`,
    `kobra_lan/upload.py`, `kobra_lan/start.py`, `kobra_lan/jobs.py`,
    `kobra_lan/watch.py`, `kobra_lan/delete_file.py`, `kobra_lan/camera.py`, and
    `kobra_lan/discovery.py` to cross-platform primitives, storing canonical
    forward-slash `owned_files` paths (`as_posix()`), case-normalizing explicit
    managed-config resolution on Windows, preserving exact PNG/JPEG binary
    output with `O_BINARY`, and binding UDP multicast discovery sockets cleanly
    for Winsock.
  - Update `scripts/check_python.py`, `scripts/probe_pairing.py`,
    `scripts/probe_profiles.py`, and the offline test suite (including new
    `tests/test_fs.py`) for Windows (`Scripts/python.exe`, `Scripts/kobra-lan.exe`,
    `USERPROFILE` isolation, and Windows DACL/junction/locking/binary tests),
    and add an unprivileged `windows` (`windows-latest`, `amd64`, Python `3.12`)
    job to `.github/workflows/package-checks.yml`.
  - Document Windows (`amd64`) source/wheel/venv installation, home-directory
    defaults, offline CI validation status, untested live Windows LAN hardware
    boundary, and standalone release binaries across `docs/compatibility.md`,
    `docs/releases.md`, `docs/development.md`, `README.md`, and `ROADMAP.md`.
- Add an opt-in experimental read-only LAN-family tier and generalize
  read-only `slots list` across filament-box topologies without weakening Kobra
  X safety boundaries or adding telemetry:
  - Introduce a centralized two-tier qualification model in
    `kobra_lan/qualification.py` (`qualified` default for Kobra X `20030` and
    opt-in `experimental_readonly` for known Anycubic LAN-family models
    `20024` Kobra 3, `20025` Kobra S1, `20026` Kobra 3 Max, `20027` Kobra 3 V2,
    `20028` Kobra 4, and `20029` Kobra S1 Max), accepting valid printable ASCII
    firmware strings, forcing every `hardware_*_validated` flag to `false`, and
    blocking all mutating commands (`light on|off`, `files upload|delete`,
    `print plan|start|pause|resume|cancel`) with exit `2`, while refusing the
    camera `startCapture` fallback with exit `3` (`operation_failed`).
  - Add opt-in `printer pair --experimental-model` (requiring explicit
    experimental read-only consent during TLS fingerprint confirmation and
    persisting `qualification_tier: "experimental_readonly"` while leaving
    default pairing strictly Kobra X only), surface `known_lan_family` in
    `printer discover`, surface `qualification_tier` in `printer list|info` and
    `doctor`, and allow strictly read-only commands (`doctor`, `status`,
    `slots list`, `light status`, `camera status`, direct read-only
    `camera snapshot|pipe`, `files list|info|preview`, `print watch`, and
    offline `jobs list|info`) on `experimental_readonly` profiles.
  - Generalize read-only `slots list` in `kobra_lan/filaments.py` across Kobra
    X onboard four-slot boxes (`id: -1`, `box_kind: "onboard"`, preserving
    existing keys plus additive `boxes`), single-spool printers
    (`box_kind: "none"`), and single/chained external ACE units (`id >= 0`,
    `box_kind: "external_ace"`, per-box sanitized metadata, and
    `available_for_start: false`), while keeping `print plan` and `print start`
    restricted to qualified Kobra X onboard slots.
  - Add zero-telemetry community compatibility-report instructions across
    `docs/compatibility.md`, `docs/pairing.md`, `docs/usage.md`, `README.md`,
    `ROADMAP.md`, and `.github/ISSUE_TEMPLATE/compatibility.yml`.
- Add read-only stored and active file PNG preview extraction and push-only
  storage/Wi-Fi diagnostic telemetry without weakening safety or backward
  compatibility:
  - Add `kobra-lan files preview [name] --output PATH [--kind preview|thumbnail]
    [--active] [--overwrite]` in `kobra_lan/previews.py` over one pinned MQTT
    session (`info` qualification check + `file / fileDetails`) with zero
    external image binaries, pure-Python PNG structural verification, bounded
    base64 decoding, atomic no-symlink `.png` output, and centralized
    `hardware_preview_validated` (`true` on Kobra X `20030` / firmware
    `2.0.2.8` backed by 2026-12-04 live probe evidence; `false` on `2.0.2.2`),
    wired into CLI help and offline `bash`/`zsh`/`fish` completions.
  - Extend read-only `files info <name>` with additive non-binary `previews`
    presence booleans (`preview_present`, `thumbnail_present`) without leaking
    raw base64 payloads.
  - Add strictly validated `storage` (`total_mb`, `used_mb`) and `network`
    (`wifi_signal_dbm` in `-120..0`) diagnostics: stateless `status` populates
    them live when emitted in `info` and degrades cleanly to `null` on idle
    firmware `2.0.2.2`/`2.0.2.8` without reading `--state-dir`; `print watch`
    passively observes non-retained unsolicited `print/report` and
    `buried/report` (or `buried`) push messages via `MQTT.query(..., on_message=)`
    without altering outcome honesty, exposes them in final `telemetry`, and
    persists optional sanitized `diagnostics` in saved `obs-*.json` records;
    offline `jobs info <observation-id>` validates and surfaces persisted
    `diagnostics` while preserving legacy observations untouched and flagging
    malformed `diagnostics` as `incomplete`.
- Add chamber light control, enriched read-only telemetry, and Kobra X firmware
  `2.0.2.8` qualification without breaking 0.7.0 CLI, JSON, configuration, or
  local-state contracts:
  - Add `kobra_lan/light.py` (added to the Python and Debian packaging
    `MODULES` allowlist) providing read-only `light status` and reversible
    single-shot `light on` / `light off` (omitting `--execute` while keeping
    fresh Kobra X qualification, shared `.device.lock`, pre-flight no-op
    detection, single-shot MQTT `light / control` publish, and bounded post-ACK
    `light / query` confirmation; `experimental: true`,
    `hardware_light_validated: true` on FW `2.0.2.8`, `false` on `2.0.2.2`),
    wired into CLI help, man page, and offline `bash`/`zsh`/`fish` completions.
  - Enrich read-only `status` with additive sanitized `fans` (`fan_speed_pct`,
    `aux_fan_speed_pct`), `print_speed`, active-job `remain_time`/`print_time`/
    `supplies_usage`, graceful-fallback `light`, and `peripherals`
    (`camera_present`, `multi_color_box_present`, `usb_disk_present`), enrich
    `slots list` with box-level `loaded_slot`/`box_status` and per-slot
    `remaining_pct`/`weight_g`/`sku`, and enrich `print watch` live `stderr`
    progress and final `telemetry` summary with fan speeds, print speed mode,
    and latest temperatures.
  - Qualify Kobra X model `20030` firmware `2.0.2.8` alongside `2.0.2.2` with
    per-firmware hardware-validation tracking in `kobra_lan/qualification.py`
    (`hardware_light_validated: true`, `hardware_camera_validated: true`, and
    `hardware_preview_validated: true` on `2.0.2.8`; `hardware_start_validated`,
    `hardware_control_validated`, `hardware_delete_validated`, and
    `hardware_discovery_validated` remain `false` on `2.0.2.8` until observed
    live).
- Improve `print watch` continuous observation and firmware `2.0.2.2` state
  coverage without weakening outcome honesty or redaction guarantees:
  - Track active Kobra X model `20030` / firmware `2.0.2.2` jobs continuously
    across preparation, filament-change, `printing`, pause (`paused`,
    `pausing`), `resuming`, and `stopping` phases while the validated filename
    (and non-placeholder `task_id`, if present) matches and printing counters do
    not regress, preserving high-water progress across temporary non-printing
    transitions and end-of-print layer-counter zeroing at `99%` while stopping
    with `identity_unverified`, `job_replaced`, `last_project_unattributed`,
    `active_job_unverified`, or `job_disappeared` as appropriate (terminal
    outcomes remain honestly `unknown` on firmware `2.0.2.2`).
  - Expand `PREPARATION_STATES` with live-observed firmware `2.0.2.2`
    calibration, filament-change, and cooldown states (`auto_leveling`,
    `vibrating`, `flow_calibrating`, `filament_cutting`,
    `extfilbox_filament_unfeeding`, `nozzle_cooling_off`), automatically shared
    with `print cancel` pre-flight validation and `print resume` post-ACK
    confirmation.
  - Emit deduplicated, sanitized scalar live progress updates on `stderr` during
    active `print watch` runs (excluding filenames, URLs, credentials, and
    terminal controls), and add optional `--quiet` (exposed in CLI help and
    offline `bash`/`zsh`/`fish` completions) to suppress `stderr` progress while
    keeping `stdout` strictly for the single final text or `--json` result.
  - Add bounded backward clock-skew tolerance (`max_backward_skew_ms=5000`) and
    monotonic report-timestamp enforcement (`min_timestamp`) in `MQTT.query()`
    for `print watch` while preserving non-retained and correlated/post-ACK
    freshness checks.
  - Accept persisted watch observations in `paused` and `stopping` phases
    alongside `preparing` and `printing` in offline `jobs list` and `jobs info`
    without altering existing observation files.
- Preserve private profiles, credentials, receipts, attempt markers, watch
  observations, and permissions during normal operations and package upgrades.
  Never clear markers or automatically repeat uncertain actions. Hardware
  qualification covers Kobra X model `20030` on firmware `2.0.2.2` (full
  everyday print cycle, discovery, delete, and camera) and firmware `2.0.2.8`
  (`light`, `camera`, and `files preview`, with mutating print/file operations
  and discovery remaining unvalidated on `2.0.2.8` until observed live), plus
  opt-in `experimental_readonly` inspection for known LAN-family models
  `20024`–`20029` with all `hardware_*_validated` flags `false` and all
  mutations blocked; package installation does not pair, upload, start a print,
  or migrate a live checkout installation.

## 0.7.0

- Experimental release for testing and feedback; the CLI and JSON automation
  interface remain under active development. Breaking changes are expected
  during 0.x and are documented per version.
- Distribute a downloadable `.deb` and `SHA256SUMS` through GitHub Releases,
  with package acceptance on Debian 13 and Ubuntu 24.04, amd64. Runtime
  dependencies remain Python >=3.11 and `cryptography>=41`; Debian keeps
  optional `Suggests: ffmpeg` for `camera snapshot`. macOS (`arm64`, Python
  `>=3.11`) is validated in CI for source checkout and local wheel/venv
  installs against hash-locked `requirements-runtime.txt` wheels. PyPI, `mise`,
  Homebrew, and a hosted apt repository remain unpublished.
- No breaking CLI, JSON, configuration, or local-state changes relative to
  0.6.0. Existing private profiles, credentials, upload receipts/markers,
  canonical attempt-keyed start receipts/markers, watch observations, and
  shared `--state-dir` `.device.lock` leases remain compatible in place without
  migration.
- Qualify macOS (`arm64`, Apple Silicon, Python `>=3.11`) for offline CI
  source/wheel/venv installation and live read-only LAN inspection without
  weakening Linux/Debian guarantees:
  - Add narrow `darwin`-only root system alias normalization (`/var` →
    `/private/var`, `/tmp` → `/private/tmp`, verified via `os.lstat` /
    `os.readlink` as `uid == 0` symlinks) shared by `kobra_lan/profiles.py` and
    `kobra_lan/pairing.py` while keeping strict `O_NOFOLLOW` traversal on every
    descendant component and user-owned `0700`/`0600` checks on managed target
    directories and files.
  - Make generated `bash` completions compatible with stock macOS Bash 3.2 as
    well as Bash 4+ (replacing `mapfile` with `while IFS= read -r`, guarding
    `compopt -o filenames`, and falling back to `complete -o filenames -F` when
    `compopt` is absent so spaced filenames stay quoted on Bash 3.2 too),
    keeping `zsh` and `fish` scripts intact and adding non-stubbed native `zsh`
    file-completion verification.
  - Make root `./kobra-lan` resolve symlinks portably in POSIX `/bin/sh`
    (without GNU-only `readlink -f`) and select `python3` from `PATH` with
    fallback to `/usr/bin/python3`, leaving Debian's packaged
    `/usr/bin/kobra-lan` unchanged.
  - Add an unprivileged `macos` (`macos-latest`, `arm64`) job to
    `.github/workflows/package-checks.yml` running locked `ruff`, `sh -n
    kobra-lan`, `./kobra-lan --version`, the offline `unittest` suite, a
    non-skipping native `zsh` completion check, and `scripts/check_python.py`
    outside-checkout wheel/sdist acceptance against hash-locked
    `requirements-runtime.txt` wheels.
  - Record sanitized macOS (`arm64`, macOS `27.0.1`, Python `3.12.16`, `zsh 5.9`,
    stock Bash `3.2.57`) offline verification and live 2026-11-27 read-only LAN
    verification against Kobra X model `20030` / firmware `2.0.2.2` (`doctor`,
    `status`, `slots list`, `camera status` in text and `--json`, plus clean
    `printer discover` multicast socket execution, with zero local state writes
    and zero secret/token leakage) across `docs/compatibility.md`,
    `docs/releases.md`, `docs/development.md`, `README.md`, and `ROADMAP.md`,
    while keeping mutating macOS runs, Intel `x86_64` macOS, Windows, Linux
    `arm64`, PyPI, and Homebrew explicitly unqualified/unpublished.
- Expand live Kobra X model `20030` / firmware `2.0.2.2` `print start` hardware
  qualification in `kobra_lan/qualification.py` (`StartHardwareEvidence` and
  `is_start_hardware_validated`) after a 9-run live hardware session on
  2026-11-26: `hardware_start_validated: true` now covers `PLA High Speed` with
  baseline preparation (`auto=on/vib=off/flow=off`) across all four onboard
  slots (`1..4`) and all onboard slot-mapping classes (single-filament
  including `0=3` and non-zero `2=3`, contiguous multicolor, 2/3-color subsets,
  cross-remapped `0=2, 1=1`, sparse `0=1, 2=3`, and shared physical slot
  `0=1, 1=1`, where firmware `2.0.2.2` natively skipped all superfluous
  filament changes), single-filament `PLA High Speed` (`0=1`) across the three
  observed alternative preparation combinations (`off/off/off`, `off/on/off` with
  observed `vibrating`, and `off/off/on` with observed `flow_calibrating`), and
  single-filament `PETG` on slot `4` (`0=4`, baseline prep, 75 °C / 230 °C).
  Unobserved preparation cross-products or multi-flag combinations,
  mixed-material jobs, other `PETG` cases, and untested materials remain
  `hardware_start_validated: false`. Document sanitized hardware evidence
  across `docs/usage.md`, `docs/compatibility.md`, `README.md`, and `ROADMAP.md`
  (completing Milestone 3 exit evidence with explicit firmware `2.0.2.2` and
  untested-material boundaries).
- Add strictly read-only same-subnet LAN SSDP discovery
  (`kobra-lan printer discover [--timeout SECONDS] [--interface IPv4]`) over
  `239.255.255.250:1900` (`ST: ac:3dprinter:fdm`) with strict sender-IP and
  `LOCATION` validation, sanitization, omission of raw `LOCATION` URLs and
  cloud binding codes (`cn`), explicit `unauthenticated` /
  `firmware_verified: false` and multicast/VLAN limitation disclosures, global
  `--config`/`--printer` rejection (exit `2`), socket failure mapping
  (exit `3`), interrupt handling (exit `130`), offline `bash`/`zsh`/`fish`
  completions, and centralized `hardware_discovery_validated: true` on Kobra X
  model `20030` / firmware `2.0.2.2` (live-verified read-only on 2026-11-26).
- Distinguish firmware client-limit rejection (`code: 19002`) during
  `printer pair` provisioning with a safe diagnostic directing operators to
  toggle LAN mode on the printer panel rather than repeating blind retries, and
  document the 2026-11-26 fresh-install onboarding walkthrough, unverified
  factory-reset boundary, credential-revocation findings (`accountDeleteUrl`
  unused by stock LAN clients), and non-destructive profile replacement
  workflow in `docs/pairing.md` and `docs/pairing-security-review.md`
  (completing Milestone 1 exit evidence).
- Promote `hardware_delete_validated` to `true` for qualified Kobra X model
  20030 / firmware 2.0.2.2 (remaining `false` for unqualified models and
  firmwares) after live 2026-11-26 verification of `files delete --execute`
  confirmed both remote removal (`deleteBatch` `success` / 200 and follow-up
  `files list` absence) and byte-for-byte preservation of local upload/start
  receipts, `.attempt` markers, watch observations, and directory/file
  permissions.
- Record live 2026-11-26 post-reboot cold-start camera verification on Kobra X
  model 20030 / firmware 2.0.2.2 (with no prior app, slicer, or CLI capture),
  confirming direct read-only HTTP-FLV availability immediately after boot
  across `camera status`, `camera pipe --no-start-capture`, `camera snapshot`
  (1280×720 JPEG in `direct` mode), and `camera pipe` with zero URL/token
  exposure and healthy post-capture status.
- Preserve private profiles, credentials, receipts, attempt markers, watch
  observations, and permissions during normal operations and package upgrades.
  Never clear markers or automatically repeat uncertain actions. Hardware
  qualification remains limited to Kobra X model 20030 / firmware 2.0.2.2 and
  the recorded material, slot, preparation, discovery, delete, and camera
  observations; package installation does not pair, upload, start a print, or
  migrate a live checkout installation.

## 0.6.0

- Experimental release for testing and feedback; the CLI and JSON automation
  interface remain under active development. Breaking changes are expected
  during 0.x and are documented per version.
- Distribute a downloadable `.deb` and `SHA256SUMS` through GitHub Releases,
  with package acceptance on Debian 13 and Ubuntu 24.04, amd64. Runtime
  dependencies remain Python >=3.11 and `cryptography>=41`; Debian adds
  optional `Suggests: ffmpeg` for `camera snapshot`. There is no hosted apt
  repository or automatic update channel.
- Breaking: replace `--slot` with repeatable `--slot-map PAINT_INDEX=SLOT` on
  `print plan` and `print start`. Expose `slot_mapping` in place of
  `selected_slot` on `print plan`, `print start`, and `jobs info`, and report
  `material_type` per mapping entry on `jobs info`. Existing upload
  markers/receipts, watch observations, and canonical attempt-keyed start
  receipts and reprint chains remain readable in place without migration.
- Breaking: unify `print start` local state records under `starts/<device>/` so
  both root starts and reprints are stored and looked up by their deterministic
  `attempt_id` (`<attempt_id>.attempt` and `<attempt_id>.json`), dropping legacy
  file-keyed (`<file_sha256>.*`) and pre-`attempt_id` start parsing from
  `print plan`, `print start`, `jobs list|info`, and `files delete`. Preexisting
  legacy file-keyed (`<file_sha256>.*`) start files on disk remain untouched and
  read-only, surface as `incomplete` (`unreadable-<storage-key>`) in
  `jobs list|info`, and cause `print start --execute` for that file to refuse
  rather than bypass them.
- Breaking: unify per-device mutation concurrency locking within a shared
  `--state-dir` on a single `.device.lock` lease across `files upload`,
  `print start`, `print pause|resume|cancel`, and `files delete`; stop creating
  `.upload.lock` and `.start.lock` and remove `upload_lock()`. The lease
  coordinates only 0.6.0+ processes sharing the same `--state-dir` (processes
  using different `--state-dir` paths, other clients, and 0.5.0 / pre-0.6.0
  binaries do not share `.device.lock` and do not exclude each other — stop all
  0.5.0 / older processes for a device before running any 0.6.0 mutating command
  against it).
- Add read-only `print watch` for an active job, saving sanitized local
  observations under `--state-dir` and reporting `unknown` when firmware
  telemetry cannot establish terminal outcomes (Kobra X firmware 2.0.2.2
  reports `task_id: "-1"` and empty `last_project`).
- Add reviewed intentional reprints (`--reprint-from PREVIOUS_ATTEMPT_ID` on
  `print plan` and `print start`) with durable canonical attempt-keyed start
  markers and receipts (`starts/<device>/<attempt_id>.*`) while keeping upload
  markers and receipts file-keyed (`<device>/<file_sha256>.*`).
- Add offline read-only local job history (`jobs list`, `jobs info`) over local
  start receipts/markers, correlated upload provenance, and saved watch
  observations (`scope: "local_state_only"`,
  `direct_printer_history_available: false`, `terminal_outcomes_verified: false`).
- Add experimental guarded print lifecycle controls (`print pause`,
  `print resume`, `print cancel`) requiring `--execute`, optional `--filename`
  active-job guards, strict state preconditions, shared per-device locking,
  bounded post-ACK verification, and non-replaying uncertainty reporting
  (`experimental: true`, `hardware_control_validated: true` on Kobra X model
  20030 / firmware 2.0.2.2).
- Add experimental guarded stored-file deletion (`files delete <name> --execute`)
  for an idle printer with no active job, preserving local receipts, attempt
  markers, and watch observations (`experimental: true`,
  `hardware_delete_validated: false`; live wire removal and `files list`
  absence confirmed, byte-for-byte local state preservation verified offline).
- Add read-only onboard four-slot filament inventory (`slots list`),
  multicolor-aware offline `gcode inspect` (`paint_info`, `T<n>` tools,
  optional weights, `multicolor`), and
  reviewed multicolor `print plan`/`print start --slot-map`. Live 4-color
  contiguous 1:1 `PLA High Speed` execution (`0=1, 1=2, 2=3, 3=4`) is
  hardware-validated on Kobra X model 20030 / firmware 2.0.2.2; non-identity,
  sparse, subset, shared-slot, and single-filament slot 3 starts remain
  `hardware_start_validated: false`.
- Add experimental LAN camera access (`camera status`, `camera snapshot`,
  `camera pipe`) over pinned MQTT (`info`, `peripherie`) and host-validated
  local port 18088 HTTP-FLV reads with strict token redaction, read-only-first
  acquisition with automatic single-shot `video/startCapture`/`stopCapture`
  fallback (`--no-start-capture` disables fallback), optional external `ffmpeg`
  piped over `stdin` for atomic JPEG/PNG snapshots, and zero-dependency raw FLV
  stdout piping (`experimental: true`, `hardware_camera_validated: true` on
  Kobra X model 20030 / firmware 2.0.2.2).
- Centralize hardware qualification rules in `kobra_lan/qualification.py` and
  publish the maintained compatibility matrix in `docs/compatibility.md`.
- Record the 2026-11-25 stored-file download investigation for Kobra X model
  20030 / firmware 2.0.2.2: static client inspection, public references, and
  read-only LAN probes found no HTTP or MQTT endpoint for downloading stored
  `.gcode` files (or timelapse `.mp4` videos) from printer storage, so
  `files download` is deferred unless a supported LAN endpoint is identified or
  added by future firmware.
- Preserve private profiles, credentials, receipts, attempt markers, watch
  observations, and permissions during normal operations and package upgrades.
  Never clear markers or automatically repeat uncertain actions. Hardware
  qualification remains limited to Kobra X model 20030 / firmware 2.0.2.2 and
  the recorded material, slot, preparation, and camera observations; package
  installation does not pair, upload, start a print, or migrate a live checkout
  installation.

## 0.5.0

- Experimental release for testing and feedback; the CLI and JSON automation
  interface remain under active development. Breaking changes are expected
  during 0.x and are documented per version.
- Distribute a downloadable `.deb` and `SHA256SUMS` through GitHub Releases,
  with package acceptance on Debian 13 and Ubuntu 24.04, amd64. There is no
  hosted apt repository or automatic update channel.
- Breaking: replace flat operations with `files list|info|upload`, `gcode inspect`
  and `print plan|start`, without aliases. Root options precede commands and
  cannot be abbreviated.
- Breaking: readable text is now the default. Automation uses root `--json`
  and the version-1 envelope with safe error codes and partial diagnostic data.
- Require explicit reviewed hashes and `--execute` for upload and start;
  planning stays read-only. Upload never starts printing.
- Add offline bash/zsh/fish completion generators and installed-interface probes.
- Quote local file completions correctly in Bash, including paths with spaces.
- Serialize uploads per device within shared state storage so different payloads
  cannot race the destination preflight; existing attempt markers remain intact.
- Fix doctor compatibility for qualified firmware that omits optional MQTT
  device/model IDs, aligning with pairing while retaining pinned authentication
  and rejecting supplied conflicting IDs. Distinguish missing required evidence
  from observed incompatibility in diagnostic reasons.
- Breaking: require `printer pair --name`; remove unnamed pairing, root-config
  discovery, legacy inventory and default fallback without migration. Registry
  default is null or a named selection; old string defaults are rejected.
- Preserve private config fields, receipts, permissions and device/file
  attempt identities during normal operations. Do not clear markers or repeat uncertain actions when
  updating commands. Existing qualification and experimental limits still apply.
- Printer support remains limited to Kobra X model 20030 / firmware 2.0.2.2
  and the recorded material/preparation observations. Physical print completion
  and part quality remain unassessed. Package installation does not pair, upload,
  start a print or migrate a live checkout installation.

## 0.4.0

- Add named private printer profiles, offline inventory/info, explicit target
  selection, opt-in saved defaults and consent-based local removal.
- Extend named pairing without changing initial trust, no-overwrite guarantees,
  legacy config schema or device-based upload/start reservations.
- Add bounded read-only doctor with eight ordered stages, sanitized version 1
  reports and existing exit classes. No automatic provisioning or repair.
- Preserve legacy access; removal of a saved default requires explicit selection.
  Older binaries ignore profile defaults, including cleared defaults: review
  selection and state compatibility before rollback; preserve private state.
- Extend installed Python/Debian probes and non-root lifecycle fixtures. Runtime
  dependencies and Kobra X model 20030 / firmware 2.0.2.2 qualification are unchanged.
- This prepares source only; no release, tag, publication or live migration.

## 0.3.0

- Add `printer pair --host` for direct provisioning of an already LAN-enabled
  Kobra X model 20030 / firmware 2.0.2.2, with explicit terminal consent or an
  exact `--trust-sha256` fingerprint and a read-only status check before save.
- Publish private compatible configuration atomically without overwriting an
  existing destination. Preserve existing access and upload/start markers.
- Require `cryptography>=41` in Python and `python3-cryptography (>=41)` in Debian
  packaging; carry dependencies through offline tests and installed acceptance.
- Keep existing commands, JSON, exit codes and configuration/state schemas.
  HTTP provisioning remains unauthenticated; other firmware, discovery,
  replacement, revocation and initial LAN-mode setup remain unqualified.
- This is source version preparation, not publication of a package or release.

- Prepare independent Python and Debian distributions and a gated release workflow.
- Preserve existing CLI, JSON, configuration and durable state contracts.

## 0.2.1

- Experimental direct Kobra X LAN client with offline G-code inspection, reviewed
  uploads and guarded print start. See README for the limited observed hardware
  configuration; print completion and quality remain unqualified.
- Commands, flags, JSON output, exit codes, configuration and receipt/attempt
  formats remain experimental during 0.x. This packaging setup introduces no
  state migration and does not change duplicate protection.
- This section records the existing source version; it does not claim that a
  public release or Debian package was previously published.
