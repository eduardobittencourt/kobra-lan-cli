# Design

## Context

See [proposal.md](proposal.md) for motivation and scope.

In the current codebase:
- `kobra_lan/printer.py` (`snapshot()` and `sanitized()`) fetches HTTP `/info` and one MQTT `info` report, keeping an explicit allowlist of keys (`identity`, `info`, `print`, `last_print`) and discarding extra scalar fields already present in firmware `2.0.2.2` `info/report` payloads.
- `kobra_lan/watch.py` polls fresh `info` reports every 5 seconds, formats deduplicated scalar `stderr` progress lines via `_format_progress_line()`, and emits one final result on `stdout` while persisting private observations under `<state-dir>/observations/<device>/`.
- `kobra_lan/filaments.py` queries `multiColorBox / getInfo` over one pinned MQTT session and parses `id`, `slots[].index`, `status`, `type`, and `color`, discarding `loaded_slot`, `status` (box), `consumables_percent`, `weight`, and `sku`.
- `kobra_lan/camera.py` already queries `peripherie / query` (returning `camera`, `multiColorBox`, `udisk`) and `kobra_lan/control.py` demonstrates the single-shot MQTT command + `.device.lock` + bounded post-ACK verification pattern.
- Sanitized live captures from Kobra X model `20030` / firmware `2.0.2.2` (2026-11-25) already confirm the read-only response schemas of `info / query`, `light / query` (`data.lights = [{"type": 3, "status": 0, "brightness": 0}]`), `peripherie / query`, and `multiColorBox / getInfo`.
- `kobra_lan/cli_output.py` renders the same sanitized dictionary for both default text output and `--json` (`schema_version: 1`), so grouping additive telemetry into concise sub-objects directly controls terminal readability.

## Goals / Non-Goals

**Goals:**
- Provide `kobra-lan light status`, `kobra-lan light on`, and `kobra-lan light off` in a dedicated `kobra_lan/light.py` module with strict sanitization, centralized qualification, single-session MQTT execution, per-device locking on write, and bounded post-ACK state confirmation.
- Enrich `status`, `print watch`, and `slots list` with allowlisted, strictly validated telemetry already exposed by Kobra X firmware `2.0.2.2` over MQTT while preserving 100% backward compatibility with `0.7.0` CLI flags, JSON v1 keys, and persisted state files.
- Keep packaging module allowlists, completions, man page, and offline tests fully synchronized.

**Non-Goals:**
- Persisting time-series JSONL telemetry logs during `print watch` (explicitly deferred for a future change).
- Adding destructive, thermal, fan-override, or mechanical motion controls (`move_axis`, `home_axis`, `motors_off`, manual nozzle/bed preheat, fan speed writes).
- Adding brightness dimmer CLI options (this change supports binary `on` / `off` for the chamber LED; `brightness` is reported in status/results).
- Exposing raw filesystem paths (`mount_path`, `usb_path`), raw IPs/SSIDs, URLs, tokens, or unvalidated firmware strings.
- Claiming live hardware validation for `light on`/`off` before an explicitly authorized hardware verification session is executed and recorded.

## Decisions

### 1. Command hierarchy and `--execute` boundary for chamber light control
- **Decision:** Introduce a top-level `kobra-lan light` command group with `status`, `on`, and `off`, and omit `--execute` on `light on` and `light off`.
- **Rationale:** Every operational resource in `kobra-lan` follows `<resource> <verb>` (`printer`, `slots`, `camera`, `files`, `gcode`, `print`, `jobs`). The LED illuminates the printer chamber for both visual and camera inspection (not solely camera streaming), and `printer` is reserved for discovery and local profile management. Toggling an LED is benign and immediately reversible, unlike `files upload|delete` or `print start|pause|resume|cancel`, where `--execute` protects against irreversible storage or print-job mutations.
- **Safety preserved without `--execute`:** `light on` and `light off` still enforce fresh Kobra X qualification, acquire `.device.lock` under `--state-dir`, check current state via pre-flight `light / query` (no-op with `light_already_on` / `light_already_off` when already in the target state), send at most one MQTT publish without automatic retry, and run bounded post-ACK `light / query` confirmation.
- **Alternatives considered:**
  - `camera light on|off`: Rejected because chamber light is a printer-level peripheral independent of video streaming.
  - Requiring `--execute` on `light on|off`: Rejected as excessive friction for a reversible LED toggle (user explicitly requested reserving `--execute` for destructive/print-affecting commands).

### 2. Chamber LED MQTT wire protocol and validation stance
- **Decision:** Add a dedicated `MQTT.set_light_once(status, brightness, *, light_type=3)` method in `kobra_lan/mqtt.py` publishing to `anycubic/anycubicCloud/v1/slicer/printer/<type_id>/<printer_id>/light` and waiting for a correlated ACK (`code == 0`), followed by bounded post-ACK `light / query` polling in `kobra_lan/light.py` (up to 5 polls at 1 s intervals, matching `control.py`).
- **Pre-implementation protocol verification:** `light / query` is already live-observed on FW `2.0.2.2` (`data.lights = [{"type": 3, "status": 0, "brightness": 0}]`). For the write action, Anycubic firmware protocols use `type: "light"` with `action: "update"` or `action: "control"` and `data: {"type": 3, "status": 0|1, "brightness": 0|100}`. During implementation, confirm the exact FW `2.0.2.2` write `action` (against public protocol evidence and/or an explicitly authorized live probe) before marking `light_hardware_validated=True`. Until live hardware confirmation is recorded, `KOBRA_X.light_hardware_validated` remains `False` so results honestly report `experimental: true` and `hardware_light_validated: false`.
- **Idempotency & uncertainty:** If pre-flight `light / query` already shows the requested state, exit `0` with `light_already_on` / `light_already_off` and publish nothing. If ACK succeeds (`code == 0`) but post-ACK `light / query` does not observe the new state within the poll window, exit `0` with `light_acknowledged_unconfirmed` and retain the latest sanitized state without retrying. If transport fails or the user interrupts after publish, raise a typed uncertainty error preserving partial evidence (exit `3` or `130`).

### 3. Additive telemetry structure in `status` (`kobra_lan/printer.py`)
- **Decision:** Keep `identity`, `info`, `print`, and `last_print` in `snapshot(config)` backward-compatible and add validated, allowlisted telemetry:
  - In `print` (when an active `project` dict is present): add validated `remain_time` (non-negative int), `print_time` (non-negative int), and `supplies_usage` (non-negative finite float/int) alongside existing `filename`, `state`, `progress`, `curr_layer`, `total_layers`, `task_id`/`taskid`, `print_state`, `print_status`.
  - Top-level additive blocks on `snapshot(config)` (rendered cleanly as indented sections in `cli_output.py` and structured objects in `--json`):
    - `fans`: `{"part_pct": int | None, "aux_pct": int | None}` extracted from `info` (`fan_speed_pct`, `aux_fan_speed_pct`, validated `type is int` and `0 <= v <= 100`).
    - `print_speed`: `{"mode": int | None, "label": str | None}` extracted from `info.print_speed_mode` (validated integer with conservative label map `1 -> "quiet"`, `2 -> "standard"`, `3 -> "sport"`, unknown ints -> `"other"`).
    - `light`: `{"present": bool, "state": "on"|"off"|"unknown", "brightness": int|None, "light_type": int|None}` from a best-effort read-only `light / query` on the same MQTT session (if unavailable/rejected, degrades cleanly to `{"present": None, "state": "unknown", "brightness": None, "light_type": None}`).
    - `peripherals`: `{"camera_present": bool|None, "multi_color_box_present": bool|None, "usb_disk_present": bool|None}` from a best-effort read-only `peripherie / query` on the same MQTT session (strictly excluding `mount_path` and `usb_path`; degrades cleanly to `None` fields if unsupported).
  - **Optional storage / Wi-Fi telemetry gate:** Internal storage (`total_mb`/`used_mb`) and Wi-Fi RSSI (`wifi_rssi_dbm`) were observed in Home Assistant, not in the idle `info/report` capture. If a dedicated read-only FW `2.0.2.2` MQTT query is confirmed during implementation without introducing extra failure modes, it may be included as an optional degraded-safe block (`storage`, `network`); otherwise omit it cleanly rather than shipping speculative queries or fabricated fields.
- **Alternatives considered:**
  - Adding a new `kobra-lan telemetry` command: Rejected because `status` is already the canonical read-only snapshot command and users expect operational readings there.
  - Dumping all fields flat inside `info`: Rejected because `cli_output.py` renders nested blocks far more readably and keeping `info` close to its existing schema minimizes noise for existing scripts.

### 4. `print watch` live `stderr` progress and final telemetry summary (`kobra_lan/watch.py`)
- **Decision:**
  - Extend `_format_progress_line()` to append compact sanitized fan and speed scalars when present in the poll's `info` report (e.g., `fan 80%`, `aux 40%` when non-zero, `speed standard`), keeping the line concise, scalar-only, deduplicated, and suppressed by `--quiet`.
  - Track the latest sanitized telemetry snapshot (`temp`, `fans`, `print_speed`) inside `WatchProgress` and include `"telemetry"` in the final `stdout` result (and partial result on deadline/disconnect/interrupt).
  - Keep persisted observation files under `<state-dir>/observations/<device>/` backward-compatible with `jobs list|info` (existing required fields unchanged; any optional telemetry field ignored cleanly by older readers or omitted from `obs-*.json` if not needed by `jobs`).
- **Rationale:** Directly serves monitoring printer behavior during a print without changing `stdout` framing or requiring a new log format yet.

### 5. `slots list` additive metadata (`kobra_lan/filaments.py`)
- **Decision:** Extract fields already delivered in `multiColorBox / getInfo` with zero extra MQTT queries:
  - Box level: `loaded_slot` (`ams_index + 1` when integer `0 <= loaded_slot < slot_count`, `None` when `-1` or absent/invalid) and `box_status` (validated integer `status`, or `None`).
  - Per-slot level: `remaining_pct` (validated integer `consumables_percent` in `0..100`, else `None`), `weight_g` (validated integer `weight >= 0` and `<= 100000`, else `None`), and `sku` (printable non-empty ASCII string `<= 80` chars excluding `://` and `-----BEGIN`, else `None`).
- **Rationale:** Zero network overhead, strict type/range validation (rejecting `bool` as `int`), and full compatibility with existing `slots list` consumers.

### 6. Packaging allowlists and centralized per-firmware qualification
- **Decision:**
  - Qualify Kobra X model `20030` firmware `2.0.2.8` alongside `2.0.2.2` (`QUALIFIED_FIRMWARES = frozenset({"2.0.2.2", "2.0.2.8"})`) with explicit per-firmware hardware-validation sets (`*_validated_firmwares` and `StartHardwareEvidence.firmware_versions`) in `kobra_lan/qualification.py` so hardware evidence observed on `2.0.2.2` is never inferred onto `2.0.2.8` and vice versa.
  - Add `light_hardware_validated` / `is_light_hardware_validated(model_id, firmware)` to `kobra_lan/qualification.py` (live-validated on `2.0.2.8` on 2026-11-28, remaining `False` on `2.0.2.2`), and include `2.0.2.8` in `camera_validated_firmwares` after live `camera status|pipe|snapshot` confirmation while keeping `start`, `control`, `delete`, and `discovery` `False` on `2.0.2.8`.
  - Add `"light"` to the module allowlists in `scripts/check_python.py` and `scripts/build_deb.py`, update `scripts/probe_completions.py` and `scripts/accept_deb.py` to verify `light` help and completions, and document `light status|on|off`, `2.0.2.8` qualification, and enriched telemetry in `debian/kobra-lan.1`, `docs/usage.md`, `docs/compatibility.md`, `README.md`, and `ROADMAP.md`.

## Risks / Trade-offs

- **[Risk] Secondary read-only queries (`light / query`, `peripherie / query`) inside `status` could break existing unit tests or slow down `status` if firmware/mock omits them** → **Mitigation:** Execute them over the already-open MQTT session with bounded graceful fallback so `info` remains authoritative and `status` never fails solely because a secondary optional query is absent or returns a non-200 code; update `tests/test_cli.py` / `tests/test_printer.py` synthetic transports accordingly.
- **[Risk] Exact MQTT write `action` for chamber light on FW `2.0.2.2` (`update` vs `control`) is not yet live-captured in this repo** → **Mitigation:** Verify the exact action on FW `2.0.2.2` before enabling live claims, keep `light_hardware_validated=False` until an authorized hardware session confirms `light on` and `light off` transitions, and never auto-retry rejected or uncertain writes.
- **[Risk] `print_speed_mode` integer codes could vary across firmware versions** → **Mitigation:** Always expose both the raw integer `mode` and the mapped `label` (with `"other"` for unrecognized codes) so scripts can inspect the exact value without misinterpretation.
- **[Risk] Extra telemetry fields on `print watch` `stderr` could create chatty output if fan percentages fluctuate every poll** → **Mitigation:** Only emit lines when the formatted scalar key changes, omit `aux` when `0%`, and keep `--quiet` to suppress all `stderr` progress lines.
- **[Risk] Adding `kobra_lan/light.py` without updating packaging allowlists would fail CI package checks** → **Mitigation:** Include explicit tasks for `scripts/check_python.py`, `scripts/build_deb.py`, `scripts/probe_completions.py`, `scripts/accept_deb.py`, and `debian/kobra-lan.1`.
