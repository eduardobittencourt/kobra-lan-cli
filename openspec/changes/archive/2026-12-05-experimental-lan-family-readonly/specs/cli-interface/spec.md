# Spec Delta

## MODIFIED Requirements

### Requirement: Discover filament slot inventory
Installed help and English docs SHALL expose `slots list` as a read-only command supporting onboard, single-spool, and external ACE boxes (noting `print start` remains limited to qualified onboard Kobra X slots) and document offline `gcode inspect` filament fields. Offline bash, zsh, and fish completions SHALL expose `slots` and `list` without config, state writes, or printer access.

#### Scenario: Discover slots offline on clean installation
- **WHEN** `slots --help`, `slots list --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `slots` and `list` with no network access and no state writes

## ADDED Requirements

### Requirement: Discover experimental read-only pairing and compatibility reporting
Installed help, English documentation, and offline `bash`/`zsh`/`fish` completions SHALL expose `--experimental-model` on `printer pair` without config, state writes, or network access, clearly stating that it applies only to known Anycubic LAN-family models (`20024`–`20029`) in read-only mode and documenting how owners can submit sanitized `--json` observations via `.github/ISSUE_TEMPLATE/compatibility.yml`.

#### Scenario: Discover --experimental-model offline on clean installation
- **WHEN** `printer pair --help` or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `--experimental-model` under `printer pair`, note the experimental read-only scope (`20024`–`20029`), and perform no network access or state writes
