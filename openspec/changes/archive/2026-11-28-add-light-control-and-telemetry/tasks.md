# Tasks

## 1. Qualification and Wire Protocol Support

- [x] 1.1 Add `light_hardware_validated: bool = False` to `PrinterQualification` and `is_light_hardware_validated(model_id, firmware)` in `kobra_lan/qualification.py`, add unit tests in `tests/test_qualification.py`, and verify with `uv run --locked python -m unittest tests/test_qualification.py -v`
- [x] 1.2 Confirm the exact Kobra X firmware `2.0.2.2` MQTT wire `action` for chamber LED writes (and whether any dedicated read-only storage/Wi-Fi MQTT topic exists without failing idle queries), implement single-shot non-replaying `MQTT.set_light_once()` in `kobra_lan/mqtt.py` with strict ACK validation, add synthetic transport unit tests in `tests/test_mqtt.py`, and verify with `uv run --locked python -m unittest tests/test_mqtt.py -v`

## 2. Chamber Light Control (`light status|on|off`)

- [x] 2.1 Implement `kobra_lan/light.py` with read-only `light_status(config)` (`info` qualification + `light / query`) and reversible single-shot `set_light(config, target_state, state_dir)` (shared `.device.lock`, fresh qualification, pre-flight no-op detection `light_already_on`/`light_already_off`, single-shot publish, bounded post-ACK `light / query` confirmation, `light_acknowledged_unconfirmed`, and typed post-publish uncertainty preserving partial evidence); verify all paths with new offline tests in `tests/test_light.py` via `uv run --locked python -m unittest tests/test_light.py -v`
- [x] 2.2 Wire `light status|on|off` (without requiring `--execute`, with bare `light` exiting 2 and contextual help) into `kobra_lan/cli.py` and offline completions (`bash`/`zsh`/`fish`), update `tests/test_cli.py` and `tests/test_completions.py`, and verify with `uv run --locked python -m unittest tests/test_cli.py tests/test_completions.py -v`
- [x] 2.3 Synchronize packaging module allowlists and probes for `kobra_lan/light.py` (`scripts/check_python.py`, `scripts/build_deb.py`, `scripts/probe_completions.py`, `scripts/accept_deb.py`), document `light status|on|off` in `docs/usage.md`, `docs/compatibility.md`, `README.md`, `ROADMAP.md`, and `debian/kobra-lan.1`, and verify allowlist/packaging unit tests pass via `uv run --locked python -m unittest discover -s tests -p "test_*packag*.py" -v`

## 3. Enriched Telemetry in `status`, `slots list`, and `print watch`

- [x] 3.1 Enrich `kobra_lan/printer.py` (`snapshot()` and `sanitized()`) with additive allowlisted telemetry (`fans`, `print_speed`, active-job `remain_time`/`print_time`/`supplies_usage`, graceful-fallback `light` and `peripherals` excluding raw paths/URLs/credentials, plus verified optional system/storage/network fields if confirmed in 1.2), add offline unit tests covering active, idle, degraded-fallback, and hostile-input cases in `tests/test_cli.py` (or `tests/test_printer.py`), document the enriched `status` fields in `docs/usage.md` and `docs/compatibility.md`, and verify with `uv run --locked python -m unittest tests/test_cli.py -v`
- [x] 3.2 Enrich `kobra_lan/filaments.py` (`parse_onboard_box` / `list_slots`) with additive box-level (`loaded_slot`, `box_status`) and per-slot (`remaining_pct`, `weight_g`, sanitized `sku`) metadata from `multiColorBox / getInfo`, add unit tests for normal, unloaded (`-1`), and hostile/out-of-range fields in `tests/test_filaments.py`, update `docs/usage.md` and `docs/compatibility.md`, and verify with `uv run --locked python -m unittest tests/test_filaments.py -v`
- [x] 3.3 Enrich `kobra_lan/watch.py` (`_format_progress_line()` and `WatchProgress`) to emit compact sanitized fan speed and print speed mode on deduplicated `stderr` progress lines (still suppressed by `--quiet`) and include a sanitized `telemetry` summary in final/partial `print watch` results while keeping persisted observations backward-compatible with `jobs list|info`, add tests in `tests/test_watch.py` and `tests/test_jobs.py`, update `docs/usage.md`, and verify with `uv run --locked python -m unittest tests/test_watch.py tests/test_jobs.py -v`

## 4. Firmware 2.0.2.8 Qualification, Live Verification, and Integration Validation

- [x] 4.1 Run the full offline validation gate (`uv run --locked python -m unittest discover -s tests -v`, `uv run --locked ruff check kobra_lan scripts tests`, and `sh -n kobra-lan`) and confirm all tests, lint checks, shell syntax checks, and documentation links pass cleanly
- [x] 4.2 Qualify Kobra X model `20030` firmware `2.0.2.8` alongside `2.0.2.2` with per-firmware hardware-validation sets in `kobra_lan/qualification.py` (never inferring `2.0.2.2` hardware flags onto `2.0.2.8`), run authorized live verification on Kobra X FW `2.0.2.8` (`doctor`, `status`, `slots list`, `light status|on|off`, `camera status|pipe|snapshot`, `files list`, idle `print watch`), record sanitized evidence in `docs/usage.md` and `docs/compatibility.md`, update unit tests, and re-run the full offline validation gate

## Workflow follow-up

- Archive the change once review and verification are satisfied; qualify mutating print/file operations (`print start|pause|resume|cancel`, `files delete`) and SSDP `printer discover` on firmware `2.0.2.8` in a separate authorized hardware session when appropriate.
