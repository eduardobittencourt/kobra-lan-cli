# Spec Delta

## MODIFIED Requirements

### Requirement: Explicit compatibility results
Doctor SHALL distinguish connectivity from qualification and expose `qualification_tier`. Fresh MQTT `info` SHALL confirm the paired model, valid firmware (allowlisted on `qualified`; printable ASCII on `experimental_readonly`), and valid state; optional `deviceId`/`modelId`/`modeId` SHALL match when supplied and be disclosed when omitted. Missing required evidence SHALL fail `qualification_incomplete`; conflicts SHALL fail `outside_qualification`. Doctor SHALL NOT retry, fall back, or expand qualification.

#### Scenario: Qualified firmware omits optional MQTT identifiers
- **WHEN** a pinned authenticated target reports the qualified model name, firmware and valid state but omits some or all optional device/model identifiers
- **THEN** compatibility passes and the report states that optional identifiers were omitted and target trust uses pinned authentication

#### Scenario: Connected but unsupported firmware
- **WHEN** authentication and status succeed on a qualified profile but reported firmware is outside qualification or any supplied device/model identifier contradicts the selected config
- **THEN** connection stages pass, compatibility fails with `outside_qualification` and no value is silently ignored or repaired

#### Scenario: Missing required qualification evidence
- **WHEN** authentication and fresh status succeed but required model, firmware or state evidence is absent or null and no contradictory value is present
- **THEN** connection stages pass, compatibility fails with `qualification_incomplete` and the report distinguishes incomplete evidence from confirmed incompatibility

#### Scenario: Experimental read-only LAN-family printer passes read-only compatibility honestly
- **WHEN** `doctor` targets an `experimental_readonly` profile for Kobra S1 (`20025`) whose fresh `info` report confirms `model: "Anycubic Kobra S1"`, a valid printable ASCII firmware version, and a valid state
- **THEN** all stages pass with exit 0, `target.qualification_tier` is `"experimental_readonly"`, and the compatibility stage message explicitly discloses experimental read-only support (never claiming qualified hardware validation)

#### Scenario: Experimental read-only profile contradicts paired model or identity
- **WHEN** `doctor` targets an `experimental_readonly` profile for Kobra S1 (`20025`) whose fresh `info` report declares a different `model`, `modelId`, or `deviceId`
- **THEN** compatibility fails with `outside_qualification` and exit 2
