# Spec Delta

## MODIFIED Requirements

### Requirement: Bound observation and preserve partial results

Watch SHALL enforce a finite timeout, stopping on confirmed outcome, lost continuity, deadline, failure, or interrupt, and emit one final `stdout` result containing a sanitized `telemetry` summary (latest observed temperatures, fan speeds, and print speed mode). By default during active jobs, watch SHALL emit concise sanitized scalar progress lines (including fan and speed telemetry, excluding filenames, URLs, credentials, and controls) to `stderr`; `--quiet` SHALL suppress `stderr` progress.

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
