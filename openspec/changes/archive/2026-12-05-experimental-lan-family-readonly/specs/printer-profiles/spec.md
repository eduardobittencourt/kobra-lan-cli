# Spec Delta

## MODIFIED Requirements

### Requirement: Local profile inspection
`printer info [name]` SHALL show the selected profile's name, address, saved identity, accepted TLS fingerprint, default status, `qualification_tier` (`"qualified"` or `"experimental_readonly"`), and configuration source without network access. Saved firmware, if available, SHALL be labeled as last observed. It SHALL NOT expose credentials, private key contents, certificate bodies or raw configuration.

#### Scenario: Inspect an offline profile
- **WHEN** the user runs `printer info bancada` while that printer is off
- **THEN** saved safe metadata including `qualification_tier` is returned with no live-state claim and no network access

#### Scenario: Omitted name
- **WHEN** `printer info` has no positional name
- **THEN** it uses the same target selection rules as `status`

## ADDED Requirements

### Requirement: Qualification tier persistence and profile compatibility
Managed configs and profile entries SHALL store optional `qualification_tier` (`"qualified"` when omitted for backward compatibility, or `"experimental_readonly"`). `printer list` and `printer info` SHALL expose `qualification_tier`, and profile validation SHALL enforce strict model-to-tier matching (`20030` for `"qualified"`, `20024`–`20029` for `"experimental_readonly"`).

#### Scenario: Existing Kobra X profile without qualification_tier remains valid
- **WHEN** an existing `config.json` and `profiles.json` for Kobra X model `20030` omits `qualification_tier`
- **THEN** config loading, `printer list`, `printer info`, and operational commands treat the profile as `qualification_tier: "qualified"` with zero migration required

#### Scenario: Experimental read-only profile loads cleanly with observed firmware string
- **WHEN** a saved profile for Kobra S1 (`20025`) declares `qualification_tier: "experimental_readonly"` and records a valid printable ASCII firmware string (for example `"2.5.3.1"`)
- **THEN** config loading, `printer list`, `printer info`, and `printer use` succeed offline and expose `qualification_tier: "experimental_readonly"`

#### Scenario: Invalid or mismatched qualification_tier is rejected safely
- **WHEN** a config file sets an unknown `qualification_tier`, sets `"qualified"` on model `20025`, or sets `"experimental_readonly"` on model `20030` or an unknown model ID
- **THEN** config loading fails with exit 2/3 validation error without opening any network connection
