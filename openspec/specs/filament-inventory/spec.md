# filament-inventory Specification

## Purpose

Provide read-only visibility into the qualified Kobra X onboard four-slot filament box so operators and agents can inspect loaded materials, colors, and slot availability before planning single- or multi-color prints.

## Requirements

### Requirement: Read-only onboard filament slot inventory
`slots list` SHALL resolve the selected printer and open at most one pinned MQTT session without writing local state or publishing mutating commands. Over that session it SHALL verify a fresh `info` report matching the profile's qualification tier (`qualified` Kobra X or `experimental_readonly` known LAN-family model) without requiring idle state, query `multiColorBox / getInfo` (plus `peripherie` when confirming no box), and emit one sanitized inventory result.

#### Scenario: Inspect slots on an idle or printing qualified printer
- **WHEN** `slots list` targets a qualified Kobra X (`Anycubic Kobra X`, firmware `2.0.2.2`, `2.0.2.8`, or `2.0.3.0`) that is idle or actively printing and reports the onboard four-slot box (`id == -1`, four unique slot indices `0..3`)
- **THEN** the CLI exits 0, returns one sanitized inventory result in text or root `--json` format, leaves all local state untouched, and succeeds whether the printer is idle or busy

#### Scenario: Unqualified model, firmware, or external box topology
- **WHEN** fresh `info` fails the profile's qualification/identity check, or `multiColorBox / getInfo` returns a malformed box list, invalid box ID (`< -1`), duplicate box IDs, non-integer or duplicate slot indices, or unsupported slot count
- **THEN** `slots list` fails with exit 2 (`validation_failed`) without fabricating slot metadata or falling back to other endpoints

#### Scenario: Network or TLS pin failure
- **WHEN** the saved configuration is unusable, the TLS pin fails, or MQTT communication times out or disconnects
- **THEN** `slots list` exits 2 for trust/authentication/protocol failure or exit 3 for configuration/network failure without retrying automatically or mutating state

### Requirement: Structured and sanitized onboard slot presentation
For the qualified Kobra X onboard box, `slots list` SHALL preserve the existing top-level summary (`box_id: -1`, `box_kind: "onboard"`, `slot_count: 4`, `loaded_count`, nullable `loaded_slot`, nullable `box_status`), four ordered `slots` (`1..4`), and an additive `boxes` array. Each slot SHALL expose `slot`, `ams_index`, `status`, `status_label`, `available_for_start`, and nullable `material_type`, `color_rgb`, `color_hex`, `remaining_pct`, `weight_g`, and `sku`, excluding unsafe fields.

#### Scenario: Mixed loaded and empty onboard slots
- **WHEN** onboard slots contain loaded spools (`status == 5`, non-empty printable material, valid 3- or 4-channel RGB/RGBA color in `0..255`, `consumables_percent: 100`, `weight: 1000`, `sku: ""`) alongside empty slots (`status == 0` with empty or absent material/color) and the box reports `loaded_slot: 1` (`ams_index` 1) and `status: 1`
- **THEN** `slots list` reports `loaded_slot: 2`, `box_status: 1`, slots `1..4` in order, marks loaded slots `status_label: "loaded"` and `available_for_start: true` with 3-int `color_rgb`, `#RRGGBB` `color_hex`, `remaining_pct: 100`, `weight_g: 1000`, and `sku: null`, marks empty slots `status_label: "empty"` and `available_for_start: false` with null material/color fields, and reports accurate `loaded_count`

#### Scenario: No slot currently fed to extruder
- **WHEN** the onboard box reports `loaded_slot: -1`
- **THEN** `slots list` reports `loaded_slot: null` without failing validation

#### Scenario: Unrecognized slot status code or incomplete loaded metadata
- **WHEN** an onboard slot reports an integer status code other than `0` or `5`, or reports `status == 5` without both a non-empty material and valid color
- **THEN** `slots list` preserves the raw integer `status`, uses `status_label: "other"` for unrecognized codes, sets `available_for_start: false`, and avoids claiming the slot is ready for print start

#### Scenario: Hostile or out-of-range optional slot metadata sanitized safely
- **WHEN** a slot payload contains an out-of-range `consumables_percent`, negative `weight`, or a `sku` containing a URL or control characters
- **THEN** `slots list` coerces those optional fields to `null` without failing valid slot discovery or leaking unsafe strings

#### Scenario: Equivalent text and JSON presentation
- **WHEN** identical synthetic slot inventory responses are rendered in default text mode and root `--json` mode
- **THEN** both expose the same slot numbering, loaded slot, material, color, remaining percentage, weight, availability, and qualification metadata without additional network requests

### Requirement: Read-only single-spool and external ACE filament inventory
`slots list` SHALL also report single-spool printers without a multicolor box (`box_kind: "none"`, empty `slots` and `boxes`) and external ACE units (`id >= 0`, one or more 4-slot boxes, `box_kind: "external_ace"`). External ACE slots and `experimental_readonly` slots SHALL always set `available_for_start: false`, and `print plan` / `print start` SHALL remain restricted to the qualified Kobra X onboard four-slot box.

#### Scenario: Single-spool printer reports no multicolor box cleanly
- **WHEN** `slots list` runs against a printer whose `multiColorBox / getInfo` returns an empty `multi_color_box` list without a conflicting `peripherie` flag (or whose `peripherie` confirms `multiColorBox: 0` when `multiColorBox / getInfo` is rejected or omits `multi_color_box`)
- **THEN** `slots list` exits 0 with `box_kind: "none"`, `box_id: null`, `slot_count: 0`, `loaded_count: 0`, `loaded_slot: null`, `box_status: null`, `slots: []`, and `boxes: []` without failing validation or fabricating slots

#### Scenario: Empty box list contradicting peripherie fails validation
- **WHEN** `slots list` receives an empty `multi_color_box` list from `multiColorBox / getInfo` while `peripherie` reports `multiColorBox: 1`
- **THEN** `slots list` fails with exit 2 (`validation_failed`) without fabricating a no-box inventory

#### Scenario: Single external ACE box reported cleanly with start unavailable
- **WHEN** `slots list` runs against a Kobra S1 (`experimental_readonly`) or Kobra X reporting one external ACE box (`id: 0`, four unique slot indices `0..3`, with optional sanitized `temp` and `humidity` scalars)
- **THEN** `slots list` exits 0 with `box_kind: "external_ace"`, `box_id: 0`, `slot_count: 4`, one sanitized entry in `boxes`, four ordered slots (`slot` `1..4`, `box_id: 0`), and `available_for_start: false` on every slot

#### Scenario: Multiple chained external ACE boxes reported cleanly in box order
- **WHEN** `slots list` receives two external ACE boxes (`id: 0` and `id: 1`, each with four unique slot indices `0..3`)
- **THEN** `slots list` exits 0 with `box_kind: "external_ace"`, `box_id: null`, `slot_count: 8`, accurate aggregate `loaded_count`, two ordered entries in `boxes`, flattened `slots` carrying each slot's `box_id` and `ams_index`, and `available_for_start: false` on every slot

#### Scenario: External ACE remains rejected by print plan and print start
- **WHEN** `print plan` or `print start` encounters an external ACE box (`id >= 0`) or multiple boxes on a qualified Kobra X
- **THEN** `print plan` and `print start` still reject the topology with exit 2 without sending a start command
