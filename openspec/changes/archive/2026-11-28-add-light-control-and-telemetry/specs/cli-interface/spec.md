# Spec Delta

## MODIFIED Requirements

### Requirement: Canonical command tree
The CLI SHALL expose `printer discover|pair|list|info|use|remove`, `doctor`, `status`, `slots list`, `light status|on|off`, `camera status|snapshot|pipe`, `files list|info|upload|delete`, `gcode inspect`, `print plan|start|watch|pause|resume|cancel`, `jobs list|info`, and `completion bash|zsh|fish`. Superseded flat commands and bare operational groups (including bare `printer`, `slots`, `light`, and `camera`) SHALL exit 2 with contextual help.

#### Scenario: Removed invocation
- **WHEN** a superseded flat command or bare operational group (including bare `printer`, bare `slots`, bare `light`, or bare `camera`) is invoked
- **THEN** the CLI exits 2 with contextual guidance and performs no network or state mutation

#### Scenario: Group help
- **WHEN** `printer --help`, `files --help`, `slots --help`, `light --help`, `camera --help`, `print --help`, or `jobs --help` is requested
- **THEN** help lists the group's supported operations and distinguishes read-only discovery/inspection, pairing, reversible chamber light toggling (`light on|off`, without `--execute`), snapshot/stream capture (including optional `startCapture`/`stopCapture` fallback and `--no-start-capture`), local history inspection, network observation, planning, and destructive/print-affecting execution controls requiring `--execute` (such as `files upload|delete` and `print start|pause|resume|cancel`)

### Requirement: Discoverable installed workflow

Help and English documentation SHALL show discovery, pairing, profiles, diagnosis, status telemetry, slot inventory, `light status|on|off`, camera access, files, G-code inspection, print plan/start/watch (`--timeout`, `--quiet`), lifecycle controls, local job history, global option placement, and execution guards. Python and Debian packages SHALL expose the same help, formats, and completion generator outside the checkout.

#### Scenario: Installed acceptance
- **WHEN** clean supported installations exercise help, version, completion, local inspection, invalid commands and synthetic diagnosis
- **THEN** their output contracts and exit codes match source execution without contacting real hardware

#### Scenario: Discover watch offline
- **WHEN** installed help or shell completion (`bash`, `zsh`, `fish`) is generated without a printer configuration
- **THEN** it exposes `print watch`, `--timeout`, and `--quiet` without contacting a printer

## ADDED Requirements

### Requirement: Discover chamber light control
Installed help and English documentation SHALL expose `light status`, `light on`, and `light off`, stating that `light status` is read-only, `light on|off` are reversible controls omitting `--execute` (while destructive/print-affecting commands keep `--execute`), and noting hardware validation boundaries. Offline bash, zsh, and fish completions SHALL expose `light`, `status`, `on`, and `off` without configuration, state writes, or printer access.

#### Scenario: Discover light commands offline on clean installation
- **WHEN** `light --help`, `light status --help`, `light on --help`, `light off --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `light`, `status`, `on`, and `off` (without requiring `--execute`) with no network access and no state writes
