# Spec Delta

## MODIFIED Requirements

### Requirement: Read-only connection verification
Pairing SHALL verify MQTT authentication and a fresh status response before publishing configuration. Without `--experimental-model`, it SHALL qualify only registered qualified models and firmwares (Kobra X model `20030` on qualified firmwares). Pairing SHALL NOT upload files or issue commands that start, pause, resume, cancel, heat, move, or otherwise control the printer.

#### Scenario: Verified supported printer
- **WHEN** accepted credentials authenticate and a fresh status response confirms the provisioned model and supported firmware
- **THEN** pairing becomes eligible to save configuration and reports the observed status

#### Scenario: Unsupported model or firmware
- **WHEN** the provisioned model is unsupported (or a known LAN-family model is paired without `--experimental-model`) or the authenticated response contradicts that identity or reports unsupported firmware
- **THEN** pairing reports the qualification limit without publishing configuration

#### Scenario: Authentication or status failure
- **WHEN** authentication is rejected or a fresh valid status response is unavailable
- **THEN** pairing fails without publishing configuration or replaying commands

## ADDED Requirements

### Requirement: Opt-in experimental read-only pairing for known LAN-family models
`printer pair` SHALL accept an optional `--experimental-model` flag permitting provisioning and read-only verification only for known LAN-family models (`20024`–`20029`). Interactive trust prompts SHALL disclose that the profile is experimental and read-only, and successful pairing SHALL persist `qualification_tier: "experimental_readonly"` while retaining all existing trust, privacy, and no-overwrite rules.

#### Scenario: Pair a known LAN-family printer with --experimental-model
- **WHEN** `printer pair --name s1 --host 192.0.2.25 --experimental-model` runs with explicit TLS trust acceptance against a synthetic Kobra S1 (`modelId: 20025`, `model: "Anycubic Kobra S1"`, valid printable ASCII firmware and state)
- **THEN** pairing publishes a private named profile recording `qualification_tier: "experimental_readonly"`, reports `qualification_tier: "experimental_readonly"` in stdout, and requires no weakening of TLS pinning or file permissions

#### Scenario: Experimental flag still rejects unknown model IDs
- **WHEN** `printer pair --name unknown --host 192.0.2.99 --experimental-model` receives a provisioned `modelId` outside `20024`–`20029` (or a contradicting MQTT `model` / `deviceId`)
- **THEN** pairing fails with exit 2 without publishing configuration or persisting secrets

#### Scenario: Experimental flag on a qualified Kobra X does not downgrade qualification
- **WHEN** `printer pair --name bench --host 192.0.2.10 --experimental-model` targets a Kobra X (`20030`)
- **THEN** pairing rejects the mismatched experimental flag with exit 2 and directs the operator to pair Kobra X normally without `--experimental-model`
