# Product roadmap

Current direction as of 2026-12-07. Kobra LAN CLI is experimental and under active development. This roadmap distinguishes implemented behavior from future work; it is not a release schedule or a promise that the firmware supports every proposed operation. Use [README.md](README.md), [release notes](https://github.com/eduardobittencourt/kobra-lan-cli/releases) and `kobra-lan --help` for the interface of a particular version.

## Product boundary

Make Kobra LAN CLI an installable LAN client for the Anycubic Kobra X, usable by people, scripts and agents. The intended workflow connects a user's own printer, inspects its state, manages sliced files and eventually follows a complete print cycle without Home Assistant or another bridge.

```text
CAD/modeling → STL/3MF → external slicer → G-code → Kobra LAN CLI → printer
```

Modeling, mesh editing, orientation, supports, toolpaths and slicing profiles belong to external CAD and slicing tools. The CLI preserves already sliced G-code bytes. Current input checks require Anycubic Slicer Next output declaring the Kobra X profile; the slicer need not be installed on the computer running the CLI. Other slicers require separate compatibility work.

## Current baseline — 0.8.0

| Area | Implemented behavior |
| --- | --- |
| Access | Read-only same-subnet SSDP discovery (`printer discover`, reporting `qualified_model` and `known_lan_family`), explicit-address named pairing (default qualified Kobra X `20030` plus opt-in `--experimental-model` read-only tier for known LAN-family models `20024`–`20029`, `code 19002` client-limit diagnostics), [first-use trust](docs/pairing.md), pinned authentication, local profiles with `qualification_tier`, explicit/default selection, confirmed local removal, and documented credential-replacement/revocation boundaries |
| Diagnostics | Bounded read-only `doctor`, fresh status, tier-aware compatibility checks (`qualified` and `experimental_readonly`) and disclosure of optional MQTT identifiers omitted by firmware |
| Filament inventory | Read-only filament inventory (`slots list`) across Kobra X onboard four-slot boxes, single-spool printers (`none`), and single/chained external ACE units (`external_ace`, `available_for_start: false`), plus multicolor-aware offline `gcode inspect` (`paint_info`, tools, weights) |
| Stored files | `files list`, `files info` (with non-binary preview presence flags), read-only PNG `files preview` (named or `--active`, `--kind preview\|thumbnail`, zero external binaries, `hardware_preview_validated: true` on FW `2.0.2.8`, `false` on `2.0.2.2`), local `gcode inspect`, reviewed execution-only `files upload`, and guarded `files delete --execute` (no LAN download endpoint found on stock FW `2.0.2.2`) |
| Print submission | Read-only `print plan` and experimental `print start` (single-filament, multicolor `--slot-map`, and reviewed `--reprint-from`), with explicit material/slot/preparation choices and reviewed hashes |
| Observation & control | Read-only `print watch` (continuous coherent tracking across preparation, printing, filament-change, pause, and stopping phases, sanitized `stderr` progress with `--quiet`, bounded clock-skew tolerance, passive non-retained `print`/`buried` push capture of `storage`/`network` diagnostics, and local observation persistence), offline `jobs list\|info` (surfacing optional persisted `diagnostics`), stateless `status` (with cleanly degrading idle `storage`/`network` blocks), and experimental guarded `print pause\|resume\|cancel` |
| Chamber light | Read-only `light status` and reversible single-shot `light on\|off` (omitting `--execute`, keeping `.device.lock`, fresh qualification, and post-ACK confirmation; `hardware_light_validated: true` on FW `2.0.2.8`, `false` on `2.0.2.2`) |
| Camera access | Read-only `camera status`, atomic JPEG/PNG `camera snapshot` (optional `ffmpeg`), and raw HTTP-FLV `camera pipe` with strict host validation and token redaction |
| Compatibility | Centralized hardware qualification rules (`kobra_lan/qualification.py`) and the maintained [compatibility matrix](docs/compatibility.md) |
| Automation | English text by default, root `--json` version-1 envelope, documented error/exit contracts and offline bash/zsh/fish completion |
| Distribution | Python archive/build/install validation across Linux (`amd64`), macOS (`arm64`, with native `zsh`, stock Bash 3.2 compatibility, and portable POSIX `./kobra-lan`), and Windows (`amd64`, offline-validated with protected owner DACLs, NTFS reparse-point refusal, `LockFileEx`, and `O_BINARY`), plus a gated GitHub release workflow producing a `.deb` (Debian 13 / Ubuntu 24.04 `amd64` acceptance), 5 standalone `--onefile` binary archives (`linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, `windows_amd64` offline acceptance), and one unified `SHA256SUMS` |

Initial HTTP provisioning is unauthenticated and exposes credentials on the network. Use a trusted LAN and explicitly establish server trust; pinned MQTT authentication applies only after that trust is established. Follow the [pairing prerequisites and trust procedure](docs/pairing.md).

The source launcher and Python archives work outside a desktop, bridge, HA or cloud service. Publication state is recorded on [GitHub Releases](https://github.com/eduardobittencourt/kobra-lan-cli/releases), not inferred from a source version or merged PR. Standalone `--onefile` binary archives are wired into CI and attached starting with `0.8.0`; PyPI, `mise`, Homebrew, `winget`, and a hosted apt repository are not current distribution channels.

The CLI and JSON automation interface remain subject to documented changes during 0.x. Version 0.5.0 replaced flat commands and JSON-default output, required named pairing, and removed automatic root-config fallback without migration; version 0.6.0 replaces `--slot` with repeatable `--slot-map PAINT_INDEX=SLOT`, exposes `slot_mapping` in place of `selected_slot`, unifies `print start` local state on canonical attempt-keyed records (`starts/<device>/<attempt_id>.*`), and unifies per-device mutation locking within a shared `--state-dir` on `.device.lock` while keeping upload markers/receipts and canonical start chains readable in place (preexisting legacy file-keyed start files remain untouched on disk and surface read-only as `incomplete`); version 0.7.0 adds strictly read-only `printer discover`, expands Kobra X hardware qualification (`files delete`, camera cold-start, and the Milestone 3 `print start` matrix), and qualifies macOS (`arm64`) offline CI and read-only LAN inspection without breaking 0.6.0 CLI, JSON, configuration, or local-state contracts; version 0.8.0 adds continuous `print watch` phase tracking and `--quiet`, reversible chamber `light status|on|off`, enriched telemetry, Kobra X firmware `2.0.2.8` qualification (`light`, `camera`, `files preview`), read-only PNG `files preview` and push-only `storage`/`network` diagnostics, the opt-in `--experimental-model` read-only tier for LAN-family models `20024`–`20029` with generalized `slots list`, native Windows (`amd64`) offline CI qualification, and five unsigned standalone `--onefile` release binaries without breaking 0.7.0 CLI, JSON, configuration, or local-state contracts. Existing private credentials and device-based receipt/attempt identities remain protected in normal operations; never clear markers to make a retry work.

Hardware evidence covers Kobra X model 20030 / firmware 2.0.2.2, Next-generated G-code (Linux `2.0.0.3`, `2.0.0.5`, `2.0.0.6`), `PLA High Speed` starts with baseline preparation (`auto=on/vib=off/flow=off`) across all four onboard slots (`1..4`) and all onboard slot-mapping classes (single-filament `0=1..4`, non-zero `2=3`, 4-color contiguous 1:1 `0..3 -> 1..4`, 2-color cross-remapped `0=2, 1=1`, 2-color sparse `0=1, 2=3`, and shared physical slot `0=1, 1=1` cleanly skipping filament changes), single-filament `PLA High Speed` (`0=1`) across the three alternative single-flag preparation combinations (`off/off/off`, `off/on/off`, `off/off/on`), single-filament `PETG` on onboard slot `4` (`0=4`, baseline preparation), reviewed intentional reprints (`--reprint-from`), read-only `print watch` observation persistence, offline `jobs list|info`, live `print pause|resume|cancel` wire transitions (`pause`, `resume`, `stop`), live `files delete` wire confirmation plus byte-for-byte local state/permission preservation, live LAN camera access (`camera status|snapshot|pipe` including post-reboot cold-start), and live read-only SSDP `printer discover`. Unobserved preparation-flag cross-products or multi-flag combinations, mixed-material prints, `PETG` on untested slots/multicolor/prep flags, other untested materials (`PLA`, `TPU`, `ABS`, etc.), and external ACE units remain unqualified. Package acceptance and offline tests do not expand hardware evidence.

## Milestone 1 — Independent onboarding (complete)

Implemented:

- Strictly read-only same-subnet SSDP multicast discovery (`kobra-lan printer discover [--timeout 1..15] [--interface IPv4]`) over `239.255.255.250:1900` (`ST: ac:3dprinter:fdm`) with strict sender-IP validation, `cn`/raw-URL omission, explicit unauthenticated and `firmware_verified: false` disclosures, multicast/VLAN topology limits, and centralized `hardware_discovery_validated: true` on Kobra X model `20030` / firmware `2.0.2.2`.
- End-to-end fresh-install onboarding walkthrough in [docs/pairing.md](docs/pairing.md) covering printer-panel LAN-mode prerequisites, `printer discover` vs explicit IPv4 pairing, first-use TLS fingerprint consent, private atomic publication, local profile selection/removal, `doctor`, and `status`.
- Credential-lifecycle research and safeguards (2026-11-26): provisioning distinguishes firmware client-limit rejection (`code 19002`), stock LAN removal (`accountDeleteUrl` unused by `AnycubicSlicerNext`) is documented alongside panel-side LAN-mode toggle/reset for credential revocation, and [docs/pairing.md](docs/pairing.md#credential-lifecycle-client-limits-and-non-destructive-replacement) defines the non-destructive credential/IP/TLS-pin replacement workflow preserving existing access and `printer_id`-scoped attempt markers.

Recorded unresolved limitation:

- Factory-new / post-factory-reset first-boot wizard cloud or account requirements have not been tested via destructive factory reset on hardware and remain explicitly documented as unverified rather than inferred from cloud-free runtime operation.

Exit evidence (satisfied 2026-11-26): a new owner can follow [docs/pairing.md](docs/pairing.md) from a fresh client installation through read-only `printer discover` (live-verified on Kobra X `20030` / firmware `2.0.2.2` with zero profile/state writes and zero `LOCATION`/`cn` leakage), explicit `printer pair`, `doctor`, and `status`, with external prerequisites, multicast limits, credential-revocation boundaries, and the untested factory-reset boundary explicitly recorded.

## Milestone 2 — A coherent CLI and an installable preview

Implemented: canonical command groups, contextual help, text/JSON output, noninteractive refusal, explicit execution controls, reviewed hashes, completion generators, packaging and disposable installation/upgrade/removal acceptance. The release workflow publishes one tested Debian artifact and its checksums only after both supported distributions accept it.

Ongoing work:

- Publish versioned experimental packages through the documented gates, verify public downloads and keep release notes aligned with the actual supported interface.
- Collect installation and onboarding feedback. Record missing native-shell validation instead of claiming that generated scripts prove runtime support.
- Preserve clear differences between local inspection, network observation, planning and explicitly authorized execution.

Exit evidence: a published artifact installs outside the checkout, exposes help/version/completion and supports the documented setup/diagnosis workflow. Published package assets remain the evidence of download availability.

## Milestone 3 — A complete everyday print cycle (complete)

The source CLI includes a read-only `print watch` for an already active job.
It tracks active jobs continuously across firmware `2.0.2.2` preparation,
filament-change, `printing`, pause, `resuming`, and `stopping` phases with
regression guards and bounded clock-skew tolerance, emits sanitized live
progress on `stderr` (with optional `--quiet`), saves a sanitized local
observation under `--state-dir` once an active job is observed, and honestly
reports `unknown` when firmware telemetry cannot establish a terminal outcome
or attempt continuity. See
[watch outcomes and evidence](docs/usage.md#watch-an-active-print).
The source CLI also includes reviewed intentional reprints (`--reprint-from`)
with canonical attempt-keyed start markers and receipts (`<attempt_id>.*`),
offline read-only `jobs list|info` over local start
receipts/markers, upload provenance, and saved watch observations with explicit
local-only coverage, unattributed other-client observations, and incomplete
record visibility, and experimental guarded lifecycle controls
(`print pause`, `print resume`, `print cancel`) requiring `--execute`, optional
`--filename` active-job matching, strict fresh state preconditions, shared
per-device locking, bounded post-ACK verification, and non-replaying uncertainty
reporting (`experimental: true`, `hardware_control_validated: true` on qualified
Kobra X model 20030 / firmware 2.0.2.2). An integrated Kobra X hardware session
on 2026-11-23 validated intentional reprints across slots 2 and 4, watch
observation persistence and `jobs list|info` chain inspection, and live
`pause`, `resume`, and `cancel` (`stop`) transitions (confirming that
`resuming`/`stopping` can exceed the 5-second post-ACK poll window and that
`last_project` remains empty after cancellation as well as completion). See
[reprint workflow](docs/usage.md#deliberately-reprint-a-stored-file),
[lifecycle controls](docs/usage.md#pause-resume-and-cancel-an-active-print),
and [local job history](docs/usage.md#inspect-local-job-history).

The source CLI includes `files delete <name> --execute` for an idle printer
with no active job. It sends one request, checks removal with bounded listing
polls, and preserves local receipts, attempt markers, and watch observations.
A live Kobra X test on 2026-11-23 confirmed the correlated ACK (`code 0`),
`deleteBatch` report (`success` / `200`), `delete_observed_removed` (exit 0),
and absence in a follow-up `files list`; a live verification on 2026-11-26
confirmed byte-for-byte preservation of local upload/start receipts, attempt
markers, watch observations, and directory/file permissions across deletion,
so results report `experimental: true` and `hardware_delete_validated: true`
on Kobra X model 20030 / firmware 2.0.2.2.
An uncertain result retains partial evidence for inspection with `files list`
and never triggers a replay. See [stored-file deletion](docs/usage.md#delete-a-stored-file)
and [validation evidence](docs/usage.md#validation-evidence).

The source CLI also includes read-only onboard four-slot filament inventory
(`slots list`) over one pinned MQTT session without requiring idle state or
writing local state, plus multicolor-aware offline `gcode inspect` reporting
validated `; paint_info =` filament/color entries, `T<n>` tool indices,
optional filament weights, and `multicolor` while keeping `files upload`
byte-preserving. The multicolor workflow
uses `gcode inspect`, `slots list`, `files upload`, `print plan --slot-map`,
and `print start --slot-map`. The 0.x interface replaces `--slot` with repeatable
`--slot-map PAINT_INDEX=SLOT` and exposes `slot_mapping` in place of
`selected_slot` on plan, start and job details. On `jobs info`, material is
reported per entry in `slot_mapping`. Canonical attempt-keyed start receipts
and reprint chains are readable in place (preexisting pre-v1 file-keyed files
remain untouched and surface read-only as `incomplete`). A live end-to-end 4-color CLI print on 2026-11-24
(`--slot-map 0=1 --slot-map 1=2 --slot-map 2=3 --slot-map 3=4`, `PLA High Speed`,
`auto-leveling on`, vibration/flow off, `AnycubicSlicerNext 2.0.0.6`) completed
with operator-confirmed physical quality across all four slots, and a follow-up
9-run live print-start matrix session on 2026-11-26 (`AnycubicSlicerNext 2.0.0.6`,
isolated `--state-dir`, operator-confirmed physical completion across all nine
runs, followed by `files delete --execute` cleanup) qualified single-filament
slot 3 (`0=3`), alternative preparation-flag tuples (`auto=off/vib=off/flow=off`
skipping `auto_leveling`, `off/on/off` observing `vibrating` ~96 s, and
`off/off/on` observing `flow_calibrating` ~138 s), 2-color cross-remapped
(`0=2, 1=1`), 2-color sparse (`0=1, 2=3`), single-filament non-zero index
(`2=3`), shared physical slot (`0=1, 1=1`, where firmware `2.0.2.2` natively
skipped all 3 superfluous filament changes), and single-filament `PETG` on slot
4 (`0=4`, baseline prep, 75 °C / 230 °C). See the
[multicolor workflow](docs/usage.md#plan-and-start-a-multicolor-print) and
[validation evidence](docs/usage.md#validation-evidence).

The source CLI also includes experimental LAN camera access (`camera status`,
`camera snapshot`, and `camera pipe`) over pinned MQTT discovery (`info` and
`peripherie`) and strictly host-validated local port `18088` HTTP-FLV reads
with strict token redaction. `camera status` is strictly read-only without
opening port `18088`; `camera snapshot` pipes validated FLV bytes over `stdin`
into an optional external `ffmpeg` binary and writes JPEG/PNG frames
atomically; `camera pipe` streams raw FLV bytes directly to `stdout` with zero
external video dependencies (rejecting `--json`). Both capture commands use
read-only-first access with an optional single-shot `video/startCapture` +
best-effort `video/stopCapture` cleanup fallback (`--no-start-capture` disables
fallback). End-to-end live CLI verification on Kobra X model 20030 / firmware 2.0.2.2
(2026-11-25) confirmed `camera status` (text/`--json`), `camera pipe` (direct
read-only FLV delivery, `--max-bytes`, broken-pipe exit `0`, `SIGINT` exit
`130`, and `startCapture`/`stopCapture` transitions), and `camera snapshot`
(1280×720 JPEG and PNG frames via `ffmpeg 7.1.5`, existing-file refusal, and
`--overwrite --no-start-capture`), and a 2026-11-26 post-reboot cold-start
verification (with no prior app, slicer, or CLI capture) confirmed that
firmware `2.0.2.2` already announces the local stream URL and serves direct
read-only HTTP-FLV immediately after boot (`camera status`, `camera pipe
--no-start-capture`, `camera snapshot` 1280×720 JPEG, and `camera pipe` all
succeeded in `direct` mode with zero URL/token exposure), so camera operations
report `hardware_camera_validated: true` on `20030` / `2.0.2.2`. See
[camera inspection and capture](docs/usage.md#inspect-and-capture-camera-video).

A stored-file download investigation on 2026-11-25 (static inspection of
`AnycubicSlicerNext` `1:2.0.0.6` SDK/UI binaries, public `anycubic-lan` /
`anycubic_kobrax` references, and strictly read-only live probes on Kobra X
model 20030 / firmware 2.0.2.2) found no LAN HTTP (`:18910`/`:18088`) or MQTT
`file/*` endpoint for downloading stored `.gcode` files or timelapse `.mp4`
videos (`listLocal`'s `fileKey` is `md5(filename)` rather than a content
checksum or download handle). Stored-file download (`files download`) is
therefore deferred unless a supported LAN download endpoint is identified or
added by future firmware. See [validation evidence](docs/usage.md#validation-evidence)
and [compatibility matrix](docs/compatibility.md).

Recorded firmware `2.0.2.2` limits and deferred boundaries:

- Attempt identity and terminal signals remain limited by stock firmware `2.0.2.2` (`task_id: "-1"` and empty `last_project` after both normal completion and cancellation); revisit only if future firmware exposes attributable attempt IDs or terminal outcomes.
- Stored-file download (`files download`) remains deferred because stock firmware `2.0.2.2` exposes no LAN download endpoint.
- Untested materials (`PLA`, `TPU`, `ABS`, mixed-material jobs, and `PETG` outside single-filament slot 4 baseline), unobserved multi-flag preparation combinations (`auto+vib`, `auto+flow`, `vib+flow`, `all-on`), external ACE units, and other printer models/firmwares continue to report `hardware_start_validated: false` (or fail qualification) and continue under Milestone 4.

Exit evidence (satisfied 2026-11-26): the everyday LAN print cycle on Kobra X model `20030` / firmware `2.0.2.2` — `slots list`, `gcode inspect`, `files upload`, `print plan`, `print start` (all onboard slot-mapping classes across `PLA High Speed`, observed preparation flags, and single-filament `PETG` slot 4), `--reprint-from`, `print watch` local observation persistence, `jobs list|info`, `print pause|resume|cancel`, `camera status|snapshot|pipe` (including cold-start), and `files delete --execute` (preserving local state byte-for-byte) — is implemented, offline-tested, and live hardware-verified with explicit firmware `2.0.2.2` boundaries documented.

## Milestone 4 — Broader compatibility and stable releases

Implemented: centralized two-tier hardware qualification rules in `kobra_lan/qualification.py` (`qualified` for Kobra X `20030` and opt-in `experimental_readonly` for known Anycubic LAN-family models `20024`–`20029` with zero mutation surface and generalized read-only `slots list` across onboard, single-spool, and external ACE topologies), the published [compatibility matrix](docs/compatibility.md) separating implemented, offline-validated, and hardware-observed evidence across models, firmwares, slicers, filament-box topology, slots, materials, preparation flags, operations, and host platforms (plus zero-telemetry community reporting guidance), macOS (`arm64`, Python `>=3.11`) platform qualification covering narrow root-verified Darwin `/var`/`/tmp` alias traversal, Bash 3.2-compatible completions, portable POSIX `./kobra-lan`, a `macos-latest` (`arm64`) offline CI job (including non-skipping native `zsh` and `scripts/check_python.py` outside-checkout wheel acceptance), and live read-only LAN verification on Apple Silicon (`doctor`, `status`, `slots list`, `camera status` against Kobra X `20030` / firmware `2.0.2.2`; `printer discover` multicast sockets executed cleanly without error), and native Windows (`amd64`, Python `>=3.11`) offline qualification via `kobra_lan/fs.py` (protected current-user/token-owner DACLs, symlink/NTFS junction refusal, `LockFileEx`, `O_BINARY`, canonical POSIX-style `owned_files`, and a `windows-latest` offline CI + wheel acceptance job).

Remaining work:

- Expand material coverage (untested materials such as standard `PLA`, `TPU`, `ABS`, mixed-material prints, and broader `PETG` slot/multicolor/prep combinations), multi-flag preparation combinations, and gather live hardware evidence from community compatibility reports before qualifying Kobra 3 / S1 / 4 mutating commands or external ACE print start. Do not infer hardware qualification from read-only compatibility or similar fields.
- Qualify additional live workflows and platforms separately: live Windows LAN hardware runs, mutating macOS runs (`printer pair`, `files upload`/`delete`, `print start`/`pause`/`resume`/`cancel`, `camera snapshot`/`pipe`), live `linux_arm64` / `macos_x86_64` hardware runs, Windows `arm64`, and static musl Linux builds remain untested and need their own evidence.
- Evaluate code signing / Apple notarization / Windows signing certificates for standalone executables once release cadence justifies the maintenance overhead.
- Maintain release notes, compatibility policy and explicit migration decisions for commands, JSON and persisted state.
- Consider other slicers and optional orchestration while keeping the LAN client independently usable.

A stable release requires reproducible onboarding, a supported installation path, a full validated print cycle, recovery from uncertainty and maintained compatibility/migration documentation. Version 0.8.0 does not claim those stable-release guarantees.

## Distribution channels

| Channel | Current position | Remaining work |
| --- | --- | --- |
| GitHub `.deb` downloads | Gated build and acceptance on Debian 13 / Ubuntu 24.04; versioned assets include `SHA256SUMS` | Verify each public release and maintain install/upgrade/removal guidance |
| Python archives / PyPI | Canonical Python package, wheel/sdist content checks and independent installation are implemented on Linux (`amd64`), macOS (`arm64`), and Windows (`amd64`) | Verify registry ownership and configure publishing before documenting registry installation as available |
| mise | Possible consumer of a future published Python package | Validate the supported backend, prerequisites and commands before recommending installation |
| Homebrew | Future channel (not yet published; macOS `arm64` offline CI and live read-only LAN verification complete) | Maintain a formula, isolated runtime, installation checks and release updates |
| winget | Future channel (not yet published; Windows `amd64` offline CI source/wheel and standalone `.zip` validation complete) | Maintain manifest and update checks once tagged standalone Windows binaries are published |
| Hosted apt repository | Future channel, separate from downloadable `.deb` assets | Repository signing, index hosting and update/recovery procedures |
| Standalone executable | Implemented and offline-CI gated for Linux (`amd64`/`arm64` in `debian:12` / Python-free `debian:12-slim`), macOS (`arm64`/`x86_64`), and Windows (`amd64`) with unified `SHA256SUMS` (unsigned; attached starting with `0.8.0`) | Verify each tagged release, track `macos-15-intel` November 2027 runner retirement, and consider code signing / notarization |

Keep one authoritative version and the existing Python implementation. Additional channels do not require rewriting the application. Installation must preserve private state and never initiate a printer action; updates should use the selected package manager rather than a competing self-updater.

## Open questions

- Which initial factory-reset / first-boot setup steps require Anycubic services, an account, or physical confirmation before LAN mode can be enabled?
- Which additional file-management and lifecycle operations do future firmware versions expose reliably?
- How should intentional reprints be represented without weakening durable attempt protection?
- Which additional platforms and firmware versions can be maintained and physically qualified?
- When does an additional distribution channel justify its ongoing maintenance?

Keep the README focused on available behavior and qualified limits. Use implementation changes for new capabilities; update this roadmap as evidence resolves these questions.
