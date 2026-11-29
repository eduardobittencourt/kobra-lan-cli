# printer-light-control Specification

## Purpose

Provide direct, bounded, sanitized inspection and reversible on/off control of the qualified Anycubic Kobra X chamber LED over the pinned LAN MQTT session without a daemon, bridge, or credential leakage.

## ADDED Requirements

### Requirement: Read-only chamber light status inspection
`light status` SHALL open at most one pinned authenticated MQTT session without mutating printer or local state. It SHALL verify fresh qualification against the centralized Kobra X `20030` qualified firmware set (`2.0.2.2`, `2.0.2.8`; idle or busy), query `light / query`, and emit one sanitized result with `light_present`, `light_state` (`"on"`, `"off"`, `"unknown"`), `brightness`, `light_type`, `experimental: true`, and per-firmware `hardware_light_validated` (`true` on `2.0.2.8`, `false` on `2.0.2.2`), excluding raw fields, URLs, and credentials.

#### Scenario: Inspect chamber light on a qualified idle or printing printer
- **WHEN** `light status` targets a qualified Kobra X (`Anycubic Kobra X`, firmware `2.0.2.2` or `2.0.2.8`) that is idle or actively printing and responds to `light / query` with a chamber light entry (`type: 3`, `status: 0` or `1`, integer `brightness` in `0..100`)
- **THEN** the CLI exits 0, reports `light_present: true`, `light_state: "off"` or `"on"`, the validated integer `brightness` and `light_type`, `experimental: true`, and centralized per-firmware `hardware_light_validated` (`true` on `2.0.2.8`, `false` on `2.0.2.2`) in text or root `--json` format, and performs zero state writes

#### Scenario: Empty or missing light entry reported cleanly
- **WHEN** `light / query` returns an empty `lights` array on a qualified printer
- **THEN** `light status` exits 0 and reports `light_present: false`, `light_state: "unknown"`, `brightness: null`, and `light_type: null` without fabricating light state

#### Scenario: Unqualified printer or malformed light schema rejected
- **WHEN** fresh `info` reports an unqualified model or firmware, or `light / query` returns a non-list `lights` payload or invalid status/brightness types
- **THEN** `light status` fails with exit 2 (`validation_failed`) without mutating printer or local state

### Requirement: Reversible single-shot chamber light toggle without --execute
`light on` and `light off` SHALL NOT require `--execute`. Each command SHALL acquire the shared per-device lock under `--state-dir`, verify fresh Kobra X qualification over one pinned MQTT session (idle or busy), inspect current state via `light / query`, publish at most one non-replaying chamber LED command when not already in the target state, wait for the correlated ACK, and run bounded post-ACK `light / query` confirmation.

#### Scenario: Toggle chamber light on and confirm observed state
- **WHEN** `light on` targets a qualified Kobra X, receives a correlated success ACK (`code: 0`), and a bounded post-ACK `light / query` reports `status: 1`
- **THEN** the CLI exits 0, reports `action: "on"`, `status: "light_observed_on"`, `light_state: "on"`, validated `brightness`, `experimental: true`, and centralized `hardware_light_validated` while preserving all existing local profiles, receipts, markers, and observations

#### Scenario: Toggle chamber light off when already off
- **WHEN** `light off` targets a qualified Kobra X whose pre-flight `light / query` already reports `status: 0`
- **THEN** the CLI exits 0 with `action: "off"`, `status: "light_already_off"`, `light_state: "off"`, and publishes no redundant MQTT write command

#### Scenario: Post-ACK confirmation does not observe target state within poll window
- **WHEN** `light on` or `light off` receives a correlated success ACK (`code: 0`) but bounded post-ACK `light / query` polls do not yet report the requested state
- **THEN** the CLI exits 0 with `status: "light_acknowledged_unconfirmed"`, retains the latest sanitized light state and ACK metadata, and does not resend the command

#### Scenario: Pre-flight refusal, rejection, or post-publish uncertainty
- **WHEN** qualification fails, the target reports no chamber light entry, or the printer rejects the light command (`code != 0`)
- **THEN** the CLI exits 2 (`validation_failed`) with no automatic retry
- **AND** when a transport timeout, disconnect, or interruption occurs after publish, the CLI exits 3 (or 130 on interrupt) with a safe partial result and never replays the command automatically
