# print-observation Spec Delta

## MODIFIED Requirements

### Requirement: Bound observation and preserve partial results

Watch SHALL enforce a finite timeout, stopping on confirmed outcome, lost continuity, deadline, failure, or interrupt, and emit one final `stdout` result containing a sanitized `telemetry` summary (temperatures, fans, print speed mode, and observed `storage`/`network` diagnostics). By default during active jobs, watch SHALL emit sanitized scalar progress lines to `stderr`; `--quiet` SHALL suppress `stderr` progress.

#### Scenario: Live progress on stderr with clean stdout
- **WHEN** `print watch` runs without `--quiet` in text or `--json` mode while an active job advances across preparation and printing polls reporting temperatures, `fan_speed_pct`, `aux_fan_speed_pct`, and `print_speed_mode`
- **THEN** `stderr` receives deduplicated sanitized progress updates containing safe scalar status (including fan and speed telemetry when present, without filenames, URLs, credentials, or terminal controls)
- **AND** `stdout` contains only the single final text summary or single-line JSON envelope including the latest sanitized `telemetry` summary

#### Scenario: Quiet flag suppresses stderr progress
- **WHEN** `print watch --quiet` runs in text or `--json` mode while observing an active job
- **THEN** `stderr` remains empty and `stdout` emits the normal final result including the latest sanitized `telemetry` summary when observed

#### Scenario: Observation deadline
- **WHEN** the deadline expires while the outcome remains unconfirmed
- **THEN** watch exits 0 with outcome `unknown`, a deadline reason and the latest verified progress and sanitized telemetry

#### Scenario: Connection lost after observation starts
- **WHEN** the pinned connection fails after the job has been observed
- **THEN** watch exits 3 with outcome `unknown` in the partial result and preserves the latest verified progress and sanitized telemetry
- **AND** it does not reconnect or switch targets

#### Scenario: User stops watching
- **WHEN** the operator interrupts the foreground watcher
- **THEN** watch exits 130 with an interruption error and, once a job has been observed, outcome `unknown` and the latest verified progress and sanitized telemetry
- **AND** it sends no printer control command

### Requirement: Persist local watch observations

After establishing a verified active phase (`preparing`, `printing`, `paused`, or `stopping`), `print watch` SHALL atomically save one private (`0600`) sanitized observation under `<state-dir>/observations/<device-prefix>/` (`0700`, no-follow), including optional sanitized `diagnostics` (`storage`, `network`) when observed. It SHALL write nothing on `no_active_job` or pre-observation failure; unsafe paths or I/O errors SHALL preserve the result with `observation_recorded: false`.

#### Scenario: Active job observed until stop or deadline
- **WHEN** `print watch` observes an active job across one or more polls and stops due to disappearance, replacement, regression, or deadline expiration
- **THEN** it writes one private atomic observation record with `observation_id`, `device_digest`, timestamps, validated `observed_filename`, `client_attribution: "unattributed"`, outcome, reason, and the latest verified phase (`preparing`, `printing`, `paused`, or `stopping`) and scalar progress, preserves existing profiles/receipts/markers, and reports `observation_id` and `observation_recorded: true` in stdout without leaking raw telemetry

#### Scenario: Active job observed with push diagnostics persists sanitized storage and network
- **WHEN** `print watch` observes an active job and captures non-retained `print` or `buried` push payloads containing valid `storage_total`, `storage_used`, and `wifi_signal` before stopping
- **THEN** the persisted observation record includes sanitized `diagnostics` (`storage: {"total_mb", "used_mb"}`, `network: {"wifi_signal_dbm"}`) without altering existing profiles, receipts, or markers or leaking raw payload fields

#### Scenario: Active job interrupted or disconnected after observation
- **WHEN** `print watch` observes an active job and then encounters a connection failure (exit 3) or user interruption (exit 130)
- **THEN** it persists the partial observation record with the latest verified progress (and any observed `diagnostics`) under `--state-dir` and includes `observation_id` and `observation_recorded: true` in its partial result alongside the existing exit code

#### Scenario: Idle printer or pre-observation failure writes nothing
- **WHEN** `print watch` sees `no_active_job` or fails before establishing a verified active phase
- **THEN** it creates no observation directory and writes no observation file under `--state-dir`

#### Scenario: Unsafe observation directory preserves watch result
- **WHEN** `print watch` observes an active job but `--state-dir/observations/<device-prefix>` is a symlink or has non-private permissions
- **THEN** it does not follow the symlink or change permissions, keeps the watch outcome and exit status intact, and reports `observation_recorded: false` without an `observation_id`

## ADDED Requirements

### Requirement: Capture push-only diagnostic telemetry during observation
During `print watch`, the CLI SHALL passively inspect non-retained unsolicited `print/report` and `buried/report` (or `buried`) JSON payloads arriving on the open MQTT session (plus `info` if present) without issuing extra queries or changing outcome/continuity rules. Validated `storage_total`, `storage_used`, and `wifi_signal` scalars SHALL populate `telemetry.storage` and `telemetry.network`; retained, invalid, or hostile payloads SHALL be ignored safely.

#### Scenario: Unsolicited buried/print push updates storage and Wi-Fi diagnostics during watch
- **WHEN** an unsolicited non-retained MQTT message arrives on `.../buried/report` or `.../print/report` carrying valid `storage_total`, `storage_used`, and `wifi_signal` during an active `print watch`
- **THEN** `print watch` captures those validated scalars without disturbing `info` polling or outcome honesty, includes `storage` and `network` inside the final `telemetry` summary, and persists them in the saved observation record

#### Scenario: Retained or out-of-range push diagnostics are ignored
- **WHEN** a retained message or a push payload with boolean values, negative storage, Wi-Fi RSSI outside `-120..0`, or token-bearing strings arrives during `print watch`
- **THEN** `print watch` ignores the invalid values, continues observing normally, and never leaks raw payload content
