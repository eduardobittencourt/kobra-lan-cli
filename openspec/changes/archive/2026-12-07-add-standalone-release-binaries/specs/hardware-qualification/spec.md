# Spec Delta

## MODIFIED Requirements

### Requirement: Published and packaged compatibility matrix
The project SHALL maintain `docs/compatibility.md` separating implemented, offline-validated, and hardware-observed evidence across models, firmwares, slicers, topologies, slots, materials, preparation flags, operations, and host platforms, checked in packaging. Documentation and `.github/ISSUE_TEMPLATE/compatibility.yml` SHALL list the sanitized read-only `--json` commands (`doctor`, `status`, `slots list`, `files info`) for community hardware reports without network telemetry.

#### Scenario: Compatibility matrix distinguishes evidence tiers
- **WHEN** an operator reads `docs/compatibility.md`
- **THEN** every row (including `experimental_readonly` LAN-family models `20024`–`20029`, onboard/external ACE/no-box `slots list`, `files preview`, `files info` preview flags, push-only `storage`/`wifi_signal` boundaries across idle `status` vs `print watch`/`jobs info`, `light status|on|off`, camera commands, and host platform / standalone binary rows for `linux_amd64`, `linux_arm64`, `macos_arm64`, `macos_x86_64`, and `windows_amd64`) separates implementation status, offline test coverage, and live hardware evidence without inferring support for untested operations or claiming idle on-demand storage/Wi-Fi queries where firmware does not expose them

#### Scenario: New module and documentation stay synchronized with packaging allowlists
- **WHEN** Python sdist/wheel and Debian package allowlist checks inspect the repository and built archives
- **THEN** all shipped modules (including `kobra_lan/fs.py`, `kobra_lan/previews.py`, and `kobra_lan/light.py`) and `docs/compatibility.md` remain synchronized with the allowlists and all relative Markdown links resolve within shipped documentation

#### Scenario: Compatibility issue template guides sanitized read-only evidence collection
- **WHEN** an owner of an experimental LAN-family model consults `docs/compatibility.md` or `.github/ISSUE_TEMPLATE/compatibility.yml`
- **THEN** the guidance names the read-only `--json` commands (`doctor`, `status`, `slots list`, `files info`), instructs never to attach credentials, PEMs, configs, or raw receipts, and confirms the CLI sends no automatic telemetry
