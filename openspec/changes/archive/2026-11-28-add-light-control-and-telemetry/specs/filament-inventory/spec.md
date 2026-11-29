# Spec Delta

## MODIFIED Requirements

### Requirement: Structured and sanitized onboard slot presentation
`slots list` SHALL report the onboard box summary (`box_id: -1`, `box_kind: "onboard"`, `slot_count: 4`, `loaded_count`, nullable `loaded_slot`, nullable `box_status`) and four `slots` ordered `0..3` (`slot` `1..4`). Each slot SHALL include `slot`, `ams_index`, `status`, `status_label`, `available_for_start`, and nullable `material_type`, `color_rgb`, `color_hex`, `remaining_pct`, `weight_g`, and `sku`, excluding raw unknown fields, URLs, and credentials.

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
