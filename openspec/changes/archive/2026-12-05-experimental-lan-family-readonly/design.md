# Design

## Context

See `proposal.md` for motivation and scope. Currently:
- `kobra_lan/qualification.py` holds a single `QUALIFIED_PRINTERS` mapping containing only `KOBRA_X` (`model_id=20030`, firmwares `2.0.2.2` and `2.0.2.8`, onboard 4-slot box `id=-1`, `gcode_model_marker=b"; printer_model = Anycubic Kobra X"`).
- `kobra_lan/config.py`, `provisioning.py`, `pairing.py`, `profiles.py`, `diagnostics.py`, `filaments.py`, `light.py`, `camera.py`, `previews.py`, `watch.py`, `control.py`, `delete_file.py`, `upload.py`, and `start.py` all gate on `qualification_for_model_id` / `info_compatibility_issue`.
- `kobra_lan/mqtt.py` already parameterizes topics using `cfg.type_id` and `cfg.printer_id`, and `kobra_lan/printer.py` already degrades optional telemetry fields (`fans`, `print_speed`, `light`, `peripherals`, `storage`, `network`) to `null`/`unknown` cleanly.
- `kobra_lan/filaments.py` currently requires exactly one box with `id == -1` and 4 slots (`0..3`), and `kobra_lan/light.py` hardcodes `CHAMBER_LIGHT_TYPE = 3`.
- Official AnycubicSlicerNext profiles confirm the exact canonical model names for the LAN-mode family (`Anycubic Kobra 3`, `Anycubic Kobra S1`, `Anycubic Kobra 3 Max`, `Anycubic Kobra 3 V2`, `Anycubic Kobra 4`, `Anycubic Kobra S1 Max`, `Anycubic Kobra X`), matching LAN `modelId` codes `20024`–`20030`.

## Goals / Non-Goals

**Goals:**
- Keep `qualified` Kobra X (`20030`) behavior, JSON contracts, TLS pinning, and safety checks 100% unchanged and backward compatible with existing `config.json` and `profiles.json` files.
- Provide a narrow, explicit `experimental_readonly` tier limited to known LAN-mode FDM family models (`20024`–`20029`) with fail-closed validation and zero physical/printer mutation surface.
- Generalize read-only `slots list` to cleanly represent onboard (`id == -1`), single-spool/no-box (`none`), and external ACE (`id >= 0`, single or chained) topologies without breaking Kobra X onboard output or relaxing `print plan` / `print start` restrictions.
- Enable owners of Kobra 3 / S1 / 4 printers to run sanitized `--json` commands (`doctor`, `status`, `slots list`, `files info`) and open `.github/ISSUE_TEMPLATE/compatibility.yml` reports without adding any network telemetry.

**Non-Goals:**
- Enabling any mutating operation (`light on|off`, `files upload`, `files delete`, `print plan`, `print start`, `print pause|resume|cancel`, or camera `video/startCapture`/`stopCapture`) on `experimental_readonly` profiles.
- Supporting arbitrary unknown `modelId` values outside `20024`–`20030`, older cloud-only Kobra 2 Pro/Plus/Max models, Marlin-only printers, or Photon resin printers.
- Adding RTSP camera transport (camera capture remains strictly local HTTP-FLV on port `18088`), external ACE drying controls, or network telemetry/analytics.
- Adding new Python modules or runtime dependencies (keep packaging module allowlists untouched).

## Decisions

### 1. Bounded two-tier registry (`qualified` vs `experimental_readonly`) instead of a generic bypass flag
- **Decision**: Define two explicit tier constants (`QUALIFICATION_TIER_QUALIFIED = "qualified"`, `QUALIFICATION_TIER_EXPERIMENTAL_READONLY = "experimental_readonly"`) and a separate immutable mapping `EXPERIMENTAL_LAN_PRINTERS` in `kobra_lan/qualification.py` covering only `20024` (`Anycubic Kobra 3`), `20025` (`Anycubic Kobra S1`), `20026` (`Anycubic Kobra 3 Max`), `20027` (`Anycubic Kobra 3 V2`), `20028` (`Anycubic Kobra 4`), and `20029` (`Anycubic Kobra S1 Max`). Add `ALL_KNOWN_LAN_PRINTERS` for discovery/lookup while keeping `QUALIFIED_PRINTERS` strictly Kobra X (`20030`).
- **Rationale**: A bounded catalog preserves strict model-name/model-ID consistency checks (`info_compatibility_issue` still rejects mismatched `model`, `modelId`/`modeId`, or `deviceId`) while preventing accidental acceptance of unrelated Anycubic devices (such as Photon resin or legacy models). Keeping `QUALIFIED_PRINTERS` separate ensures every `is_*_hardware_validated()` predicate naturally returns `False` for experimental models.
- **Alternative considered**: A global `--allow-unqualified` runtime flag accepting any integer `modelId` and any command. Rejected because it weakens fail-closed guarantees, blurs read-only vs mutating risk, and makes accidental physical commands too easy on untested hardware.

### 2. Opt-in `--experimental-model` at pairing time, persisted in `config.json` and `profiles.json`
- **Decision**: Add `qualification_tier: str = "qualified"` to `Config` (defaulting to `"qualified"` when omitted in existing `config.json` files) and optional `qualification_tier` metadata in `profiles.json`. `Config.validate()` enforces exact tier-to-model matching: `"qualified"` requires `model_id in QUALIFIED_PRINTERS`; `"experimental_readonly"` requires `model_id in EXPERIMENTAL_LAN_PRINTERS`. `printer pair --experimental-model` enables provisioning of `20024`–`20029`, prints an explicit experimental read-only notice during interactive TLS trust confirmation, and refuses Kobra X (`20030`) with `--experimental-model` so qualified hardware is never silently downgraded.
- **Rationale**: Recording the tier in the profile makes experimental status explicit, persistent, visible in `printer list` / `printer info` / `doctor`, and impossible to confuse with a qualified profile without forcing users to re-type an unsafe flag on every read-only `status` call.
- **Alternative considered**: Passing `--experimental-model` on every operational command without persisting it. Rejected because `Config.load()` and `profiles.py` already enforce model/firmware validation at load time, and repeating an override flag on every command encourages muscle-memory bypassing.

### 3. Centralized read-only compatibility & mutation gate
- **Decision**:
  - Extend `info_compatibility_issue(model_id, printer_id, info, *, tier=QUALIFICATION_TIER_QUALIFIED)` so `qualified` checks exact `profile.firmware_versions`, while `experimental_readonly` validates exact `profile.model_name` (and any supplied `modelId`/`modeId`/`deviceId`) plus a valid non-empty printable ASCII firmware string (`1..80` chars) and valid state (`1..80` chars).
  - Add a shared helper `require_qualified_tier(config, operation)` called at the entry of every mutating command (`light on|off`, `files upload`, `files delete`, `print plan`, `print start`, `print pause|resume|cancel`) before acquiring device locks or opening network sockets, raising `ProtocolError` (exit `2`).
  - In `camera.py`, force `allow_start_capture = False` whenever `config.qualification_tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY` (regardless of `--no-start-capture`), returning a clear exit `3` diagnostic if direct FLV read fails rather than emitting `video/startCapture` / `video/stopCapture`.
  - In `diagnostics.py`, include `qualification_tier` in `target` and pass stage `compatibility` on healthy `experimental_readonly` targets with an explicit message disclosing experimental read-only mode (never claiming qualified hardware support).
- **Rationale**: Enforcing mutation blocking before locks/sockets guarantees zero side effects on `experimental_readonly` profiles and keeps every command's fail-closed behavior uniform across text and JSON modes.

### 4. Model-configured chamber light channel (`chamber_light_type`)
- **Decision**: Add `chamber_light_type: int | None` to `PrinterQualification` (`3` for Kobra X; `1` for Kobra 3 / 3 Max / 3 V2 / S1 / S1 Max / 4). Update `parse_light_report(data, *, preferred_type=3, allow_single_fallback=False)` so:
  - Qualified Kobra X selects strictly `type == 3` (unchanged).
  - `experimental_readonly` selects `preferred_type` first, and if absent while `lights` contains exactly one valid light entry, surfaces that entry read-only (with its actual `light_type`) so community `light status --json` reports reveal the exact `type` ID used by each firmware!
- **Rationale**: Community reverse-engineering indicates Kobra 3 and Kobra S1 typically use `type: 1` for chamber/work lights, but some variants may use another channel. A single-entry read-only fallback avoids false `present: false` while remaining completely safe because `light on|off` is blocked on experimental profiles.

### 5. Generalized read-only `slots list` (`onboard`, `none`, `external_ace`) with Kobra X compatibility
- **Decision**: Keep `parse_onboard_box()` unchanged for `print plan` / `print start` (strictly requiring Kobra X onboard `id == -1`, 4 slots). Add `parse_filament_boxes(boxes, *, model_id, tier)` for read-only `slots list`:
  - **Empty / absent (`boxes == []` or `boxes is None` when `peripherie` confirms `multiColorBox == 0`)**: return `box_kind: "none"`, `box_id: null`, `slot_count: 0`, `loaded_count: 0`, `loaded_slot: null`, `box_status: null`, `slots: []`, `boxes: []`.
  - **Onboard Kobra X (`len == 1`, `id == -1`, 4 slots `0..3`)**: preserve all existing top-level keys (`box_id: -1`, `box_kind: "onboard"`, `slot_count: 4`, `loaded_count`, `loaded_slot`, `box_status`, `slots`) and add an additive `boxes: [...]` entry. `available_for_start` remains `True` only for loaded qualified onboard slots with valid material and color.
  - **External ACE (`1..N` boxes, unique non-negative integer `id >= 0`, each with 4 unique slot indices `0..3`)**: sort boxes by `id`; sanitize optional per-box scalars (`temp_c` from `temp` in `-50..120`, `humidity_pct` from `humidity` in `0..100`, `dry_status` from `dry_status` int); return `box_kind: "external_ace"`, `box_id` (the single box ID if `len == 1`, else `null`), aggregate `slot_count` / `loaded_count`, `loaded_slot` (single-box 1-based slot if `len == 1`, else `null`), `box_status` (single-box status if `len == 1`, else `null`), per-box `boxes` list, and flattened `slots` (each including `box_id`, `slot`, `ams_index`, and `available_for_start: false`).
  - **Mixed or malformed** (negative `id < -1`, duplicate `box_id`, mixing `id == -1` with `id >= 0` if unsupported—actually fail closed on malformed indices/counts or duplicate box IDs; if a Kobra X ever reports `id == -1` alongside `id >= 0`, reject as unsupported mixed topology until observed live, or handle cleanly—fail-closed is safest until observed).
  - In `list_slots(config)`: query `info`, then `multiColorBox / getInfo`; if `multiColorBox / getInfo` is rejected or returns an empty/missing `multi_color_box` list, query `peripherie` on the same MQTT session and treat `multiColorBox == 0` as `box_kind: "none"` (still failing closed with exit `2` if `peripherie` claims `multiColorBox == 1` while box data is malformed).
- **Rationale**: Single-spool Kobra 3 / S1 printers without an ACE unit may either return `multi_color_box: []` or reject `multiColorBox / getInfo` while reporting `peripherie.multiColorBox == 0`. Checking `peripherie` on empty/rejected box query handles both stock firmware behaviors cleanly without fabricating data, while preserving exact Kobra X onboard JSON compatibility.

### 6. Proactive community compatibility evidence (zero telemetry)
- **Decision**: Do not add any network telemetry or analytics. Update `.github/ISSUE_TEMPLATE/compatibility.yml` and `docs/compatibility.md` with copy-pasteable read-only `--json` commands (`doctor`, `status`, `slots list`, `files info`) and explicit instructions never to share credentials, PEMs, configs, or raw receipts.
- **Rationale**: Aligns with the project's offline/LAN-first security posture and gives owners a transparent, auditable way to contribute real Kobra 3 / S1 / 4 payloads that can later become offline test fixtures and hardware qualification evidence.

## Risks / Trade-offs

- **[Firmware-specific `model` string variations across Kobra 3/S1/4 firmwares]** → Some firmwares might report minor naming variants (e.g., `"Anycubic Kobra S1 Combo"` vs `"Anycubic Kobra S1"`). Mitigation: initialize `model_name` from official AnycubicSlicerNext machine profiles (`Anycubic Kobra 3`, `Anycubic Kobra S1`, `Anycubic Kobra 3 Max`, `Anycubic Kobra 3 V2`, `Anycubic Kobra 4`, `Anycubic Kobra S1 Max`) and fail closed with a clear diagnostic so community compatibility reports reveal any exact firmware string alias before widening matching.
- **[Unobserved `multiColorBox / getInfo` schema quirks on K3 firmware]** → External ACE payloads might include extra fields or omit `loaded_slot`/`status`. Mitigation: allowlist only validated scalar fields, coerce invalid optional fields (`temp`, `humidity`, `consumables_percent`, `weight`, `sku`) to `null`, and fail closed with exit `2` on structurally malformed box/slot arrays.
- **[Additional `cli_output.py` qualification banner clarity]** → The global `QUALIFICATION` footer currently names only Kobra X. Mitigation: keep the existing `QUALIFICATION` string intact for backward compatibility with existing tests/parsers, and surface explicit `qualification_tier: "experimental_readonly"` in profile, `doctor`, and read-only command outputs where relevant so experimental sessions are unmistakable.
- **[No physical Kobra 3 / S1 / 4 hardware on the bench]** → Wire behavior on `20024`–`20029` is verified offline with synthetic fixtures only. Mitigation: keep every `hardware_*_validated` flag `False` and block every mutating command on `experimental_readonly` profiles until real hardware observations are recorded.

## Migration Plan

- **Backwards compatibility**: Existing Kobra X `config.json` and `profiles.json` files without `qualification_tier` automatically load as `"qualified"`. No user migration or re-pairing is needed.
- **Packaging**: No new Python modules or third-party dependencies are added, so `pyproject.toml`, `debian/`, and packaging allowlists remain synchronized.
- **Rollback**: Reverting this change restores qualified-only pairing, but not registry compatibility. After this version registers any profile (including Kobra X), the previous reader rejects the entire registry because of the new `qualification_tier` entry key, so all named profiles fail to load. Review the state-format compatibility process in `docs/releases.md` before rolling back.
