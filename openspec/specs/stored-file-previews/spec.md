# stored-file-previews Specification

## Purpose

Retrieve embedded PNG preview and thumbnail images for named or active stored files on a qualified Anycubic Kobra X over a single pinned read-only MQTT session without external image binaries, printer mutations, or local state-directory writes, while exposing non-binary preview presence metadata in `files info`.

## Requirements

### Requirement: Read-only PNG preview and thumbnail extraction
`files preview [name] --output PATH [--kind preview|thumbnail] [--active] [--overwrite]` SHALL run strictly read-only over one pinned MQTT session (`info` compatibility check for the profile's `qualified` or `experimental_readonly` tier + `file / fileDetails`) without external image binaries, printer mutations, or `--state-dir` writes. Exactly one of `name` or `--active` SHALL be supplied; `--kind` SHALL accept `preview` (default) or `thumbnail`.

#### Scenario: Extract 512x512 preview for a named stored file
- **WHEN** `files preview model.gcode --output /tmp/preview.png` runs against a qualified Kobra X whose `file / fileDetails` response includes a valid base64-encoded PNG in `png_image`
- **THEN** the CLI validates the PNG structure purely in Python, writes the decoded PNG bytes atomically to `/tmp/preview.png` without following symlinks, and exits 0 with sanitized metadata (`filename`, `source: "named"`, `kind: "preview"`, `image_field: "png_image"`, `output_path`, `format: "png"`, `width`, `height`, `bytes`, `sha256`, `model`, `firmware`, `experimental: true`, and centralized `hardware_preview_validated`) in text or `--json` mode

#### Scenario: Extract preview on an experimental read-only profile
- **WHEN** `files preview model.gcode --output /tmp/preview.png` runs against an `experimental_readonly` Kobra S1 (`20025`) whose `file / fileDetails` includes a valid base64 PNG in `png_image`
- **THEN** the CLI validates and writes the PNG atomically, exits 0, and reports `hardware_preview_validated: false` with zero printer or `--state-dir` writes

#### Scenario: Extract 260x260 isometric thumbnail explicitly
- **WHEN** `files preview model.gcode --kind thumbnail --output /tmp/thumb.png` runs against a qualified Kobra X whose `file / fileDetails` response includes both `png_image` and `thumbnail`
- **THEN** the CLI extracts strictly `thumbnail` (`image_field: "thumbnail"`), validates the PNG bytes, writes them atomically to `/tmp/thumb.png`, and exits 0 without silently substituting `png_image`

#### Scenario: Preview mode falls back to thumbnail when png_image is absent
- **WHEN** `files preview model.gcode --kind preview --output /tmp/preview.png` runs and `file_details.png_image` is empty while `file_details.thumbnail` contains a valid base64 PNG
- **THEN** the CLI extracts `thumbnail`, reports `kind: "preview"` and `image_field: "thumbnail"` honestly, writes the validated PNG atomically, and exits 0

#### Scenario: Extract preview for the active print job
- **WHEN** `files preview --active --output /tmp/active.png` runs while fresh `info` reports an active job with a valid sanitized `project.filename`
- **THEN** the CLI queries `file / fileDetails` for that active filename on the same pinned MQTT session, writes the validated PNG atomically, and reports `source: "active"` alongside the validated `filename`

#### Scenario: Active flag fails cleanly when printer is idle
- **WHEN** `files preview --active --output /tmp/active.png` runs while fresh `info` reports an idle printer (`project: null` or empty/invalid filename)
- **THEN** the CLI exits 2 with a safe error before writing any output file

#### Scenario: Missing or empty embedded preview fails cleanly without writing a file
- **WHEN** `files preview model.gcode --output /tmp/preview.png` runs for a stored file whose `file_details` contains empty `png_image` and `thumbnail` fields
- **THEN** the CLI exits 2 with a safe error and creates no output file

### Requirement: Safe output path validation and strict PNG verification
Before contacting the printer, `files preview` SHALL validate `--output PATH` as a `.png` file inside an existing non-symlink directory, refusing symlinks, directories, and existing files unless `--overwrite` is set. Before writing, it SHALL reject oversized/malformed base64 or structurally invalid PNG payloads without leaking raw base64 data.

#### Scenario: Existing output file refused without --overwrite before network access
- **WHEN** `files preview model.gcode --output existing.png` runs without `--overwrite` and `existing.png` already exists
- **THEN** the CLI exits 2 (`invalid_arguments`) before target selection or MQTT access and leaves `existing.png` unchanged

#### Scenario: Non-PNG extension or symlink destination rejected before network access
- **WHEN** `files preview model.gcode --output out.jpg` or `--output symlink.png` runs
- **THEN** the CLI exits 2 (`invalid_arguments`) before target selection or MQTT access and never follows the symlink

#### Scenario: Corrupt or oversized base64 image payload rejected safely
- **WHEN** synthetic `file / fileDetails` returns malformed base64, non-PNG bytes, corrupted PNG CRCs, or an oversized image payload
- **THEN** the CLI exits 2 with a safe error message, writes no destination file, and never echoes raw base64 bytes to stdout or stderr

### Requirement: Non-binary preview availability metadata in files info
`files info <name>` SHALL include additive, sanitized boolean preview presence indicators (`previews`: `{"preview_present": bool, "thumbnail_present": bool}`) derived from the existing `file / fileDetails` response while continuing to exclude raw base64 image strings from stdout and stderr.

#### Scenario: files info reports preview presence without base64 leakage
- **WHEN** `files info model.gcode` runs against a qualified Kobra X returning populated `png_image` and `thumbnail` fields
- **THEN** `files info` exits 0, preserves all existing metadata keys, reports `previews: {"preview_present": true, "thumbnail_present": true}`, and emits no base64 image content in text or `--json` output
