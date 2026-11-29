# Proposal

## Why

The Kobra X LAN MQTT protocol on firmware `2.0.2.2` already exposes chamber LED control (`light`) and rich operational telemetry (part and auxiliary fan speeds, print speed mode, active-job remaining/elapsed time and filament usage, peripheral presence, and per-slot remaining/weight/loaded-slot details) that `kobra-lan` currently drops or omits. Adding direct LED control enables operators and scripts to illuminate the build plate on demand (especially before `camera snapshot` or `camera pipe` in low light), and surfacing the allowlisted MQTT telemetry across `status`, `print watch`, and `slots list` makes it practical to monitor printer behavior throughout an entire print cycle without Home Assistant or another bridge.

## What Changes

- Add a new `kobra-lan light` command group (`light status`, `light on`, `light off`):
  - `light status` is strictly read-only over one pinned authenticated MQTT session (`info` qualification check + `light / query`), reporting sanitized light state (`on`, `off`, `brightness`, `light_type`), `experimental: true`, and centralized `hardware_light_validated` without writing local state.
  - `light on` and `light off` perform a reversible, non-destructive single-shot LED toggle without requiring `--execute` (reserving `--execute` for destructive or print-affecting execution commands such as `files upload|delete` and `print start|pause|resume|cancel`), while still enforcing fresh Kobra X qualification, shared per-device locking under `--state-dir`, single-shot non-replaying MQTT publish, and bounded post-ACK state verification via `light / query`.
- Enrich read-only `kobra-lan status` with additive, allowlisted, sanitized telemetry while preserving existing top-level keys (`identity`, `info`, `print`, `last_print`) and JSON envelope `schema_version: 1`:
  - Surface `fan_speed_pct`, `aux_fan_speed_pct`, and `print_speed_mode` (with safe label mapping) already returned by MQTT `info / query`, plus active-job scalar telemetry already present in `project` (`remain_time`, `print_time`, `supplies_usage`, and validated active-print scalar flags when supplied).
  - Surface sanitized `light` state (from `light / query`) and safe peripheral/system telemetry when verified on firmware `2.0.2.2` (such as `usb_disk_present` from `peripherie`, plus internal storage capacity/usage and Wi-Fi RSSI dBm only once their exact read-only MQTT queries are confirmed on firmware `2.0.2.2`, omitting unavailable fields cleanly rather than fabricating values or failing `status`).
- Enrich `kobra-lan print watch` monitoring throughout active prints without adding a separate telemetry log file yet:
  - Include compact sanitized fan speed and print speed mode signals in deduplicated `stderr` progress lines alongside phase, progress, layers, remaining time, and temperatures (still suppressed by `--quiet`).
  - Include a compact sanitized `telemetry` summary (latest observed safe temperatures, fan percentages, and print speed mode) in the final `print watch` result while keeping `stdout` strictly a single text summary or JSON envelope and keeping persisted observation compatibility intact.
- Enrich `kobra-lan slots list` with additive sanitized fields already present in firmware `2.0.2.2` `multiColorBox / getInfo` payloads:
  - Box-level `loaded_slot` (`1..4` or `null` when `-1`) and `box_status`.
  - Per-slot `remaining_pct` (from `consumables_percent`), `weight_g` (from `weight`), and sanitized `sku` (or `null` when empty/unprintable).
- Add centralized `light_hardware_validated` / `is_light_hardware_validated` and per-firmware hardware-validation tracking in `kobra_lan/qualification.py`, qualify Kobra X model `20030` firmware `2.0.2.8` alongside `2.0.2.2` without inheriting unobserved `2.0.2.2` hardware-validation flags onto `2.0.2.8`, keep packaging module allowlists in sync for new module `kobra_lan/light.py`, and update help, completions, man page, and maintained documentation.

## Capabilities

### New Capabilities
- `printer-light-control`: Read-only LED status inspection (`light status`) and reversible single-shot LED toggle (`light on`, `light off`, without `--execute`) over one pinned MQTT session with fresh qualification, shared per-device locking on write, bounded post-ACK confirmation, strict sanitization, and centralized `hardware_light_validated` tracking.
- `printer-telemetry`: Additive, allowlisted, sanitized read-only printer telemetry in `status` covering fans, print speed mode, active-job timing/usage metrics, light state, and verified peripheral/system telemetry without breaking existing `status` keys or leaking raw fields, URLs, or credentials.

### Modified Capabilities
- `cli-interface`: Add `light status|on|off` to the canonical command tree, group help, bare `light` exit-2 guidance, and offline `bash`/`zsh`/`fish` completions; document that reversible non-destructive `light on|off` omit `--execute` while destructive and print-affecting execution commands continue to require `--execute`.
- `filament-inventory`: Extend `slots list` with additive sanitized box-level (`loaded_slot`, `box_status`) and per-slot (`remaining_pct`, `weight_g`, `sku`) metadata already reported by `multiColorBox / getInfo`.
- `print-observation`: Enrich `print watch` live `stderr` progress lines and final result with sanitized scalar telemetry (fan speeds, print speed mode, and latest observed temperatures) while preserving outcome honesty, `--quiet`, and existing observation compatibility.
- `hardware-qualification`: Add centralized `light_hardware_validated` / `is_light_hardware_validated` to the qualification registry, extend centralized qualification enforcement to `light status|on|off`, update `docs/compatibility.md`, and keep packaging allowlists synchronized with `kobra_lan/light.py`.

## Impact

- New runtime module: `kobra_lan/light.py` (must be added to packaging allowlists in `scripts/check_python.py` and `scripts/build_deb.py`, plus relevant package/completion probes in `scripts/probe_completions.py` and `scripts/accept_deb.py`).
- Modified runtime modules: `kobra_lan/mqtt.py`, `kobra_lan/printer.py`, `kobra_lan/filaments.py`, `kobra_lan/watch.py`, `kobra_lan/qualification.py`, `kobra_lan/cli.py`, and `kobra_lan/completions.py` (via canonical parser metadata).
- Affected offline tests: new `tests/test_light.py`, plus updates to `tests/test_cli.py`, `tests/test_completions.py`, `tests/test_filaments.py`, `tests/test_watch.py`, `tests/test_mqtt.py`, `tests/test_qualification.py`, and packaging allowlist tests.
- Affected documentation: `docs/usage.md`, `docs/compatibility.md`, `ROADMAP.md`, `README.md`, and `debian/kobra-lan.1` (all in English; no breaking changes to existing CLI, JSON v1, configuration, or local-state contracts).
