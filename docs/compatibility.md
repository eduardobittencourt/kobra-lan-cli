# Hardware and Platform Compatibility Matrix

This matrix is the maintained reference for what `kobra-lan` supports, what is verified offline, and what has been observed on live hardware. Runtime qualification rules and `hardware_*_validated` predicates are enforced from a single authoritative registry in `kobra_lan/qualification.py`.

## Evidence tiers

Each row separates three distinct levels of evidence so offline coverage is never confused with live hardware validation:

- **Implemented**: Command, parser, wire format, and safety checks exist in the CLI.
- **Offline-validated**: Covered by the offline `unittest` suite with synthetic transports/fixtures, or by disposable package acceptance probes without touching a printer.
- **Hardware-observed**: Verified directly against a live printer on a local network. Hardware observation never generalizes to unobserved models, firmware versions, slots, materials, preparation flags, or topologies.

## Printer models and firmware

| Model | Model ID (`modelId` / `modeId`) | Firmware | Implemented | Offline-validated | Hardware-observed | Enforcement |
| --- | --- | --- | --- | --- | --- | --- |
| Anycubic Kobra X (`Anycubic Kobra X`) | `20030` | `2.0.2.2` | Yes | Yes | Yes (full everyday print cycle + camera + discovery; `light / query` read-only) | Qualified; accepted across all commands (`hardware_light_validated: false`) |
| Anycubic Kobra X (`Anycubic Kobra X`) | `20030` | `2.0.2.8` | Yes | Yes | Yes (`2026-11-28`: `doctor`, `status`, `slots list`, `light status\|on\|off`, `camera status\|snapshot\|pipe`, `files list`, idle `print watch`; `2026-12-04`: `file / fileDetails` 512×512 `png_image` & 260×260 `thumbnail` across four stored files; mutating print/file ops untested on `2.0.2.8`) | Qualified; `hardware_light_validated: true`, `hardware_camera_validated: true`, and `hardware_preview_validated: true`; `hardware_start_validated`, `hardware_control_validated`, `hardware_delete_validated`, and `hardware_discovery_validated` remain `false` on `2.0.2.8` until observed live |
| Anycubic Kobra X (`Anycubic Kobra X`) | `20030` | Any other version | No | Yes (rejection tests) | No | Rejected with exit `2` (`outside_qualification` / validation failure) |
| Anycubic Kobra 3 (`Anycubic Kobra 3`) | `20024` | Valid printable ASCII string (`1..80` chars) | Yes (read-only opt-in) | Yes (synthetic) | No | `experimental_readonly` tier via `printer pair --experimental-model` only; `hardware_*_validated: false`; all mutating commands and camera `startCapture` blocked (exit `2` / `3`); rejected by default pairing |
| Anycubic Kobra S1 (`Anycubic Kobra S1`) | `20025` | Valid printable ASCII string (`1..80` chars) | Yes (read-only opt-in) | Yes (synthetic) | No | `experimental_readonly` tier via `printer pair --experimental-model` only; `hardware_*_validated: false`; all mutating commands and camera `startCapture` blocked; rejected by default pairing |
| Anycubic Kobra 3 Max (`Anycubic Kobra 3 Max`) | `20026` | Valid printable ASCII string (`1..80` chars) | Yes (read-only opt-in) | Yes (synthetic) | No | `experimental_readonly` tier via `printer pair --experimental-model` only; `hardware_*_validated: false`; all mutating commands and camera `startCapture` blocked; rejected by default pairing |
| Anycubic Kobra 3 V2 (`Anycubic Kobra 3 V2`) | `20027` | Valid printable ASCII string (`1..80` chars) | Yes (read-only opt-in) | Yes (synthetic) | No | `experimental_readonly` tier via `printer pair --experimental-model` only; `hardware_*_validated: false`; all mutating commands and camera `startCapture` blocked; rejected by default pairing |
| Anycubic Kobra 4 (`Anycubic Kobra 4`) | `20028` | Valid printable ASCII string (`1..80` chars) | Yes (read-only opt-in) | Yes (synthetic) | No | `experimental_readonly` tier via `printer pair --experimental-model` only; `hardware_*_validated: false`; all mutating commands and camera `startCapture` blocked; rejected by default pairing |
| Anycubic Kobra S1 Max (`Anycubic Kobra S1 Max`) | `20029` | Valid printable ASCII string (`1..80` chars) | Yes (read-only opt-in) | Yes (synthetic) | No | `experimental_readonly` tier via `printer pair --experimental-model` only; `hardware_*_validated: false`; all mutating commands and camera `startCapture` blocked; rejected by default pairing |
| Other Anycubic models (legacy Kobra 2, Marlin, Photon resin, unknown IDs) | Outside `20024`–`20030` | Any | No | Yes (rejection tests) | No | Rejected with exit `2` even with `--experimental-model`; never inferred from similar fields |

Missing required `model`, `version`, or `state` fields in fresh MQTT `info` reports fail `doctor` with `qualification_incomplete` (exit `2`); contradictory or unqualified values fail with `outside_qualification` (exit `2`). Optional `deviceId`, `modelId`, and `modeId` fields may be omitted by firmware, but any supplied value must match the saved configuration.

## Slicers and G-code profiles

| Input | Requirement | Implemented | Offline-validated | Hardware-observed | Notes |
| --- | --- | --- | --- | --- | --- |
| Anycubic Slicer Next plain `.gcode` (`<= 128 MiB`) | `; generated by AnycubicSlicerNext <version>` and `; printer_model = Anycubic Kobra X` | Yes | Yes | Yes (Linux `2.0.0.3`, `2.0.0.5`, `2.0.0.6`) | Uploaded byte-for-byte without modification |
| Single-filament `; paint_info` (zero or non-zero `paint_index`, e.g. `[0]`, `[2]`) | Valid JSON array, ASCII material, RGB/RGBA color | Yes | Yes | Yes (`2026-10-07`, `2026-11-23`, `2026-11-26`: slots `1..4`, `2=3`, `PETG` `0=4`) | `hardware_start_validated: true` for the class-covered `PLA High Speed` baseline rule, observed `0=1` alternative prep runs, and `PETG` `0=4` baseline below |
| Multicolor `; paint_info` (contiguous 4-color, 2/3-color subsets, cross-remapped, sparse indices, shared physical slots) | Matching `T<n>` tool indices, consistent repeated lines | Yes | Yes | Yes (`2026-11-24`: `0..3 -> 1..4`; `2026-11-26`: `0=2, 1=1`; `0=1, 2=3`; `0=1, 1=1`; 3-color subsets and other untested permutations are covered by the class-level baseline rule, with no direct 3-color run) | `hardware_start_validated: true` under the class-level `PLA High Speed` baseline rule below (`false` for alternative prep tuples or other materials); firmware `2.0.2.2` natively skips superfluous filament changes on shared physical slots |
| Other slicers (OrcaSlicer, PrusaSlicer, Bambu Studio) or `.3mf` | N/A | No | Yes (rejection tests) | No | Rejected with exit `2` |

## Filament-box topologies and onboard slots

| Topology / slot | Wire identity | Implemented | Offline-validated | Hardware-observed | Notes |
| --- | --- | --- | --- | --- | --- |
| Onboard 4-slot box (`slots list`) | Single box `id: -1`, `ams_index: 0..3` (slots `1..4`) | Yes | Yes | Yes (slots `1..4`) | Read-only inventory works while idle or printing; preserves top-level keys plus additive `boxes` array |
| Single-spool / no multicolor box (`slots list`) | Empty `multi_color_box: []` or `peripherie.multiColorBox == 0` | Yes | Yes (synthetic) | No | Read-only inventory reports `box_kind: "none"`, `slot_count: 0`, empty `slots`/`boxes` |
| External ACE / ACE Pro / ACE 2 (`slots list`) | `id >= 0` (single or chained 4-slot boxes) | Yes (read-only) | Yes (synthetic 1- and 2-box) | No | Read-only inventory reports `box_kind: "external_ace"`, per-box `boxes` metadata (sanitized `temp_c`/`humidity_pct`/`dry_status`), and `available_for_start: false` on every slot |
| Onboard slots `1`, `2`, `3`, `4` (`print start`) | `ams_index` `0`, `1`, `2`, `3` | Yes | Yes | Yes (`2026-10-07`, `2026-11-23`, `2026-11-24`, `2026-11-26`) | All four onboard slots live-verified for single-filament (`0=1..4`, `2=3`) and multicolor (`0..3 -> 1..4`, `0=2, 1=1`, `0=1, 2=3`, `0=1, 1=1`) in `PLA High Speed`, plus slot `4` (`0=4`) in `PETG` |
| External ACE / ACE Pro units (`print plan` / `print start`) | `id != -1` or multiple boxes | No | Yes (rejection tests) | No | Rejected with exit `2` by `print plan` and `print start` |

## Materials and print preparation combinations

| Combination | `paint_index` / mapping | Preparation flags | Implemented | Offline-validated | Hardware-observed | `hardware_start_validated` |
| --- | --- | --- | --- | --- | --- | --- |
| `PLA High Speed` on onboard slots `1..4` (baseline prep) | Class-level onboard mapping rule (distinct or shared physical slots, zero or non-zero `paint_index`) generalized from representative live runs: `0=1..4`, `2=3`, `0..3 -> 1..4`, `0=2, 1=1`, `0=1, 2=3`, and shared-slot `0=1, 1=1` (not every individual `4^N` permutation was printed) | `auto-leveling: on`, `vibration-compensation: off`, `flow-calibration: off` | Yes | Yes | Representative class runs (`2026-10-07`, `2026-11-23`, `2026-11-24`, `2026-11-26`) | `true` |
| `PLA High Speed` on onboard slot `1` (observed single-filament alternative prep tuples) | Single-filament `0 -> 1` | `(off, off, off)`, `(off, on, off)`, or `(off, off, on)` (`auto`, `vib`, `flow`) | Yes | Yes | Yes (`2026-11-26`: skipped `auto_leveling`, observed `vibrating` ~96 s, observed `flow_calibrating` ~138 s) | `true` |
| `PLA High Speed` other slots, multicolor, or shared-slot mappings with alternative prep tuples | Other single-filament slots (`2..4`), non-zero index, multicolor, sparse, or shared physical-slot mappings | `(off, off, off)`, `(off, on, off)`, or `(off, off, on)` (`auto`, `vib`, `flow`) | Yes | Yes | No | `false` |
| `PETG` on onboard slot `4` (baseline prep) | Single-filament `0 -> 4` | `auto-leveling: on`, `vibration-compensation: off`, `flow-calibration: off` | Yes | Yes | Yes (`2026-11-26`, 75 °C / 230 °C on Textured PEI) | `true` |
| `PETG` on untested slots (`1..3`), non-zero index, multicolor, mixed `PLA High Speed` + `PETG`, or alternative prep flags | Any other `PETG` or mixed-material mapping | Any | Yes | Yes | No | `false` |
| Unobserved preparation flag combinations (multiple active calibration flags) | Any | `(on, on, off)`, `(on, off, on)`, `(off, on, on)`, or `(on, on, on)` | Yes | Yes | No | `false` |
| Other untested loaded slot materials (for example `PLA`, `TPU`, `ABS`, `ASA`) | Single-filament or multicolor (material family must match G-code) | Any | Yes | Yes | No | `false` |

## CLI operations

| Command | Mutates printer / local state | Implemented | Offline-validated | Hardware-observed | Runtime qualification flags / notes |
| --- | --- | --- | --- | --- | --- |
| `printer discover` | Read-only (UDP multicast `239.255.255.250:1900`, `ST: ac:3dprinter:fdm`) | Yes | Yes | Yes (2026-11-26) | `hardware_discovery_validated: true` on `20030` / `2.0.2.2`; reports `qualified_model` (`20030` only) and additive `known_lan_family` (`20024`–`20030`); unauthenticated LAN advertisement, `firmware_verified: false`, same-subnet multicast only; never contacts `:18910`/`:9883`, auto-pairs, or exposes raw `LOCATION`/`cn` |
| `printer pair` | Writes private profile/PEMs after explicit trust | Yes | Yes | Yes (Kobra X `20030`) | Requires `--name`, bare IPv4 `--host`, explicit TLS pin consent, and compatible status; default pairing qualifies only Kobra X (`20030`); opt-in `--experimental-model` pairs known LAN-family models (`20024`–`20029`) into `qualification_tier: "experimental_readonly"` with explicit trust disclosure; distinguishes firmware client-limit rejection (`code 19002`) |
| `printer list\|info\|use\|remove` | Local registry only (`remove` deletes local files only) | Yes | Yes | N/A (offline) | Surfaces `qualification_tier` (`"qualified"` default or `"experimental_readonly"`); never contacts the printer or revokes device credentials |
| `doctor` | Read-only | Yes | Yes | Yes (`2.0.2.2`; `2.0.2.8` on 2026-11-28) | 8 ordered checks; exposes `target.qualification_tier`, evaluates `experimental_readonly` profiles honestly without claiming hardware qualification, and discloses omitted optional MQTT identity fields |
| `status` | Read-only | Yes | Yes | Yes (`info`, `light / query`, and `peripherie / query` observed on FW `2.0.2.2` and `2.0.2.8` on 2026-11-28; idle storage/Wi-Fi omission re-confirmed on `2.0.2.8` on 2026-12-04) | HTTP `/info` identity plus pinned MQTT `info` report (including `fans`, `print_speed`, and active-job `remain_time`/`print_time`/`supplies_usage`), graceful-fallback `light` (per-model `chamber_light_type`, single-channel fallback on `experimental_readonly`) and `peripherals` (`camera_present`, `multi_color_box_present`, `usb_disk_present`, excluding raw paths), and additive `storage` (`total_mb`, `used_mb`) / `network` (`wifi_signal_dbm`) blocks populated live when emitted in `info` and cleanly `null` on idle FW `2.0.2.2`/`2.0.2.8` (stateless; never reads `--state-dir`) |
| `slots list` | Read-only | Yes | Yes | Yes (Kobra X onboard `2.0.2.2`; `2.0.2.8` on 2026-11-28; single-spool/external ACE offline-validated only) | Supports Kobra X onboard (`id: -1`), single-spool (`box_kind: "none"`), and single/chained external ACE (`id >= 0`, `box_kind: "external_ace"`, `available_for_start: false`), idle or printing; surfaces `loaded_slot`, `box_status`, per-box metadata, and per-slot `remaining_pct`, `weight_g`, and sanitized `sku` |
| `light status` | Read-only | Yes | Yes | Yes (`2.0.2.2` `light / query` on 2026-11-25; `2.0.2.8` on 2026-11-28) | `experimental: true`; `hardware_light_validated: true` on `2.0.2.8`, `false` on `2.0.2.2` and all `experimental_readonly` models; honors per-model `chamber_light_type` (`3` on Kobra X, `1` + single-channel fallback on `experimental_readonly`); pinned MQTT `info` + `light / query` only, idle or printing, zero state writes |
| `light on` / `light off` | Reversible chamber LED write; preserves local receipts/markers | Yes | Yes | Yes on FW `2.0.2.8` (2026-11-28: `light_observed_on`, `light_already_on`, `light_observed_off`, `light_already_off`, plus optical `camera snapshot` confirmation); untested on `2.0.2.2` | Qualified profiles only (blocked with exit `2` before locking/network on `experimental_readonly`); `experimental: true`; `hardware_light_validated: true` on `2.0.2.8`, `false` on `2.0.2.2`; omits `--execute`, enforces fresh qualification, `.device.lock`, pre-flight no-op, single-shot `light / control`, and bounded post-ACK `light / query` polling |
| `camera status` | Read-only | Yes | Yes | Yes (`2.0.2.2` 2026-11-25/26; `2.0.2.8` 2026-11-28) | `experimental: true`, `hardware_camera_validated: true` on `20030` / `2.0.2.2` and `2.0.2.8` (`false` on `experimental_readonly`); pinned MQTT `info` + `peripherie` only, never opens port `18088` or exposes stream tokens |
| `camera snapshot` | Read-only-first; optional single-shot `video/startCapture` + `stopCapture` fallback (qualified only) | Yes | Yes | Yes (`2.0.2.2` 2026-11-25/26; `2.0.2.8` 2026-11-28 direct JPEG 1280×720 dark & LED-illuminated) | `experimental: true`, `hardware_camera_validated: true` on `20030` / `2.0.2.2` and `2.0.2.8` (`false` on `experimental_readonly`); requires optional external `ffmpeg` on `PATH` (piped via `stdin`, never URL in argv); `--no-start-capture` disables fallback; `experimental_readonly` profiles always force direct read-only mode (no `startCapture`/`stopCapture`) |
| `camera pipe` | Read-only-first; optional single-shot `video/startCapture` + `stopCapture` fallback (qualified only) | Yes | Yes | Yes (`2.0.2.2` 2026-11-25/26; `2.0.2.8` 2026-11-28 direct FLV) | Raw HTTP-FLV binary stdout with zero external video dependencies; rejects `--json` (exit `2`); exits `0` on broken pipe and `130` on interrupt; `experimental_readonly` profiles always force direct read-only mode (no `startCapture`/`stopCapture`) |
| `gcode inspect` | Local read-only | Yes | Yes | N/A (offline) | Computes SHA-256/MD5, layers, `paint_info`, tools, and weights offline |
| `files list` / `files info` | Read-only | Yes | Yes | Yes (`2.0.2.2`; `2.0.2.8` on 2026-12-04) | Lists root storage and inspects sanitized metadata including non-binary `previews` presence booleans (`preview_present`, `thumbnail_present`) without leaking base64 |
| `files preview` | Read-only | Yes | Yes | Yes on FW `2.0.2.8` (`2026-12-04`: distinct 512×512 `png_image` and 260×260 `thumbnail` payloads verified across four stored files); untested on `2.0.2.2` | `experimental: true`; `hardware_preview_validated: true` on `2.0.2.8`, `false` on `2.0.2.2`; supports named file or `--active`, `--kind preview\|thumbnail`, pure-Python PNG verification (zero external binaries), atomic no-symlink `.png` output, and zero `--state-dir` writes |
| `files upload` | Writes remote file + local attempt marker/receipt | Yes | Yes | Yes (2026-10-07) | Requires `--sha256` and `--execute`; `starts_print: false`; `remote_byte_hash_verified: false` |
| `files delete` | Deletes one remote root file; preserves local state | Yes | Yes | Yes (2026-11-23, 2026-11-26) | `experimental: true`, `hardware_delete_validated: true` on `20030` / `2.0.2.2` (live wire removal, `files list` absence, and byte-for-byte local state/permission preservation verified) |
| Stored-file download (`files download`) | N/A (not implemented) | No | N/A | No endpoint identified on FW `2.0.2.2` (investigated 2026-11-25) | The 2026-11-25 investigation of stock Kobra X LAN firmware `2.0.2.2` found no HTTP (`:18910`/`:18088`) or MQTT `file/*` download endpoint for stored `.gcode` or timelapse `.mp4` files; see [validation evidence](usage.md#validation-evidence) |
| `print plan` | Read-only | Yes | Yes | Yes | `dry_run: true`, `experimental: true`, `hardware_start_validated` reflects centralized evidence |
| `print start` (initial and `--reprint-from`) | Starts stored file + local attempt marker/receipt | Yes | Yes | Yes (observed cases, 2026-10-07, 2026-11-23, 2026-11-24, 2026-11-26) | `experimental: true`; `hardware_start_validated: true` for the class-level `PLA High Speed` baseline `(on/off/off)` onboard mapping rule (backed by representative live runs, including untested individual slot permutations within those classes), observed single-filament `0=1` `PLA High Speed` with `(off/off/off)`, `(off/on/off)`, or `(off/off/on)` prep, and observed `PETG` `0=4` `(on/off/off)`; combinations outside those registry rules report `false` |
| `print watch` | Read-only on printer; writes local observation on active job | Yes | Yes | Yes (2026-11-21, 2026-11-23; push-only `storage`/`wifi_signal` capture offline-validated, idle `2.0.2.8` probe 2026-12-04 confirmed push-only firmware boundary) | Tracks active jobs continuously across firmware `2.0.2.2` preparation/filament-change, `printing`, pause (`paused`/`pausing`), `resuming`, and `stopping` phases with regression guards, bounded `±5 s` clock-skew tolerance and monotonic report timestamps, sanitized `stderr` live progress (`--quiet` suppresses), passive non-retained `print/report` & `buried/report` capture of `storage`/`network` into final `telemetry` and optional `obs-*.json` `diagnostics`, and latest-phase observation persistence (`preparing`/`printing`/`paused`/`stopping`); firmware `2.0.2.2` reports `task_id: "-1"` and empty `last_project`, so terminal outcomes remain `unknown` |
| `print pause` / `print resume` / `print cancel` | Single-shot lifecycle control; preserves local receipts/markers | Yes | Yes | Yes (2026-11-23) | `experimental: true`, `hardware_control_validated: true` on `20030` / `2.0.2.2`; `cancel` preconditions and `resume` confirmation recognize firmware `2.0.2.2` calibration and filament-change preparation phases (`auto_leveling`, `vibrating`, `flow_calibrating`, `filament_cutting`, `extfilbox_filament_unfeeding`, `nozzle_cooling_off`, etc.); `resuming`/`stopping` may exceed the 5 s poll window |
| `jobs list` / `jobs info` | Local read-only | Yes | Yes | Yes (integrated session 2026-11-23) | `scope: "local_state_only"`, `direct_printer_history_available: false`, `terminal_outcomes_verified: false`; `jobs info <observation-id>` surfaces optional persisted sanitized `diagnostics` (`storage`, `network`) offline while preserving legacy observations untouched |
| `completion bash\|zsh\|fish` | Local stdout only | Yes | Yes (native `bash` 3.2 & 4+ smoke tests; native `zsh` required on macOS CI; `fish` when installed) | N/A (offline) | Offline generator; never discovers printer names or reads credentials |

## Host platforms and distribution channels

| Target / channel | Requirements | Implemented | Offline-validated | Hardware-observed | Status |
| --- | --- | --- | --- | --- | --- |
| Debian 13 (`amd64`) `.deb` via GitHub Releases | `python3 >= 3.11`, `python3-cryptography >= 41` (optional `Suggests: ffmpeg` for `camera snapshot`) | Yes | Yes (disposable install/upgrade/remove/purge) | N/A | Supported experimental `.deb` acceptance target |
| Ubuntu 24.04 (`amd64`) `.deb` via GitHub Releases | `python3 >= 3.11`, `python3-cryptography >= 41` (optional `Suggests: ffmpeg` for `camera snapshot`) | Yes | Yes (disposable install/upgrade/remove/purge) | N/A | Supported experimental `.deb` acceptance target |
| Source checkout launcher (`./kobra-lan`, Linux `amd64`) | Python `>= 3.11`, `cryptography >= 41` | Yes | Yes | Yes | Used during live Kobra X LAN hardware sessions |
| macOS (`arm64`, Apple Silicon) source checkout / local wheel + venv | Python `>= 3.11`, `cryptography >= 41` (optional `ffmpeg` on `PATH` for `camera snapshot`; Apple `/usr/bin/python3` 3.9 is below minimum) | Yes | Yes (`macos-latest` `arm64` CI + local macOS `27.0.1` `arm64` / Python `3.12.16`: locked `unittest`, native `zsh 5.9`, stock Bash `3.2.57`, `./kobra-lan`, `scripts/check_python.py` against hash-locked `macosx_11_0_arm64` wheels) | Read-only LAN only (`2026-11-27`: `doctor`, `status`, `slots list`, `camera status` verified in text & `--json` against Kobra X `20030` / firmware `2.0.2.2` with zero state writes and zero secret leakage; `printer discover` multicast sockets exited `0` cleanly while the printer did not answer SSDP on either macOS or Linux during that session; mutating macOS runs untested) | Qualified for offline CI and read-only LAN; mutating macOS runs (`printer pair`, `files upload`/`delete`, `print start`/`pause`/`resume`/`cancel`, `camera snapshot`/`pipe`) remain untested on macOS |
| Windows (`amd64`) source checkout / local wheel + venv | Python `>= 3.11`, `cryptography >= 41` (optional `ffmpeg` on `PATH` for `camera snapshot`; default config/state under `%USERPROFILE%\.config\kobra-lan` and `%USERPROFILE%\.local\share\kobra-lan\uploads`) | Yes | Yes (`windows-latest` `amd64` CI / Python `3.12`: `ruff`, locked `unittest` covering protected current-user/token-owner DACLs, NTFS junction/reparse-point refusal, `LockFileEx` shared/exclusive contention, and `O_BINARY` PNG/JPEG integrity, plus `scripts/check_python.py` outside-checkout wheel acceptance against hash-locked `win_amd64` wheels) | No (live Windows LAN printer runs untested) | Qualified for offline CI (source/wheel/venv); live Windows LAN hardware runs, PowerShell completions, standalone `.exe` binaries, and `winget` remain untested/future work |
| Python sdist / wheel (`kobra-lan-cli`) | `Requires-Python: >=3.11`, `cryptography>=41` | Yes | Yes (Linux `amd64`, macOS `arm64`, and Windows `amd64` archive and outside-checkout venv checks) | N/A | Package checks implemented; PyPI publication is future work |
| macOS (`x86_64` / Intel), Windows (`arm64`), Linux (`arm64`) / other CPU architectures | N/A | Pure Python source | No | No | Unqualified; requires separate platform acceptance |
| Standalone release binaries (Linux `amd64`/`arm64`, macOS `arm64`/`x86_64`, Windows `amd64`), PyPI, `mise`, Homebrew, `winget`, hosted `apt` repository | N/A | No | No | No | Planned / future distribution channels; see [Roadmap](../ROADMAP.md#distribution-channels) |

## Contributing sanitized compatibility reports (zero telemetry)

`kobra-lan` is strictly offline/LAN-first and sends **zero automatic telemetry** or
phone-home requests. Hardware qualification advances only from explicit, auditable
observations contributed by owners.

If you own a Kobra 3 (`20024`), Kobra S1 (`20025`), Kobra 3 Max (`20026`),
Kobra 3 V2 (`20027`), Kobra 4 (`20028`), or Kobra S1 Max (`20029`) in LAN mode,
you can pair it read-only with `--experimental-model` and share sanitized `--json`
outputs using the [Compatibility report issue template](https://github.com/eduardobittencourt/kobra-lan-cli/issues/new?template=compatibility.yml)
(`.github/ISSUE_TEMPLATE/compatibility.yml`):

```sh
kobra-lan printer pair --name bench-exp --host 192.0.2.25 --experimental-model
kobra-lan --json --printer bench-exp doctor
kobra-lan --json --printer bench-exp status
kobra-lan --json --printer bench-exp slots list
kobra-lan --json --printer bench-exp files info EXAMPLE.gcode
```

Optional additional read-only checks: `kobra-lan --json --printer bench-exp light status`
and `kobra-lan --json --printer bench-exp camera status`.

**Privacy guardrail**: Review outputs before posting and **never** attach
`config.json`, `profiles.json`, PEM certificates/keys, MQTT credentials,
token-bearing URLs, or raw local receipts.

## Related documentation

- [Project overview](../README.md)
- [Pairing and initial trust](pairing.md)
- [Operation, protocol guarantees, and validation evidence](usage.md#validation-evidence)
- [Releases, packaging gates, and supported targets](releases.md)
- [Product roadmap](../ROADMAP.md)
