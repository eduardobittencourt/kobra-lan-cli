"""Authoritative standalone release binary target registry and naming helpers."""
from dataclasses import dataclass
import platform


ARCHIVE_LICENSE_FILES = ("LICENSE", "NOTICE.md")
TAR_GZ_EXT = ".tar.gz"
ZIP_EXT = ".zip"
POSIX_EXECUTABLE = "kobra-lan"
WINDOWS_EXECUTABLE = "kobra-lan.exe"


@dataclass(frozen=True)
class BinaryTarget:
    """Metadata and canonical naming rules for one standalone release target."""

    name: str
    os_name: str
    arch: str
    archive_ext: str
    executable: str
    is_posix: bool

    def stem(self, version: str) -> str:
        """Return the canonical top-level archive directory name for version."""
        return f"kobra-lan-cli_{version}_{self.name}"

    def archive_name(self, version: str) -> str:
        """Return the canonical release archive filename for version."""
        return f"{self.stem(version)}{self.archive_ext}"

    def expected_members(self, version: str) -> tuple[str, ...]:
        """Return the sorted allowlisted file paths inside the release archive."""
        prefix = self.stem(version)
        return tuple(sorted((f"{prefix}/{self.executable}", *(f"{prefix}/{doc}" for doc in ARCHIVE_LICENSE_FILES))))


BINARY_TARGETS = (
    BinaryTarget("linux_amd64", "linux", "amd64", TAR_GZ_EXT, POSIX_EXECUTABLE, True),
    BinaryTarget("linux_arm64", "linux", "arm64", TAR_GZ_EXT, POSIX_EXECUTABLE, True),
    BinaryTarget("macos_arm64", "macos", "arm64", TAR_GZ_EXT, POSIX_EXECUTABLE, True),
    BinaryTarget("macos_x86_64", "macos", "x86_64", TAR_GZ_EXT, POSIX_EXECUTABLE, True),
    BinaryTarget("windows_amd64", "windows", "amd64", ZIP_EXT, WINDOWS_EXECUTABLE, False),
)

TARGETS_BY_NAME = {target.name: target for target in BINARY_TARGETS}
TARGET_NAMES = tuple(target.name for target in BINARY_TARGETS)

_HOST_MAP = {
    ("linux", "x86_64"): "linux_amd64",
    ("linux", "amd64"): "linux_amd64",
    ("linux", "aarch64"): "linux_arm64",
    ("linux", "arm64"): "linux_arm64",
    ("darwin", "arm64"): "macos_arm64",
    ("darwin", "aarch64"): "macos_arm64",
    ("darwin", "x86_64"): "macos_x86_64",
    ("darwin", "amd64"): "macos_x86_64",
    ("windows", "amd64"): "windows_amd64",
    ("windows", "x86_64"): "windows_amd64",
}


def get_target(name: str) -> BinaryTarget:
    """Look up a registered standalone target by name."""
    try:
        return TARGETS_BY_NAME[name]
    except KeyError:
        known = ", ".join(TARGET_NAMES)
        raise ValueError(f"Unsupported standalone target {name!r}; expected one of: {known}") from None


def detect_host_target(system: str | None = None, machine: str | None = None) -> str:
    """Resolve the current host platform to one of the registered target names."""
    resolved_system = (platform.system() if system is None else system).strip().lower()
    resolved_machine = (platform.machine() if machine is None else machine).strip().lower()
    key = (resolved_system, resolved_machine)
    if key not in _HOST_MAP:
        raise ValueError(f"Unsupported host platform for standalone binary: {resolved_system}/{resolved_machine}")
    return _HOST_MAP[key]


def expected_proof(target: BinaryTarget | str, version: str, sha256: str) -> dict[str, object]:
    """Return the canonical digest-bound acceptance proof payload for a standalone archive."""
    resolved = target if isinstance(target, BinaryTarget) else get_target(target)
    return {
        "target": resolved.name,
        "archive": resolved.archive_name(version),
        "version": version,
        "sha256": sha256,
        "passed": True,
    }
