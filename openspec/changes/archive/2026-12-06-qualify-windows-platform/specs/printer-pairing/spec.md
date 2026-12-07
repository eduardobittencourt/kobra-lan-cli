# Spec Delta

## MODIFIED Requirements

### Requirement: Private compatible configuration persistence
Successful pairing SHALL publish loadable configuration with private PEMs and configs (`0600` under a user-owned `0700` directory on POSIX, and equivalent protected owner DACLs on Windows). Publication SHALL be atomic without replacing existing destinations or following symlinks or NTFS reparse points, and SHALL occur only after trust acceptance and status verification. Handled failures SHALL remove unpublished staged secrets and preserve files referenced by a published config.

#### Scenario: Successful save
- **WHEN** pairing completes verification and saving succeeds
- **THEN** the selected config references complete private PEM files and a subsequent ordinary `status` command can use it without another provisioning exchange

#### Scenario: Failed save
- **WHEN** a write or publication operation fails before the config becomes visible
- **THEN** no partially written configuration becomes usable and staged secret files owned by the failed invocation are removed

#### Scenario: Failure after publication
- **WHEN** final cleanup or durability confirmation fails after a complete config becomes visible
- **THEN** the CLI reports a persistence diagnostic while retaining the complete config and its referenced PEM files

#### Scenario: Successful Windows private pairing publication
- **WHEN** pairing completes verification on Windows (`win32`)
- **THEN** the staging directory, client PEM files, and published `config.json` are created with protected current-user/token-owner DACLs, published atomically without replacing an existing destination, and loaded cleanly by subsequent commands
