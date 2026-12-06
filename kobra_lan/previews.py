"""Read-only extraction of embedded PNG previews and thumbnails from stored printer files."""
import base64
import hashlib
import re

from .camera import validate_png_bytes, validate_png_output_path, write_png_output_atomic
from .config import ProtocolError
from .mqtt import MQTT, MQTTClosed, validate_delete_filename
from .printer import file_details, payload_data
from .qualification import (
    QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
    QUALIFICATION_TIER_QUALIFIED,
    info_compatibility_issue,
    is_preview_hardware_validated,
)
from .watch import project_filename

PREVIEW_KINDS = ("preview", "thumbnail")
MAX_PREVIEW_B64_CHARS = 8 * 1024 * 1024
MAX_PREVIEW_IMAGE_BYTES = 6 * 1024 * 1024
MAX_PREVIEW_DIMENSION = 4096
MAX_PREVIEW_PNG_RAW_BYTES = 64 * 1024 * 1024
_ASCII_WHITESPACE_RE = re.compile(r"[ \t\r\n]+")


class PreviewArgumentError(ProtocolError):
    """Invalid caller-supplied preview selector, kind, or output path (exit 2 / invalid_arguments)."""


def validate_preview_request(*, filename=None, active=False, kind="preview", output_path, overwrite=False):
    """Validate preview target selector, kind, and output path before printer access."""
    if type(active) is not bool or type(overwrite) is not bool:
        raise PreviewArgumentError("Preview boolean options must be true or false")
    if active and filename is not None:
        raise PreviewArgumentError("Specify either a stored filename or --active, not both")
    if not active and filename is None:
        raise PreviewArgumentError("Specify a stored filename or pass --active")
    validated_name = None
    if not active:
        try:
            validated_name = validate_delete_filename(filename)
        except ProtocolError:
            raise PreviewArgumentError(
                "Invalid filename. Supply one safe root filename from kobra-lan files list."
            ) from None
    if type(kind) is not str or kind not in PREVIEW_KINDS:
        raise PreviewArgumentError("Preview --kind must be preview or thumbnail")
    dest, _name = validate_png_output_path(
        output_path,
        overwrite=overwrite,
        label="Preview",
        error_cls=PreviewArgumentError,
    )
    return validated_name, dest


def _non_empty_base64_field(details, field_name):
    value = details.get(field_name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ProtocolError("Stored file preview payload has an invalid type")
    if not value.strip():
        return None
    return value


def _select_image_payload(details, kind):
    if not isinstance(details, dict):
        raise ProtocolError("Unknown file metadata schema")
    if kind == "preview":
        png_image = _non_empty_base64_field(details, "png_image")
        if png_image is not None:
            return "png_image", png_image
        thumbnail = _non_empty_base64_field(details, "thumbnail")
        if thumbnail is not None:
            return "thumbnail", thumbnail
        raise ProtocolError("Stored file does not contain an embedded PNG preview")
    thumbnail = _non_empty_base64_field(details, "thumbnail")
    if thumbnail is not None:
        return "thumbnail", thumbnail
    raise ProtocolError("Stored file does not contain an embedded PNG thumbnail")


def _decode_and_validate_png(raw_b64):
    if len(raw_b64) > MAX_PREVIEW_B64_CHARS:
        raise ProtocolError("Embedded preview payload exceeds maximum allowed size")
    compact = _ASCII_WHITESPACE_RE.sub("", raw_b64)
    if not compact or not compact.isascii():
        raise ProtocolError("Embedded preview payload is not valid base64")
    try:
        png_bytes = base64.b64decode(compact, validate=True)
    except ValueError:
        raise ProtocolError("Embedded preview payload is not valid base64") from None
    dimensions = validate_png_bytes(
        png_bytes,
        max_bytes=MAX_PREVIEW_IMAGE_BYTES,
        max_dimension=MAX_PREVIEW_DIMENSION,
        max_raw_bytes=MAX_PREVIEW_PNG_RAW_BYTES,
    )
    if dimensions is None:
        raise ProtocolError("Embedded preview payload is not a valid PNG image")
    return png_bytes, dimensions


def _resolve_active_filename(info):
    project = info.get("project")
    if info.get("state") == "free" or not isinstance(project, dict):
        raise ProtocolError("No active print job on the printer")
    active_name = project_filename(project)
    if active_name is None:
        raise ProtocolError("No active print job with a valid filename on the printer")
    try:
        return validate_delete_filename(active_name)
    except ProtocolError:
        raise ProtocolError("Active print job filename is not a safe root filename") from None


def file_preview(config, *, filename=None, active=False, kind="preview", output_path, overwrite=False):
    """Extract and atomically save one validated embedded PNG preview or thumbnail."""
    target_name, _dest = validate_preview_request(
        filename=filename,
        active=active,
        kind=kind,
        output_path=output_path,
        overwrite=overwrite,
    )
    tier = getattr(config, "qualification_tier", QUALIFICATION_TIER_QUALIFIED)
    try:
        with MQTT(config) as client:
            info = payload_data(client.query("info", require_fresh=True))
            if info_compatibility_issue(config.type_id, config.printer_id, info, tier=tier) is not None:
                if tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY:
                    raise ProtocolError(
                        "Fresh status could not establish experimental_readonly LAN-family model compatibility"
                    )
                raise ProtocolError("Fresh status could not establish qualified Kobra X identity and firmware")
            if active:
                target_name = _resolve_active_filename(info)
            details_payload = file_details(client, target_name)
    except MQTTClosed as error:
        raise ConnectionError("MQTT connection closed") from error

    image_field, raw_b64 = _select_image_payload(details_payload.get("file_details"), kind)
    png_bytes, (width, height) = _decode_and_validate_png(raw_b64)
    dest = write_png_output_atomic(
        output_path,
        png_bytes,
        overwrite=overwrite,
        temp_prefix=".kobra-lan-preview-",
        label="Preview",
        error_cls=PreviewArgumentError,
    )
    firmware = info["version"]
    return {
        "filename": target_name,
        "source": "active" if active else "named",
        "kind": kind,
        "image_field": image_field,
        "output_path": str(dest),
        "format": "png",
        "width": width,
        "height": height,
        "bytes": len(png_bytes),
        "sha256": hashlib.sha256(png_bytes).hexdigest(),
        "model": info["model"],
        "firmware": firmware,
        "experimental": True,
        "hardware_preview_validated": is_preview_hardware_validated(config.type_id, firmware),
    }
