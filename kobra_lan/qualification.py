"""Authoritative hardware qualification definitions and pure validation predicates.

Leaf module with stdlib-only imports so every layer of kobra_lan derives
qualified printer identity, firmware, slicer markers, onboard box topology,
and per-operation hardware-evidence flags from one place.
"""
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

def _firmware_version(*parts: int) -> str:
    return ".".join(str(part) for part in parts)


_VERSION_2_0_2_2 = _firmware_version(2, 0, 2, 2)
_VERSION_2_0_2_8 = _firmware_version(2, 0, 2, 8)
_VERSION_2_0_3_0 = _firmware_version(2, 0, 3, 0)
QUALIFIED_FIRMWARE = _VERSION_2_0_2_2
QUALIFIED_FIRMWARES = frozenset({_VERSION_2_0_2_2, _VERSION_2_0_2_8, _VERSION_2_0_3_0})
QUALIFICATION_TIER_QUALIFIED = "qualified"
QUALIFICATION_TIER_EXPERIMENTAL_READONLY = "experimental_readonly"
QUALIFICATION_TIERS = frozenset(
    {QUALIFICATION_TIER_QUALIFIED, QUALIFICATION_TIER_EXPERIMENTAL_READONLY}
)
_FW_2_0_2_2 = frozenset({_VERSION_2_0_2_2})
_FW_2_0_2_8 = frozenset({_VERSION_2_0_2_8})
_FW_PREVIEW_VALIDATED = frozenset({_VERSION_2_0_2_8, _VERSION_2_0_3_0})
_PLA_HIGH_SPEED_MATERIALS = frozenset({"PLA High Speed"})
_PETG_MATERIALS = frozenset({"PETG"})
_SINGLE_SLOT_1 = frozenset({((0, 1),)})
_SINGLE_SLOT_4 = frozenset({((0, 4),)})


class ProtocolError(Exception):
    pass


@dataclass(frozen=True)
class OnboardBoxTopology:
    box_id: int
    box_kind: str
    slot_count: int


@dataclass(frozen=True)
class StartHardwareEvidence:
    slot_maps: frozenset[tuple[tuple[int, int], ...]]
    materials: frozenset[str]
    auto_leveling: bool
    vibration_compensation: bool
    flow_calibration: bool
    allow_any_distinct_onboard_slot_map: bool = False
    allow_shared_onboard_slots: bool = False
    firmware_versions: frozenset[str] = _FW_2_0_2_2


@dataclass(frozen=True)
class PrinterQualification:
    model_id: int
    model_name: str
    short_name: str
    firmware_versions: frozenset[str]
    slicer_name: str
    gcode_model_marker: bytes
    onboard_box: OnboardBoxTopology | None
    start_evidence: tuple[StartHardwareEvidence, ...]
    control_hardware_validated: bool
    delete_hardware_validated: bool
    camera_hardware_validated: bool = False
    discovery_hardware_validated: bool = False
    light_hardware_validated: bool = False
    preview_hardware_validated: bool = False
    control_validated_firmwares: frozenset[str] = frozenset()
    delete_validated_firmwares: frozenset[str] = frozenset()
    camera_validated_firmwares: frozenset[str] = frozenset()
    discovery_validated_firmwares: frozenset[str] = frozenset()
    light_validated_firmwares: frozenset[str] = frozenset()
    preview_validated_firmwares: frozenset[str] = frozenset()
    chamber_light_type: int | None = None


KOBRA_X = PrinterQualification(
    model_id=20030,
    model_name="Anycubic Kobra X",
    short_name="Kobra X",
    firmware_versions=QUALIFIED_FIRMWARES,
    slicer_name="AnycubicSlicerNext",
    gcode_model_marker=b"; printer_model = Anycubic Kobra X",
    onboard_box=OnboardBoxTopology(box_id=-1, box_kind="onboard", slot_count=4),
    start_evidence=(
        StartHardwareEvidence(
            slot_maps=frozenset(),
            materials=_PLA_HIGH_SPEED_MATERIALS,
            auto_leveling=True,
            vibration_compensation=False,
            flow_calibration=False,
            allow_any_distinct_onboard_slot_map=True,
            allow_shared_onboard_slots=True,
        ),
        StartHardwareEvidence(
            slot_maps=_SINGLE_SLOT_1,
            materials=_PLA_HIGH_SPEED_MATERIALS,
            auto_leveling=False,
            vibration_compensation=False,
            flow_calibration=False,
        ),
        StartHardwareEvidence(
            slot_maps=_SINGLE_SLOT_1,
            materials=_PLA_HIGH_SPEED_MATERIALS,
            auto_leveling=False,
            vibration_compensation=True,
            flow_calibration=False,
        ),
        StartHardwareEvidence(
            slot_maps=_SINGLE_SLOT_1,
            materials=_PLA_HIGH_SPEED_MATERIALS,
            auto_leveling=False,
            vibration_compensation=False,
            flow_calibration=True,
        ),
        StartHardwareEvidence(
            slot_maps=_SINGLE_SLOT_4,
            materials=_PETG_MATERIALS,
            auto_leveling=True,
            vibration_compensation=False,
            flow_calibration=False,
        ),
    ),
    control_hardware_validated=True,
    delete_hardware_validated=True,
    camera_hardware_validated=True,
    discovery_hardware_validated=True,
    light_hardware_validated=True,
    preview_hardware_validated=True,
    control_validated_firmwares=_FW_2_0_2_2,
    delete_validated_firmwares=_FW_2_0_2_2,
    camera_validated_firmwares=QUALIFIED_FIRMWARES,
    discovery_validated_firmwares=_FW_2_0_2_2,
    light_validated_firmwares=_FW_2_0_2_8,
    preview_validated_firmwares=_FW_PREVIEW_VALIDATED,
    chamber_light_type=3,
)


def _experimental_lan_printer(model_id, model_name, short_name, *, chamber_light_type=1):
    return PrinterQualification(
        model_id=model_id,
        model_name=model_name,
        short_name=short_name,
        firmware_versions=frozenset(),
        slicer_name="AnycubicSlicerNext",
        gcode_model_marker=f"; printer_model = {model_name}".encode("ascii"),
        onboard_box=None,
        start_evidence=(),
        control_hardware_validated=False,
        delete_hardware_validated=False,
        camera_hardware_validated=False,
        discovery_hardware_validated=False,
        light_hardware_validated=False,
        preview_hardware_validated=False,
        chamber_light_type=chamber_light_type,
    )


KOBRA_3 = _experimental_lan_printer(20024, "Anycubic Kobra 3", "Kobra 3")
KOBRA_S1 = _experimental_lan_printer(20025, "Anycubic Kobra S1", "Kobra S1")
KOBRA_3_MAX = _experimental_lan_printer(20026, "Anycubic Kobra 3 Max", "Kobra 3 Max")
KOBRA_3_V2 = _experimental_lan_printer(20027, "Anycubic Kobra 3 V2", "Kobra 3 V2")
KOBRA_4 = _experimental_lan_printer(20028, "Anycubic Kobra 4", "Kobra 4")
KOBRA_S1_MAX = _experimental_lan_printer(20029, "Anycubic Kobra S1 Max", "Kobra S1 Max")

QUALIFIED_PRINTERS = MappingProxyType({KOBRA_X.model_id: KOBRA_X})
EXPERIMENTAL_LAN_PRINTERS = MappingProxyType(
    {
        printer.model_id: printer
        for printer in (KOBRA_3, KOBRA_S1, KOBRA_3_MAX, KOBRA_3_V2, KOBRA_4, KOBRA_S1_MAX)
    }
)
ALL_KNOWN_LAN_PRINTERS = MappingProxyType(
    {**EXPERIMENTAL_LAN_PRINTERS, **QUALIFIED_PRINTERS}
)
QUALIFICATION_SUMMARY = (
    f"{KOBRA_X.short_name} model {KOBRA_X.model_id} / "
    f"firmware {', '.join(sorted(KOBRA_X.firmware_versions))}"
)


def is_valid_qualification_tier(tier):
    """Return True when tier is a recognized qualification tier constant."""
    return type(tier) is str and tier in QUALIFICATION_TIERS


def qualification_for_model_id(model_id):
    """Return the immutable PrinterQualification for an exact integer model ID, or None."""
    if type(model_id) is not int:
        return None
    return QUALIFIED_PRINTERS.get(model_id)


def experimental_printer_for_model_id(model_id):
    """Return the experimental LAN-family PrinterQualification for model_id, or None."""
    if type(model_id) is not int:
        return None
    return EXPERIMENTAL_LAN_PRINTERS.get(model_id)


def known_lan_printer_for_model_id(model_id):
    """Return the known LAN-family PrinterQualification (qualified or experimental), or None."""
    if type(model_id) is not int:
        return None
    return ALL_KNOWN_LAN_PRINTERS.get(model_id)


def printer_profile_for_tier(model_id, tier=QUALIFICATION_TIER_QUALIFIED):
    """Return the immutable PrinterQualification matching model_id under tier, or None."""
    if tier == QUALIFICATION_TIER_QUALIFIED:
        return qualification_for_model_id(model_id)
    if tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY:
        return experimental_printer_for_model_id(model_id)
    return None


def _parse_model_id(value, registry):
    if type(value) is int:
        return value if value in registry else None
    if type(value) is str:
        for model_id in registry:
            if value == str(model_id):
                return model_id
    return None


def _normalize_model_id(values, registry):
    items = list(values)
    if not items:
        return None
    parsed = [_parse_model_id(value, registry) for value in items]
    if any(item is None for item in parsed) or len(set(parsed)) != 1:
        return None
    return parsed[0]


def normalize_qualified_model_id(values):
    """Normalize one or more candidate modelId/modeId values to a single qualified int ID."""
    return _normalize_model_id(values, QUALIFIED_PRINTERS)


def normalize_experimental_model_id(values):
    """Normalize one or more candidate modelId/modeId values to a single experimental LAN int ID."""
    return _normalize_model_id(values, EXPERIMENTAL_LAN_PRINTERS)


def normalize_known_lan_model_id(values):
    """Normalize one or more candidate modelId/modeId values to any known LAN-family int ID."""
    return _normalize_model_id(values, ALL_KNOWN_LAN_PRINTERS)


def is_valid_firmware_string(version):
    """Return True for a valid non-empty printable ASCII firmware version (1..80 chars)."""
    return (
        type(version) is str
        and 0 < len(version) <= 80
        and version.isascii()
        and version.isprintable()
        and version.strip() == version
    )


def is_qualified_profile_firmware(version, *, tier=QUALIFICATION_TIER_QUALIFIED):
    """Accept None or a firmware version valid for the requested qualification tier."""
    if not is_valid_qualification_tier(tier):
        return False
    if version is None:
        return True
    if tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY:
        return is_valid_firmware_string(version)
    return type(version) is str and any(
        version in profile.firmware_versions for profile in QUALIFIED_PRINTERS.values()
    )


def chamber_light_type_for_model_id(model_id, *, tier=QUALIFICATION_TIER_QUALIFIED):
    """Return the configured chamber light type for model_id under tier, or None."""
    profile = printer_profile_for_tier(model_id, tier)
    return profile.chamber_light_type if profile is not None else None


def require_qualified_tier(config, operation):
    """Reject non-qualified profiles before acquiring locks or mutating printer state."""
    tier = getattr(config, "qualification_tier", QUALIFICATION_TIER_QUALIFIED)
    model_id = getattr(config, "type_id", None)
    if tier != QUALIFICATION_TIER_QUALIFIED or qualification_for_model_id(model_id) is None:
        raise ProtocolError(
            f"{operation} is a mutating operation and requires qualified hardware "
            f"({QUALIFICATION_SUMMARY}); experimental_readonly profiles allow read-only commands only"
        )


def _valid_printer_state(state):
    return (
        isinstance(state, str)
        and 0 < len(state) <= 80
        and state.isascii()
        and state.isprintable()
    )


def info_compatibility_issue(model_id, printer_id, info, *, tier=QUALIFICATION_TIER_QUALIFIED):
    """Evaluate fresh MQTT info report against a qualified or experimental_readonly profile.

    Returns None when compatible for the tier, 'outside_qualification' on any conflict
    or unsupported target, or 'qualification_incomplete' when required fields are
    omitted without conflicting values.
    """
    profile = printer_profile_for_tier(model_id, tier)
    if profile is None or not isinstance(info, Mapping):
        return "outside_qualification"
    model = info.get("model")
    version = info.get("version")
    state = info.get("state")
    if tier == QUALIFICATION_TIER_QUALIFIED:
        version_invalid = version is not None and (
            type(version) is not str or version not in profile.firmware_versions
        )
    else:
        version_invalid = version is not None and not is_valid_firmware_string(version)
    if (
        (model is not None and model != profile.model_name)
        or version_invalid
        or any(
            type(info[key]) not in (int, str) or str(info[key]) != str(profile.model_id)
            for key in ("modelId", "modeId")
            if key in info
        )
        or ("deviceId" in info and info["deviceId"] != printer_id)
        or (state is not None and not _valid_printer_state(state))
    ):
        return "outside_qualification"
    if any(info.get(key) is None for key in ("model", "version", "state")):
        return "qualification_incomplete"
    return None


def is_qualified_remote_model(model_id, remote_model):
    """Return True when remote file metadata printer_model matches the qualified profile."""
    profile = qualification_for_model_id(model_id)
    return profile is not None and type(remote_model) is str and remote_model == profile.model_name


def matches_slicer_model_marker(data, model_id=None):
    """Return True when G-code bytes declare a qualified printer_model marker."""
    if not isinstance(data, (bytes, bytearray)):
        return False
    if model_id is not None:
        profile = qualification_for_model_id(model_id)
        return profile is not None and profile.gcode_model_marker in data
    return any(profile.gcode_model_marker in data for profile in QUALIFIED_PRINTERS.values())


def onboard_topology(model_id=KOBRA_X.model_id):
    """Return the qualified onboard filament-box topology for model_id, or None."""
    profile = qualification_for_model_id(model_id)
    return profile.onboard_box if profile is not None else None


def is_valid_onboard_slot(model_id, slot):
    """Return True when slot is an exact integer within the model's 1..N onboard range."""
    topology = onboard_topology(model_id)
    return topology is not None and type(slot) is int and 1 <= slot <= topology.slot_count


def _evidence_matches_slot_map(evidence, normalized_map):
    if normalized_map in evidence.slot_maps:
        return True
    slots = [slot for _, slot in normalized_map]
    has_shared_slot = len(set(slots)) < len(slots)
    if has_shared_slot:
        return evidence.allow_shared_onboard_slots
    return evidence.allow_any_distinct_onboard_slot_map


def is_start_hardware_validated(
    model_id,
    firmware,
    *,
    slot_map,
    materials,
    auto_leveling,
    vibration_compensation,
    flow_calibration,
):
    """Return True only for start combinations matching recorded live hardware evidence."""
    profile = qualification_for_model_id(model_id)
    if (
        profile is None
        or type(firmware) is not str
        or firmware not in profile.firmware_versions
        or any(type(flag) is not bool for flag in (auto_leveling, vibration_compensation, flow_calibration))
        or not isinstance(slot_map, Mapping)
        or not slot_map
        or not isinstance(materials, Mapping)
        or set(materials.keys()) != set(slot_map.keys())
    ):
        return False
    for paint_index, slot in slot_map.items():
        if (
            type(paint_index) is not int
            or paint_index < 0
            or not is_valid_onboard_slot(model_id, slot)
            or type(materials[paint_index]) is not str
        ):
            return False
    normalized_map = tuple(sorted(slot_map.items()))
    return any(
        firmware in evidence.firmware_versions
        and _evidence_matches_slot_map(evidence, normalized_map)
        and all(materials[paint_index] in evidence.materials for paint_index in slot_map)
        and auto_leveling is evidence.auto_leveling
        and vibration_compensation is evidence.vibration_compensation
        and flow_calibration is evidence.flow_calibration
        for evidence in profile.start_evidence
    )


def _operation_hardware_validated(model_id, firmware, flag_attr, firmwares_attr):
    profile = qualification_for_model_id(model_id)
    if profile is None or type(firmware) is not str or firmware not in profile.firmware_versions:
        return False
    validated_firmwares = getattr(profile, firmwares_attr)
    if validated_firmwares:
        return firmware in validated_firmwares
    return getattr(profile, flag_attr)


def is_control_hardware_validated(model_id, firmware):
    """Return True when lifecycle controls are hardware-validated for model_id and firmware."""
    return _operation_hardware_validated(
        model_id, firmware, "control_hardware_validated", "control_validated_firmwares"
    )


def is_delete_hardware_validated(model_id, firmware):
    """Return True when stored-file deletion is hardware-validated for model_id and firmware."""
    return _operation_hardware_validated(
        model_id, firmware, "delete_hardware_validated", "delete_validated_firmwares"
    )


def is_camera_hardware_validated(model_id, firmware):
    """Return True when camera operations are hardware-validated for model_id and firmware."""
    return _operation_hardware_validated(
        model_id, firmware, "camera_hardware_validated", "camera_validated_firmwares"
    )


def is_discovery_hardware_validated(model_id, firmware):
    """Return True when LAN discovery is hardware-validated for model_id and firmware."""
    return _operation_hardware_validated(
        model_id, firmware, "discovery_hardware_validated", "discovery_validated_firmwares"
    )


def is_light_hardware_validated(model_id, firmware):
    """Return True when chamber light control is hardware-validated for model_id and firmware."""
    return _operation_hardware_validated(
        model_id, firmware, "light_hardware_validated", "light_validated_firmwares"
    )


def is_preview_hardware_validated(model_id, firmware):
    """Return True when stored-file preview extraction is hardware-validated for model_id and firmware."""
    return _operation_hardware_validated(
        model_id, firmware, "preview_hardware_validated", "preview_validated_firmwares"
    )
