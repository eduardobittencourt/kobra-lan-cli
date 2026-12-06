"""Shared G-code filament/color parsing and read-only onboard slot inventory."""
import hashlib
import json
import math
import re

from .config import ProtocolError
from .mqtt import MQTT, MQTTClosed, MQTTFailure
from .printer import payload_data
from .qualification import (
    KOBRA_X,
    QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
    QUALIFICATION_TIER_QUALIFIED,
    info_compatibility_issue,
    is_valid_qualification_tier,
    onboard_topology,
    printer_profile_for_tier,
)

PAINT_INFO_RE = re.compile(rb"^; paint_info = (.*)$", re.M)
TOOL_RE = re.compile(rb"^T(\d+)(?:[\s;]|$)", re.M)
FILAMENT_USED_G_RE = re.compile(rb"^; filament used \[g\] = (.*)$", re.M)
TOTAL_FILAMENT_USED_G_RE = re.compile(rb"^; total filament used \[g\] = (.*)$", re.M)
UNSUPPORTED_BOX_SCHEMA = "Unsupported filament box schema"
EXTERNAL_ACE_SLOT_COUNT = 4
STATUS_LABELS = {5: "loaded", 0: "empty"}


def validate_color_channels(color):
    """Validate 3- or 4-channel integer RGB/RGBA values in 0..255 and return a channel copy."""
    if (not isinstance(color, list) or len(color) not in (3, 4)
            or not all(type(channel) is int and 0 <= channel <= 255 for channel in color)):
        raise ProtocolError("Invalid filament color schema")
    return list(color)


def normalize_color(color):
    """Validate 3- or 4-channel integer RGB/RGBA values in 0..255 and return ([R, G, B], '#RRGGBB')."""
    channels = validate_color_channels(color)
    rgb = channels[:3]
    return rgb, f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"


def _parse_paint_info_line(raw_line):
    try:
        parsed = json.loads(raw_line.strip().decode("utf-8"))
    except (ValueError, RecursionError):
        raise ProtocolError("Malformed G-code paint_info metadata") from None
    if not isinstance(parsed, list) or not parsed:
        raise ProtocolError("Malformed G-code paint_info metadata")
    entries = []
    raw_colors = {}
    seen_indices = set()
    for item in parsed:
        if not isinstance(item, dict):
            raise ProtocolError("Malformed G-code paint_info entry")
        paint_index = item.get("paint_index")
        if type(paint_index) is not int or paint_index < 0 or paint_index in seen_indices:
            raise ProtocolError("Invalid or duplicate paint_index in G-code paint_info")
        seen_indices.add(paint_index)
        material = item.get("material_type")
        if (not isinstance(material, str) or not material.strip() or len(material) > 80
                or not material.isascii() or not material.isprintable()):
            raise ProtocolError("Invalid material_type in G-code paint_info")
        channels = validate_color_channels(item.get("paint_color"))
        color_rgb, color_hex = normalize_color(channels)
        raw_colors[paint_index] = channels
        entries.append({
            "paint_index": paint_index,
            "material_type": material.strip(),
            "color_rgb": color_rgb,
            "color_hex": color_hex,
        })
    entries.sort(key=lambda entry: entry["paint_index"])
    return entries, raw_colors


def _parse_weight(raw_value):
    try:
        value = float(raw_value.strip())
    except ValueError:
        return None
    if not math.isfinite(value) or value < 0:
        return None
    return value


def _parse_filament_weights(data):
    per_index = None
    used_matches = FILAMENT_USED_G_RE.findall(data)
    if used_matches:
        try:
            parts = used_matches[-1].decode("ascii").split(",")
        except UnicodeDecodeError:
            parts = []
        parsed = [_parse_weight(part) for part in parts]
        if parsed and all(value is not None for value in parsed):
            per_index = parsed
    total_used = None
    total_matches = TOTAL_FILAMENT_USED_G_RE.findall(data)
    if total_matches:
        try:
            total_used = _parse_weight(total_matches[-1].decode("ascii"))
        except UnicodeDecodeError:
            total_used = None
    return per_index, total_used


def inspect_gcode_filaments(data, *, return_raw_colors=False):
    """Parse all paint_info lines, T<n> tools, and optional weights from G-code bytes."""
    paint_matches = list(PAINT_INFO_RE.finditer(data))
    parsed_lines = [_parse_paint_info_line(match.group(1)) for match in paint_matches]
    declarations = [entries for entries, _ in parsed_lines]
    if len(declarations) > 1:
        canonical = declarations[0]
        if any(other != canonical for other in declarations[1:]):
            raise ProtocolError("Conflicting paint_info declarations in G-code")
    paint_info_present = bool(declarations)
    per_index_weights, total_filament_used_g = _parse_filament_weights(data)
    filaments = []
    if paint_info_present:
        for entry in declarations[0]:
            weight = None
            if per_index_weights is not None and entry["paint_index"] < len(per_index_weights):
                weight = per_index_weights[entry["paint_index"]]
            filaments.append({**entry, "filament_used_g": weight})
    tool_indices = sorted({int(match.group(1)) for match in TOOL_RE.finditer(data)})
    multicolor = len(filaments) > 1 or len(tool_indices) > 1
    result = {
        "paint_info_present": paint_info_present,
        "filaments": filaments,
        "filament_count": len(filaments),
        "multicolor": multicolor,
        "tool_indices": tool_indices,
        "total_filament_used_g": total_filament_used_g,
    }
    if return_raw_colors:
        return result, (parsed_lines[0][1] if parsed_lines else {})
    return result


def _sanitize_slot_material(raw_type):
    if raw_type is None:
        return None
    if not isinstance(raw_type, str):
        raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)
    candidate = raw_type.strip()
    if (not candidate or len(candidate) > 80 or not candidate.isprintable()
            or "://" in candidate or "-----BEGIN" in candidate):
        return None
    return candidate


def _parse_slot_color(raw_color):
    if raw_color is None or raw_color == [] or raw_color == "":
        return None, None
    if not isinstance(raw_color, list):
        raise ProtocolError("Invalid filament color schema")
    try:
        return normalize_color(raw_color)
    except ProtocolError:
        return None, None


def _sanitize_slot_sku(raw_sku):
    if not isinstance(raw_sku, str) or not raw_sku.isascii() or not raw_sku.isprintable():
        return None
    candidate = raw_sku.strip()
    if (
        not candidate
        or len(candidate) > 80
        or "://" in candidate
        or "-----BEGIN" in candidate
    ):
        return None
    return candidate


def _parse_slot(ams_index, raw, *, allow_start=True, box_id=None):
    status = raw.get("status")
    if type(status) is not int:
        raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)
    status_label = STATUS_LABELS.get(status, "other")
    material_type = _sanitize_slot_material(raw.get("type"))
    color_rgb, color_hex = _parse_slot_color(raw.get("color"))
    raw_pct = raw.get("consumables_percent")
    remaining_pct = raw_pct if (type(raw_pct) is int and 0 <= raw_pct <= 100) else None
    raw_weight = raw.get("weight")
    weight_g = raw_weight if (type(raw_weight) is int and 0 <= raw_weight <= 100_000) else None
    entry = {}
    if box_id is not None:
        entry["box_id"] = box_id
    entry.update({
        "slot": ams_index + 1,
        "ams_index": ams_index,
        "status": status,
        "status_label": status_label,
        "available_for_start": bool(
            allow_start and status == 5 and material_type is not None and color_rgb is not None
        ),
        "material_type": material_type,
        "color_rgb": color_rgb,
        "color_hex": color_hex,
        "remaining_pct": remaining_pct,
        "weight_g": weight_g,
        "sku": _sanitize_slot_sku(raw.get("sku")),
    })
    return entry


def _parse_onboard_slot(ams_index, raw):
    return _parse_slot(ams_index, raw, allow_start=True)


def _sanitize_bounded_number(value, low, high):
    if type(value) is bool or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or value < low or value > high:
        return None
    return value


def _index_onboard_slots(raw_slots, slot_count):
    if not isinstance(raw_slots, list) or len(raw_slots) != slot_count or not all(isinstance(s, dict) for s in raw_slots):
        raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)
    by_index = {}
    for raw in raw_slots:
        ams_index = raw.get("index")
        if type(ams_index) is not int or ams_index not in range(slot_count) or ams_index in by_index:
            raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)
        by_index[ams_index] = raw
    return by_index


def parse_onboard_box(boxes, *, model_id=KOBRA_X.model_id):
    """Validate and sanitize the qualified Kobra X onboard four-slot box payload."""
    topology = onboard_topology(model_id)
    if topology is None or not isinstance(boxes, list) or len(boxes) != 1 or not isinstance(boxes[0], dict):
        raise ProtocolError("Only the onboard four-slot configuration is supported")
    box_id = boxes[0].get("id")
    if type(box_id) is not int or box_id != topology.box_id:
        raise ProtocolError("Only the onboard four-slot configuration is supported")
    by_index = _index_onboard_slots(boxes[0].get("slots"), topology.slot_count)
    slots = [_parse_onboard_slot(ams_index, by_index[ams_index]) for ams_index in range(topology.slot_count)]
    raw_loaded = boxes[0].get("loaded_slot")
    loaded_slot = (raw_loaded + 1) if (type(raw_loaded) is int and 0 <= raw_loaded < topology.slot_count) else None
    raw_box_status = boxes[0].get("status")
    box_status = raw_box_status if type(raw_box_status) is int else None
    return {
        "box_id": topology.box_id,
        "box_kind": topology.box_kind,
        "slot_count": topology.slot_count,
        "loaded_count": sum(1 for item in slots if item["status_label"] == "loaded"),
        "loaded_slot": loaded_slot,
        "box_status": box_status,
        "slots": slots,
    }


def _empty_filament_inventory():
    return {
        "box_id": None,
        "box_kind": "none",
        "slot_count": 0,
        "loaded_count": 0,
        "loaded_slot": None,
        "box_status": None,
        "slots": [],
        "boxes": [],
    }


def parse_filament_boxes(boxes, *, model_id=KOBRA_X.model_id, tier=QUALIFICATION_TIER_QUALIFIED):
    """Validate and sanitize read-only onboard, no-box, or external ACE filament inventories."""
    if not is_valid_qualification_tier(tier) or printer_profile_for_tier(model_id, tier) is None:
        raise ProtocolError("Unsupported model or qualification tier for filament inventory")
    if not isinstance(boxes, list):
        raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)
    if not boxes:
        return _empty_filament_inventory()
    if not all(isinstance(item, dict) for item in boxes):
        raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)

    box_ids = []
    seen_ids = set()
    for raw_box in boxes:
        raw_id = raw_box.get("id")
        if type(raw_id) is not int or raw_id < -1 or raw_id in seen_ids:
            raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)
        seen_ids.add(raw_id)
        box_ids.append(raw_id)

    if -1 in seen_ids:
        if len(boxes) != 1 or tier != QUALIFICATION_TIER_QUALIFIED or onboard_topology(model_id) is None:
            raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)
        onboard = parse_onboard_box(boxes, model_id=model_id)
        box_entry = {
            "box_id": onboard["box_id"],
            "box_kind": onboard["box_kind"],
            "slot_count": onboard["slot_count"],
            "loaded_count": onboard["loaded_count"],
            "loaded_slot": onboard["loaded_slot"],
            "box_status": onboard["box_status"],
            "slots": onboard["slots"],
        }
        return {**onboard, "boxes": [box_entry]}

    parsed_boxes = []
    for raw_box in sorted(boxes, key=lambda item: item["id"]):
        box_id = raw_box["id"]
        by_index = _index_onboard_slots(raw_box.get("slots"), EXTERNAL_ACE_SLOT_COUNT)
        slots = [
            _parse_slot(ams_index, by_index[ams_index], allow_start=False, box_id=box_id)
            for ams_index in range(EXTERNAL_ACE_SLOT_COUNT)
        ]
        raw_loaded = raw_box.get("loaded_slot")
        loaded_slot = (
            (raw_loaded + 1)
            if (type(raw_loaded) is int and 0 <= raw_loaded < EXTERNAL_ACE_SLOT_COUNT)
            else None
        )
        raw_box_status = raw_box.get("status")
        box_status = raw_box_status if type(raw_box_status) is int else None
        raw_dry = raw_box.get("dry_status")
        dry_status = raw_dry if type(raw_dry) is int else None
        parsed_boxes.append({
            "box_id": box_id,
            "box_kind": "external_ace",
            "slot_count": EXTERNAL_ACE_SLOT_COUNT,
            "loaded_count": sum(1 for item in slots if item["status_label"] == "loaded"),
            "loaded_slot": loaded_slot,
            "box_status": box_status,
            "temp_c": _sanitize_bounded_number(raw_box.get("temp"), -50, 120),
            "humidity_pct": _sanitize_bounded_number(raw_box.get("humidity"), 0, 100),
            "dry_status": dry_status,
            "slots": slots,
        })

    single = parsed_boxes[0] if len(parsed_boxes) == 1 else None
    flat_slots = [slot for entry in parsed_boxes for slot in entry["slots"]]
    return {
        "box_id": single["box_id"] if single is not None else None,
        "box_kind": "external_ace",
        "slot_count": sum(entry["slot_count"] for entry in parsed_boxes),
        "loaded_count": sum(entry["loaded_count"] for entry in parsed_boxes),
        "loaded_slot": single["loaded_slot"] if single is not None else None,
        "box_status": single["box_status"] if single is not None else None,
        "slots": flat_slots,
        "boxes": parsed_boxes,
    }


def _query_peripherie_box_flag(client):
    """Query peripherie on the current session and return multiColorBox flag (int or None)."""
    try:
        peripherie = payload_data(client.query("peripherie"))
    except MQTTFailure:
        raise
    except ProtocolError:
        return None
    flag = peripherie.get("multiColorBox")
    return flag if type(flag) is int else None


def list_slots(config):
    """Query read-only filament inventory over one pinned MQTT session."""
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
            box_rejected = False
            raw_boxes = None
            try:
                box_data = payload_data(client.query("multiColorBox", "getInfo"))
            except MQTTFailure:
                raise
            except ProtocolError:
                box_rejected = True
            else:
                raw_boxes = box_data.get("multi_color_box")

            if box_rejected or raw_boxes is None:
                flag = _query_peripherie_box_flag(client)
                if flag == 0:
                    box = parse_filament_boxes([], model_id=config.type_id, tier=tier)
                else:
                    raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)
            elif isinstance(raw_boxes, list) and not raw_boxes:
                flag = _query_peripherie_box_flag(client)
                if flag is not None and flag != 0:
                    raise ProtocolError(UNSUPPORTED_BOX_SCHEMA)
                box = parse_filament_boxes([], model_id=config.type_id, tier=tier)
            else:
                box = parse_filament_boxes(raw_boxes, model_id=config.type_id, tier=tier)
    except MQTTClosed as error:
        raise ConnectionError("MQTT connection closed") from error
    return {
        "device_digest": hashlib.sha256(config.printer_id.encode()).hexdigest(),
        "qualification_tier": tier,
        "model": info["model"],
        "firmware": info["version"],
        "printer_state": info["state"],
        **box,
    }
