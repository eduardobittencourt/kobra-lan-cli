import http.client
import json
import math

from .cli_output import safe_text
from .config import ProtocolError
from .mqtt import MQTT, MQTTClosed, MQTTFailure, MQTTIOFailure, TASKID_RE
from .qualification import (
    QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
    QUALIFICATION_TIER_QUALIFIED,
    chamber_light_type_for_model_id,
    info_compatibility_issue,
)

PRINT_SPEED_LABELS = {
    1: "quiet",
    2: "standard",
    3: "sport",
}
TEMP_KEYS = (
    "curr_nozzle_temp",
    "target_nozzle_temp",
    "curr_hotbed_temp",
    "target_hotbed_temp",
)
UNAVAILABLE_LIGHT = {
    "present": None,
    "state": "unknown",
    "brightness": None,
    "light_type": None,
}
UNAVAILABLE_PERIPHERALS = {
    "camera_present": None,
    "multi_color_box_present": None,
    "usb_disk_present": None,
}


def public_info(config):
    conn = http.client.HTTPConnection(config.host, config.http_port, timeout=10)
    try:
        conn.request("GET", "/info")
        response = conn.getresponse()
        raw = response.read(1024 * 1024 + 1)
        if response.status != 200 or len(raw) > 1024 * 1024:
            raise ProtocolError("HTTP identity request failed")
        info = json.loads(raw)
        return {k: info[k] for k in ["deviceName", "modelName", "modelId", "modeId"] if k in info}
    finally:
        conn.close()


def payload_data(report):
    data = report.get("data")
    if not isinstance(data, dict):
        raise ProtocolError("Printer returned no structured data")
    # Don't assume a network ACK means the device accepted the command.
    if report.get("code", 200) not in (0, 200):
        raise ProtocolError("Printer rejected query")
    return data


def _valid_int_range(value, low, high):
    return type(value) is int and low <= value <= high


def _valid_non_negative_number(value, maximum):
    if type(value) is int:
        return 0 <= value <= maximum
    return type(value) is float and math.isfinite(value) and 0.0 <= value <= float(maximum)


def sanitize_temp(temp):
    """Extract allowlisted validated temperature scalars from a firmware temp mapping."""
    if not isinstance(temp, dict):
        return {}
    result = {}
    for key in TEMP_KEYS:
        value = temp.get(key)
        if (type(value) is int and -50 <= value <= 500) or (
            type(value) is float and math.isfinite(value) and -50.0 <= value <= 500.0
        ):
            result[key] = value
    return result


def sanitize_fans(info):
    """Extract validated part and auxiliary fan percentages (0..100) from MQTT info."""
    if not isinstance(info, dict):
        return {"part_pct": None, "aux_pct": None}
    part = info.get("fan_speed_pct")
    aux = info.get("aux_fan_speed_pct")
    return {
        "part_pct": part if _valid_int_range(part, 0, 100) else None,
        "aux_pct": aux if _valid_int_range(aux, 0, 100) else None,
    }


def sanitize_print_speed(info):
    """Extract validated print_speed_mode and conservative human label from MQTT info."""
    if not isinstance(info, dict):
        return {"mode": None, "label": None}
    mode = info.get("print_speed_mode")
    if not _valid_int_range(mode, 0, 100):
        return {"mode": None, "label": None}
    return {"mode": mode, "label": PRINT_SPEED_LABELS.get(mode, "other")}


def sanitize_peripherals(data):
    """Extract allowlisted peripheral presence booleans, excluding raw paths and unknown fields."""
    if not isinstance(data, dict):
        return dict(UNAVAILABLE_PERIPHERALS)

    def _flag(key):
        value = data.get(key)
        return (value == 1) if (type(value) is int and value in (0, 1)) else None

    return {
        "camera_present": _flag("camera"),
        "multi_color_box_present": _flag("multiColorBox"),
        "usb_disk_present": _flag("udisk"),
    }


def sanitize_storage(data):
    """Extract validated storage MB counters (0..10_000_000), degrading missing/invalid fields to None."""
    if not isinstance(data, dict):
        return {"total_mb": None, "used_mb": None}
    total = data.get("storage_total")
    used = data.get("storage_used")
    return {
        "total_mb": total if _valid_non_negative_number(total, 10_000_000) else None,
        "used_mb": used if _valid_non_negative_number(used, 10_000_000) else None,
    }


def sanitize_network(data):
    """Extract validated Wi-Fi RSSI in dBm (-120..0), degrading missing/invalid values to None."""
    if not isinstance(data, dict):
        return {"wifi_signal_dbm": None}
    signal = data.get("wifi_signal")
    return {
        "wifi_signal_dbm": signal if _valid_int_range(signal, -120, 0) else None,
    }


def _sanitize_telemetry_filename(value):
    if not isinstance(value, str):
        return None
    if value == "":
        return ""
    if (
        len(value) > 255
        or not value.isprintable()
        or value in (".", "..")
        or any(ch in value for ch in "/\\:?#")
        or "://" in value
        or "-----BEGIN" in value
    ):
        return None
    return value


def sanitized(data):
    # URLs, credentials, certificates and raw unknown fields never reach stdout.
    if not isinstance(data, dict):
        return {}
    keys = [
        "printerName", "version", "modelId", "modeId", "state", "temp", "filename",
        "print_state", "progress", "curr_layer", "total_layers",
        "remain_time", "print_time", "supplies_usage",
        "taskid", "task_id", "print_status", "model",
    ]
    result = {}
    for k in keys:
        if k not in data:
            continue
        value = data[k]
        if k in ("taskid", "task_id"):
            if not isinstance(value, str) or TASKID_RE.fullmatch(value) is None:
                continue
            result[k] = value
        elif k == "filename":
            cleaned_name = _sanitize_telemetry_filename(value)
            if cleaned_name is not None:
                result[k] = cleaned_name
        elif k == "temp":
            if isinstance(value, dict):
                result[k] = sanitize_temp(value)
        elif k == "progress":
            if _valid_int_range(value, 0, 100):
                result[k] = value
        elif k in ("curr_layer", "total_layers", "remain_time", "print_time"):
            if _valid_int_range(value, 0, 1_000_000):
                result[k] = value
        elif k == "supplies_usage":
            if _valid_non_negative_number(value, 10_000_000):
                result[k] = value
        elif k in ("modelId", "modeId"):
            if type(value) is int:
                result[k] = value
            elif isinstance(value, str):
                result[k] = safe_text(value)
        elif k == "print_status":
            if type(value) is int:
                result[k] = value
            elif isinstance(value, str):
                result[k] = safe_text(value)
        elif isinstance(value, str):
            result[k] = safe_text(value)
    return result


def _transport_broken(error):
    return isinstance(error, (MQTTClosed, MQTTIOFailure, OSError)) or (
        isinstance(error, MQTTFailure) and error.code == "timeout"
    )


def _query_optional_telemetry(client, config=None):
    """Best-effort read-only light and peripheral queries over an already-open MQTT session."""
    from .light import CHAMBER_LIGHT_TYPE, parse_light_report

    tier = (
        getattr(config, "qualification_tier", QUALIFICATION_TIER_QUALIFIED)
        if config is not None
        else QUALIFICATION_TIER_QUALIFIED
    )
    preferred_type = (
        chamber_light_type_for_model_id(config.type_id, tier=tier)
        if config is not None
        else CHAMBER_LIGHT_TYPE
    )
    if preferred_type is None:
        preferred_type = CHAMBER_LIGHT_TYPE
    allow_single_fallback = tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY

    light = dict(UNAVAILABLE_LIGHT)
    peripherals = dict(UNAVAILABLE_PERIPHERALS)
    try:
        light = parse_light_report(
            payload_data(client.query("light")),
            preferred_type=preferred_type,
            allow_single_fallback=allow_single_fallback,
        )
    except (ProtocolError, OSError) as error:
        if _transport_broken(error):
            return light, peripherals
    try:
        peripherals = sanitize_peripherals(payload_data(client.query("peripherie")))
    except (ProtocolError, OSError):
        pass
    return light, peripherals


def snapshot(config):
    tier = getattr(config, "qualification_tier", QUALIFICATION_TIER_QUALIFIED)
    with MQTT(config) as client:
        info = payload_data(client.query("info"))
        if (
            tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY
            and info_compatibility_issue(config.type_id, config.printer_id, info, tier=tier) is not None
        ):
            raise ProtocolError(
                "Fresh status could not establish experimental_readonly LAN-family model compatibility"
            )
        # Idle firmware ACKs print/query without a report; info is authoritative.
        light, peripherals = _query_optional_telemetry(client, config)
        project = info.get("project")
        return {
            "qualification_tier": tier,
            "identity": public_info(config),
            "info": sanitized(info),
            "fans": sanitize_fans(info),
            "print_speed": sanitize_print_speed(info),
            "light": light,
            "peripherals": peripherals,
            "storage": sanitize_storage(info),
            "network": sanitize_network(info),
            "print": sanitized(project) if isinstance(project, dict) else None,
            "last_print": sanitized(info.get("last_project") or {}),
        }


def file_details(client, filename):
    data = payload_data(client.query("file", "fileDetails", {"root": "local", "filename": filename}))
    if data.get("filename") != filename:
        raise ProtocolError("File metadata belongs to a different file")
    return data


def _has_non_empty_text(value):
    return isinstance(value, str) and bool(value.strip())


def safe_file_details(data):
    details = data.get("file_details") or {}
    if not isinstance(details, dict):
        raise ProtocolError("Unknown file metadata schema")
    return {
        "filename": data.get("filename"),
        **{
            k: details[k]
            for k in [
                "file_size", "file_format", "layer_count", "printer_model", "estimated_time_s",
                "model_dimensions", "total_filament_used", "nozzle_diameter", "bed_type",
            ]
            if k in details
        },
        "previews": {
            "preview_present": _has_non_empty_text(details.get("png_image")),
            "thumbnail_present": _has_non_empty_text(details.get("thumbnail")),
        },
    }


def list_files(client):
    records = []
    for page in range(1, 21):
        data = payload_data(client.query("file", "listLocal", {"page_num": page, "page_size": 200, "path": "/"}))
        batch = data.get("records")
        if not isinstance(batch, list) or not all(isinstance(item, dict) for item in batch):
            raise ProtocolError("Unknown file listing schema")
        records.extend({k: r[k] for k in ["filename", "size", "is_dir"] if k in r} for r in batch)
        if len(batch) < 200:
            return records
    raise ProtocolError("Storage listing exceeds qualified pagination limit")
