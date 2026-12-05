# Design

## Context

See [proposal.md](proposal.md) for motivation and empirical 2026-12-04 live probe evidence on Kobra X model `20030` / firmware `2.0.2.8`.

In the current codebase:
- `kobra_lan/printer.py` already queries `file / fileDetails` via `file_details(client, filename)` and sanitizes metadata in `safe_file_details(data)`, discarding `png_image`, `thumbnail`, and `svg_image`.
- `kobra_lan/camera.py` already implements pure-Python PNG structural verification (signature, IHDR/IDAT/IEND/CRCs, zlib decompression size guard, dimension bounds) and atomic no-symlink output writing (`--output` / `--overwrite`, refusing existing files and symlinks before network access).
- `kobra_lan/mqtt.py` subscribes to `anycubic/anycubicCloud/v1/printer/+/<type_id>/<printer_id>/#` on connect, so unsolicited `print/report` and `buried/report` (or `buried`) push messages already arrive on the open TCP/TLS socket during `print watch`, but `MQTT.query()` currently drops any non-matching publish packet.
- `kobra_lan/watch.py` polls fresh `info` reports every 5 seconds, tracks `WatchProgress` with `latest_telemetry()` (`temp`, `fans`, `print_speed`), and writes private (`0600`) atomic observation files under `<state-dir>/observations/<device-prefix>/obs-<32hex>.json`.
- `kobra_lan/jobs.py` reads observation files offline with strict allowlist validation (`OBSERVATION_PHASES`, `OBSERVATION_REASONS`, `OBSERVATION_OUTCOMES`) and preserves existing files byte-for-byte.
- `kobra_lan/qualification.py` centralizes `PrinterQualification` and per-firmware `*_validated_firmwares` sets.

## Goals / Non-Goals

**Goals:**
- Provide `kobra-lan files preview [name] --output PATH [--kind preview|thumbnail] [--active] [--overwrite]` in a dedicated `kobra_lan/previews.py` module with zero external image binaries, pure-Python PNG validation, atomic no-symlink output, and centralized `hardware_preview_validated` reporting.
- Expose safe non-binary preview presence booleans (`previews: {"preview_present", "thumbnail_present"}`) in `files info`.
- Capture strictly validated `storage` (`total_mb`, `used_mb`) and `network` (`wifi_signal_dbm`) diagnostics from non-retained push `print`/`buried` payloads during `print watch` (and from `info` in `status`/`print watch` when supplied by firmware), persist them cleanly on saved watch observations, and expose them offline in `jobs info`.
- Maintain 100% backward compatibility with `0.7.0` / current `main` CLI flags, JSON v1 envelope, configs, receipts, and existing watch observation files.

**Non-Goals:**
- Extracting or writing `svg_image` (SVG introduces XML/script rendering attack surface while both PNG preview and PNG thumbnail are universally supported and already structurally verified in pure Python).
- Offline `.gcode` thumbnail extraction (`gcode preview`) — can be added separately later without affecting `files preview`.
- Reading `--state-dir` inside `kobra-lan status` to display cached storage/Wi-Fi values in idle (keeps `status` strictly stateless and network-authoritative; offline inspection of persisted observations belongs in `jobs info`).
- Querying or exposing lifetime usage counters (`info / statistic-query`) in this change (separate future telemetry option if desired).
- Adding mutating printer controls (temperature, fan speed, motors, light brightness dimmer).

## Decisions

### 1. Command shape and module layout for `files preview`
- **Decision:** Add `files preview [name] --output PATH [--kind preview|thumbnail] [--active] [--overwrite]` implemented in `kobra_lan/previews.py`, plus additive `previews` presence booleans in `kobra_lan/printer.py` (`safe_file_details`).
- **Rationale:** Matches the canonical `<resource> <verb>` tree (`files list|info|preview|upload|delete`) and mirrors `camera snapshot` flags (`--output`, `--overwrite`) for predictable muscle memory and completion behavior. Keeping preview extraction in `kobra_lan/previews.py` avoids bloating `printer.py` or `camera.py` and keeps responsibilities cleanly separated.
- **Target resolution (`name` vs `--active`):**
  - Positional `name` and `--active` are mutually exclusive; supplying neither or both fails in argument validation (exit `2`, `invalid_arguments`) before target lookup or network access.
  - Named mode validates `name` with `validate_delete_filename` (same safe root-filename rules: no slashes, traversal, colons, query/fragment, or control chars).
  - Active mode queries fresh `info` on the same pinned MQTT session, verifies qualification, extracts `project.filename` via `watch.project_filename`, and fails cleanly with exit `2` (`no_active_job` or validation error) when idle or when the active filename is missing/unsafe.
- **Image field selection (`--kind preview` vs `--kind thumbnail`):**
  - On FW `2.0.2.8` (live-observed 2026-12-04), `file_details.png_image` is a 512×512 top-down plate PNG and `file_details.thumbnail` is a 260×260 isometric PNG (`png_image != thumbnail`).
  - `--kind preview` (default) prefers `png_image`, falling back to `thumbnail` only when `png_image` is empty/absent (matching `stribor/anycubic_kobrax`), and always reports `image_field: "png_image" | "thumbnail"` so callers know exactly which field was decoded.
  - `--kind thumbnail` strictly reads `thumbnail` without falling back to `png_image`.
  - When no non-empty image exists for the requested kind, fail with exit `2` without creating or touching `--output`.
- **Alternatives considered:**
  - `print preview` separate from `files preview`: Rejected because images belong to stored files on the printer (`file / fileDetails`) whether idle or printing; `--active` cleanly covers the active-job shortcut under `files preview`.
  - Writing raw PNG to `stdout` like `camera pipe`: Rejected because `--output PATH` preserves text/`--json` envelope parity and prevents terminal corruption, matching `camera snapshot`.

### 2. Shared pure-Python PNG validation and atomic no-symlink output
- **Decision:** Extract or reuse pure-Python PNG validation (`validate_png_bytes`) and atomic no-symlink file publication (`validate_output_path` / `write_output_atomic`) between `kobra_lan/camera.py` and `kobra_lan/previews.py` (keeping `camera.py`'s existing error classes and contracts unchanged).
- **Bounds for `files preview`:**
  - Maximum accepted base64 string length: `8 * 1024 * 1024` characters (~6 MiB decoded; live Kobra X previews are 4–17 KiB, so 6 MiB gives ample headroom while bounding memory).
  - Strict `base64.b64decode(raw, validate=True)` after stripping ASCII whitespace (`\r`, `\n`, spaces) if any.
  - Strict PNG validation: `\x89PNG\r\n\x1a\n` signature, IHDR/IDAT/IEND structure and CRC verification, positive bounded dimensions (`<= 4096×4096`), and bounded decompressed pixel buffer (`<= 64 MiB`).
  - Output path must end with `.png` (case-insensitive); destination parent is opened via `O_NOFOLLOW` / real-directory checks, temp file created exclusively with `O_CREAT | O_EXCL | O_NOFOLLOW`, published via `os.link` + `os.unlink` when `--overwrite` is false (race-free refusal if file appeared) or `os.replace` when `--overwrite` is true.

### 3. Passive push-telemetry hook in `MQTT.query()` for `storage` and `network`
- **Decision:** Add an optional keyword parameter `on_message=None` (or `push_observer=None`) on `MQTT` / `MQTT.query()` that receives `(topic, payload)` for non-retained JSON `PUBLISH` packets arriving while waiting on a query, and wire `print watch` to inspect unsolicited `print/report` and `buried/report` (or `buried`) messages.
- **Why this approach:**
  - Live 2026-12-04 probing on Kobra X FW `2.0.2.8` (and 2026-11-27 probing on `2.0.2.2`) confirmed that no read-only idle MQTT query (`info/query`, `info/net`, `status/query`, `print/getSliceParam`, `file/listLocal`, etc.) returns `storage_total`, `storage_used`, or `wifi_signal`.
  - Firmware pushes these fields asynchronously in `print/report` and `buried/report` payloads during print lifecycle transitions. Because `MQTT` already subscribes to `printer/+/<type_id>/<printer_id>/#`, observing those messages passively adds zero extra network requests, zero protocol risk, and zero interference with `info` freshness/correlation checks.
- **Strict validation rules (shared sanitizer helpers in `kobra_lan/printer.py`):**
  - `sanitize_storage(data)`: accepts `storage_total` and `storage_used` as non-bool finite `int`/`float` in `0..10_000_000` (rounded/preserved as numeric MB), returning `{"total_mb": ..., "used_mb": ...}` (with `None` for missing/invalid fields). Rejects `used_mb > total_mb`? No — tolerate firmware rounding quirks while keeping both non-negative finite numbers; omit derived fields to keep the contract simple and lossless.
  - `sanitize_network(data)`: accepts `wifi_signal` as exact `int` (non-bool) in `-120..0` (dBm), returning `{"wifi_signal_dbm": ...}` (or `None` when missing/invalid).
  - Never accept `storage_*` or `wifi_signal` from retained MQTT packets (`header & 1 != 0`).
  - Never allow unsolicited `print`/`buried` push packets to alter `WatchProgress` active phase, progress counters, or terminal `outcome` (outcome honesty remains exclusively governed by fresh `info` reports).
- **Persistence & offline visibility:**
  - `WatchProgress` tracks the latest non-null observed `storage` (`total_mb`, `used_mb`) and `network` (`wifi_signal_dbm`) fields across the watch session (merging individual non-null keys so an update carrying only `wifi_signal` does not wipe an earlier `storage_total`/`storage_used`).
  - `print watch` includes `"storage"` and `"network"` inside its final `telemetry` summary (always present with `null` values when unobserved, matching `fans` and `print_speed`, OR present with observed values — keeping consistent structure with `status`!).
  - Saved observation files (`obs-*.json`) include `"diagnostics": {"storage": ..., "network": ...}` when at least one storage or Wi-Fi scalar was observed during the run (omitted when none was observed so idle/mock observations stay minimal, and existing `obs-*.json` files without `diagnostics` remain 100% valid).
  - `jobs.py` validates optional `diagnostics` strictly (same range checks; malformed `diagnostics` marks the observation `incomplete` / `unreadable_record` rather than echoing hostile data) and exposes it on `jobs info <observation-id>`.
- **Stateless `status` behavior:**
  - `snapshot(config)` in `kobra_lan/printer.py` adds `"storage": sanitize_storage(info)` and `"network": sanitize_network(info)` directly from the authoritative `info` payload (zero extra queries, zero `--state-dir` access). On idle FW `2.0.2.2`/`2.0.2.8` this yields `{"total_mb": None, "used_mb": None}` and `{"wifi_signal_dbm": None}`; if firmware supplies them in `info` during printing or in a future firmware release, `status` surfaces them automatically.

### 4. Centralized per-firmware qualification and packaging sync
- **Decision:** Add `preview_hardware_validated: bool = False` and `preview_validated_firmwares: frozenset[str] = frozenset()` to `PrinterQualification` in `kobra_lan/qualification.py`, with `is_preview_hardware_validated(model_id, firmware)`:
  - On `KOBRA_X`: `preview_hardware_validated=True`, `preview_validated_firmwares=_FW_2_0_2_8` (backed by 2026-12-04 live probe confirming 512×512 `png_image` and 260×260 `thumbnail` across four stored files on FW `2.0.2.8`; remains `False` on `2.0.2.2` where only a thumbnail-less file was probed on 2026-11-25).
- Add `"previews"` to module allowlists in `scripts/check_python.py` and `scripts/build_deb.py`, and extend `scripts/probe_completions.py` and `scripts/accept_deb.py` to probe `files preview --help`, invalid selector exit `2`, and completions.

## Risks / Trade-offs

- **[Risk] Unsolicited `buried`/`print` payloads could contain sensitive fields (SSID, IP, filename, tokens) or arrive as retained stale messages** → **Mitigation:** Gate `on_message` strictly to non-retained packets (`not (header & 1)`) and run only strict numeric allowlist extractors (`sanitize_storage`, `sanitize_network`), discarding every string or unknown key immediately.
- **[Risk] A `file / fileDetails` response for a large preview PNG could exceed small socket read assumptions** → **Mitigation:** `MQTT.receive()` already reads full MQTT remaining-length packets cleanly; enforce an explicit upper bound (`MAX_PREVIEW_B64_CHARS = 8 * 1024 * 1024`) when decoding `png_image`/`thumbnail` and verify `validate_png_bytes` rejects malformed or decompression-bomb PNGs before writing.
- **[Risk] Adding `storage` and `network` keys to `status` and `previews` to `files info` could surprise existing strict-equality unit tests** → **Mitigation:** Keep changes strictly additive on `schema_version: 1` (preserving all existing keys and types) and update unit tests and installed probes cleanly.
- **[Risk] Users running `kobra-lan status` while idle might expect `storage` and `network` to be populated like in Home Assistant** → **Mitigation:** Document the firmware push-only limitation transparently in `docs/usage.md`, `docs/compatibility.md`, `README.md`, and `status` help/output (explaining that `storage`/`network` populate live when emitted by firmware and are captured/persisted during `print watch` for offline inspection in `jobs info`).
