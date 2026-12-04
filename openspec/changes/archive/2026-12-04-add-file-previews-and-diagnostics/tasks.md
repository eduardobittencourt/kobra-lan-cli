# Tasks

## 1. Centralized preview qualification and shared PNG/output safety helpers

- [x] 1.1 Add `preview_hardware_validated`, `preview_validated_firmwares` (`{"2.0.2.8"}` on `KOBRA_X`), and `is_preview_hardware_validated(model_id, firmware)` in `kobra_lan/qualification.py`, and verify with unit tests in `tests/test_qualification.py` covering `2.0.2.8` (`True`), `2.0.2.2` (`False`), and unqualified models/firmwares (`False`).
- [x] 1.2 Expose or share pure-Python PNG structural validation and atomic no-symlink `.png` output writing helpers from `kobra_lan/camera.py` without changing existing `camera snapshot` error classes or behavior, and verify existing `tests/test_camera.py` passes unchanged.

## 2. Stored and active file preview extraction (`files preview` and `files info`)

- [x] 2.1 Implement `kobra_lan/previews.py` for read-only `file_preview(config, *, filename=None, active=False, kind="preview", output_path, overwrite=False)` over one pinned MQTT session (`info` qualification check + `file / fileDetails`), validating `--output` (`.png` suffix, real non-symlink parent, refuse existing without `--overwrite`) before network access, decoding bounded base64 (`png_image` with fallback to `thumbnail` for `preview`; strict `thumbnail` for `thumbnail`), validating PNG structure in pure Python, writing atomically, and returning sanitized metadata with `hardware_preview_validated`; verify with comprehensive unit tests in `tests/test_previews.py` (named, `--active`, idle refusal, preview fallback, strict thumbnail, empty/corrupt/oversized payloads, symlink/existing-file refusal, qualification rejection).
- [x] 2.2 Extend `safe_file_details()` in `kobra_lan/printer.py` to include additive non-binary `previews: {"preview_present": bool, "thumbnail_present": bool}` without leaking raw base64, and verify in `tests/test_printer.py`.
- [x] 2.3 Wire `files preview [name] --output PATH [--kind preview|thumbnail] [--active] [--overwrite]` into `kobra_lan/cli.py` (enforcing mutual exclusivity of `name` and `--active`, safe contextual exit-2 guidance, text and `--json` v1 rendering) and offline `bash`/`zsh`/`fish` completions via canonical parser metadata; verify in `tests/test_cli.py` and `tests/test_completions.py`.
- [x] 2.4 Document `files preview` and `files info` preview presence metadata in `docs/usage.md`, `docs/compatibility.md`, `README.md`, `ROADMAP.md`, and `debian/kobra-lan.1`, and verify with `tests/test_debian_docs.py`.

## 3. Storage and Wi-Fi diagnostic telemetry (`status`, `print watch`, and `jobs info`)

- [x] 3.1 Add `sanitize_storage(data)` (`total_mb`, `used_mb`) and `sanitize_network(data)` (`wifi_signal_dbm` in `-120..0`) in `kobra_lan/printer.py` and include additive `storage` and `network` blocks in `snapshot(config)` (populated when present in `info`, degraded cleanly to `None` fields when omitted without extra queries or `--state-dir` access); verify in `tests/test_printer.py` and `tests/test_cli.py` (including hostile/boolean/out-of-range inputs).
- [x] 3.2 Add an optional read-only non-retained push-message observer hook (`on_message`) to `MQTT.query()` in `kobra_lan/mqtt.py` that passes non-retained JSON `(topic, payload)` packets without affecting query correlation, freshness, or retained-packet rejection; verify in `tests/test_mqtt.py`.
- [x] 3.3 Update `WatchProgress` and `observe()` in `kobra_lan/watch.py` to passively capture validated `storage` and `network` diagnostics from unsolicited non-retained `print/report` and `buried/report` (or `buried`) push messages (and `info` if present), surface them in `print watch`'s final `telemetry` summary without altering outcome honesty, and persist an optional sanitized `diagnostics` block in saved `obs-*.json` files when observed; verify in `tests/test_watch.py`.
- [x] 3.4 Update `kobra_lan/jobs.py` to validate and expose optional persisted `diagnostics` (`storage`, `network`) on `jobs info <observation-id>` while keeping legacy observations without `diagnostics` valid and byte-for-byte untouched and flagging malformed `diagnostics` as incomplete/unreadable; verify in `tests/test_jobs.py`.
- [x] 3.5 Document the push-only `storage`/`wifi_signal` firmware boundary (idle `status` vs `print watch` capture and `jobs info` offline inspection) and 2026-12-04 FW `2.0.2.8` probe evidence in `docs/usage.md`, `docs/compatibility.md`, `README.md`, `ROADMAP.md`, `CHANGELOG.md`, and `debian/kobra-lan.1`.

## 4. Packaging allowlists, probes, and offline integration gates

- [x] 4.1 Synchronize module allowlists (`"previews"`) and installed CLI/completion probes in `scripts/check_python.py`, `scripts/build_deb.py`, `scripts/probe_completions.py`, and `scripts/accept_deb.py`, and verify with `tests/test_release.py` and `tests/test_package_dependencies.py`.
- [x] 4.2 Run full offline verification gates (`uv run --locked python -m unittest discover -s tests -v`, `uv run --locked ruff check kobra_lan scripts tests`, `sh -n kobra-lan`, and `./kobra-lan files preview --help`) and confirm zero errors or regressions.

## Workflow follow-up

- Run live read-only verification of `files preview` (named, `--kind thumbnail`, and `--active` if printing) and `status` on Kobra X model `20030` / firmware `2.0.2.8` after implementation if authorized by the operator.
- Archive the change with `openspec archive` once implementation and review requirements are satisfied.
