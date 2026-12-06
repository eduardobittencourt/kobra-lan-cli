# Spec Delta

## MODIFIED Requirements

### Requirement: Explicit unauthenticated and topology-limit disclosures
Discovery results SHALL state that SSDP replies are unauthenticated, do not verify firmware (`firmware_verified: false`), and still require explicit `printer pair --name NAME --host IPv4` with TLS fingerprint consent. Results SHALL disclose same-subnet multicast limits, report centralized `hardware_discovery_validated`, and include additive `known_lan_family` alongside `qualified_model` for each candidate.

#### Scenario: Unqualified printer model discovered on LAN
- **WHEN** a valid LAN SSDP advertisement reports a known LAN-family unqualified `modelId` (for example `20025` for Kobra S1)
- **THEN** discovery lists the candidate with `qualified_model: false`, `known_lan_family: true`, and `firmware_verified: false` so the operator sees why default pairing rejects it and that opt-in `--experimental-model` read-only pairing applies without implying qualified support

#### Scenario: Qualified Kobra X discovered on LAN reports both flags cleanly
- **WHEN** a valid LAN SSDP advertisement reports qualified `modelId` `20030`
- **THEN** discovery lists the candidate with `qualified_model: true`, `known_lan_family: true`, and `firmware_verified: false`

#### Scenario: Unrecognized model ID discovered on LAN
- **WHEN** a valid LAN SSDP advertisement reports an unrecognized `modelId` outside `20024`–`20030`
- **THEN** discovery lists the candidate with `qualified_model: false`, `known_lan_family: false`, and `firmware_verified: false`
