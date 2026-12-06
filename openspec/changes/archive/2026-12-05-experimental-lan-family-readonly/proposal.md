# Proposal

## Why

`kobra-lan-cli` currently enforces a closed qualification boundary limited to Anycubic Kobra X (`20030`) on validated firmwares (`2.0.2.2`, `2.0.2.8`) and its single onboard four-slot box (`id: -1`). Other modern Anycubic FDM printers in the same native LAN-mode family—Kobra 3 (`20024`), Kobra S1 (`20025`), Kobra 3 Max (`20026`), Kobra 3 V2 (`20027`), Kobra 4 (`20028`), and Kobra S1 Max (`20029`)—share the same SSDP (`ac:3dprinter:fdm`), HTTP provisioning (`:18910`), and pinned mTLS MQTT (`:9883`) transport, yet owners cannot pair or inspect them even read-only, nor can they gather sanitized CLI diagnostics to submit hardware evidence via `.github/ISSUE_TEMPLATE/compatibility.yml`. Because we do not have those models on the bench to validate mutating commands physically, adding an explicit opt-in **experimental read-only** tier—alongside generalized read-only `slots list` support for single-spool and external ACE topologies—lets owners safely inspect their printers and proactively contribute sanitized compatibility reports without adding telemetry or weakening Kobra X safety guarantees.

## What Changes

- Introduce a centralized two-tier qualification model in `kobra_lan/qualification.py`:
  - `qualified` (default): preserves existing strict Kobra X (`20030`) model, firmware (`2.0.2.2`, `2.0.2.8`), slicer marker, onboard topology, and per-operation `hardware_*_validated` rules unchanged.
  - `experimental_readonly` (explicit opt-in): adds a bounded catalog of known Anycubic LAN-mode FDM family models (`20024` Kobra 3, `20025` Kobra S1, `20026` Kobra 3 Max, `20027` Kobra 3 V2, `20028` Kobra 4, `20029` Kobra S1 Max) with model-specific metadata (`model_name`, `gcode_model_marker`, `chamber_light_type`), accepts valid non-empty printable ASCII firmware strings, forces every `hardware_*_validated` flag to `false`, and blocks every mutating operation with exit `2`.
- Add opt-in `printer pair --experimental-model` accepting only known LAN-family models (`20024`–`20029`), displaying an explicit experimental read-only notice during TLS fingerprint confirmation, persisting `qualification_tier: "experimental_readonly"` in the managed profile (`config.json` and `profiles.json`), and leaving default pairing (without `--experimental-model`) strictly unchanged.
- Surface `known_lan_family` alongside `qualified_model` in `printer discover`, and surface `qualification_tier` in `printer list`, `printer info`, and `doctor` (evaluating compatibility for `experimental_readonly` profiles without claiming qualified hardware support).
- Enable strictly read-only operational commands on `experimental_readonly` profiles: `doctor`, `status`, `slots list`, `light status` (honoring per-model `chamber_light_type`), `camera status`, direct read-only `camera snapshot` / `camera pipe` (forcing no `video/startCapture` or `video/stopCapture` fallback), `files list`, `files info`, `files preview`, `print watch`, and offline `jobs list|info`.
- Keep all mutating commands strictly blocked with exit `2` on `experimental_readonly` profiles: `light on|off`, `files upload`, `files delete`, `print plan`, `print start`, and `print pause|resume|cancel`.
- Generalize read-only `slots list` (`kobra_lan/filaments.py`) across all three LAN-family filament topologies while preserving Kobra X onboard JSON compatibility:
  - Onboard 4-slot box (`id == -1`, `box_kind: "onboard"`), preserving existing keys and adding an additive `boxes` array.
  - Single-spool / no multicolor box (`multiColorBox == 0` or empty box list, `box_kind: "none"`, empty `slots`/`boxes`).
  - External ACE / ACE Pro / ACE 2 boxes (`id >= 0`, one or more 4-slot boxes, `box_kind: "external_ace"`, per-box metadata, and `available_for_start: false`).
  - Keep `print plan` and `print start` strictly restricted to the qualified Kobra X onboard four-slot box.
- Update CLI help, offline `bash`/`zsh`/`fish` completions, `README.md`, `docs/pairing.md`, `docs/usage.md`, `docs/compatibility.md`, `ROADMAP.md`, and `.github/ISSUE_TEMPLATE/compatibility.yml` to document `--experimental-model`, read-only boundaries, and the exact sanitized `--json` commands (`doctor`, `status`, `slots list`, `files info`) for community-submitted compatibility reports (zero telemetry / no network phone-home).

## Capabilities

### New Capabilities

None. This change extends existing qualification, discovery, pairing, profile, diagnostic, filament-inventory, read-only inspection, and CLI contracts rather than introducing a separate standalone subsystem.

### Modified Capabilities

- `hardware-qualification`: Add the `experimental_readonly` tier and known LAN-family catalog (`20024`–`20029`) with per-model metadata, centralized mutation blocking, strict `hardware_*_validated: false` enforcement, and updated compatibility matrix/issue-template guidance.
- `printer-discovery`: Report additive `known_lan_family` alongside `qualified_model` for discovered LAN-mode advertisements.
- `printer-pairing`: Add opt-in `--experimental-model` pairing for known LAN-family models (`20024`–`20029`), explicit experimental read-only trust disclosure, and persisted `qualification_tier` without altering default qualified-only pairing.
- `printer-profiles`: Persist and surface `qualification_tier` (`"qualified"` default when absent, or `"experimental_readonly"`) in profile configs, registry validation, `printer list`, and `printer info`.
- `connection-diagnostics`: Evaluate `experimental_readonly` profiles honestly in `doctor` stage `compatibility` (passing connectivity/identity checks for known LAN-family models while explicitly disclosing experimental read-only status rather than claiming qualified support).
- `filament-inventory`: Extend read-only `slots list` to support onboard (`id == -1`), single-spool/no-box (`none`), and external ACE (`id >= 0`, single or multi-box) topologies while preserving Kobra X onboard JSON compatibility and keeping `available_for_start: false` outside qualified onboard slots.
- `printer-light-control`: Allow read-only `light status` on `experimental_readonly` profiles using per-model `chamber_light_type` with safe single-channel fallback while keeping `light on|off` blocked with exit `2`.
- `camera-access`: Allow `camera status` and direct read-only `camera snapshot`/`camera pipe` on `experimental_readonly` profiles while strictly forbidding `video/startCapture`/`video/stopCapture` fallback on those profiles.
- `stored-file-previews`: Allow read-only `files preview` and `files info` preview presence reporting on `experimental_readonly` profiles with `hardware_preview_validated: false`.
- `print-observation`: Allow read-only `print watch` on `experimental_readonly` profiles with `experimental_readonly` disclosure and conservative outcome honesty.
- `cli-interface`: Expose `--experimental-model` on `printer pair`, updated `slots list` help/docs, and proactive compatibility-report guidance across help, docs, and offline `bash`/`zsh`/`fish` completions.

## Impact

- **Code (`kobra_lan/`)**: `qualification.py`, `config.py`, `provisioning.py`, `pairing.py`, `profiles.py`, `discovery.py`, `diagnostics.py`, `printer.py`, `filaments.py`, `light.py`, `camera.py`, `previews.py`, `watch.py`, `control.py`, `delete_file.py`, `upload.py`, `start.py`, `cli.py`, `cli_output.py`, `completions.py`. No new runtime dependencies and no new shipped modules (packaging module allowlists remain unchanged).
- **Tests (`tests/`)**: Offline unit and CLI tests with synthetic transports/fixtures covering qualified Kobra X non-regression, `--experimental-model` pairing/profile/doctor flows, all read-only commands on Kobra 3/S1 fixtures, strict exit-2 mutation rejection, 0-box and 1–2 external ACE `slots list` parsing, and offline `bash`/`zsh`/`fish` completions.
- **Docs & community templates**: `README.md`, `ROADMAP.md`, `docs/compatibility.md`, `docs/pairing.md`, `docs/usage.md`, `.github/ISSUE_TEMPLATE/compatibility.yml`.
- **Backwards compatibility**: Existing Kobra X `config.json` and `profiles.json` files without `qualification_tier` default seamlessly to `"qualified"`; all Kobra X CLI/JSON/exit-code contracts remain backward compatible (only additive fields where introduced).
