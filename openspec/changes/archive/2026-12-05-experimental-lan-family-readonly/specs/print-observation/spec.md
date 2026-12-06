# Spec Delta

## MODIFIED Requirements

### Requirement: Observe one active print
`print watch` SHALL poll fresh `info` reports matching the profile's qualification tier (`qualified` or `experimental_readonly`) over one pinned MQTT session across recognized preparation, `printing`, pause, `resuming`, and `stopping` states. It SHALL tolerate bounded negative clock skew on correlated non-retained post-ACK reports with strictly increasing timestamps, issuing only read-only queries and writing only under `--state-dir/observations/`.

#### Scenario: Job started by another client
- **WHEN** fresh qualified telemetry reports an active job started from another client
- **THEN** watch observes that job without requiring a local upload or start receipt

#### Scenario: Active job observed on an experimental read-only profile
- **WHEN** `print watch` runs against an `experimental_readonly` Kobra 3 (`20024`) reporting an active print job over pinned MQTT
- **THEN** watch polls read-only `info`, preserves conservative outcome honesty without inferring unvalidated terminal outcomes, saves a sanitized local observation under `--state-dir/observations/`, and issues no mutating printer commands

#### Scenario: Active job in calibration, filament-change, pause, or stopping state
- **WHEN** fresh qualified telemetry reports an active job in `auto_leveling`, `vibrating`, `flow_calibrating`, `filament_cutting`, `extfilbox_filament_unfeeding`, `nozzle_cooling_off`, `paused`, `pausing`, `resuming`, or `stopping`
- **THEN** watch recognizes the active job, maps it to its normalized phase (`preparing`, `paused`, or `stopping`), and continues polling rather than exiting with `active_job_unverified`

#### Scenario: Small printer clock skew during a long watch
- **WHEN** a correlated, non-retained post-ACK `info` report carries a timestamp slightly behind the host send clock (within the bounded skew tolerance) and strictly greater than the previous accepted report timestamp
- **THEN** watch accepts the report and continues polling without timing out
- **AND** genuinely stale reports outside the skew window, retained reports, or non-increasing timestamps are ignored

#### Scenario: No active job
- **WHEN** the initial fresh report establishes that the printer is idle without an active job
- **THEN** watch exits 0 with outcome `no_active_job` and does not attribute a last-project record to this invocation

#### Scenario: Invalid trust or qualification
- **WHEN** the target fails pin or compatibility validation
- **THEN** watch exits 2 with a safe error and no terminal print claim
- **AND** a pin mismatch prevents transmission of MQTT credentials
