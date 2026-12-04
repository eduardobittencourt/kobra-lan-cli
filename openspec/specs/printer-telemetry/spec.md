# printer-telemetry Specification

## Purpose

Expose allowlisted, sanitized operational telemetry from the qualified Anycubic Kobra X LAN MQTT session in `status` so operators and scripts can inspect cooling fans, print speed mode, active-job timing and filament usage, chamber light state, and verified peripheral/system health without raw payload leakage or breaking existing JSON v1 contracts.

## Requirements

### Requirement: Additive sanitized telemetry in status
`status` SHALL preserve its existing top-level keys (`identity`, `info`, `print`, `last_print`) and JSON `schema_version: 1` envelope while adding validated, allowlisted telemetry blocks (`fans`, `print_speed`, `light`, `peripherals`, `storage`, `network`) over the same pinned MQTT session without mutating printer state or touching `--state-dir`. Absent idle `storage`/`network` fields SHALL degrade to `null` cleanly, and raw unsafe strings SHALL NEVER appear in output.

#### Scenario: Enriched status during an active print
- **WHEN** `status` runs against a qualified Kobra X whose fresh `info` report includes `fan_speed_pct`, `aux_fan_speed_pct`, `print_speed_mode`, `temp`, and an active `project` containing `remain_time`, `print_time`, and `supplies_usage` (alongside `light / query` and `peripherie / query` data, plus optional `storage_total`, `storage_used`, and `wifi_signal` when supplied)
- **THEN** `status` preserves `identity`, `info`, `print`, and `last_print`, exposes sanitized `fans` (`part_pct`, `aux_pct`), `print_speed` (`mode`, `label`), active-print timing/usage fields (`remain_time`, `print_time`, `supplies_usage`), `light` (`present`, `state`, `brightness`), `peripherals` (`camera_present`, `multi_color_box_present`, `usb_disk_present`), `storage` (`total_mb`, `used_mb`), and `network` (`wifi_signal_dbm`), and renders equivalently in text and `--json` modes

#### Scenario: Enriched status on an idle printer omits empty active-job metrics cleanly
- **WHEN** `status` runs against an idle qualified Kobra X (`state: "free"`, `project: null`) whose `info` report omits `storage_total`, `storage_used`, and `wifi_signal`
- **THEN** `status` retains `print: null`, reports idle-safe `fans`, `print_speed`, `light`, and `peripherals` telemetry alongside `storage: {"total_mb": null, "used_mb": null}` and `network: {"wifi_signal_dbm": null}` without fabricating active-print, storage, or Wi-Fi values or reading local state, and exits 0

#### Scenario: Optional telemetry sub-queries degrade safely without breaking status
- **WHEN** a secondary read-only telemetry query (such as `light / query` or `peripherie / query`) is omitted or unsupported by a synthetic response
- **THEN** `status` still succeeds using the authoritative `info` payload, marks only the unavailable optional block as absent/`unknown`, and never fabricates numeric values or triggers mutating commands

#### Scenario: Hostile or out-of-bounds telemetry values are rejected or omitted safely
- **WHEN** synthetic MQTT telemetry contains a token-bearing URL, control characters, boolean masquerading as integer, or out-of-range numeric values in fan, speed, light, peripheral, storage (`< 0` or non-finite), Wi-Fi RSSI (outside `-120..0`), or active-job fields
- **THEN** `status` never echoes raw unsafe strings or invalid scalars to stdout or stderr
