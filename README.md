# Kobra LAN CLI

A direct Anycubic Kobra X LAN client with readable text and opt-in JSON for automation. Slicing is handled separately by the official Anycubic Slicer Next. This client preserves G-code bytes and does not require KX-Bridge, Moonraker, a desktop, or Home Assistant at runtime.

**Status: experimental, under active development.** The CLI and its JSON automation interface are intended for testing and feedback. Commands, output and stored-state contracts can change during 0.x; read each version's [compatibility notes](https://github.com/eduardobittencourt/kobra-lan-cli/releases) before upgrading. A downloadable package does not imply stable or broadly qualified printer support.

Upload, print start, reviewed intentional reprints (`--reprint-from`), read-only `print watch` observation persistence, offline `jobs list|info`, guarded `print pause|resume|cancel`, stored-file deletion (`files delete`), LAN camera access (`camera status|snapshot|pipe`), and read-only SSDP discovery (`printer discover`) were observed on Kobra X hardware (`20030` / firmware `2.0.2.2`). Live `print start` qualification covers `PLA High Speed` with baseline preparation (`auto=on/vib=off/flow=off`) across all four onboard slots (`1..4`, single-filament including `0=3` and non-zero `2=3`, 4-color contiguous 1:1, 2-color cross-remapped `0=2, 1=1`, 2-color sparse `0=1, 2=3`, and shared physical slot `0=1, 1=1` cleanly skipping filament changes), single-filament `PLA High Speed` (`0=1`) across alternative preparation flags (`off/off/off`, `off/on/off`, `off/off/on`), and single-filament `PETG` (`0=4`, baseline preparation). Unobserved preparation-flag cross-products or multi-flag combinations, mixed-material prints, `PETG` on untested slots/multicolor/prep flags, other materials (`PLA`, `TPU`, `ABS`, etc.), and external ACE units remain unqualified.

See the [compatibility matrix](docs/compatibility.md) for supported models (including opt-in `experimental_readonly` LAN-family models `20024`–`20029` and how to contribute sanitized `--json` observations without telemetry), firmwares, materials, preparation flags and host platforms, the [roadmap](ROADMAP.md) for implemented capabilities and future work, and the [release guide](docs/releases.md) for supported installation targets, package checks and recovery.

## Experimental packages

Versioned Debian `.deb` packages and standalone `--onefile` binary archives are distributed through [GitHub Releases](https://github.com/eduardobittencourt/kobra-lan-cli/releases). Select a published version with the target asset and `SHA256SUMS` attached (standalone binary archives are attached starting with `0.8.0`); CI artifacts and merged source alone do not establish package availability. Debian 13 and Ubuntu 24.04 on amd64 are the `.deb` acceptance targets, and Linux (`amd64`, `arm64`), macOS (`arm64`, `x86_64`), and Windows (`amd64`) are the standalone binary offline-CI acceptance targets. There is no hosted apt repository or automatic update channel.

To install the Debian package, download the `.deb` and `SHA256SUMS` from the same release into an empty directory, then verify and install. The example uses `0.8.0`; replace the `.deb` filename with the asset from your selected release:

```sh
sha256sum --ignore-missing --check SHA256SUMS
sudo apt install ./kobra-lan-cli_0.8.0-1_all.deb
/usr/bin/kobra-lan --version
/usr/bin/kobra-lan --help
```

To use a standalone binary without installing Python, download the archive for your platform (`kobra-lan-cli_<VERSION>_linux_amd64.tar.gz`, `kobra-lan-cli_<VERSION>_linux_arm64.tar.gz`, `kobra-lan-cli_<VERSION>_macos_arm64.tar.gz`, `kobra-lan-cli_<VERSION>_macos_x86_64.tar.gz`, or `kobra-lan-cli_<VERSION>_windows_amd64.zip`) together with `SHA256SUMS`, verify the checksum, and extract — see [standalone release binaries](docs/releases.md#standalone-release-binaries-linux-macos-windows) for Linux, macOS, and Windows steps, including expected macOS Gatekeeper (`xattr -d com.apple.quarantine`) and Windows SmartScreen notices for unsigned executables. Optional `ffmpeg` on `PATH` is required only for `camera snapshot`.

The `.deb` package installs `/usr/bin/kobra-lan`. If a checkout launcher already exists in your PATH, inspect `type -a kobra-lan` and follow the [deliberate switching instructions](docs/releases.md#download-install-and-deliberately-switch-commands). Installation preserves private configuration and operational state and does not contact a printer. macOS (`arm64`, Python `>=3.11`) and Windows (`amd64`, Python `>=3.11`, offline-validated in CI; live Windows printer runs remain untested) are also supported via source checkout or local wheel/venv installation — see [macOS installation](docs/releases.md#macos-arm64-source-and-wheel-installation) and [Windows installation](docs/releases.md#windows-amd64-source-and-wheel-installation). PyPI, `mise`, Homebrew, `winget`, and hosted `apt` distribution channels are not yet published and remain future work.

## Running the client

For independent package builds, supported Debian/Ubuntu, macOS (`arm64`), and Windows (`amd64`) targets, compatibility
policy and installation/release procedures, see the [release guide](docs/releases.md).

Python >=3.11 with `cryptography>=41`; no daemon. Python package installers resolve the declared dependency. On Linux and macOS, the source launcher `./kobra-lan` resolves `python3` from `PATH` (falling back to `/usr/bin/python3`): on Debian 13 / Ubuntu 24.04 install `python3-cryptography` with apt or use a virtual environment; on macOS (`arm64`) use a Python `>=3.11` virtual environment (`uv` or `python3 -m venv`, since Apple's `/usr/bin/python3` is 3.9). On Windows (`amd64`), install into a Python `>=3.11` virtual environment and run `.venv\Scripts\kobra-lan.exe` (configs and local state default under `%USERPROFILE%\.config\kobra-lan` and `%USERPROFILE%\.local\share\kobra-lan\uploads`). Optional `ffmpeg` on `PATH` is required only if using `camera snapshot`.

```sh
git clone https://github.com/eduardobittencourt/kobra-lan-cli.git
cd kobra-lan-cli
./kobra-lan --help
# Optionally discover LAN-enabled printers on the same subnet (read-only SSDP; never auto-pairs):
./kobra-lan printer discover
# Set up a named profile, with explicit initial trust on a terminal:
./kobra-lan printer pair --name bench --host 192.0.2.10 --default
# Or opt in to experimental read-only pairing on known LAN-family models (20024-20029):
./kobra-lan printer pair --name kobra-s1 --host 192.0.2.25 --experimental-model
# Local inspection needs no configuration (hashes, metadata, and filament/color info):
./kobra-lan gcode inspect /path/to/model.gcode --name agent-model.gcode
# Read-only operations on the selected printer:
./kobra-lan status
./kobra-lan slots list
./kobra-lan light status
./kobra-lan camera status
./kobra-lan files list
./kobra-lan files info agent-model.gcode
./kobra-lan files preview agent-model.gcode --output /tmp/preview.png
./kobra-lan files preview --active --kind thumbnail --output /tmp/thumb.png
# Reversible chamber light control (omits --execute; still enforces qualification and .device.lock):
./kobra-lan light on
./kobra-lan light off
# Capture a single camera frame (requires optional external ffmpeg) or pipe raw FLV:
./kobra-lan camera snapshot --output /tmp/bed.jpg
./kobra-lan camera pipe --max-bytes 65536 > /tmp/sample.flv
# Upload only when authorized, using the inspected SHA-256:
./kobra-lan files upload /path/to/model.gcode --name agent-model.gcode --sha256 FILE_HASH --execute
# Review a read-only experimental start plan:
./kobra-lan print plan /path/to/model.gcode --name agent-model.gcode --slot-map 0=1 \
  --auto-leveling on --vibration-compensation off --flow-calibration off
# Physical start only when separately authorized, using the reviewed plan hash:
./kobra-lan print start /path/to/model.gcode --name agent-model.gcode --slot-map 0=1 \
  --auto-leveling on --vibration-compensation off --flow-calibration off \
  --plan-sha256 PLAN_HASH --execute
# Observe a job already active on the selected printer:
./kobra-lan --printer bench print watch --timeout 3600
# Experimental guarded lifecycle controls (explicit --execute, optional --filename guard):
./kobra-lan --printer bench print pause --execute --filename agent-model.gcode
./kobra-lan --printer bench print resume --execute --filename agent-model.gcode
./kobra-lan --printer bench print cancel --execute --filename agent-model.gcode
# Inspect local job history offline (start receipts/markers and saved watch observations):
./kobra-lan --printer bench jobs list --kind all --limit 20
./kobra-lan --printer bench jobs info RECORD_ID
# Delete a stored file once the printer is idle:
./kobra-lan --printer bench files delete old-model.gcode --execute
./kobra-lan --json --printer bench status
./kobra-lan completion fish
```

To deliberately reprint a stored file, find the latest eligible local `attempt_id`
with `print plan` or `jobs list`, then review and explicitly execute a new plan
with `--reprint-from PREVIOUS_ATTEMPT_ID` on both commands. See the
[reprint workflow](docs/usage.md#deliberately-reprint-a-stored-file) for eligibility and safety checks.

The canonical tree is `printer discover|pair|list|info|use|remove`, `doctor`, `status`,
`slots list`, `light status|on|off`, `camera status|snapshot|pipe`, `files list|info|preview|upload|delete`,
`gcode inspect`, `print plan|start|watch|pause|resume|cancel`, `jobs list|info`,
and `completion bash|zsh|fish`. Group `--help` describes read-only discovery/inventory,
reversible chamber light control (`light on|off`, without `--execute`),
camera inspection/capture, local history inspection, observation, planning and
execution controls.
`slots list` inspects filament slots read-only over one pinned MQTT session
without writing local state across Kobra X onboard four-slot boxes (`1..4`,
idle or printing), single-spool printers (`box_kind: "none"`), and single or
chained external ACE units (`box_kind: "external_ace"`,
`available_for_start: false`); `gcode inspect` reports parsed `paint_info`
filaments/colors, `T<n>` tool indices, optional weights, and `multicolor`
offline. `print plan` and `print start` remain limited to qualified Kobra X
onboard slots.

For multicolor prints, use `gcode inspect` to get the file hash and paint
indices, then `slots list` to find loaded, material-compatible slots. After
`files upload`, use one `--slot-map PAINT_INDEX=SLOT` per declared index
on both `print plan` and `print start`. For example, `--slot-map 0=1
--slot-map 2=3` maps two sparse indices to onboard slots 1 and 3. On Kobra X
model `20030` / firmware `2.0.2.2`, `hardware_start_validated: true` covers
`PLA High Speed` with baseline preparation (`on/off/off`) across valid onboard
slot-mapping classes generalized from representative live runs across slots
`1..4` (single-filament `0=1..4` and non-zero `2=3`, 4-color `0..3 -> 1..4`,
2-color cross-remapped `0=2, 1=1`, 2-color sparse `0=1, 2=3`, and shared
physical slot `0=1, 1=1`, where firmware natively skipped filament changes —
not every individual slot permutation is physically printed), single-filament
`PLA High Speed` (`0=1`) with observed alternative preparation flags
(`off/off/off`, `off/on/off`, `off/off/on`), and single-filament `PETG` `0=4`
(`on/off/off`). Unobserved preparation cross-products or multi-flag
combinations, mixed materials, other `PETG` cases, and untested materials
report `hardware_start_validated: false`. External ACE units remain outside the
supported topology. See the [multicolor workflow](docs/usage.md#plan-and-start-a-multicolor-print).

This 0.x change replaces `--slot` with `--slot-map`. Read `slot_mapping`
in place of `selected_slot` on `print plan`, `print start` and `jobs info`,
and read `material_type` per mapping entry on `jobs info`.

Upload requires both execution controls and never starts a print.
It checks HTTP health before reserving the attempt, streams progress to
`stderr` (suppress with `--quiet`) and verifies the file on a new pinned
MQTT session. See [upload progress and recovery](docs/usage.md#upload-progress-and-recovery). Inspection and
job history are local and read-only; planning queries the printer without changing
it. Text is the default; root `--json` selects the versioned machine contract.
Exit codes are 0 (success, or `camera pipe` downstream pipe closure), 2
(arguments/protocol/validation), 3 (configuration/dependency/network failure),
and 130 (interrupted `files upload`, `printer discover`, `print watch`, `camera pipe`, chamber light toggle, lifecycle control, or
stored-file deletion after publish).
Global `--config`, `--printer`, `--state-dir` and `--json` precede the command.
These examples describe the workflow; automated checks use synthetic fixtures.

`light status` inspects the chamber LED state and brightness read-only over
one pinned MQTT session (`info` and `light / query`, idle or printing) without
writing local state. `light on` and `light off` are reversible non-destructive
controls omitting `--execute` (while destructive and print-affecting commands
keep `--execute`); they still enforce fresh Kobra X qualification, shared
`.device.lock` locking, pre-flight no-op detection (`light_already_on|off`),
single-shot MQTT `light / control` publish without retries, and bounded
post-ACK `light / query` confirmation (`experimental: true`,
`hardware_light_validated: true` on Kobra X model `20030` / firmware `2.0.2.8`,
`false` on `2.0.2.2` and `2.0.3.0`).
See [chamber light control](docs/usage.md#inspect-and-control-the-chamber-light)
and [compatibility matrix](docs/compatibility.md) for per-firmware qualification
evidence across `2.0.2.2`, `2.0.2.8`, and `2.0.3.0`.

`camera status` performs strictly read-only inspection over pinned MQTT (`info`
and `peripherie`) without opening port `18088` or exposing stream URLs or
tokens. `camera snapshot --output PATH` captures one JPEG or PNG frame by
piping validated local HTTP-FLV bytes via `stdin` into an optional external
`ffmpeg` binary (never passing stream URLs in process arguments) and writes the
file atomically; `camera pipe` streams raw validated FLV bytes directly to
`stdout` with zero external video dependencies and rejects global `--json` with
exit 2 before target lookup. Both capture commands attempt a direct read-only
stream read first and fall back to one MQTT `video/startCapture` + best-effort
`video/stopCapture` cleanup pair only when needed (pass `--no-start-capture` to
disable fallback). Camera results carry `experimental: true` and
`hardware_camera_validated: true` on qualified Kobra X model 20030 / firmware
2.0.2.2, 2.0.2.8, and 2.0.3.0. See [camera inspection and capture](docs/usage.md#inspect-and-capture-camera-video).

`files preview [name] --output PATH [--kind preview|thumbnail] [--active] [--overwrite]`
extracts embedded PNG preview (`png_image`, falling back to `thumbnail`) or
strict `thumbnail` images for a named stored file or the currently `--active`
job over one pinned read-only MQTT session with zero external image binaries,
pure-Python PNG validation, atomic no-symlink `.png` output, and centralized
`hardware_preview_validated` (`true` on Kobra X model `20030` / firmware
`2.0.2.8` and `2.0.3.0`, `false` on `2.0.2.2`). `files info` also reports non-binary
`previews` presence booleans (`preview_present`, `thumbnail_present`) without
emitting raw base64 payloads. See
[stored file previews](docs/usage.md#extract-stored-or-active-file-previews).

`files delete <name> --execute` removes one root-level file from an idle
Kobra X with no active job. It preserves local receipts, attempt markers, and
watch observations. Results include `experimental: true` and
`hardware_delete_validated: true` on qualified Kobra X model 20030 / firmware
2.0.2.2. After an uncertain or unconfirmed result,
inspect `files list` before taking further action. The CLI never resends the
delete command automatically. The 2026-11-25 investigation of stock Kobra X LAN
firmware 2.0.2.2 found no stored-file download endpoint, so `files download`
remains unsupported. See
[stored-file deletion](docs/usage.md#delete-a-stored-file) and
[validation evidence](docs/usage.md#validation-evidence).

`print pause`, `print resume`, and `print cancel` are experimental single-shot
lifecycle controls (`experimental: true`, `hardware_control_validated: true` on
qualified Kobra X model 20030 / firmware 2.0.2.2) requiring `--execute`, fresh
qualification, and strict state preconditions, with an optional `--filename`
active-job guard. They hold the per-device lease under `--state-dir` without
modifying existing profiles, receipts, markers, or watch observations, and
never replay uncertain commands automatically. See
[lifecycle controls](docs/usage.md#pause-resume-and-cancel-an-active-print).

`print watch` uses read-only telemetry on Kobra X model 20030 / firmware
2.0.2.2, 2.0.2.8, or 2.0.3.0. It defaults to 86400 seconds, passively captures validated
push-only `storage` (`total_mb`, `used_mb`) and `network` (`wifi_signal_dbm`)
diagnostics from non-retained `print`/`buried` MQTT events into its final
`telemetry` summary and saved observation (`diagnostics`), saves a sanitized
local observation under `--state-dir` once an active job is observed, and
returns `unknown` when telemetry cannot establish a job's outcome. On idle
firmware `2.0.2.2`/`2.0.2.8`/`2.0.3.0`, `status` exposes additive `storage` and `network`
blocks degraded cleanly to `null` (staying strictly stateless without reading
`--state-dir`). `jobs list` and `jobs info` inspect local
CLI start receipts/markers and saved watch observations (including persisted
`diagnostics` when recorded) without contacting the
printer; unwatched prints started by other clients are absent, watched jobs are
labeled unattributed, and incomplete or unreadable records remain visible. See
[watch outcomes](docs/usage.md#watch-an-active-print) and
[local job history](docs/usage.md#inspect-local-job-history).

## Setup and safe operation

Pairing and status access require private configuration. Read [LAN onboarding and initial trust](docs/pairing.md) before connecting: initial HTTP provisioning is unauthenticated and exposes credentials on the network. Provision only on a trusted network and establish the TLS fingerprint explicitly. `printer discover` locates LAN-enabled printers on the same subnet via strictly read-only SSDP multicast (`ac:3dprinter:fdm`) without auto-pairing, verifying firmware, or touching profiles/state; across routed VLANs, VPNs, or firewalls blocking UDP `1900`, pair directly with explicit `--host <IPv4>`.

Every new pairing requires `--name`; unnamed access and automatic root-config
fallback are unsupported. A fresh inventory is empty with a null default.
Named access supports offline `printer list`, `printer info [name]` and `printer use <name>`. Use `--printer <name>` for one command, `printer pair --name <name> --host <IPv4> [--default] [--experimental-model]` for new managed access, and confirmed `printer remove <name>` for local deletion. `doctor` performs bounded read-only checks without provisioning or repair. The CLI sends zero automatic telemetry; owners of Kobra 3 / S1 / 4 models can submit sanitized `--json` observations (`doctor`, `status`, `slots list`, `files info`) via [docs/compatibility.md](docs/compatibility.md#contributing-sanitized-compatibility-reports-zero-telemetry). See [profile selection and recovery](docs/pairing.md#select-and-inspect-saved-printers) and [diagnostics](docs/usage.md#diagnose-a-selected-connection).

Read [operation and protocol guarantees](docs/usage.md) before uploading or starting a print. Print start is experimental, requires an explicitly reviewed plan and authorization for the physical action, and never repeats automatically. Preserve private credentials, upload receipts and durable attempt markers.

## Documentation and contribution

- [Documentation map](docs/README.md): pairing, operation, protocol, development and releases.
- [Contributing](CONTRIBUTING.md): reproducible environment and offline checks.
- [Security policy](SECURITY.md): private vulnerability reporting.
- [Code of conduct](CODE_OF_CONDUCT.md) and [repository maintenance](docs/maintenance.md).

## Support

If this project has been useful to you, consider
[sponsoring my open-source work](https://github.com/sponsors/eduardobittencourt).
Your support helps me keep building and maintaining these projects.

## License and references

GPL-3.0-only. Independent implementation based on protocol references from [KX-Bridge](https://gitea.it-drui.de/viewit/KX-Bridge-Release), commit `f0ce700fbcc9b3aed54f1a142b4e0318bc11638e`, and the [Anycubic Kobra X Home Assistant integration](https://github.com/stribor/anycubic_kobrax), version 0.1.6. No modules from either project are imported at runtime. See [NOTICE.md](NOTICE.md) and [full license text](https://www.gnu.org/licenses/gpl-3.0.html).
