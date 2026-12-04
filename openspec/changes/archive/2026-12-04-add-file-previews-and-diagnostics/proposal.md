# Proposal

## Why

Operators and scripts currently lack a way to retrieve the embedded preview and thumbnail images for stored or active print jobs on the Kobra X, and lack visibility into the printer's internal storage usage (`storage_total`, `storage_used`) and Wi-Fi signal strength (`wifi_signal`) that Home Assistant's `anycubic_kobrax` integration exposes. A live read-only probe on Kobra X model `20030` / firmware `2.0.2.8` (2026-12-04) confirmed that `file / fileDetails` already returns distinct base64-encoded PNG `png_image` (512×512 top-down plate preview) and `thumbnail` (260×260 isometric model thumbnail) payloads over the same pinned MQTT channel `files info` uses, while confirming that `storage_total`, `storage_used`, and `wifi_signal` are not returned by any idle read-only query (`info/query`, `info/net`, `status/query`, `print/getSliceParam`, etc.) and instead arrive only in push-only `print/report` and `buried/report` MQTT events during print transitions.

## What Changes

- Add read-only stored/active job image extraction via `kobra-lan files preview`:
  - `files preview [name] --output PATH [--kind preview|thumbnail] [--active] [--overwrite]` runs over one pinned MQTT session (`info` qualification check + `file / fileDetails`) without mutating printer state or `--state-dir` and with zero external video/image binaries.
  - Accepts either a named stored root file (`name`) or `--active` (resolving the current active job filename from fresh `info`), mutually exclusive.
  - Extracts `png_image` (with optional fallback to `thumbnail` when `png_image` is empty, disclosed via `image_field`) for `--kind preview` (default), or strictly `thumbnail` for `--kind thumbnail`.
  - Decodes base64 safely with bounded size limits, validates PNG structure purely in Python (signature, IHDR/IDAT/IEND/CRCs, bounded dimensions/decompressed size), and writes atomically without following symlinks (refusing existing files unless `--overwrite` is supplied).
  - Returns sanitized text / `--json` v1 metadata (`filename`, `source`, `kind`, `image_field`, `output_path`, `format`, `width`, `height`, `bytes`, `sha256`, `model`, `firmware`, `experimental: true`, `hardware_preview_validated`).
- Extend read-only `kobra-lan files info <name>` with additive, non-binary preview presence metadata (`previews`: `{"preview_present": bool, "thumbnail_present": bool}`) derived from the existing `file / fileDetails` response without ever emitting raw base64 payloads.
- Add strictly validated, allowlisted `storage` (`total_mb`, `used_mb`) and `network` (`wifi_signal_dbm`) diagnostic telemetry without fabricating idle values:
  - In `kobra-lan print watch`: observe non-retained unsolicited `print/report` and `buried/report` (or `buried`) push messages arriving on the already-open MQTT session (and `info` if ever present), extract strictly validated `storage` (`total_mb`, `used_mb`) and `network` (`wifi_signal_dbm`) scalars into the final `telemetry` summary, and persist them cleanly as optional additive `diagnostics` in saved watch observations (`obs-*.json`).
  - In `kobra-lan jobs info <observation-id>`: surface persisted sanitized `diagnostics` (`storage`, `network`) offline when recorded on an observation, keeping existing observation records without `diagnostics` valid and untouched.
  - In `kobra-lan status`: add additive `storage` (`{"total_mb": ..., "used_mb": ...}`) and `network` (`{"wifi_signal_dbm": ...}`) blocks populated live when present in `info/report` and cleanly degraded to `null` fields on idle firmware `2.0.2.2` / `2.0.2.8` (staying strictly stateless and never reading `--state-dir` or issuing speculative failing queries).
- Centralize `preview_hardware_validated` / `is_preview_hardware_validated` in `kobra_lan/qualification.py` (`True` on Kobra X `20030` / firmware `2.0.2.8` backed by 2026-12-04 live probe evidence; `False` on `2.0.2.2`), keep packaging module allowlists synchronized, and update help, completions, man page, and documentation.

## Capabilities

### New Capabilities
- `stored-file-previews`: Read-only PNG preview and thumbnail extraction for named or active stored printer files via pinned MQTT `file / fileDetails` (`files preview`) with pure-Python PNG validation, atomic no-symlink output, preview-presence flags on `files info`, and centralized `hardware_preview_validated` tracking.

### Modified Capabilities
- `cli-interface`: Add `files preview` (`[name]`, `--active`, `--kind`, `--output`, `--overwrite`) to the canonical command tree, `files` group help, exit-2 guidance, and offline `bash`/`zsh`/`fish` completions.
- `printer-telemetry`: Extend `status` with additive, allowlisted, cleanly degrading `storage` (`total_mb`, `used_mb`) and `network` (`wifi_signal_dbm`) diagnostic blocks while documenting stock firmware `2.0.2.2`/`2.0.2.8` idle omission boundaries.
- `print-observation`: Capture non-retained unsolicited `print` and `buried` MQTT push telemetry during `print watch` to surface validated `storage` (`total_mb`, `used_mb`) and `network` (`wifi_signal_dbm`) diagnostics in `print watch`'s final `telemetry` summary and saved observation records.
- `job-history`: Surface optional persisted sanitized `diagnostics` (`storage`, `network`) when inspecting saved watch observations via `jobs info <observation-id>`, preserving full compatibility with existing observation files.
- `hardware-qualification`: Add centralized `preview_hardware_validated` / `is_preview_hardware_validated` per-firmware tracking, synchronize packaging allowlists for `kobra_lan/previews.py`, and record 2026-12-04 FW `2.0.2.8` live probe evidence and push-only `storage`/`wifi_signal` boundaries in `docs/compatibility.md`.

## Impact

- New runtime module: `kobra_lan/previews.py` (must be added to packaging allowlists in `scripts/check_python.py` and `scripts/build_deb.py`, plus package/completion probes in `scripts/probe_completions.py` and `scripts/accept_deb.py`).
- Modified runtime modules: `kobra_lan/mqtt.py`, `kobra_lan/printer.py`, `kobra_lan/watch.py`, `kobra_lan/jobs.py`, `kobra_lan/qualification.py`, `kobra_lan/cli.py`, and `kobra_lan/camera.py` (or shared pure-Python PNG/atomic-write helpers).
- Affected offline tests: new `tests/test_previews.py`, plus updates to `tests/test_cli.py`, `tests/test_completions.py`, `tests/test_printer.py`, `tests/test_mqtt.py`, `tests/test_watch.py`, `tests/test_jobs.py`, `tests/test_qualification.py`, and packaging allowlist tests.
- Affected documentation: `docs/usage.md`, `docs/compatibility.md`, `ROADMAP.md`, `README.md`, `CHANGELOG.md`, and `debian/kobra-lan.1` (all in English; zero breaking changes to existing CLI, JSON v1, config, or local-state contracts).
