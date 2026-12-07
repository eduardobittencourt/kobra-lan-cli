import ipaddress
import json
from dataclasses import dataclass, field
from pathlib import Path

from . import fs
from .qualification import (
    KOBRA_X,
    QUALIFICATION_TIER_QUALIFIED,
    ProtocolError,
    is_valid_qualification_tier,
    printer_profile_for_tier,
)


def validate_filename(value):
    """Validate a remote basename without echoing unsafe input."""
    if (not isinstance(value, str) or not value or not value.strip() or len(value) > 255
            or not value.isprintable() or value in (".", "..")
            or any(c in value for c in "/\\:?#")):
        raise ProtocolError("Filename guard must be a safe printable filename without path separators or URL characters")
    return value


@dataclass(repr=False)
class Config:
    host: str
    type_id: int
    printer_id: str
    mqtt_username: str = field(repr=False)
    mqtt_password: str = field(repr=False)
    client_cert: str
    client_key: str = field(repr=False)
    tls_sha256: str
    mqtt_port: int = 9883
    http_port: int = 18910
    qualification_tier: str = QUALIFICATION_TIER_QUALIFIED

    @classmethod
    def load(cls, path: Path):
        fs.check_private_file_path(
            path, error_cls=ProtocolError, message="Config must have permissions 0600"
        )
        config = cls(**json.loads(path.read_text(encoding="utf-8")))
        return config.validate()

    def validate(self):
        config = self
        text_fields = ('host', 'printer_id', 'mqtt_username', 'mqtt_password', 'client_cert', 'client_key', 'tls_sha256')
        if (any(not isinstance(getattr(config, field), str) for field in text_fields)
                or type(config.type_id) is not int
                or any(type(port) is not int or not 1 <= port <= 65535 for port in (config.mqtt_port, config.http_port))):
            raise ValueError('Invalid configuration field types or ports')
        ipaddress.IPv4Address(config.host)
        if not is_valid_qualification_tier(config.qualification_tier):
            raise ProtocolError("Unsupported qualification_tier in configuration")
        if printer_profile_for_tier(config.type_id, config.qualification_tier) is None:
            if config.qualification_tier == QUALIFICATION_TIER_QUALIFIED:
                raise ProtocolError(f"Only {KOBRA_X.short_name} model {KOBRA_X.model_id} is qualified")
            raise ProtocolError(
                "Only known Anycubic LAN-family models (20024-20029) are allowed in experimental_readonly tier"
            )
        if not config.printer_id.isalnum():
            raise ProtocolError("Invalid device identity")
        if len(config.tls_sha256) != 64:
            raise ProtocolError("TLS SHA-256 pin is required")
        bytes.fromhex(config.tls_sha256)
        for filename in [config.client_cert, config.client_key]:
            fs.check_private_file_path(
                filename,
                error_cls=ProtocolError,
                message="Client certificate/key must have permissions 0600",
            )
        return config

