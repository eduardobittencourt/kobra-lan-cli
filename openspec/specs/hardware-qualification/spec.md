# hardware-qualification Specification

## Purpose

Maintain one authoritative hardware qualification definition and a published compatibility matrix so every CLI operation enforces identical model, firmware, slicer, topology, and hardware-evidence boundaries without drift.

## Requirements

### Requirement: Authoritative hardware qualification definitions
The CLI SHALL derive qualified printer identity, firmware, slicer markers, onboard box topology, and known LAN-family metadata (`20024`–`20029`, model names, slicer markers, chamber light types) from one authoritative qualification registry across all commands. Unqualified targets without explicit experimental opt-in SHALL remain rejected with existing exit codes and safe errors (while `printer discover` marks them `qualified_model: false`).

#### Scenario: Qualified target passes every operation consistently
- **WHEN** synthetic discovery, provisioning, pairing, diagnostics, slots, light status/on/off, camera status/snapshot/pipe, file preview extraction, upload, print plan, print start, print control, and file deletion run against Kobra X model `20030` reporting `"Anycubic Kobra X"` and qualified firmware (`"2.0.2.2"`, `"2.0.2.8"`, or `"2.0.3.0"`) with the onboard four-slot box (`id: -1`, indices `0..3`)
- **THEN** every operation accepts or qualifies the target using the same centralized qualification rules without weakening existing safety or trust checks

#### Scenario: Unqualified model, firmware, or topology fails consistently
- **WHEN** a synthetic response reports an unqualified model ID, model name, firmware version, or slicer profile marker on a default qualified profile, or reports a non-onboard filament box topology to an operation that requires onboard slots (including `print plan` and `print start`)
- **THEN** provisioning, config loading, profile validation, diagnostics, and operational commands (including `light status|on|off`, `camera status|snapshot|pipe`, and `files preview`) reject the unqualified model/firmware/marker (and onboard-slot operations reject non-onboard topologies) with exit 2 (`validation_failed` or compatibility failure) without mutating printer or local state, while read-only `slots list` still reports valid external ACE boxes with `available_for_start: false` and `printer discover` labels the candidate `qualified_model: false`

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
- **WHEN** `camera status` or `camera snapshot` builds results on the qualified Kobra X model `20030` / firmware `2.0.2.2`, `2.0.2.8`, or `2.0.3.0` target
- **THEN** camera operations report `hardware_camera_validated: true` from the centralized qualification profile (and `false` for unqualified models or firmwares)

#### Scenario: Light and per-firmware hardware validation reflect recorded evidence only
- **WHEN** `light status`, `light on`, or `light off` (or other hardware-validated operations) builds results on Kobra X model `20030` across qualified firmwares `2.0.2.2`, `2.0.2.8`, and `2.0.3.0`
- **THEN** `is_light_hardware_validated(20030, "2.0.2.8")` returns `True` (backed by 2026-11-28 live transitions and optical confirmation) while `is_light_hardware_validated(20030, "2.0.2.2")` and `is_light_hardware_validated(20030, "2.0.3.0")` return `False`, and neither `2.0.2.8` nor `2.0.3.0` inherits `start`, `control`, `delete`, or `discovery` hardware-validation flags recorded only on `2.0.2.2`

#### Scenario: Preview hardware validation reflects recorded per-firmware evidence only
- **WHEN** `files preview` evaluates `is_preview_hardware_validated` on Kobra X model `20030` across qualified firmwares `2.0.2.2`, `2.0.2.8`, and `2.0.3.0`
- **THEN** `is_preview_hardware_validated(20030, "2.0.2.8")` (2026-12-04 live probe) and `is_preview_hardware_validated(20030, "2.0.3.0")` (2026-12-22 live verification of populated 512x512 `png_image` and 260x260 `thumbnail` payloads from `file / fileDetails`) return `True`, while `is_preview_hardware_validated(20030, "2.0.2.2")` returns `False` and unqualified models or firmwares return `False`

### Requirement: Published and packaged compatibility matrix
The project SHALL maintain `docs/compatibility.md` separating implemented, offline-validated, and hardware-observed evidence across models, firmwares, slicers, topologies, slots, materials, preparation flags, operations, and host platforms, checked in packaging. Documentation and `.github/ISSUE_TEMPLATE/compatibility.yml` SHALL list the sanitized read-only `--json` commands (`doctor`, `status`, `slots list`, `files info`) for community hardware reports without network telemetry.

#### Scenario: Compatibility matrix distinguishes evidence tiers
- **WHEN** an operator reads `docs/compatibility.md`
- **THEN** every row (including `experimental_readonly` LAN-family models `20024`–`20029`, onboard/external ACE/no-box `slots list`, `files preview`, `files info` preview flags, push-only `storage`/`wifi_signal` boundaries across idle `status` vs `print watch`/`jobs info`, `light status|on|off`, camera commands, and host platform / standalone binary rows for `linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, and `windows_amd64`) separates implementation status, offline test coverage, and live hardware evidence without inferring support for untested operations or claiming idle on-demand storage/Wi-Fi queries where firmware does not expose them

#### Scenario: New module and documentation stay synchronized with packaging allowlists
- **WHEN** Python sdist/wheel and Debian package allowlist checks inspect the repository and built archives
- **THEN** all shipped modules (including `kobra_lan/fs.py`, `kobra_lan/previews.py`, and `kobra_lan/light.py`) and `docs/compatibility.md` remain synchronized with the allowlists and all relative Markdown links resolve within shipped documentation

#### Scenario: Compatibility issue template guides sanitized read-only evidence collection
- **WHEN** an owner of an experimental LAN-family model consults `docs/compatibility.md` or `.github/ISSUE_TEMPLATE/compatibility.yml`
- **THEN** the guidance names the read-only `--json` commands (`doctor`, `status`, `slots list`, `files info`), instructs never to attach credentials, PEMs, configs, or raw receipts, and confirms the CLI sends no automatic telemetry

### Requirement: Experimental read-only LAN-family tier and mutation gate
The qualification registry SHALL define a bounded `experimental_readonly` catalog for known Anycubic LAN-mode FDM models (`20024` Kobra 3, `20025` Kobra S1, `20026` Kobra 3 Max, `20027` Kobra 3 V2, `20028` Kobra 4, `20029` Kobra S1 Max). Experimental profiles SHALL permit only read-only operations, report `false` for all `hardware_*_validated` predicates, and reject every mutating command with exit 2.

#### Scenario: Experimental profile blocks every mutating command before side effects
- **WHEN** `light on`, `light off`, `files upload`, `files delete`, `print plan`, `print start`, `print pause`, `print resume`, or `print cancel` targets a profile with `qualification_tier: "experimental_readonly"`
- **THEN** the CLI exits 2 (`validation_failed`) with a safe message stating that mutating operations require qualified hardware, without mutating printer or local state

#### Scenario: Experimental profile validates identity and firmware shape without claiming hardware validation
- **WHEN** a read-only command evaluates a fresh `info` report on an `experimental_readonly` profile matching its paired known LAN-family model ID/name and supplying a valid non-empty printable ASCII firmware version and state
- **THEN** compatibility succeeds for read-only access while every `hardware_*_validated` predicate returns `False`

#### Scenario: Experimental profile still rejects mismatched model, device identity, or unknown model ID
- **WHEN** an `experimental_readonly` profile encounters a model ID outside `20024`–`20029`, a contradicting `model`, `modelId`, `modeId`, or `deviceId`, or missing/invalid `version` or `state`
- **THEN** the CLI rejects the target with exit 2 (`outside_qualification` or `qualification_incomplete`) without degrading security checks
