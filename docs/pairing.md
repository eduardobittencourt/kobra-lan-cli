# LAN pairing and private configuration

## Fresh-install onboarding walkthrough

Follow this sequence from a fresh installation to a verified status query on a
trusted local network. The examples use the source-checkout launcher; after
package installation, use `kobra-lan` in place of `./kobra-lan`.

1. **Enable LAN mode on the printer panel**:
   - Connect the Kobra X to your local network and enable **LAN Mode** on the
     printer's touchscreen (`Settings` → `Cloud` / `Network` → `LAN Mode` on
     stock firmware `2.0.2.2`). Confirm the printer is reachable on TCP `18910`
     (HTTP) and TCP `9883` (MQTT/TLS), and note its IPv4 address on the panel.
   - **Unverified factory-reset / first-boot boundary**: Once LAN mode is
     enabled, `kobra-lan` operates completely cloud-free without Anycubic Slicer
     Next, Home Assistant, or KX-Bridge. However, whether a factory-new or
     post-factory-reset Kobra X requires an Anycubic account or cloud step in
     its initial first-boot wizard before LAN mode can be enabled has **not**
     been tested via destructive factory reset on hardware. Do not infer
     cloud-free initial unboxing from cloud-independent runtime operation.

2. **Locate the printer (`printer discover` or panel IPv4)**:
   - On the same local subnet, run strictly read-only SSDP multicast discovery:

     ```sh
     ./kobra-lan printer discover
     # Optional listen window (1..15 seconds, default 5) or explicit local IPv4 interface:
     ./kobra-lan printer discover --timeout 5 --interface 192.0.2.5
     ```

   - `printer discover` sends bounded UDP multicast `M-SEARCH` probes to
     `239.255.255.250:1900` (`ST: ac:3dprinter:fdm`) and validates replies
     against the UDP sender IPv4 address. It never contacts HTTP `18910` or
     MQTT `9883`, never reads or writes profiles or operational state, never
     auto-pairs, omits raw `LOCATION` URLs and cloud binding codes (`cn`), and
     rejects global `--config` and `--printer` selectors with exit `2`.
   - **Discovery trust and topology limits**: SSDP advertisements are
     **unauthenticated LAN broadcasts** (`unauthenticated: true`) and do **not**
     report firmware version (`firmware_verified: false`). Each candidate
     reports both `qualified_model` (`true` only for Kobra X `20030`) and
     `known_lan_family` (`true` for known Anycubic LAN-mode FDM models
     `20024`–`20030`, `false` otherwise). Unqualified models show
     `qualified_model: false` so you can see why default pairing rejects them
     and whether opt-in `--experimental-model` read-only pairing applies.
     Multicast discovery works only within the same local network
     segment; across routed VLANs, Wi-Fi client isolation, VPNs, firewalls
     blocking UDP `1900`, or multi-homed hosts whose default route points
     elsewhere (without `--interface IPv4`), discovery exits `0` with an empty
     `printers` list. In those topologies, use the printer's IPv4 address from
     the panel directly in step 3.

3. **Pair into a new named profile with explicit TLS fingerprint consent**:

   ```sh
   ./kobra-lan printer pair --name bench --default --host 192.0.2.10
   ```

   Review the observed server SHA-256 fingerprint on stderr and enter `y` or
   `yes` (or supply `--trust-sha256 EXPECTED_SHA256` obtained via a trusted
   path for unattended setup).

4. **Verify health and read live status**:

   ```sh
   ./kobra-lan doctor
   ./kobra-lan status
   ```

   `doctor` runs nine read-only checks (`configuration` through
   `compatibility`) and confirms Kobra X model `20030` / qualified firmware
   (`2.0.2.2`, `2.0.2.8`, or `2.0.3.0`)—or, for an `--experimental-model` profile,
   experimental read-only compatibility—before `status` queries live printer
   state.

### LAN onboarding and initial trust

Pairing targets a printer already in LAN mode at a known IPv4 address, reachable
on TCP 18910 (HTTP) and 9883 (MQTT/TLS). The local exchange uses `/info` and a
signed `/ctrl` request without HA, Slicer, or cloud requests. The HTTP exchange
is unauthenticated: its token, signature and encrypted credential bundle do not
prove the printer's identity against an active network attacker. Provision only
on a trusted network: a fingerprint obtained through an independent trusted path
protects the later MQTT connection, but does not authenticate or protect the HTTP
provisioning exchange or its credentials. Enabling LAN mode, account setup and resets are separate from this
command; no claims are made about their internet requirements.

The examples use the source-checkout launcher. After package installation, use
`kobra-lan` in place of `./kobra-lan`.

Interactive first use (prompts and fingerprint are shown on stderr):

```sh
./kobra-lan printer pair --name bench --default --host 192.0.2.10
./kobra-lan status
```

Unattended setup requires a fingerprint obtained through a trusted path. Replace
`EXPECTED_SHA256` with its 64 hexadecimal digits; there is no `--yes` bypass:

```sh
./kobra-lan printer pair --name bench --default --host 192.0.2.10 --trust-sha256 EXPECTED_SHA256
```

Every pairing requires a new local `--name`; `--config` and `--printer` are
access selectors and are rejected for pairing. To create an independent profile,
use another unused name. Existing names or destinations fail with exit 2 before
network access. The first profile is selected only when `--default` is explicit;
otherwise use `--printer NAME` or `printer use NAME` before network operations.

Default qualification is limited to Kobra X model 20030 / firmware 2.0.2.2, 2.0.2.8, and 2.0.3.0.
Pairing observes TLS using the provisioned client certificate, then requires
explicit acceptance of the observed server SHA-256 fingerprint. Only `y` or
`yes` accepts interactively; empty input, EOF or noninteractive input refuses.
Unattended setup requires an exact `--trust-sha256` value of 64 hexadecimal
digits. Malformed or mismatched pins fail and never fall back to a prompt.

### Experimental read-only pairing (`--experimental-model`)

Owners of other known Anycubic LAN-mode FDM family models—Kobra 3 (`20024`),
Kobra S1 (`20025`), Kobra 3 Max (`20026`), Kobra 3 V2 (`20027`), Kobra 4
(`20028`), and Kobra S1 Max (`20029`)—can opt in explicitly to an
`experimental_readonly` profile:

```sh
./kobra-lan printer pair --name kobra-s1 --host 192.0.2.25 --experimental-model
```

- **Default pairing stays unchanged**: Omitting `--experimental-model`
  continues to accept only qualified Kobra X (`20030`) hardware.
- **No accidental downgrade**: Passing `--experimental-model` against Kobra X
  (`20030`) is rejected with exit `2` so qualified hardware is never downgraded;
  unknown model IDs outside `20024`–`20029` are also rejected with exit `2`.
- **Same trust and privacy rules**: TLS certificate pinning, interactive
  fingerprint consent (with an explicit `experimental_readonly` notice on
  stderr), `--trust-sha256`, `0600`/`0700` storage, and no-overwrite atomic
  publication remain unchanged.
- **Strict read-only boundary**: Profiles paired with `--experimental-model`
  record `qualification_tier: "experimental_readonly"` in `config.json` and
  `profiles.json` (surfaced by `printer list`, `printer info`, and `doctor`).
  Only read-only inspection commands (`doctor`, `status`, `slots list`,
  `light status`, `camera status`, direct read-only `camera snapshot`/`pipe`,
  `files list`/`info`/`preview`, `print watch`, and offline `jobs list`/`info`)
  are allowed; every mutating command (`light on`/`off`, `files upload`,
  `files delete`, `print plan`, `print start`, `print pause`/`resume`/`cancel`,
  and camera `video/startCapture`/`stopCapture` fallback) is blocked with exit
  `2` (or exit `3` when direct FLV camera read fails). See the
  [compatibility matrix](compatibility.md) for current evidence tiers and
  how to contribute sanitized `--json` observations.

The TLS handshake sends the client certificate, but never its private key.
MQTT username/password are sent only on a subsequent connection after the
accepted server fingerprint is checked again. A changed certificate fails.
Pairing only queries `info`, accepts either free or busy state, and requires
fresh supported identity/firmware before saving. It never uploads or controls
the printer. Keep the accepted pin for subsequent connections.

The selected config must be absent, including dangling symlinks. Pairing refuses
replacement before any network access; choose another unused `--name` for an independent
profile. Its parent must be a nonsymlink, user-owned directory with mode 0700.
Missing directories are created privately; existing shared directories are
refused without changing their permissions. Directory symlinks are refused.

Generated PEMs live in an unpredictable `.pair-<id>/` directory under the config
parent. Directories have mode 0700, files mode 0600. The complete config is
published atomically without replacement only after trust and status checks.
Handled failures remove unpublished secrets. If a persistence error leaves a
visible config, keep its referenced PEM directory: it may already be committed.

Remove registered access with `printer remove NAME` after confirmation.
A process kill may leave an unpublished `.pair-<id>/` directory; inspect it
privately and verify no config references it before manual cleanup. Never promote
`candidate.json` manually or repeat an uncertain provisioning exchange.

Pairing stores configuration in `~/.config/kobra-lan/profiles/<name>/config.json`, with file permissions 0600 and directory permissions 0700. Fields:

- `host`: printer LAN IPv4 address; `type_id`: `20030` for qualified Kobra X (or `20024`–`20029` for `experimental_readonly`); `printer_id`: device identity returned by LAN provisioning.
- `qualification_tier`: `"qualified"` (default when omitted in existing Kobra X configs) or `"experimental_readonly"`.
- `mqtt_username`, `mqtt_password`: per-device LAN credentials.
- `client_cert`, `client_key`: paths to private PEM files, with permissions 0600.
- `tls_sha256`: SHA-256 of the MQTT server's DER certificate, obtained through a trusted path.
- `mqtt_port`: 9883; `http_port`: 18910. Both are optional and use these defaults.

Use `printer pair` above to obtain credentials directly from the LAN-enabled printer, using a required local name. This project includes no third-party certificates/credentials. Do not commit configuration, keys, tokens, or receipts. Connections verify the TLS pin **before** sending the MQTT username/password; do not automatically update a mismatched pin. The operator must establish initial trust. This is certificate pinning rather than public CA validation.

The upload session token comes from `info/report`. URLs containing tokens are neither printed nor stored in receipts. The destination is restricted to the configured host/port and `/gcode_upload?s=...`. This implementation relies on community interoperability research, rather than an officially supported Anycubic SDK.


## Managed profile storage and recovery

Named profiles use `~/.config/kobra-lan/profiles.json` (registry version 1) and
`~/.config/kobra-lan/profiles/<name>/config.json`. Names match
`[a-z][a-z0-9-]{0,47}`. Each config references
pairing material in its private `.pair-<id>/` directory. Managed directories must
be owned by the current user with mode 0700; files use 0600. Symlink components
and existing destinations are rejected. The registry records destinations and
owned filenames, never passwords or PEM contents.

A bounded advisory lock serializes writers. Deletion requires an exclusive
lease. Most managed consumers hold a shared lease for their entire operation.
`print watch` holds the lease through pinned session establishment and continues
on that session after releasing it. A busy store fails locally. Index writes
fsync a private temporary file, atomically replace the index and fsync its parent.
A failure after replacement can mean the complete new index is already visible;
inspect the inventory before deciding what to do next. Unknown registry versions
fail closed and must be preserved for local review.

Publication commits a complete verified config first, its registration second,
and an optional default third. A complete config can therefore survive without
registration, or a registered profile can survive without becoming default.
Keep its PEMs and inspect the complete `config.json` locally; never automatically
adopt `candidate.json` or repeat provisioning to recover a local write failure.
An empty reserved directory after failed pairing also requires local inspection
before manual cleanup and a new pairing attempt. Existing files are never replaced.

## Select and inspect saved printers

```sh
kobra-lan printer list
kobra-lan printer info bancada
kobra-lan printer use bancada
kobra-lan --printer oficina status
kobra-lan --config "$HOME/.config/kobra-lan/profiles/bancada/config.json" status
```

These inventory, info and use operations are offline. Inventory reports an
unavailable entry if its local config is damaged; addresses are saved metadata,
not a reachability claim. Firmware is labeled last observed. `info` without a
name follows ordinary selection. Explicit `--printer` or `--config` overrides
the saved named default; both together are an error. With no registry or before
any default is selected, target-dependent commands refuse implicit selection.
A broken named default fails for that target without trying another profile.
Registration alone never selects a default. A null default
requires `printer use NAME` or an explicit selector on subsequent operations.

Global options precede the command. `printer list/use/remove` reject global
target selectors; `printer info NAME` rejects them when a positional name is
present. Local `gcode inspect` operations validate selector syntax but do not
require config or network access. Explicit `--config` can inspect a complete config deliberately, including an
unregistered publication; no config file is discovered automatically.

## Pair into a new named profile

```sh
kobra-lan printer pair --name bancada --host 192.0.2.10
kobra-lan printer pair --name oficina --host 192.0.2.11 --default
# Unattended pairing additionally requires --trust-sha256 with an exact trusted pin.
```

`--name` is required and reserves a new managed destination before provisioning.
Pairing rejects global `--config` and `--printer`. Omitting `--default` preserves
the existing named default or null, even on a fresh installation. No unnamed
pairing, automatic root-config selection, old-state conversion or migration is
supported. Existing managed access is never replaced. Trust consent,
exact fingerprint verification and qualified fresh status remain mandatory.

A local finalization error reports whether registration/default selection was
observed committed, unchanged or uncertain. Preserve complete configs and PEMs.
For an already registered profile, inspect `printer list` and `printer info NAME`,
then run `printer use NAME` to finish selection offline. For an unregistered
complete config, inspect via explicit `--config` without re-provisioning; preserve
its directory for manual review. There is no automatic orphan adoption command.

## Remove local managed access

```sh
kobra-lan printer remove bancada       # terminal preview and affirmative consent
kobra-lan printer remove bancada --yes # unattended local deletion consent
```

Removal never contacts a printer or revokes its credentials. Refusal, EOF and
nonterminal input without `--yes` leave files unchanged. Metadata is revalidated
after consent and an active managed consumer prevents exclusive removal. Global
target selectors and arbitrary config files are excluded from this command.

Removal commits registry detachment first. Removing the default persists
`default: null`, so an unqualified command refuses even when other profiles
exist. Use `printer use NAME`, `--printer NAME` or explicit `--config`.
Removing a nondefault profile preserves the selected default.

Only recorded, exclusively owned regular private files are cleanup candidates.
Known shared references, external material, symlinks and unexpected files remain.
The JSON receipt lists `deleted_files`, `preserved_files`, registration removal,
cleanup failure and `device_credentials_revoked: false`. A cleanup I/O failure
returns exit 3 with the receipt; a detached directory is an orphan requiring
local review. Repeated removal cannot reclaim arbitrary orphan files. A failed
index commit preserves files and reports whether detachment was observed.

Manually sharing managed PEM paths in arbitrary external configs is unsupported:
the CLI checks retained managed configs, but cannot discover every
external reference. Preserve and review ambiguous files manually. Local removal,
new names and re-pairing never delete upload receipts or start attempt markers;
identities remain based on `printer_id`, including with explicit `--state-dir`.
Never clear markers to retry an uncertain operation.

## Credential lifecycle, client limits, and non-destructive replacement

Static inspection of `AnycubicSlicerNext 1:2.0.0.6` on 2026-11-26 established
two firmware `2.0.2.2` credential-lifecycle boundaries:

- **No client-side credential revocation endpoint**: Although the decrypted
  `/ctrl` response schema includes an `accountDeleteUrl` field, the official
  LAN client never calls it when deleting a printer—it only closes local MQTT
  and removes local state. `kobra-lan printer remove` therefore deletes local
  files only (`device_credentials_revoked: false`) and does not send speculative
  revocation requests. To revoke previously issued device credentials on the
  printer, toggle or reset **LAN Mode** on the printer panel.
- **Printer LAN client limit (`code 19002`)**: Firmware `2.0.2.2` rejects
  `POST /ctrl` with integer `code: 19002` when the printer's LAN client
  connection limit is reached. `printer pair` fails with exit `2`
  (`validation_failed`) and a dedicated diagnostic without echoing raw payloads.
  Do not repeat blind pairing retries; toggle LAN mode on the printer panel to
  clear stale clients before pairing again.

When a printer's IPv4 address changes, its TLS certificate changes, or you need
fresh credentials, replace access **without overwriting an existing profile or
auto-updating a mismatched TLS pin**:

1. Pair into a fresh unused profile name on a trusted network and explicitly
   verify the TLS fingerprint:

   ```sh
   kobra-lan printer pair --name bench-v2 --host 192.0.2.20
   ```

2. Verify the new profile read-only while preserving your previous profile:

   ```sh
   kobra-lan --printer bench-v2 doctor
   kobra-lan --printer bench-v2 status
   ```

3. Switch the default selection once verified:

   ```sh
   kobra-lan printer use bench-v2
   ```

4. Remove the superseded local profile after confirming normal operation:

   ```sh
   kobra-lan printer remove bench
   ```

This workflow keeps your previous working profile intact if pairing fails,
never weakens TLS pin checking, and preserves all `printer_id`-scoped upload
receipts, start attempt markers, and watch observations across the transition.

## Diagnose without pairing again

Run `kobra-lan --printer bancada doctor` after saving access. See the
[diagnostic contract](usage.md#diagnose-a-selected-connection) for stage order,
12-second stage / 60-second total network limits and exits 0/2/3. A missing local
config or dependency prevents printer connections. TCP checks do not prove
protocol support. A separate five-second `GET /info` checks HTTP service health. Pin mismatches fail before MQTT credentials; preserve existing
trust and inspect locally. Doctor reads fresh status without provisioning or
requiring idle state and never repairs profile/default/receipt state.

## CLI presentation

Pairing and profile commands print readable text by default. Automation uses
root `--json`, before all commands and target options as desired:

```sh
kobra-lan --json printer list
kobra-lan --json --printer bench printer info
```

Results use the [version-1 output contract](usage.md#output-and-exit-contract).
Trust and removal prompts remain on stderr. JSON never confirms trust or removes profiles implicitly.
