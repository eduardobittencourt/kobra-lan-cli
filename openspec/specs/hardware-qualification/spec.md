# hardware-qualification Specification

## Purpose

Maintain one authoritative hardware qualification definition and a published compatibility matrix so every CLI operation enforces identical model, firmware, slicer, topology, and hardware-evidence boundaries without drift.

## Requirements

### Requirement: Authoritative hardware qualification definitions
The CLI SHALL derive qualified printer identity, firmware, slicer markers, and onboard filament-box topology from one authoritative qualification definition across discovery, pairing, profiles, diagnostics, status, slots, chamber light control, camera, file previews, upload, planning, start, lifecycle controls, and file deletion. Unqualified targets SHALL remain rejected with existing exit codes and safe errors (while `printer discover` marks them `qualified_model: false`).

#### Scenario: Qualified target passes every operation consistently
- **WHEN** synthetic discovery, provisioning, pairing, diagnostics, slots, light status/on/off, camera status/snapshot/pipe, file preview extraction, upload, print plan, print start, print control, and file deletion run against Kobra X model `20030` reporting `"Anycubic Kobra X"` and qualified firmware (`"2.0.2.2"` or `"2.0.2.8"`) with the onboard four-slot box (`id: -1`, indices `0..3`)
- **THEN** every operation accepts or qualifies the target using the same centralized qualification rules without weakening existing safety or trust checks

#### Scenario: Unqualified model, firmware, or topology fails consistently
- **WHEN** a synthetic response reports an unqualified model ID, model name, firmware version, slicer profile marker, or non-onboard filament box topology
- **THEN** provisioning, config loading, profile validation, diagnostics, and operational commands (including `light status|on|off`, `camera status|snapshot|pipe`, and `files preview`) reject the target with exit 2 (`validation_failed` or compatibility failure) without mutating printer or local state, and `printer discover` labels the candidate `qualified_model: false`

### Requirement: Centralized per-operation hardware validation flags
The CLI SHALL compute `hardware_discovery_validated`, `hardware_start_validated`, `hardware_control_validated`, `hardware_delete_validated`, `hardware_camera_validated`, `hardware_light_validated`, and `hardware_preview_validated` from one centralized qualification registry tied to qualified model and firmware records. Observed boundaries SHALL remain conservative and never infer validation for unobserved materials, preparation combinations, topologies, operations, models, or firmwares.

#### Scenario: Discovery hardware validation reflects recorded evidence
- **WHEN** `printer discover` builds its result using centralized qualification rules for Kobra X model `20030` / firmware `2.0.2.2`
- **THEN** `is_discovery_hardware_validated(20030, "2.0.2.2")` returns `True` (and `False` for unqualified models or firmwares) and `printer discover` reports `hardware_discovery_validated: true` backed by live Kobra X SSDP evidence

#### Scenario: Start hardware validation matches observed evidence only
- **WHEN** `print plan` or `print start` evaluates a Kobra X `20030` / firmware `2.0.2.2` job covered by exact recorded runs or the class-level `PLA High Speed` baseline-preparation onboard slot-mapping rule backed by representative live runs (distinguishing individual untested slot permutations within those observed mapping classes from unobserved materials, unobserved preparation combinations or cross-products, unobserved mapping classes, or unqualified models/firmwares)
- **THEN** only combinations covered by recorded exact runs or those class-level representative-run rules report `hardware_start_validated: true`, and every combination with an unobserved material, unobserved preparation combination/cross-product, unobserved mapping class, or unqualified model/firmware reports `hardware_start_validated: false`

#### Scenario: Control and delete hardware validation reflect recorded evidence
- **WHEN** guarded `print pause|resume|cancel` and `files delete` build results on the qualified Kobra X model `20030` / firmware `2.0.2.2` target (versus an unqualified model or firmware)
- **THEN** lifecycle controls report `hardware_control_validated: true` and stored-file deletion reports `hardware_delete_validated: true` from the centralized qualification profile on `20030` / `2.0.2.2`, and both report `false` for unqualified models or firmwares

#### Scenario: Camera hardware validation reflects recorded evidence
- **WHEN** `camera status` or `camera snapshot` builds results on the qualified Kobra X model `20030` / firmware `2.0.2.2` or `2.0.2.8` target
- **THEN** camera operations report `hardware_camera_validated: true` from the centralized qualification profile (and `false` for unqualified models or firmwares)

#### Scenario: Light and per-firmware hardware validation reflect recorded evidence only
- **WHEN** `light status`, `light on`, or `light off` (or other hardware-validated operations) builds results on Kobra X model `20030` across qualified firmwares `2.0.2.2` and `2.0.2.8`
- **THEN** `is_light_hardware_validated(20030, "2.0.2.8")` returns `True` (backed by 2026-11-28 live transitions and optical confirmation) while `is_light_hardware_validated(20030, "2.0.2.2")` returns `False`, and `2.0.2.8` never inherits `start`, `control`, `delete`, or `discovery` hardware-validation flags recorded only on `2.0.2.2`

#### Scenario: Preview hardware validation reflects recorded per-firmware evidence only
- **WHEN** `files preview` evaluates `is_preview_hardware_validated` on Kobra X model `20030` across qualified firmwares `2.0.2.2` and `2.0.2.8`
- **THEN** `is_preview_hardware_validated(20030, "2.0.2.8")` returns `True` (backed by 2026-12-04 live verification of populated 512x512 `png_image` and 260x260 `thumbnail` payloads from `file / fileDetails`), while `is_preview_hardware_validated(20030, "2.0.2.2")` returns `False` and unqualified models or firmwares return `False`

### Requirement: Published and packaged compatibility matrix
The project SHALL maintain `docs/compatibility.md` separating implemented, offline-validated, and hardware-observed evidence across models, firmwares, slicers, topologies, slots, materials, preparation flags, CLI operations, and host platforms, indexed from docs and checked in packaging. Host-platform rows SHALL distinguish Linux `amd64` and macOS `arm64` offline CI and read-only LAN evidence from untested mutating runs, unqualified platforms, and unpublished channels.

#### Scenario: Compatibility matrix distinguishes evidence tiers
- **WHEN** an operator reads `docs/compatibility.md`
- **THEN** every row (including `files preview`, `files info` preview flags, push-only `storage`/`wifi_signal` boundaries across idle `status` vs `print watch`/`jobs info`, `light status|on|off`, camera commands, and macOS `arm64` host platform) separates implementation status, offline test coverage, and live hardware evidence without inferring support for untested operations or claiming idle on-demand storage/Wi-Fi queries where firmware does not expose them

#### Scenario: New module and documentation stay synchronized with packaging allowlists
- **WHEN** Python sdist/wheel and Debian package allowlist checks inspect the repository and built archives
- **THEN** all shipped modules (including `kobra_lan/previews.py` and `kobra_lan/light.py`) and `docs/compatibility.md` remain synchronized with the allowlists and all relative Markdown links resolve within shipped documentation
