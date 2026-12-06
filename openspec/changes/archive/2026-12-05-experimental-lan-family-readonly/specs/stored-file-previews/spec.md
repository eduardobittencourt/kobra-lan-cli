# Spec Delta

## MODIFIED Requirements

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
