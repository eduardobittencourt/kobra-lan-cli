"""Read-only chamber LED status inspection and reversible single-shot on/off control.

Protocol reference: KX-Bridge f0ce700fbcc9b3aed54f1a142b4e0318bc11638e and
stribor/anycubic_kobrax 9e22712454b5c65fec6e33c92fd894a61f7f4d6f.
`light / query` was observed live on Kobra X model 20030 / FW 2.0.2.2 and 2.0.2.8;
`light / control` on/off transitions and optical camera confirmation were observed
live on Kobra X model 20030 / FW 2.0.2.8 on 2026-11-28 (hardware_light_validated=True
on 2.0.2.8, False on 2.0.2.2).
"""
from contextlib import ExitStack
import hashlib
from pathlib import Path
import time

from .config import ProtocolError
from .mqtt import MQTT, MQTTClosed, MQTTFailure
from .printer import payload_data
from .qualification import (
    QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
    QUALIFICATION_TIER_QUALIFIED,
    chamber_light_type_for_model_id,
    info_compatibility_issue,
    is_light_hardware_validated,
    require_qualified_tier,
)
from .upload import device_lock, ensure_directory_bound

CHAMBER_LIGHT_TYPE = 3
TARGET_WIRE = {
    "on": (1, 100),
    "off": (0, 0),
}
OBSERVED_STATUS = {
    "on": "light_observed_on",
    "off": "light_observed_off",
}
POLL_COUNT = 5
POLL_INTERVAL = 1
UNSUPPORTED_LIGHT_SCHEMA = "Unsupported printer light schema"


class LightUncertain(ProtocolError):
    """Post-publish rejection, communication, protocol, or interrupt failure retaining safe partial evidence."""

    def __init__(self, result, *, exit_code=3, message=None):
        super().__init__(
            message or "Chamber light outcome is uncertain; inspect light status before taking further action and never resend blindly"
        )
        self.result = result
        self.exit_code = exit_code if exit_code in (2, 3, 130) else 2


def parse_light_report(data, *, preferred_type=CHAMBER_LIGHT_TYPE, allow_single_fallback=False):
    """Validate and sanitize a light/query report payload for the chamber LED."""
    if not isinstance(data, dict):
        raise ProtocolError(UNSUPPORTED_LIGHT_SCHEMA)
    lights = data.get("lights")
    if not isinstance(lights, list):
        raise ProtocolError(UNSUPPORTED_LIGHT_SCHEMA)
    validated = []
    chamber = None
    for entry in lights:
        if not isinstance(entry, dict):
            raise ProtocolError(UNSUPPORTED_LIGHT_SCHEMA)
        light_type = entry.get("type")
        status = entry.get("status")
        brightness = entry.get("brightness")
        if (
            type(light_type) is not int
            or not (1 <= light_type <= 16)
            or type(status) is not int
            or status not in (0, 1)
            or type(brightness) is not int
            or not (0 <= brightness <= 100)
        ):
            raise ProtocolError(UNSUPPORTED_LIGHT_SCHEMA)
        parsed = {
            "present": True,
            "state": "on" if status == 1 else "off",
            "brightness": brightness,
            "light_type": light_type,
        }
        validated.append(parsed)
        if preferred_type is not None and light_type == preferred_type and chamber is None:
            chamber = parsed
    if chamber is None and allow_single_fallback and len(validated) == 1:
        chamber = validated[0]
    if chamber is None:
        return {
            "present": False,
            "state": "unknown",
            "brightness": None,
            "light_type": None,
        }
    return chamber


def _light_query_options(config):
    tier = getattr(config, "qualification_tier", QUALIFICATION_TIER_QUALIFIED)
    preferred_type = chamber_light_type_for_model_id(config.type_id, tier=tier)
    if preferred_type is None:
        preferred_type = CHAMBER_LIGHT_TYPE
    allow_single_fallback = tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY
    return tier, preferred_type, allow_single_fallback


def _query_qualified_light_state(client, config):
    tier, preferred_type, allow_single_fallback = _light_query_options(config)
    info = payload_data(client.query("info", require_fresh=True))
    if info_compatibility_issue(config.type_id, config.printer_id, info, tier=tier) is not None:
        if tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY:
            raise ProtocolError(
                "Fresh status could not establish experimental_readonly LAN-family model compatibility"
            )
        raise ProtocolError("Fresh status could not establish qualified Kobra X identity and firmware")
    light_data = payload_data(client.query("light", "query", require_fresh=True))
    return info, parse_light_report(
        light_data,
        preferred_type=preferred_type,
        allow_single_fallback=allow_single_fallback,
    )


def light_status(config):
    """Read-only chamber light inspection over one pinned MQTT session; writes no local state."""
    tier = getattr(config, "qualification_tier", QUALIFICATION_TIER_QUALIFIED)
    try:
        with MQTT(config) as client:
            info, parsed = _query_qualified_light_state(client, config)
    except MQTTClosed as error:
        raise ConnectionError("MQTT connection closed") from error
    return {
        "device_digest": hashlib.sha256(config.printer_id.encode()).hexdigest(),
        "qualification_tier": tier,
        "model": info["model"],
        "firmware": info["version"],
        "printer_state": info["state"],
        "light_present": parsed["present"],
        "light_state": parsed["state"],
        "brightness": parsed["brightness"],
        "light_type": parsed["light_type"],
        "experimental": True,
        "hardware_light_validated": is_light_hardware_validated(config.type_id, info["version"]),
    }


def set_light(config, target_state, state_dir):
    """Toggle the qualified Kobra X chamber LED on or off in one non-replaying MQTT session."""
    if target_state not in TARGET_WIRE:
        raise ProtocolError("Unsupported chamber light action")
    require_qualified_tier(config, f"light {target_state}")
    device_digest = hashlib.sha256(config.printer_id.encode()).hexdigest()
    device_dir = Path(state_dir) / device_digest[:16]
    with ExitStack() as resources:
        device_fd = resources.enter_context(device_lock(device_dir))
        ensure_directory_bound(device_dir, device_fd, f"light {target_state}")
        try:
            client = resources.enter_context(MQTT(config))
            info, before = _query_qualified_light_state(client, config)
        except MQTTClosed as error:
            raise ConnectionError("MQTT connection closed") from error
        if not before["present"]:
            raise ProtocolError("Printer reports no chamber light entry; no light command was sent")
        result = {
            "action": target_state,
            "wire_action": "control",
            "device_digest": device_digest,
            "model": info["model"],
            "firmware": info["version"],
            "printer_state": info["state"],
            "light_present": True,
            "light_state": before["state"],
            "brightness": before["brightness"],
            "light_type": before["light_type"],
            "status": f"light_already_{target_state}",
            "experimental": True,
            "hardware_light_validated": is_light_hardware_validated(config.type_id, info["version"]),
            "before": {
                "state": before["state"],
                "brightness": before["brightness"],
                "light_type": before["light_type"],
            },
        }
        if before["state"] == target_state:
            return result
        ensure_directory_bound(device_dir, device_fd, f"light {target_state}")
        wire_status, wire_brightness = TARGET_WIRE[target_state]
        result["status"] = "light_uncertain_no_retry"
        try:
            result["ack"] = client.set_light_once(
                wire_status,
                wire_brightness,
                light_type=before["light_type"],
            )
            confirmed = False
            for poll in range(POLL_COUNT):
                after = parse_light_report(
                    payload_data(client.query("light", "query", require_fresh=True))
                )
                result["after"] = {
                    "state": after["state"],
                    "brightness": after["brightness"],
                    "light_type": after["light_type"],
                }
                result["light_present"] = after["present"]
                result["light_state"] = after["state"]
                result["brightness"] = after["brightness"]
                result["light_type"] = after["light_type"]
                if after["present"] and after["state"] == target_state:
                    result["status"] = OBSERVED_STATUS[target_state]
                    confirmed = True
                    break
                if poll + 1 < POLL_COUNT:
                    time.sleep(POLL_INTERVAL)
            if not confirmed:
                result["status"] = "light_acknowledged_unconfirmed"
        except KeyboardInterrupt:
            result["status"] = "light_uncertain_no_retry"
            raise LightUncertain(
                result,
                exit_code=130,
                message="Chamber light control interrupted after publish; inspect light status before taking further action and never resend blindly",
            ) from None
        except Exception as error:
            if isinstance(error, MQTTFailure) and error.code == "light_rejected" and "ack" not in result:
                result["status"] = "light_rejected"
                raise LightUncertain(result, exit_code=2, message=str(error)) from None
            result["status"] = "light_uncertain_no_retry"
            raise LightUncertain(result, exit_code=3) from None
        return result
