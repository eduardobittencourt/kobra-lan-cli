# cli-interface Spec Delta

## MODIFIED Requirements

### Requirement: Canonical command tree
The CLI SHALL expose `printer discover|pair|list|info|use|remove`, `doctor`, `status`, `slots list`, `light status|on|off`, `camera status|snapshot|pipe`, `files list|info|preview|upload|delete`, `gcode inspect`, `print plan|start|watch|pause|resume|cancel`, `jobs list|info`, and `completion bash|zsh|fish`. Superseded flat commands and bare operational groups (including bare `printer`, `slots`, `light`, `camera`, and `files`) SHALL exit 2 with contextual help.

#### Scenario: Removed invocation
- **WHEN** a superseded flat command or bare operational group (including bare `printer`, bare `slots`, bare `light`, bare `camera`, or bare `files`) is invoked
- **THEN** the CLI exits 2 with contextual guidance and performs no network or state mutation

#### Scenario: Group help
- **WHEN** `printer --help`, `files --help`, `slots --help`, `light --help`, `camera --help`, `print --help`, or `jobs --help` is requested
- **THEN** help lists the group's supported operations and distinguishes read-only discovery/inspection (including `files preview`), pairing, reversible chamber light toggling (`light on|off`, without `--execute`), snapshot/stream capture (including optional `startCapture`/`stopCapture` fallback and `--no-start-capture`), local history inspection, network observation, planning, and destructive/print-affecting execution controls requiring `--execute` (such as `files upload|delete` and `print start|pause|resume|cancel`)

### Requirement: Discoverable installed workflow

Help and English documentation SHALL show discovery, pairing, profiles, diagnosis, status telemetry, slot inventory, `light status|on|off`, camera access, files (including `files preview`), G-code inspection, print plan/start/watch (`--timeout`, `--quiet`), lifecycle controls, local job history, global option placement, and execution guards. Python and Debian packages SHALL expose the same help, formats, and completion generator outside the checkout.

#### Scenario: Installed acceptance
- **WHEN** clean supported installations exercise help, version, completion, local inspection, invalid commands and synthetic diagnosis
- **THEN** their output contracts and exit codes match source execution without contacting real hardware

#### Scenario: Discover watch offline
- **WHEN** installed help or shell completion (`bash`, `zsh`, `fish`) is generated without a printer configuration
- **THEN** it exposes `print watch`, `--timeout`, and `--quiet` without contacting a printer

## ADDED Requirements

### Requirement: Discover stored file preview extraction
Installed help and English documentation SHALL expose `files preview [name] --output PATH [--kind preview|thumbnail] [--active] [--overwrite]` as a read-only PNG extraction command with zero external image binaries and centralized `hardware_preview_validated` boundaries. Offline `bash`, `zsh`, and `fish` completions SHALL expose `preview`, `--output` (file completion), `--kind` (`preview`, `thumbnail`), `--active`, and `--overwrite` under `files` without config, state writes, or network access.

#### Scenario: Discover files preview offline on clean installation
- **WHEN** `files --help`, `files preview --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `preview`, `--output`, `--kind` (`preview`, `thumbnail`), `--active`, and `--overwrite` under `files` with no network access and no state writes

#### Scenario: Invalid files preview selector arguments fail safely before printer access
- **WHEN** `files preview --output out.png` omits both `name` and `--active`, supplies both `name` and `--active`, or passes an unsupported `--kind` or hostile argument
- **THEN** the CLI exits 2 (`invalid_arguments`) before target selection or network access and emits one safe contextual error without echoing raw unsafe values
