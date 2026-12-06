# Spec Delta

## MODIFIED Requirements

### Requirement: Authoritative hardware qualification definitions
The CLI SHALL derive qualified printer identity, firmware, slicer markers, onboard box topology, and known LAN-family metadata (`20024`–`20029`, model names, slicer markers, chamber light types) from one authoritative qualification registry across all commands. Unqualified targets without explicit experimental opt-in SHALL remain rejected with existing exit codes and safe errors (while `printer discover` marks them `qualified_model: false`).

#### Scenario: Qualified target passes every operation consistently
- **WHEN** synthetic discovery, provisioning, pairing, diagnostics, slots, light status/on/off, camera status/snapshot/pipe, file preview extraction, upload, print plan, print start, print control, and file deletion run against Kobra X model `20030` reporting `"Anycubic Kobra X"` and qualified firmware (`"2.0.2.2"` or `"2.0.2.8"`) with the onboard four-slot box (`id: -1`, indices `0..3`)
- **THEN** every operation accepts or qualifies the target using the same centralized qualification rules without weakening existing safety or trust checks

#### Scenario: Unqualified model, firmware, or topology fails consistently
- **WHEN** a synthetic response reports an unqualified model ID, model name, firmware version, or slicer profile marker on a default qualified profile, or reports a non-onboard filament box topology to an operation that requires onboard slots (including `print plan` and `print start`)
- **THEN** provisioning, config loading, profile validation, diagnostics, and operational commands (including `light status|on|off`, `camera status|snapshot|pipe`, and `files preview`) reject the unqualified model/firmware/marker (and onboard-slot operations reject non-onboard topologies) with exit 2 (`validation_failed` or compatibility failure) without mutating printer or local state, while read-only `slots list` still reports valid external ACE boxes with `available_for_start: false` and `printer discover` labels the candidate `qualified_model: false`

### Requirement: Published and packaged compatibility matrix
The project SHALL maintain `docs/compatibility.md` separating implemented, offline-validated, and hardware-observed evidence across models, firmwares, slicers, topologies, slots, materials, preparation flags, operations, and host platforms, checked in packaging. Documentation and `.github/ISSUE_TEMPLATE/compatibility.yml` SHALL list the sanitized read-only `--json` commands (`doctor`, `status`, `slots list`, `files info`) for community hardware reports without network telemetry.

#### Scenario: Compatibility matrix distinguishes evidence tiers
- **WHEN** an operator reads `docs/compatibility.md`
- **THEN** every row (including `experimental_readonly` LAN-family models `20024`–`20029`, onboard/external ACE/no-box `slots list`, `files preview`, `files info` preview flags, push-only `storage`/`wifi_signal` boundaries across idle `status` vs `print watch`/`jobs info`, `light status|on|off`, camera commands, and macOS `arm64` host platform) separates implementation status, offline test coverage, and live hardware evidence without inferring support for untested operations or claiming idle on-demand storage/Wi-Fi queries where firmware does not expose them

#### Scenario: New module and documentation stay synchronized with packaging allowlists
- **WHEN** Python sdist/wheel and Debian package allowlist checks inspect the repository and built archives
- **THEN** all shipped modules (including `kobra_lan/previews.py` and `kobra_lan/light.py`) and `docs/compatibility.md` remain synchronized with the allowlists and all relative Markdown links resolve within shipped documentation

#### Scenario: Compatibility issue template guides sanitized read-only evidence collection
- **WHEN** an owner of an experimental LAN-family model consults `docs/compatibility.md` or `.github/ISSUE_TEMPLATE/compatibility.yml`
- **THEN** the guidance names the read-only `--json` commands (`doctor`, `status`, `slots list`, `files info`), instructs never to attach credentials, PEMs, configs, or raw receipts, and confirms the CLI sends no automatic telemetry

## ADDED Requirements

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
