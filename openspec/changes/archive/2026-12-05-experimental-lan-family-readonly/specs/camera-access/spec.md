# Spec Delta

## MODIFIED Requirements

### Requirement: Read-only camera status inspection
`camera status` SHALL connect over one pinned MQTT session, verify fresh compatibility for the profile's tier (`qualified` or `experimental_readonly`), query `info` and `peripherie` without mutating printer state, opening port `18088`, or writing local state, and report `camera_present`, `timelapse_supported`, `stream_url_announced`, `stream_protocol`, `stream_port`, `printer_state`, `experimental: true`, and centralized `hardware_camera_validated` without exposing any URL or token.

#### Scenario: Qualified printer with camera present and local FLV URL announced
- **WHEN** `camera status` runs against a qualified printer whose fresh `peripherie` report declares `camera: 1` and whose fresh `info` report announces a valid `http://<host>:18088/live/<token>` URL in `urls.rtspUrl` and `features.camera_timelapse_support: true`
- **THEN** the CLI exits 0 and reports `camera_present: true`, `timelapse_supported: true`, `stream_url_announced: true`, `stream_protocol: "http-flv"`, `stream_port: 18088`, `experimental: true`, and centralized `hardware_camera_validated` without exposing the URL or token in stdout or stderr

#### Scenario: Experimental read-only printer inspects camera status safely
- **WHEN** `camera status` runs against an `experimental_readonly` Kobra S1 (`20025`) reporting `camera: 1` and a valid local `http://<host>:18088/live/<token>` URL
- **THEN** the CLI exits 0, reports `camera_present: true`, `stream_url_announced: true`, `stream_protocol: "http-flv"`, `stream_port: 18088`, `experimental: true`, and `hardware_camera_validated: false` without exposing the URL or token

#### Scenario: Camera absent or stream URL not announced
- **WHEN** `camera status` runs against a qualified or `experimental_readonly` printer reporting `camera: 0` or omitting `urls.rtspUrl`
- **THEN** the CLI exits 0 and reports `camera_present: false` and/or `stream_url_announced: false` (`stream_protocol: null`, `stream_port: null`) without sending `startCapture` or contacting port `18088`

#### Scenario: Unqualified printer rejected before camera inspection
- **WHEN** `camera status` receives an unqualified or mismatched model, firmware version, or identity in the fresh `info` report
- **THEN** the CLI exits 2 (`validation_failed`) without opening port `18088` or writing local state

### Requirement: Read-only-first stream acquisition with optional capture fallback
`camera snapshot` and `camera pipe` SHALL verify compatibility and `camera == 1`, then attempt a direct read-only HTTP `GET` (`200`/`206` with `FLV` magic) without sending `startCapture`. On `qualified` profiles, if direct read fails and `--no-start-capture` is omitted, the CLI SHALL send one `video/startCapture`, refresh `info`, retry `GET` once, and send best-effort `video/stopCapture` in cleanup. On `experimental_readonly` profiles, capture fallback SHALL remain strictly disabled.

#### Scenario: Direct read succeeds without mutating printer state
- **WHEN** `camera snapshot` or `camera pipe` connects to a qualified or `experimental_readonly` printer whose `:18088/live/<token>` endpoint directly serves `HTTP 206 Partial Content` with valid FLV bytes
- **THEN** no MQTT `video/startCapture` or `video/stopCapture` message is published and capture completes with `capture_mode: "direct"`, `start_capture_used: false`, `stop_capture_sent: false` (and `hardware_camera_validated: false` on `experimental_readonly` profiles)

#### Scenario: Direct read fails and fallback activates and cleans up capture
- **WHEN** direct `GET :18088/live/<token>` returns `404`, closes empty, or refuses connection on a qualified profile and `--no-start-capture` is omitted
- **THEN** the CLI sends one `video/startCapture`, refreshes `info`, retries the validated stream `GET` once, and sends best-effort `video/stopCapture` in cleanup regardless of whether decoding succeeds, fails, or is interrupted

#### Scenario: Fallback disabled with --no-start-capture
- **WHEN** direct `GET :18088/live/<token>` fails to deliver a valid FLV stream and `--no-start-capture` is supplied
- **THEN** the CLI sends no `video/startCapture` or `video/stopCapture` message and exits 3 (`operation_failed`) with a safe diagnostic message

#### Scenario: Experimental read-only profile forbids capture fallback even without --no-start-capture
- **WHEN** `camera snapshot` or `camera pipe` targets an `experimental_readonly` profile and direct `GET :18088/live/<token>` fails or no stream URL is announced
- **THEN** the CLI sends no `video/startCapture` or `video/stopCapture` message and exits 3 (`operation_failed`) with a safe diagnostic stating that capture fallback is disabled on experimental read-only profiles
