# connection-diagnostics Specification

## Purpose

Help users identify configuration and connection failures through bounded read-only checks with actionable results that preserve credentials, trust and printer state.

## Requirements

### Requirement: Selected-target diagnosis
`doctor` SHALL use an explicit --config/--printer selector or saved named default, as operational commands do, without automatic root-config fallback. It SHALL report safe target metadata and local configuration/dependency checks even when later network checks cannot run. It SHALL NOT scan addresses or try another target.

#### Scenario: Missing config or dependency
- **WHEN** the selected config or a required runtime dependency is absent
- **THEN** doctor reports the failed local stage and a concrete next step, marks dependent checks skipped and opens no printer connection

### Requirement: Bounded staged checks
Doctor SHALL report configuration, dependencies, HTTP TCP reachability, bounded HTTP identity read, MQTT TCP reachability, pinned TLS, MQTT authentication, fresh status and compatibility as distinct stages. Each stage SHALL be `passed`, `failed` or `skipped`, with safe reason codes and next steps. Network stages SHALL have finite timeouts and SHALL NOT automatically retry.

#### Scenario: HTTP unavailable but MQTT usable
- **WHEN** the configured HTTP port refuses connections but MQTT is reachable
- **THEN** the HTTP stage fails while independent MQTT/status checks run, and the result explains that upload/provisioning connectivity is unavailable

#### Scenario: Stalled HTTP service with healthy MQTT
- **WHEN** TCP connects but GET /info times out within its five-second budget
- **THEN** `http_info` fails independently and pinned MQTT diagnosis continues within the shared deadline

#### Scenario: Clock estimate
- **WHEN** a fresh pinned status report arrives
- **THEN** doctor reports the estimated printer offset from the local query midpoint and the round trip in milliseconds without changing either clock

#### Scenario: MQTT timeout
- **WHEN** a MQTT connection attempt times out
- **THEN** doctor reports a network-stage failure within its documented timeout budget and skips dependent stages without replay or fallback

### Requirement: Pinned authenticated read-only verification
Doctor SHALL compare the server TLS fingerprint to the saved pin before sending MQTT credentials and require a fresh correlated status response. It SHALL NOT provision credentials, POST to HTTP endpoints, upload, control the printer, change trust, repair files or mutate profile and operational state.

#### Scenario: Changed certificate
- **WHEN** the observed server certificate differs from the saved pin
- **THEN** the TLS stage fails, MQTT credentials are not sent, authentication/status stages are skipped and the stored pin remains unchanged

#### Scenario: Rejected authentication or stale reports
- **WHEN** authentication is rejected or no fresh valid status response arrives
- **THEN** the appropriate authentication/status stage fails without re-pairing, accepting stale state or replaying a command

#### Scenario: Busy printer
- **WHEN** the selected printer is already printing and fresh status is available
- **THEN** doctor can succeed without requiring idle state or changing the ongoing job

### Requirement: Explicit compatibility results
Doctor SHALL report connectivity separately from `qualification_tier`. Fresh MQTT `info` SHALL confirm the paired model, valid state and firmware (allowlisted for `qualified`, printable ASCII for `experimental_readonly`). Doctor SHALL verify supplied `deviceId`/`modelId`/`modeId` and name omissions. Missing evidence SHALL fail `qualification_incomplete` and conflicts SHALL fail `outside_qualification`. Doctor SHALL NOT retry, fall back or expand qualification.

#### Scenario: Qualified firmware omits optional MQTT identifiers
- **WHEN** a pinned authenticated target reports the qualified model name, firmware and valid state but omits some or all optional device/model identifiers
- **THEN** compatibility passes and the report states that optional identifiers were omitted and target trust uses pinned authentication

#### Scenario: Connected but unsupported firmware
- **WHEN** authentication and status succeed on a qualified profile but reported firmware is outside qualification or any supplied device/model identifier contradicts the selected config
- **THEN** connection stages pass, compatibility fails with `outside_qualification` and no value is silently ignored or repaired

#### Scenario: Missing required qualification evidence
- **WHEN** authentication and fresh status succeed but required model, firmware or state evidence is absent or null and no contradictory value is present
- **THEN** connection stages pass, compatibility fails with `qualification_incomplete` and the report distinguishes incomplete evidence from confirmed incompatibility

#### Scenario: Experimental read-only LAN-family printer passes read-only compatibility honestly
- **WHEN** `doctor` targets an `experimental_readonly` profile for Kobra S1 (`20025`) whose fresh `info` report confirms `model: "Anycubic Kobra S1"`, a valid printable ASCII firmware version, and a valid state
- **THEN** all stages pass with exit 0, `target.qualification_tier` is `"experimental_readonly"`, and the compatibility stage message explicitly discloses experimental read-only support (never claiming qualified hardware validation)

#### Scenario: Experimental read-only profile contradicts paired model or identity
- **WHEN** `doctor` targets an `experimental_readonly` profile for Kobra S1 (`20025`) whose fresh `info` report declares a different `model`, `modelId`, or `deviceId`
- **THEN** compatibility fails with `outside_qualification` and exit 2

### Requirement: Sanitized diagnostic result and exit status
Doctor SHALL emit ordered stages, health and safe next steps in readable text or one versioned JSON envelope with global `--json`. It SHALL omit raw config, credentials, certificates and token-bearing reports. Exit 0 SHALL mean all required stages passed. Exit 2 SHALL indicate validation, trust, protocol or compatibility failure. Exit 3 SHALL indicate local configuration, dependency, I/O or network failure and take precedence over exit 2.

#### Scenario: Structured failure report
- **WHEN** any diagnostic stage fails
- **THEN** stdout still contains one report in the selected format, including the shared error envelope and partial result with `--json`, with failed and skipped stages and its nonzero exit status, without secret material or a traceback

#### Scenario: Healthy target
- **WHEN** all local, reachability, trust, authentication, status and compatibility checks pass
- **THEN** doctor exits 0 and states only that the diagnosed connection is healthy within the recorded qualification

### Requirement: Offline and installed diagnostic acceptance
Automated doctor verification SHALL use synthetic transports and configs without contacting a real printer. Installed-command checks SHALL exercise diagnostics outside the checkout on supported Python/Debian installations, and package lifecycle operations SHALL NOT invoke live diagnostics.

#### Scenario: Installed synthetic diagnosis
- **WHEN** an installed CLI runs synthetic healthy and failed diagnosis cases in acceptance
- **THEN** stage reports, exit codes and data preservation match source behavior without accessing real devices
