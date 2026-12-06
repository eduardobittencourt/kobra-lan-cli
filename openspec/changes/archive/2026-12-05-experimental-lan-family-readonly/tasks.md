# Tasks

## 1. Centralized Two-Tier Qualification Registry

- [x] 1.1 Add `QUALIFICATION_TIER_QUALIFIED`, `QUALIFICATION_TIER_EXPERIMENTAL_READONLY`, `EXPERIMENTAL_LAN_PRINTERS` (`20024`–`20029` with canonical `model_name`, `gcode_model_marker`, and `chamber_light_type`), `ALL_KNOWN_LAN_PRINTERS`, tier-aware `info_compatibility_issue`, firmware shape validation, and `require_qualified_tier` in `kobra_lan/qualification.py`; verify with unit tests in `tests/` covering `20030` qualified rules, `20024`–`20029` experimental rules, `hardware_*_validated == False` on all experimental entries, and rejection of unknown/mismatched models.
- [x] 1.2 Add `qualification_tier` (`"qualified"` default) to `Config` in `kobra_lan/config.py` with strict model-to-tier validation (`20030` for `"qualified"`, `20024`–`20029` for `"experimental_readonly"`), preserving backward compatibility for existing `config.json` files lacking `qualification_tier`; verify with unit tests for legacy Kobra X configs, valid experimental configs, and invalid/mismatched tiers.

## 2. Discovery, Opt-In Pairing, Profiles, and Diagnostics

- [x] 2.1 Update `kobra_lan/discovery.py` to include additive `known_lan_family` alongside `qualified_model` for each discovered candidate (`true` for `20024`–`20030`, `false` otherwise) while keeping `qualified_model: true` only for `20030`; verify with offline SSDP discovery unit tests across Kobra X (`20030`), Kobra S1 (`20025`), and unknown model IDs.
- [x] 2.2 Update `kobra_lan/provisioning.py`, `kobra_lan/pairing.py`, `kobra_lan/profiles.py`, and `kobra_lan/cli.py` to support `printer pair --experimental-model` for `20024`–`20029`, display an explicit experimental read-only notice during interactive TLS trust confirmation, reject `--experimental-model` on Kobra X (`20030`) and unknown IDs, persist `qualification_tier` in `config.json` and `profiles.json`, and expose `qualification_tier` in `printer list` and `printer info`; verify with synthetic pairing/profile tests covering default Kobra X pairing, `--experimental-model` pairing, trust refusal, and offline profile inspection/selection.
- [x] 2.3 Update `kobra_lan/diagnostics.py` to expose `qualification_tier` in `target` and evaluate stage `compatibility` honestly for `experimental_readonly` profiles (passing with explicit experimental read-only disclosure on valid known LAN-family `info`, failing with `outside_qualification`/`qualification_incomplete` on mismatch or missing fields); verify with synthetic `doctor` tests in text and `--json` modes.
- [x] 2.4 Update `docs/pairing.md` to document `--experimental-model` opt-in pairing, `known_lan_family` discovery output, read-only boundaries, and unchanged default Kobra X pairing; verify Markdown links and pairing CLI help output stay consistent.

## 3. Generalized Read-Only Filament Inventory (`slots list`)

- [x] 3.1 Extend `kobra_lan/filaments.py` with `parse_filament_boxes()` and tier-aware `list_slots()` supporting Kobra X onboard (`id == -1`, preserving existing top-level keys plus additive `boxes`), single-spool/no-box (`box_kind: "none"`, using `peripherie` fallback when `multiColorBox` is absent/empty), and single/chained external ACE units (`id >= 0`, `box_kind: "external_ace"`, sanitized optional `temp_c`/`humidity_pct`/`dry_status`, `available_for_start: false`), while keeping `parse_onboard_box()` strictly enforced by `kobra_lan/start.py`; verify with unit tests covering onboard Kobra X, 0-box single-spool, 1-box ACE, 2-box chained ACE, hostile/malformed payloads, and `print plan`/`print start` rejection of external ACE.
- [x] 3.2 Update `kobra_lan/cli.py` help text and `docs/usage.md` for `slots list` covering onboard, single-spool, and external ACE read-only inventory while stating that `print plan`/`print start` remain limited to qualified onboard Kobra X slots; verify via `slots list --help` tests.

## 4. Read-Only Operational Commands & Strict Mutation Gate

- [x] 4.1 Update `kobra_lan/light.py` and `kobra_lan/printer.py` so `light status` and `status` honor per-model `chamber_light_type` (with single-channel read-only fallback on `experimental_readonly` profiles and `hardware_light_validated: false`), while `light on` and `light off` enforce `require_qualified_tier` and exit 2 before locking or network access on `experimental_readonly` profiles; verify with synthetic `status` and `light status|on|off` tests for Kobra X (`type: 3`) and Kobra S1 (`type: 1` and single-channel fallback).
- [x] 4.2 Update `kobra_lan/camera.py` so `camera status`, `camera snapshot`, and `camera pipe` accept `experimental_readonly` profiles strictly in direct read-only mode (forcing no `video/startCapture` or `video/stopCapture` fallback even when `--no-start-capture` is omitted, and reporting `hardware_camera_validated: false`); verify with synthetic direct-FLV success and direct-read-failure tests asserting zero capture-control MQTT publishes on `experimental_readonly` profiles.
- [x] 4.3 Update `kobra_lan/previews.py` and `kobra_lan/watch.py` so `files preview`, `files info`, `files list`, and `print watch` work read-only on `experimental_readonly` profiles (reporting `hardware_preview_validated: false` on previews and preserving conservative watch outcome honesty); verify with synthetic Kobra 3/S1 preview, file listing/info, and watch tests.
- [x] 4.4 Enforce `require_qualified_tier` before locks or network mutations in `kobra_lan/upload.py`, `kobra_lan/delete_file.py`, `kobra_lan/start.py`, and `kobra_lan/control.py` so `files upload`, `files delete`, `print plan`, `print start`, `print pause`, `print resume`, and `print cancel` reject `experimental_readonly` profiles with exit 2 (`validation_failed`) and zero side effects; verify with CLI and module tests asserting exit 2 and no sockets/locks/state writes across all mutating commands.

## 5. Completions, Documentation, and Community Compatibility Reporting

- [x] 5.1 Update `kobra_lan/completions.py` and `kobra_lan/cli.py` so `--experimental-model` is exposed in `printer pair --help` and offline `bash`, `zsh`, and `fish` completion scripts without config or network access; verify with existing and new completion tests (including Bash 3.2/4+ and zsh smoke tests where available).
- [x] 5.2 Update `docs/compatibility.md`, `README.md`, `ROADMAP.md`, `docs/usage.md`, and `.github/ISSUE_TEMPLATE/compatibility.yml` to document the `experimental_readonly` tier (`20024`–`20029`), generalized read-only `slots list`, exact sanitized `--json` commands (`doctor`, `status`, `slots list`, `files info`) for proactive GitHub compatibility reports, and the zero-telemetry/offline-first policy; verify all relative Markdown links resolve cleanly.

## 6. Cross-Cutting Offline Verification

- [x] 6.1 Run the full offline test suite (`uv run --locked python -m unittest discover -s tests -v`), lint (`uv run --locked ruff check kobra_lan scripts tests`), and shell syntax check (`sh -n kobra-lan`), and verify packaging module allowlists remain in sync with zero unexpected diffs.

## Workflow follow-up

- Archive the change with `openspec archive` after implementation, review, and local offline verification gates pass.
