# cli-interface Specification

## Purpose

Provide a discoverable CLI for people and automation with deliberate commands, predictable presentation and installed shell assistance.

## Requirements

### Requirement: Canonical command tree
The CLI SHALL expose `printer discover|pair|list|info|use|remove`, `doctor`, `status`, `slots list`, `light status|on|off`, `camera status|snapshot|pipe`, `files list|info|preview|upload|delete`, `gcode inspect`, `print plan|start|watch|pause|resume|cancel`, `jobs list|info`, and `completion bash|zsh|fish`. Superseded flat commands and bare operational groups (including bare `printer`, `slots`, `light`, `camera`, and `files`) SHALL exit 2 with contextual help.

#### Scenario: Removed invocation
- **WHEN** a superseded flat command or bare operational group (including bare `printer`, bare `slots`, bare `light`, bare `camera`, or bare `files`) is invoked
- **THEN** the CLI exits 2 with contextual guidance and performs no network or state mutation

#### Scenario: Group help
- **WHEN** `printer --help`, `files --help`, `slots --help`, `light --help`, `camera --help`, `print --help`, or `jobs --help` is requested
- **THEN** help lists the group's supported operations and distinguishes read-only discovery/inspection (including `files preview`), pairing, reversible chamber light toggling (`light on|off`, without `--execute`), snapshot/stream capture (including optional `startCapture`/`stopCapture` fallback and `--no-start-capture`), local history inspection, network observation, planning, and destructive/print-affecting execution controls requiring `--execute` (such as `files upload|delete` and `print start|pause|resume|cancel`)

### Requirement: Deterministic presentation
Operational commands SHALL emit readable English text by default and one JSON document when global `--json` is supplied before the command, EXCEPT `camera pipe`, which writes raw binary HTTP-FLV bytes to stdout and SHALL reject global `--json` with exit 2 before target selection or network access. Piping SHALL NOT change the selected format. Prompts, progress, and `camera pipe` diagnostics SHALL use stderr. Help, version and completion SHALL retain their native textual formats.

#### Scenario: Piped output
- **WHEN** `status` runs with redirected stdout, with and without `--json`
- **THEN** default output remains text and explicit JSON remains a single parseable document without progress or prompts

#### Scenario: Same operation in either format
- **WHEN** identical synthetic responses for `status`, `camera status`, or `camera snapshot` are rendered in text and JSON
- **THEN** both expose equivalent outcomes and qualification limits without extra network requests or state writes for presentation

#### Scenario: Camera pipe rejects global --json before printer access
- **WHEN** `kobra-lan --json camera pipe` is invoked
- **THEN** the CLI exits 2 (`invalid_arguments`) with one safe JSON error envelope on stdout and performs no target lookup or network access

### Requirement: Versioned machine envelope
Operational JSON SHALL contain integer `schema_version: 1` and boolean `ok`. Success SHALL contain `result`; failure SHALL contain `error` with documented stable `code` and safe `message`, and SHALL retain a safe partial `result` when available. Output SHALL exclude secrets, raw private configuration and token-bearing URLs.

#### Scenario: Failed diagnosis with partial result
- **WHEN** a doctor stage fails in JSON mode
- **THEN** one failure envelope contains the ordered checks and health result alongside a safe error code and message

#### Scenario: Unsafe failure input
- **WHEN** parsing or execution fails on synthetic input containing a token-bearing URL or private data
- **THEN** neither output stream nor exception text exposes that sensitive input

### Requirement: Consistent errors and exit classes
The CLI SHALL use exit 0 for success (and `camera pipe` downstream pipe closure), 2 for argument/selection/trust/protocol validation, 3 for configuration/dependency/I/O/network failure, and 130 for foreground interruption of `printer discover`, `print watch`, or `camera pipe`. Operational argument errors with global `--json` SHALL use the machine envelope without argparse usage prose on stdout, and SHALL fail before side effects.

#### Scenario: Missing execution option
- **WHEN** an execution command omits a required hash or `--execute` in JSON mode
- **THEN** it exits 2 with one sanitized JSON error and no printer access or attempt reservation

#### Scenario: Unknown command in text mode
- **WHEN** an unknown command is supplied
- **THEN** it exits 2 with safe contextual guidance without echoing arbitrary argument values

#### Scenario: Invalid watch timeout
- **WHEN** the watch timeout is malformed or outside the documented bounds
- **THEN** watch exits 2 before network access with one safe error in the selected format

#### Scenario: Interrupted watch in JSON mode
- **WHEN** the user interrupts `print watch` with global `--json`
- **THEN** it exits 130 and stdout holds one failure envelope with a safe partial result when available

#### Scenario: Interrupted discovery in JSON mode
- **WHEN** the user interrupts `printer discover` with global `--json`
- **THEN** it exits 130 and stdout holds one failure envelope (`code: "interrupted"`)

#### Scenario: Missing ffmpeg dependency on camera snapshot
- **WHEN** `camera snapshot --output frame.jpg` runs without `ffmpeg` available on `PATH` in text or JSON mode
- **THEN** the CLI exits 3 (`operation_failed`) before network access with one safe error in the selected format

### Requirement: Uniform target and interaction rules
Target-dependent commands SHALL share explicit selectors and a saved named default, honoring --state-dir. Root options SHALL precede commands. No default SHALL require explicit selection; root configs SHALL NOT be discovered. Broken selections SHALL NOT try another target. Pairing SHALL require --name and reject selectors. Format SHALL NOT grant consent or physical authorization.

#### Scenario: Noninteractive confirmation
- **WHEN** named pairing lacks a trusted fingerprint or removal lacks `--yes` without a terminal
- **THEN** it refuses without hanging or treating JSON/text selection as consent

#### Scenario: Shared selected target
- **WHEN** status, files or print commands select the same named profile
- **THEN** they use the same access selection and device-based state without implicit destination changes

### Requirement: Offline shell completion
`completion <shell>` SHALL emit an installable script for bash, zsh or fish covering canonical commands, flags, choices, and local files without config, network, or state writes. Generated bash completion SHALL run cleanly on Bash 3.2 and Bash 4+ without Bash 4-only builtins, guarding optional `compopt`. Native `zsh` completion SHALL be verified in macOS CI alongside Linux bash checks. Dynamic printer-name discovery is outside this contract.

#### Scenario: Fresh installation completion
- **WHEN** completion is generated and sourced for a supported shell without configuration
- **THEN** canonical commands and options can be completed offline without contacting any printer

#### Scenario: Bash 3.2 and Bash 4+ compatibility
- **WHEN** generated `bash` completion is sourced and invoked under Bash 3.2 (without `mapfile` or `compopt`) or Bash 4+
- **THEN** root commands, nested subcommands, option flags, fixed choices, and file arguments complete without stderr errors, and `compopt -o filenames` is invoked when `compopt` is available

#### Scenario: Native zsh completion runtime validation
- **WHEN** macOS CI runs the offline suite with native `zsh`
- **THEN** generated `zsh` completion loads under `compinit` and completes canonical commands, flags, fixed choices, and file options offline without skipping

### Requirement: Discoverable installed workflow

Help and English documentation SHALL show discovery, pairing, profiles, diagnosis, status telemetry, slot inventory, `light status|on|off`, camera access, files (including `files preview`), G-code inspection, print plan/start/watch (`--timeout`, `--quiet`), lifecycle controls, local job history, global option placement, and execution guards. Python and Debian packages SHALL expose the same help, formats, and completion generator outside the checkout.

#### Scenario: Installed acceptance
- **WHEN** clean supported installations exercise help, version, completion, local inspection, invalid commands and synthetic diagnosis
- **THEN** their output contracts and exit codes match source execution without contacting real hardware

#### Scenario: Discover watch offline
- **WHEN** installed help or shell completion (`bash`, `zsh`, `fish`) is generated without a printer configuration
- **THEN** it exposes `print watch`, `--timeout`, and `--quiet` without contacting a printer

### Requirement: Discover intentional reprint workflow
Installed help and documentation SHALL show `--reprint-from` on `print plan` and `print start`, explain where to find the prior local attempt reference and show how to review and explicitly execute a reprint. Offline bash, zsh and fish completion SHALL offer the flag on both commands.

#### Scenario: Installed CLI without printer configuration
- **WHEN** help is requested for `print plan` or `print start`, or shell completion is generated on a clean installation
- **THEN** the relevant help and completions expose the flag without network access or state writes

#### Scenario: Invalid predecessor reference
- **WHEN** `--reprint-from` is supplied with a malformed value in text or JSON mode
- **THEN** the CLI exits 2 before printer access or reservation and emits a safe error in the selected format

### Requirement: Discover local job history workflow
Installed help and documentation SHALL show `jobs list` (`--kind`, `--limit`) and `jobs info <record-id>`, explain local-only coverage and unattributed watch observations, and note how to locate `attempt_id` for `--reprint-from`. Offline bash, zsh, and fish completion SHALL expose `jobs`, `list`, `info`, `--kind` choices, and `--limit` without reading state or contacting a printer.

#### Scenario: Discover jobs offline on clean installation
- **WHEN** `jobs --help`, `jobs list --help`, `jobs info --help`, or shell completion is requested without a printer configuration or state directory
- **THEN** the help and completion scripts expose `jobs list`, `jobs info`, `--kind` choices (`all`, `start`, `observation`), and `--limit` without network access or state writes

### Requirement: Discover print lifecycle controls
Installed help and English documentation SHALL expose `print pause`, `print resume`, and `print cancel` with `--execute` and optional `--filename`, stating experimental qualification and non-replay uncertainty guidance. Offline bash, zsh, and fish completion SHALL expose `pause`, `resume`, `cancel`, `--execute`, and `--filename` under `print` without configuration, state writes, or printer access.

#### Scenario: Discover lifecycle controls offline on clean installation
- **WHEN** `print --help`, `print pause --help`, `print resume --help`, `print cancel --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `pause`, `resume`, `cancel`, `--execute`, and `--filename` with no network access and no state writes

### Requirement: Discover filament slot inventory
Installed help and English docs SHALL expose `slots list` as a read-only command supporting onboard, single-spool, and external ACE boxes (noting `print start` remains limited to qualified onboard Kobra X slots) and document offline `gcode inspect` filament fields. Offline bash, zsh, and fish completions SHALL expose `slots` and `list` without config, state writes, or printer access.

#### Scenario: Discover slots offline on clean installation
- **WHEN** `slots --help`, `slots list --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `slots` and `list` with no network access and no state writes

### Requirement: Discover stored file deletion
Installed help and English documentation SHALL expose `files delete <name> --execute` as an experimental single-shot storage deletion command, stating its idle-printer precondition, local receipt/marker preservation, and non-replay uncertainty guidance. Offline bash, zsh, and fish completion SHALL expose `delete` and `--execute` under `files` without configuration, state writes, or printer access.

#### Scenario: Discover files delete offline on clean installation
- **WHEN** `files --help`, `files delete --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `delete` and `--execute` under `files` with no network access and no state writes

### Requirement: Discover multicolor slot mapping
Installed help, English documentation, and offline bash/zsh/fish completions SHALL expose repeatable required `--slot-map PAINT_INDEX=SLOT` (and omit removed `--slot`) on `print plan` and `print start` without configuration, state writes, or printer access. Removed `--slot`, missing `--slot-map`, malformed syntax, out-of-range slots, or duplicate `paint_index` keys SHALL exit 2 (`invalid_arguments`) before target selection without echoing raw values.

#### Scenario: Discover --slot-map offline on clean installation
- **WHEN** `print plan --help`, `print start --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `--slot-map` and omit `--slot` on both `print plan` and `print start` with no network access and no state writes

#### Scenario: Removed --slot or invalid/hostile --slot-map fails safely before printer access
- **WHEN** `print plan` or `print start` receives removed `--slot`, omits `--slot-map`, or receives malformed `--slot-map` input (including a token-bearing URL, non-integer key/slot, slot outside `1..4`, or duplicate `paint_index`) in text or JSON mode
- **THEN** the CLI exits 2 (`invalid_arguments`) before target selection or printer access and emits one safe error without echoing the raw argument value

### Requirement: Discover camera access
Installed help and English documentation SHALL expose `camera status`, `camera snapshot` (`--output`, `--timeout`, `--overwrite`, `--no-start-capture`), and `camera pipe` (`--timeout`, `--max-bytes`, `--no-start-capture`), noting optional external `ffmpeg` for `snapshot`, token redaction, and read-only-first capture. Offline bash, zsh, and fish completion SHALL expose `camera` subcommands and flags (with file completion for `--output`) without configuration or network access.

#### Scenario: Discover camera offline on clean installation
- **WHEN** `camera --help`, `camera status --help`, `camera snapshot --help`, `camera pipe --help`, or `completion bash|zsh|fish` runs without a printer configuration, state directory, or `ffmpeg` installed
- **THEN** help and generated completions expose `camera`, `status`, `snapshot`, `pipe`, `--output`, `--timeout`, `--overwrite`, `--max-bytes`, and `--no-start-capture` with no network access and no state writes

### Requirement: Discover LAN printer discovery
Installed help and English documentation SHALL expose `printer discover` with optional `--timeout` and `--interface`, stating that discovery is strictly read-only over same-subnet SSDP multicast (`ac:3dprinter:fdm`), unauthenticated, does not verify firmware, and never pairs automatically. Offline bash, zsh, and fish completion SHALL expose `discover`, `--timeout`, and `--interface` under `printer` without configuration, state writes, or network access.

#### Scenario: Discover printer discover offline on clean installation
- **WHEN** `printer --help`, `printer discover --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `discover`, `--timeout`, and `--interface` under `printer` with no network access and no state writes

### Requirement: Discover chamber light control
Installed help and English documentation SHALL expose `light status`, `light on`, and `light off`, stating that `light status` is read-only, `light on|off` are reversible controls omitting `--execute` (while destructive/print-affecting commands keep `--execute`), and noting hardware validation boundaries. Offline bash, zsh, and fish completions SHALL expose `light`, `status`, `on`, and `off` without configuration, state writes, or printer access.

#### Scenario: Discover light commands offline on clean installation
- **WHEN** `light --help`, `light status --help`, `light on --help`, `light off --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `light`, `status`, `on`, and `off` (without requiring `--execute`) with no network access and no state writes

### Requirement: Discover stored file preview extraction
Installed help and English documentation SHALL expose `files preview [name] --output PATH [--kind preview|thumbnail] [--active] [--overwrite]` as a read-only PNG extraction command with zero external image binaries and centralized `hardware_preview_validated` boundaries. Offline `bash`, `zsh`, and `fish` completions SHALL expose `preview`, `--output` (file completion), `--kind` (`preview`, `thumbnail`), `--active`, and `--overwrite` under `files` without config, state writes, or network access.

#### Scenario: Discover files preview offline on clean installation
- **WHEN** `files --help`, `files preview --help`, or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `preview`, `--output`, `--kind` (`preview`, `thumbnail`), `--active`, and `--overwrite` under `files` with no network access and no state writes

#### Scenario: Invalid files preview selector arguments fail safely before printer access
- **WHEN** `files preview --output out.png` omits both `name` and `--active`, supplies both `name` and `--active`, or passes an unsupported `--kind` or hostile argument
- **THEN** the CLI exits 2 (`invalid_arguments`) before target selection or network access and emits one safe contextual error without echoing raw unsafe values

### Requirement: Discover experimental read-only pairing and compatibility reporting
Installed help, English documentation, and offline `bash`/`zsh`/`fish` completions SHALL expose `--experimental-model` on `printer pair` without config, state writes, or network access, clearly stating that it applies only to known Anycubic LAN-family models (`20024`–`20029`) in read-only mode and documenting how owners can submit sanitized `--json` observations via `.github/ISSUE_TEMPLATE/compatibility.yml`.

#### Scenario: Discover --experimental-model offline on clean installation
- **WHEN** `printer pair --help` or `completion bash|zsh|fish` runs without a printer configuration or state directory
- **THEN** help and generated completions expose `--experimental-model` under `printer pair`, note the experimental read-only scope (`20024`–`20029`), and perform no network access or state writes
