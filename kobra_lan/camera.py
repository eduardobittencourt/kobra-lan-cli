"""Direct, bounded, token-redacted Kobra X LAN camera status, snapshot, and FLV piping."""
import errno
import hashlib
import http.client
import io
import os
from pathlib import Path
import re
import select
import shutil
import socket
import stat
import struct
import subprocess
import threading
import time
from urllib.parse import urlsplit
import uuid
import zlib

from . import fs
from .config import ProtocolError
from .mqtt import MQTT, MQTTClosed
from .printer import payload_data
from .qualification import (
    QUALIFICATION_TIER_EXPERIMENTAL_READONLY,
    QUALIFICATION_TIER_QUALIFIED,
    info_compatibility_issue,
    is_camera_hardware_validated,
)

CAMERA_STREAM_PORT = 18088
CAMERA_STREAM_PROTOCOL = "http-flv"
STREAM_PATH_RE = re.compile(r"^/live/[A-Za-z0-9_.-]{1,128}$")
UNSAFE_STREAM_URL_MSG = "Printer announced an invalid or unsafe camera stream URL"

DEFAULT_SNAPSHOT_TIMEOUT = 15
MAX_SNAPSHOT_TIMEOUT = 60
MAX_PIPE_TIMEOUT = 86400
MAX_PIPE_BYTES = 10 * 1024 * 1024 * 1024
MAX_SNAPSHOT_STREAM_BYTES = 8 * 1024 * 1024
MAX_IMAGE_BYTES = 32 * 1024 * 1024
MAX_PNG_RAW_BYTES = 128 * 1024 * 1024
CHUNK_SIZE = 16384
DEFAULT_CONNECT_TIMEOUT = 10
STOP_CAPTURE_TIMEOUT = 5

FLV_MAGIC = b"FLV"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
JPEG_MAGIC = b"\xff\xd8\xff"
INVALID_SNAPSHOT_IMAGE_MSG = "Decoded camera snapshot was not a valid image"
SUPPORTED_SNAPSHOT_FORMATS = {
    ".jpg": "jpeg",
    ".jpeg": "jpeg",
    ".png": "png",
}
PNG_COLOR_CHANNELS = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}
PNG_ALLOWED_DEPTHS = {
    0: frozenset({1, 2, 4, 8, 16}),
    2: frozenset({8, 16}),
    3: frozenset({1, 2, 4, 8}),
    4: frozenset({8, 16}),
    6: frozenset({8, 16}),
}
PNG_ADAM7_PASSES = (
    (0, 0, 8, 8),
    (4, 0, 8, 8),
    (0, 4, 4, 8),
    (2, 0, 4, 4),
    (0, 2, 2, 4),
    (1, 0, 2, 2),
    (0, 1, 1, 2),
)
JPEG_SOF_MARKERS = frozenset({
    0xC0, 0xC1, 0xC2, 0xC3,
    0xC5, 0xC6, 0xC7,
    0xC9, 0xCA, 0xCB,
    0xCD, 0xCE, 0xCF,
})


class CameraArgumentError(ProtocolError):
    """Invalid caller-supplied camera option or output path (exit 2 / invalid_arguments)."""


class CameraOperationError(ProtocolError):
    """Camera dependency, stream, or decode operational failure (exit 3 / operation_failed)."""

    def __init__(self, message):
        super().__init__(message)
        self.exit_code = 3


class _PartialBrokenPipe(BrokenPipeError):
    """BrokenPipeError carrying the partial byte count transferred before closure."""

    def __init__(self, bytes_written):
        super().__init__("Broken pipe")
        self.bytes_written = bytes_written


class _DeadlineSocket:
    """Socket wrapper enforcing an absolute monotonic deadline across multi-read HTTP calls."""

    def __init__(self, raw_sock, deadline):
        self._sock = raw_sock
        self._deadline = deadline
        self._nonblocking = False
        self._io_refs = 0
        self._closed = False

    def _apply_deadline(self):
        if self._nonblocking or self._deadline is None:
            return
        remaining = self._deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("HTTP deadline exceeded")
        self._sock.settimeout(remaining)

    def recv(self, bufsize, flags=0):
        self._apply_deadline()
        return self._sock.recv(bufsize, flags)

    def recv_into(self, buffer, nbytes=0, flags=0):
        self._apply_deadline()
        return self._sock.recv_into(buffer, nbytes, flags)

    def sendall(self, data, flags=0):
        self._apply_deadline()
        return self._sock.sendall(data, flags)

    def send(self, data, flags=0):
        self._apply_deadline()
        return self._sock.send(data, flags)

    def makefile(self, mode="r", buffering=None):
        raw = socket.SocketIO(self, mode)
        self._io_refs += 1
        if buffering is None or buffering < 0:
            buffering = io.DEFAULT_BUFFER_SIZE
        if buffering == 0:
            return raw
        return io.BufferedReader(raw, buffering)

    def _decref_socketios(self):
        if self._io_refs > 0:
            self._io_refs -= 1
        if self._closed and self._io_refs <= 0:
            self._sock.close()

    def fileno(self):
        return self._sock.fileno()

    def gettimeout(self):
        return self._sock.gettimeout()

    def settimeout(self, value):
        self._nonblocking = value is not None and value <= 0
        self._sock.settimeout(value)

    def setblocking(self, flag):
        self._nonblocking = not flag
        self._sock.setblocking(flag)

    def close(self):
        self._closed = True
        if self._io_refs <= 0:
            self._sock.close()

    def __getattr__(self, name):
        return getattr(self._sock, name)


class _DeadlineHTTPConnection(http.client.HTTPConnection):
    """HTTPConnection enforcing an absolute deadline across connect, headers, and body reads."""

    def __init__(self, host, port, *, timeout, deadline=None):
        super().__init__(host, port, timeout=timeout)
        self._deadline = deadline

    def connect(self):
        if self._deadline is not None:
            remaining = self._deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("HTTP connect deadline exceeded")
            self.timeout = min(self.timeout, remaining)
        super().connect()
        if self._deadline is not None and self.sock is not None:
            self.sock = _DeadlineSocket(self.sock, self._deadline)


def validate_stream_url(host, url, *, port=None):
    """Validate an announced local HTTP-FLV stream URL and return only its path.

    Accepts only plain HTTP targeting the exact paired IPv4 host and port with
    a bounded /live/<token> path and no userinfo, query, fragment, traversal,
    or control characters. Never includes the URL or token in error messages.
    """
    expected_port = CAMERA_STREAM_PORT if port is None else port
    if not isinstance(url, str) or not url:
        raise ProtocolError("Printer did not announce a valid local camera stream URL")
    if "?" in url or "#" in url or any(ord(c) <= 32 or ord(c) == 127 for c in url):
        raise ProtocolError(UNSAFE_STREAM_URL_MSG)
    try:
        parsed = urlsplit(url)
        parsed_port = parsed.port
    except ValueError:
        raise ProtocolError(UNSAFE_STREAM_URL_MSG) from None
    valid = (
        parsed.scheme == "http"
        and parsed.username is None
        and parsed.password is None
        and parsed.hostname == host
        and parsed_port == expected_port
        and parsed.netloc == f"{host}:{expected_port}"
        and not parsed.query
        and not parsed.fragment
        and STREAM_PATH_RE.fullmatch(parsed.path) is not None
        and ".." not in parsed.path.split("/")
    )
    if not valid:
        raise ProtocolError(UNSAFE_STREAM_URL_MSG)
    return parsed.path


def _extract_announced_stream_path(host, info):
    urls = info.get("urls")
    raw_url = urls.get("rtspUrl") if isinstance(urls, dict) else None
    if not isinstance(raw_url, str) or not raw_url:
        return None
    try:
        return validate_stream_url(host, raw_url)
    except ProtocolError:
        return None


def _parse_camera_present(peripherie):
    camera_flag = peripherie.get("camera")
    if type(camera_flag) is not int or camera_flag not in (0, 1):
        raise ProtocolError("Unsupported printer peripheral camera schema")
    return camera_flag == 1


def _parse_timelapse_supported(info):
    features = info.get("features")
    if isinstance(features, dict) and type(features.get("camera_timelapse_support")) is bool:
        return features["camera_timelapse_support"]
    return None


def _query_qualified_camera_state(client, config):
    tier = getattr(config, "qualification_tier", QUALIFICATION_TIER_QUALIFIED)
    info = payload_data(client.query("info", require_fresh=True))
    if info_compatibility_issue(config.type_id, config.printer_id, info, tier=tier) is not None:
        if tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY:
            raise ProtocolError(
                "Fresh status could not establish experimental_readonly LAN-family model compatibility"
            )
        raise ProtocolError("Fresh status could not establish qualified Kobra X identity and firmware")
    peripherie = payload_data(client.query("peripherie", "query", require_fresh=True))
    camera_present = _parse_camera_present(peripherie)
    return info, camera_present


def camera_status(config):
    """Read-only camera inspection over one pinned MQTT session; never touches port 18088."""
    tier = getattr(config, "qualification_tier", QUALIFICATION_TIER_QUALIFIED)
    try:
        with MQTT(config) as client:
            info, camera_present = _query_qualified_camera_state(client, config)
    except MQTTClosed as error:
        raise ConnectionError("MQTT connection closed") from error
    stream_path = _extract_announced_stream_path(config.host, info)
    stream_announced = stream_path is not None
    return {
        "device_digest": hashlib.sha256(config.printer_id.encode()).hexdigest(),
        "qualification_tier": tier,
        "model": info["model"],
        "firmware": info["version"],
        "printer_state": info["state"],
        "camera_present": camera_present,
        "timelapse_supported": _parse_timelapse_supported(info),
        "stream_url_announced": stream_announced,
        "stream_protocol": CAMERA_STREAM_PROTOCOL if stream_announced else None,
        "stream_port": CAMERA_STREAM_PORT if stream_announced else None,
        "experimental": True,
        "hardware_camera_validated": is_camera_hardware_validated(config.type_id, info["version"]),
    }


def _set_response_timeout(conn, response, timeout):
    sock = getattr(getattr(response.fp, "raw", None), "_sock", None) or conn.sock
    if sock is not None:
        try:
            sock.settimeout(timeout)
        except OSError:
            pass


def _read_flv_prefix(conn, response, deadline):
    buf = bytearray()
    while len(buf) < len(FLV_MAGIC):
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return b""
            _set_response_timeout(conn, response, remaining)
        chunk = response.read1(CHUNK_SIZE)
        if not chunk:
            break
        buf.extend(chunk)
    return bytes(buf)


def _open_flv_http(host, port, path, *, deadline=None):
    timeout = DEFAULT_CONNECT_TIMEOUT
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None, None, b""
        timeout = min(timeout, remaining)
    conn = _DeadlineHTTPConnection(host, port, timeout=timeout, deadline=deadline)
    response = None
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status not in (200, 206):
            response.close()
            conn.close()
            return None, None, b""
        first_chunk = _read_flv_prefix(conn, response, deadline)
        if len(first_chunk) < len(FLV_MAGIC) or not first_chunk.startswith(FLV_MAGIC):
            response.close()
            conn.close()
            return None, None, b""
        return conn, response, first_chunk
    except (OSError, http.client.HTTPException):
        if response is not None:
            response.close()
        conn.close()
        return None, None, b""


def _best_effort_stop_capture(config):
    """Send one bounded video/stopCapture without raising cleanup failures."""
    try:
        with MQTT(config, timeout=STOP_CAPTURE_TIMEOUT) as client:
            client.stop_video_capture_once()
        return True
    except (ProtocolError, OSError):
        return False


def _resolve_direct_stream_path(config, info, *, experimental_readonly):
    urls = info.get("urls")
    raw_url = urls.get("rtspUrl") if isinstance(urls, dict) else None
    if experimental_readonly and (raw_url is None or raw_url == ""):
        raise CameraOperationError(
            "Camera stream URL not announced; capture fallback is disabled on experimental_readonly profiles"
        )
    return validate_stream_url(config.host, raw_url)


def _raise_direct_read_unavailable(*, experimental_readonly):
    if experimental_readonly:
        raise CameraOperationError(
            "Camera stream unavailable over direct read; capture fallback is disabled on experimental_readonly profiles"
        )
    raise CameraOperationError(
        "Camera stream unavailable over direct read and --no-start-capture was specified"
    )


def _refresh_stream_after_start_capture(client, config):
    refreshed_info = payload_data(client.query("info", require_fresh=True))
    if info_compatibility_issue(config.type_id, config.printer_id, refreshed_info) is not None:
        raise ProtocolError("Fresh status could not establish qualified Kobra X identity and firmware")
    refreshed_urls = refreshed_info.get("urls")
    refreshed_raw = refreshed_urls.get("rtspUrl") if isinstance(refreshed_urls, dict) else None
    return validate_stream_url(config.host, refreshed_raw), refreshed_info["version"]


def _acquire_camera_stream(config, *, allow_start_capture=True, deadline=None):
    """Discover and open a validated local HTTP-FLV stream using read-only-first access.

    Returns (conn, response, first_chunk, firmware, capture_mode, start_capture_used).
    If fallback startCapture was sent and a subsequent step fails, sends best-effort
    stopCapture before re-raising.
    """
    tier = getattr(config, "qualification_tier", QUALIFICATION_TIER_QUALIFIED)
    experimental_readonly = tier == QUALIFICATION_TIER_EXPERIMENTAL_READONLY
    effective_allow_start_capture = allow_start_capture and not experimental_readonly
    start_capture_used = False
    try:
        with MQTT(config, deadline=deadline) as client:
            info, camera_present = _query_qualified_camera_state(client, config)
            if not camera_present:
                raise ProtocolError("Printer reports no camera attached")
            stream_path = _resolve_direct_stream_path(
                config, info, experimental_readonly=experimental_readonly
            )
            firmware = info["version"]

            conn, response, first_chunk = _open_flv_http(
                config.host, CAMERA_STREAM_PORT, stream_path, deadline=deadline
            )
            if conn is not None:
                return conn, response, first_chunk, firmware, "direct", False

            if not effective_allow_start_capture:
                _raise_direct_read_unavailable(experimental_readonly=experimental_readonly)

            if deadline is not None and time.monotonic() >= deadline:
                raise CameraOperationError("Camera stream timed out before fallback capture could start")

            start_capture_used = True
            client.start_video_capture_once()
            stream_path, firmware = _refresh_stream_after_start_capture(client, config)

        conn, response, first_chunk = _open_flv_http(
            config.host, CAMERA_STREAM_PORT, stream_path, deadline=deadline
        )
        if conn is None:
            raise CameraOperationError("Camera stream unavailable after starting capture")
        return conn, response, first_chunk, firmware, "start_capture", True
    except MQTTClosed as error:
        if start_capture_used:
            _best_effort_stop_capture(config)
        raise ConnectionError("MQTT connection closed") from error
    except BaseException:
        if start_capture_used:
            _best_effort_stop_capture(config)
        raise


def _check_existing_snapshot_entry(parent_handle, name, *, overwrite):
    try:
        existing = fs.stat_entry(parent_handle, name)
    except FileNotFoundError:
        return
    if fs.is_reparse_or_symlink(existing):
        raise ProtocolError("Snapshot --output must not be a symbolic link")
    if stat.S_ISDIR(existing.st_mode):
        raise CameraArgumentError("Snapshot --output must be a file path, not a directory")
    if not stat.S_ISREG(existing.st_mode):
        raise ProtocolError("Snapshot --output must be a regular file")
    if not overwrite:
        raise ProtocolError("Snapshot output path already exists; pass --overwrite to replace it")


def _resolve_snapshot_target(output_path):
    """Validate snapshot path and open its parent directory without following symlinks or junctions."""
    if not isinstance(output_path, (str, Path)) or not str(output_path).strip():
        raise CameraArgumentError("Snapshot --output must be a file path ending in .jpg, .jpeg, or .png")
    dest = Path(output_path)
    if ".." in dest.parts:
        raise CameraArgumentError("Snapshot --output must not contain parent-directory traversal ('..')")
    if dest.exists() and dest.is_dir() and not fs.is_reparse_or_symlink(os.lstat(dest)):
        raise CameraArgumentError("Snapshot --output must be a file path, not a directory")
    image_format = SUPPORTED_SNAPSHOT_FORMATS.get(dest.suffix.lower())
    if image_format is None:
        raise CameraArgumentError("Snapshot --output must end in .jpg, .jpeg, or .png")
    name = dest.name
    if (
        not name
        or name in (".", "..")
        or os.path.basename(name) != name
        or any(ch in name for ch in ("/", "\\", "\x00"))
    ):
        raise CameraArgumentError("Snapshot --output must end in .jpg, .jpeg, or .png")
    parent = dest.parent if str(dest.parent) else Path(".")
    parent_handle = fs.open_output_parent_nofollow(parent, "Snapshot", ProtocolError)
    return dest, parent_handle, name, image_format


def validate_snapshot_output(output_path, *, overwrite=False):
    """Validate snapshot output path and format before target lookup or network access."""
    dest, parent_handle, name, image_format = _resolve_snapshot_target(output_path)
    try:
        _check_existing_snapshot_entry(parent_handle, name, overwrite=overwrite)
    finally:
        parent_handle.close()
    return dest, image_format


def validate_snapshot_request(output_path, *, timeout=DEFAULT_SNAPSHOT_TIMEOUT, overwrite=False):
    """Run all pre-network snapshot checks: arguments, destination safety, and ffmpeg presence."""
    if type(timeout) is not int or not (1 <= timeout <= MAX_SNAPSHOT_TIMEOUT):
        raise CameraArgumentError(
            f"Snapshot --timeout accepts whole seconds from 1 to {MAX_SNAPSHOT_TIMEOUT}"
        )
    dest, image_format = validate_snapshot_output(output_path, overwrite=overwrite)
    ffmpeg_bin = shutil.which("ffmpeg")
    if ffmpeg_bin is None:
        raise CameraOperationError(
            "Camera snapshot requires external ffmpeg on PATH; install ffmpeg or use kobra-lan camera pipe"
        )
    return dest, image_format, ffmpeg_bin


def _read_png_chunk(data, pos):
    if pos + 12 > len(data):
        return None
    chunk_len = struct.unpack("!I", data[pos:pos + 4])[0]
    end = pos + 12 + chunk_len
    if end > len(data):
        return None
    chunk_type = data[pos + 4:pos + 8]
    payload = data[pos + 8:pos + 8 + chunk_len]
    expected_crc = struct.unpack("!I", data[pos + 8 + chunk_len:end])[0]
    if (zlib.crc32(chunk_type + payload) & 0xFFFFFFFF) != expected_crc:
        return None
    return chunk_type, payload, end


def _png_scanline_layout(width, height, bit_depth, color_type, interlace):
    channels = PNG_COLOR_CHANNELS.get(color_type)
    if channels is None or bit_depth not in PNG_ALLOWED_DEPTHS[color_type]:
        return None
    if interlace == 0:
        return [(height, (width * channels * bit_depth + 7) // 8)]
    if interlace != 1:
        return None
    layout = []
    for x0, y0, dx, dy in PNG_ADAM7_PASSES:
        pw = (width - x0 + dx - 1) // dx
        ph = (height - y0 + dy - 1) // dy
        if pw > 0 and ph > 0:
            layout.append((ph, (pw * channels * bit_depth + 7) // 8))
    return layout


def _valid_plte_chunk(payload, color_type, bit_depth, seen_plte, seen_idat):
    if seen_plte or seen_idat or color_type in (0, 4):
        return False
    length = len(payload)
    if length < 3 or length > 768 or length % 3 != 0:
        return False
    if color_type == 3 and (length // 3) > (1 << bit_depth):
        return False
    return True


def _valid_png_iend(idat_parts, payload, pos, total_len, color_type, seen_plte):
    if not idat_parts or payload or pos != total_len:
        return False
    return color_type != 3 or seen_plte


def _consume_png_body_chunk(chunk_type, payload, idat_parts, idat_ended, seen_plte, color_type, bit_depth):
    if chunk_type == b"PLTE":
        if not _valid_plte_chunk(payload, color_type, bit_depth, seen_plte, bool(idat_parts)):
            return None
        return idat_ended, True
    if chunk_type == b"IDAT":
        if idat_ended:
            return None
        idat_parts.append(payload)
        return False, seen_plte
    if (chunk_type[0] & 0x20) == 0:
        return None
    return idat_ended or bool(idat_parts), seen_plte


def _collect_png_idat(data, pos, *, color_type, bit_depth):
    idat_parts = []
    idat_ended = False
    seen_plte = False
    while pos < len(data):
        chunk = _read_png_chunk(data, pos)
        if chunk is None:
            return None
        chunk_type, payload, pos = chunk
        if chunk_type == b"IEND":
            if _valid_png_iend(idat_parts, payload, pos, len(data), color_type, seen_plte):
                return idat_parts
            return None
        step = _consume_png_body_chunk(
            chunk_type, payload, idat_parts, idat_ended, seen_plte, color_type, bit_depth
        )
        if step is None:
            return None
        idat_ended, seen_plte = step
    return None


def _validate_png_scanlines(raw, layout):
    offset = 0
    for rows, stride in layout:
        row_bytes = 1 + stride
        for _ in range(rows):
            if raw[offset] > 4:
                return False
            offset += row_bytes
    return offset == len(raw)


def _validate_png_idat(idat_parts, layout, *, max_raw_bytes=MAX_PNG_RAW_BYTES):
    expected = sum(rows * (1 + stride) for rows, stride in layout)
    if expected <= 0 or expected > max_raw_bytes:
        return False
    decomp = zlib.decompressobj()
    try:
        raw = decomp.decompress(b"".join(idat_parts), expected + 1)
    except zlib.error:
        return False
    if not decomp.eof or decomp.unconsumed_tail or decomp.unused_data or len(raw) != expected:
        return False
    return _validate_png_scanlines(raw, layout)


def validate_png_bytes(
    data,
    *,
    max_bytes=MAX_IMAGE_BYTES,
    max_dimension=None,
    max_raw_bytes=MAX_PNG_RAW_BYTES,
):
    """Validate PNG signature, chunks, CRCs, bounded dimensions, and IDAT scanlines in pure Python."""
    if not isinstance(data, (bytes, bytearray)) or not data or len(data) > max_bytes:
        return None
    if len(data) < 33 or data[:8] != PNG_MAGIC:
        return None
    first = _read_png_chunk(data, 8)
    if first is None or first[0] != b"IHDR" or len(first[1]) != 13:
        return None
    width, height, bit_depth, color_type, compression, filter_method, interlace = struct.unpack(
        "!IIBBBBB", first[1]
    )
    if width <= 0 or height <= 0 or compression != 0 or filter_method != 0:
        return None
    if max_dimension is not None and (width > max_dimension or height > max_dimension):
        return None
    layout = _png_scanline_layout(width, height, bit_depth, color_type, interlace)
    if layout is None:
        return None
    idat_parts = _collect_png_idat(data, first[2], color_type=color_type, bit_depth=bit_depth)
    if idat_parts is None or not _validate_png_idat(idat_parts, layout, max_raw_bytes=max_raw_bytes):
        return None
    return (width, height)


def _parse_png_dimensions(data):
    return validate_png_bytes(data)


def _next_jpeg_marker(data, index):
    length = len(data)
    if index >= length or data[index] != 0xFF:
        return None, length
    while index < length and data[index] == 0xFF:
        index += 1
    if index >= length:
        return None, length
    return data[index], index + 1


def _read_jpeg_segment(data, index):
    length = len(data)
    if index + 2 > length:
        return None
    seg_len = struct.unpack("!H", data[index:index + 2])[0]
    if seg_len < 2 or index + seg_len > length:
        return None
    return seg_len


def _extract_sof_dimensions(data, index, seg_len):
    if seg_len < 7:
        return None
    height, width = struct.unpack("!HH", data[index + 3:index + 7])
    return (width, height) if width > 0 and height > 0 else None


def _is_standalone_jpeg_marker(marker):
    return marker == 0x01 or 0xD0 <= marker <= 0xD7


def _skip_jpeg_scan_data(data, index):
    seg_len = _read_jpeg_segment(data, index)
    if seg_len is None:
        return None
    scan_start = index + seg_len
    pos = scan_start
    length = len(data)
    while pos < length:
        ff_pos = data.find(0xFF, pos)
        if ff_pos == -1:
            return None
        next_pos = ff_pos
        while next_pos < length and data[next_pos] == 0xFF:
            next_pos += 1
        if next_pos >= length:
            return None
        marker = data[next_pos]
        if marker == 0x00 or 0xD0 <= marker <= 0xD7:
            pos = next_pos + 1
            continue
        return ff_pos if ff_pos > scan_start else None
    return None


def _step_jpeg_segment(data, index, marker, dims, seen_dqt, seen_sos):
    if marker == 0xDA:
        next_index = _skip_jpeg_scan_data(data, index)
        return None if next_index is None else (next_index, dims, seen_dqt, True)
    if _is_standalone_jpeg_marker(marker):
        return index, dims, seen_dqt, seen_sos
    seg_len = _read_jpeg_segment(data, index)
    if seg_len is None:
        return None
    if marker == 0xDB:
        seen_dqt = True
    elif marker in JPEG_SOF_MARKERS and dims is None:
        dims = _extract_sof_dimensions(data, index, seg_len)
    return index + seg_len, dims, seen_dqt, seen_sos


def _parse_jpeg_dimensions(data):
    if len(data) < 4 or data[:3] != JPEG_MAGIC:
        return None
    index = 2
    length = len(data)
    dims = None
    seen_dqt = False
    seen_sos = False
    while index < length:
        marker, index = _next_jpeg_marker(data, index)
        if marker is None:
            return None
        if marker == 0xD9:
            return dims if (dims and seen_dqt and seen_sos and index == length) else None
        step = _step_jpeg_segment(data, index, marker, dims, seen_dqt, seen_sos)
        if step is None:
            return None
        index, dims, seen_dqt, seen_sos = step
    return None


def parse_image_dimensions(data, image_format):
    """Validate magic bytes and parse (width, height) from PNG or JPEG bytes in pure Python."""
    if not isinstance(data, (bytes, bytearray)) or not data or len(data) > MAX_IMAGE_BYTES:
        return None
    if image_format == "png":
        return _parse_png_dimensions(data)
    if image_format == "jpeg":
        return _parse_jpeg_dimensions(data)
    return None


def _response_socket(conn, response):
    return getattr(getattr(response.fp, "raw", None), "_sock", None) or conn.sock


def _response_has_buffered_data(response, sock):
    """Return True if response.fp already holds buffered payload bytes without blocking."""
    fp = getattr(response, "fp", None)
    peek = getattr(fp, "peek", None)
    if peek is None:
        return False
    prev_timeout = sock.gettimeout()
    sock.setblocking(False)
    try:
        buffered = peek(4) if getattr(response, "chunked", False) else peek(1)
        if getattr(response, "chunked", False):
            return bool(buffered.lstrip(b"\r\n"))
        return bool(buffered)
    except (OSError, ValueError):
        return False
    finally:
        try:
            sock.settimeout(prev_timeout)
        except OSError:
            pass


def _wait_socket_readable(conn, response, deadline, *, proc=None):
    """Poll socket readability without triggering SocketIO timeout corruption."""
    sock = _response_socket(conn, response)
    if sock is None:
        return True
    if _response_has_buffered_data(response, sock):
        return True
    while True:
        if proc is not None and proc.poll() is not None:
            return False
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        ready, _, _ = select.select([sock], [], [], min(0.2, remaining))
        if ready:
            return True


def _wait_fd_writable(fd, deadline, proc):
    """Wait one bounded slice for fd writability; return 'ready', 'retry', or 'stop'."""
    if proc is not None and proc.poll() is not None:
        return "stop"
    remaining = None if deadline is None else (deadline - time.monotonic())
    if remaining is not None and remaining <= 0:
        return "stop"
    wait_s = 0.2 if remaining is None else min(0.2, remaining)
    _, writable, _ = select.select([], [fd], [], wait_s)
    return "ready" if writable else "retry"


_REAL_OS_WRITE = os.write
_WINDOWS_PIPE_WRITE_CHUNK = 1024
_WIN_ERROR_BROKEN_PIPE = 109
_WIN_ERROR_NO_DATA = 232
_WIN_ERROR_OPERATION_ABORTED = 995


def _write_chunk_windows(fd, chunk, total_written):
    if os.write is not _REAL_OS_WRITE:
        try:
            return os.write(fd, chunk), True
        except BrokenPipeError:
            raise _PartialBrokenPipe(total_written) from None
        except OSError as err:
            if getattr(err, "winerror", None) in (_WIN_ERROR_BROKEN_PIPE, _WIN_ERROR_NO_DATA) or err.errno in (
                errno.EPIPE,
                errno.EINVAL,
            ):
                raise _PartialBrokenPipe(total_written) from None
            raise
    written, err = fs.win_write_fd(fd, chunk)
    if err == 0:
        return written, True
    if err == _WIN_ERROR_OPERATION_ABORTED:
        return written, False
    if err in (_WIN_ERROR_BROKEN_PIPE, _WIN_ERROR_NO_DATA):
        raise _PartialBrokenPipe(total_written + written) from None
    raise OSError(errno.EIO, f"Windows pipe write failed ({err})")


def _write_fd_windows_unbounded(fd, view):
    total_written = 0
    while view:
        written, ok = _write_chunk_windows(fd, view[:_WINDOWS_PIPE_WRITE_CHUNK], total_written)
        total_written += written
        if not ok or written <= 0:
            return total_written, False
        view = view[written:]
    return total_written, True


def _windows_write_worker(fd, view, cancel, done, state):
    state["tid"] = threading.get_native_id()
    remaining_view = view
    try:
        while remaining_view and not cancel.is_set():
            written, ok = _write_chunk_windows(
                fd, remaining_view[:_WINDOWS_PIPE_WRITE_CHUNK], state["written"]
            )
            state["written"] += written
            if not ok or written <= 0:
                return
            remaining_view = remaining_view[written:]
        state["completed"] = not remaining_view
    except BaseException as exc:
        if not cancel.is_set():
            state["error"] = exc
    finally:
        done.set()


def _wait_windows_writer(done, deadline, proc):
    while not done.is_set():
        if proc is not None and proc.poll() is not None:
            return False
        if deadline is not None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return False
            wait_s = min(0.05, remaining) if proc is not None else remaining
        else:
            wait_s = 0.05
        if done.wait(wait_s):
            return True
    return True


def _stop_windows_writer(thread, state, cancel, done):
    cancel.set()
    while thread.is_alive():
        tid = state["tid"]
        if tid is not None:
            fs.cancel_synchronous_io(tid)
        done.wait(0.02)
        thread.join(timeout=0.05)


def _write_fd_windows(fd, view, deadline, proc):
    if deadline is None and proc is None:
        return _write_fd_windows_unbounded(fd, view)
    if proc is not None and proc.poll() is not None:
        return 0, False
    if deadline is not None and time.monotonic() >= deadline:
        return 0, False
    cancel = threading.Event()
    done = threading.Event()
    state = {"written": 0, "completed": False, "error": None, "tid": None}
    thread = threading.Thread(
        target=_windows_write_worker,
        args=(fd, view, cancel, done, state),
        daemon=True,
    )
    thread.start()
    try:
        completed = _wait_windows_writer(done, deadline, proc)
    except BaseException:
        _stop_windows_writer(thread, state, cancel, done)
        raise
    if completed:
        thread.join()
    else:
        _stop_windows_writer(thread, state, cancel, done)
    if state["error"] is not None:
        raise state["error"]
    return state["written"], state["completed"]


def _write_fd_posix(fd, view, deadline, proc):
    total_written = 0
    was_blocking = os.get_blocking(fd)
    os.set_blocking(fd, False)
    try:
        while view:
            state = _wait_fd_writable(fd, deadline, proc)
            if state == "stop":
                return total_written, False
            if state == "retry":
                continue
            try:
                written = os.write(fd, view)
            except BlockingIOError:
                continue
            except BrokenPipeError:
                raise _PartialBrokenPipe(total_written) from None
            if written <= 0:
                return total_written, False
            total_written += written
            view = view[written:]
        return total_written, True
    finally:
        try:
            os.set_blocking(fd, was_blocking)
        except OSError:
            pass


def _write_fd_with_deadline(fd, data, deadline, *, proc=None):
    """Write bytes to a file descriptor before deadline; return (bytes_written, completed)."""
    view = memoryview(data)
    if fs.IS_WINDOWS:
        return _write_fd_windows(fd, view, deadline, proc)
    return _write_fd_posix(fd, view, deadline, proc)


def _feed_flv_to_ffmpeg(proc, conn, response, first_chunk, deadline):
    streamed = 0
    stdin_fd = proc.stdin.fileno()
    try:
        written, ok = _write_fd_with_deadline(stdin_fd, first_chunk, deadline, proc=proc)
        streamed += written
        if not ok:
            return
        while streamed < MAX_SNAPSHOT_STREAM_BYTES and proc.poll() is None:
            if not _wait_socket_readable(conn, response, deadline, proc=proc):
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            _set_response_timeout(conn, response, remaining)
            try:
                chunk = response.read1(min(CHUNK_SIZE, MAX_SNAPSHOT_STREAM_BYTES - streamed))
            except (OSError, http.client.HTTPException):
                break
            if not chunk:
                break
            written, ok = _write_fd_with_deadline(stdin_fd, chunk, deadline, proc=proc)
            streamed += written
            if not ok:
                break
    except OSError:
        pass
    finally:
        try:
            proc.stdin.close()
        except OSError:
            pass


def _kill_ffmpeg_process(proc):
    if proc.poll() is not None:
        return
    if fs.IS_WINDOWS:
        try:
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(proc.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired):
            pass
    if proc.poll() is None:
        try:
            proc.kill()
        except OSError:
            pass


def _wait_killed_ffmpeg(proc):
    try:
        proc.wait(timeout=2)
    except subprocess.TimeoutExpired:
        pass


def _finish_ffmpeg(proc, deadline):
    remaining = max(0.1, deadline - time.monotonic())
    try:
        proc.wait(timeout=remaining)
    except subprocess.TimeoutExpired:
        _kill_ffmpeg_process(proc)
        _wait_killed_ffmpeg(proc)
        raise CameraOperationError("Timed out decoding camera snapshot") from None
    if proc.returncode != 0:
        raise CameraOperationError("ffmpeg failed to decode a frame from the camera stream")


def _decode_snapshot_with_ffmpeg(ffmpeg_bin, image_format, conn, response, first_chunk, out_fd, deadline):
    codec = "png" if image_format == "png" else "mjpeg"
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-probesize",
        "131072",
        "-analyzeduration",
        "1000000",
        "-f",
        "flv",
        "-i",
        "pipe:0",
        "-frames:v",
        "1",
        "-c:v",
        codec,
        "-f",
        "image2pipe",
        "pipe:1",
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.PIPE,
            stdout=out_fd,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        raise CameraOperationError("Failed to start external ffmpeg process") from None

    watchdog = None
    if fs.IS_WINDOWS:
        wait_s = max(0.01, deadline - time.monotonic())
        watchdog = threading.Timer(wait_s, _kill_ffmpeg_process, args=(proc,))
        watchdog.daemon = True
        watchdog.start()
    try:
        _feed_flv_to_ffmpeg(proc, conn, response, first_chunk, deadline)
        _finish_ffmpeg(proc, deadline)
    except BaseException:
        _kill_ffmpeg_process(proc)
        _wait_killed_ffmpeg(proc)
        raise
    finally:
        if watchdog is not None:
            watchdog.cancel()


def _read_snapshot_fd(tmp_fd):
    size = os.fstat(tmp_fd).st_size
    if size <= 0 or size > MAX_IMAGE_BYTES:
        raise CameraOperationError("Decoded camera snapshot was empty or exceeded size limit")
    os.lseek(tmp_fd, 0, os.SEEK_SET)
    chunks = []
    remaining = MAX_IMAGE_BYTES + 1
    while remaining > 0:
        part = os.read(tmp_fd, min(65536, remaining))
        if not part:
            break
        chunks.append(part)
        remaining -= len(part)
    image_bytes = b"".join(chunks)
    if not image_bytes or len(image_bytes) > MAX_IMAGE_BYTES:
        raise CameraOperationError("Decoded camera snapshot was empty or exceeded size limit")
    return image_bytes


def _verify_snapshot_decodable(ffmpeg_bin, image_format, image_bytes, deadline):
    """Verify the encoded snapshot decodes cleanly without errors via strict ffmpeg."""
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise CameraOperationError("Timed out verifying decoded camera snapshot")
    codec = "png" if image_format == "png" else "mjpeg"
    cmd = [
        ffmpeg_bin,
        "-hide_banner",
        "-loglevel",
        "error",
        "-err_detect",
        "+explode",
        "-xerror",
        "-f",
        "image2pipe",
        "-vcodec",
        codec,
        "-i",
        "pipe:0",
        "-frames:v",
        "1",
        "-f",
        "null",
        "-",
    ]
    try:
        result = subprocess.run(
            cmd,
            input=image_bytes,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=remaining,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise CameraOperationError("Timed out verifying decoded camera snapshot") from None
    except OSError:
        raise CameraOperationError("Failed to verify decoded camera snapshot") from None
    if result.returncode != 0:
        raise CameraOperationError(INVALID_SNAPSHOT_IMAGE_MSG)


def _publish_snapshot_at(parent_handle, tmp_name, dest_name, *, overwrite):
    if overwrite:
        _check_existing_snapshot_entry(parent_handle, dest_name, overwrite=True)
        fs.replace_entry(parent_handle, tmp_name, dest_name)
        fs.sync_directory(parent_handle)
        return
    try:
        fs.link_entry(parent_handle, tmp_name, parent_handle, dest_name)
    except FileExistsError:
        raise ProtocolError("Snapshot output path already exists; pass --overwrite to replace it") from None
    fs.unlink_entry(parent_handle, tmp_name)
    fs.sync_directory(parent_handle)


def _validate_png_filename(name, label, error_cls):
    if (
        not name
        or name in (".", "..")
        or os.path.basename(name) != name
        or any(ch in name for ch in ("/", "\\", "\x00"))
    ):
        raise error_cls(f"{label} --output must end in .png")


def _open_parent_nofollow(parent, label, error_cls):
    """Open parent directory by walking every component without following symlinks or reparse points."""
    return fs.open_output_parent_nofollow(parent, label, error_cls)


def _check_existing_png_entry(parent_handle, safe_name, *, overwrite, label, error_cls):
    try:
        existing = fs.stat_entry(parent_handle, safe_name)
    except FileNotFoundError:
        return
    if fs.is_reparse_or_symlink(existing):
        raise error_cls(f"{label} --output must not be a symbolic link")
    if stat.S_ISDIR(existing.st_mode):
        raise error_cls(f"{label} --output must be a file path, not a directory")
    if not stat.S_ISREG(existing.st_mode):
        raise error_cls(f"{label} --output must be a regular file")
    if not overwrite:
        raise error_cls(f"{label} output path already exists; pass --overwrite to replace it")


def _open_png_output_parent(output_path, *, overwrite=False, label="PNG", error_cls=CameraArgumentError):
    if not isinstance(output_path, (str, Path)) or not str(output_path).strip():
        raise error_cls(f"{label} --output must be a file path ending in .png")
    dest = Path(output_path)
    if ".." in dest.parts:
        raise error_cls(f"{label} --output must not contain parent-directory traversal ('..')")
    if dest.suffix.lower() != ".png":
        raise error_cls(f"{label} --output must end in .png")
    name = dest.name
    _validate_png_filename(name, label, error_cls)
    safe_name = os.path.basename(name)
    parent = dest.parent if str(dest.parent) else Path(".")
    parent_handle = _open_parent_nofollow(parent, label, error_cls)
    try:
        _check_existing_png_entry(parent_handle, safe_name, overwrite=overwrite, label=label, error_cls=error_cls)
        return dest, parent_handle, safe_name
    except BaseException:
        parent_handle.close()
        raise


def validate_png_output_path(output_path, *, overwrite=False, label="PNG", error_cls=CameraArgumentError):
    """Validate a .png output path inside an existing non-symlink directory without following symlinks."""
    dest, parent_handle, safe_name = _open_png_output_parent(
        output_path, overwrite=overwrite, label=label, error_cls=error_cls
    )
    parent_handle.close()
    return dest, safe_name


def write_png_output_atomic(
    output_path,
    png_bytes,
    *,
    overwrite=False,
    temp_prefix=".kobra-lan-png-",
    label="PNG",
    error_cls=CameraArgumentError,
):
    """Write validated PNG bytes atomically to output_path without following symlinks or reparse points."""
    dest, parent_handle, dest_name = _open_png_output_parent(
        output_path, overwrite=overwrite, label=label, error_cls=error_cls
    )
    try:
        safe_dest = os.path.basename(dest_name)
        if safe_dest != dest_name or safe_dest in ("", ".", ".."):
            raise error_cls(f"{label} --output must end in .png")
        fs.write_binary_atomic(
            parent_handle,
            safe_dest,
            png_bytes,
            overwrite=overwrite,
            temp_prefix=temp_prefix,
            suffix=".png",
            exists_error=error_cls(f"{label} output path already exists; pass --overwrite to replace it"),
            before_replace=lambda: _check_existing_png_entry(
                parent_handle, safe_dest, overwrite=True, label=label, error_cls=error_cls
            ),
        )
    finally:
        parent_handle.close()
    return dest


def camera_snapshot(
    config,
    output_path,
    *,
    timeout=DEFAULT_SNAPSHOT_TIMEOUT,
    overwrite=False,
    allow_start_capture=True,
):
    """Capture one JPEG or PNG frame via stdin-piped ffmpeg and atomic file publication."""
    dest, image_format, ffmpeg_bin = validate_snapshot_request(
        output_path, timeout=timeout, overwrite=overwrite
    )
    deadline = time.monotonic() + timeout
    conn, response, first_chunk, firmware, capture_mode, start_capture_used = _acquire_camera_stream(
        config, allow_start_capture=allow_start_capture, deadline=deadline
    )
    stop_capture_sent = False
    tmp_name = None
    tmp_fd = None
    parent_handle = None
    try:
        _, parent_handle, dest_name, _ = _resolve_snapshot_target(output_path)
        candidate = f".kobra-lan-snapshot-{uuid.uuid4().hex}{dest.suffix.lower()}"
        tmp_fd = fs.create_private_file(
            parent_handle,
            candidate,
            binary=True,
            read_write=True,
            private=True,
        )
        tmp_name = candidate

        _decode_snapshot_with_ffmpeg(
            ffmpeg_bin, image_format, conn, response, first_chunk, tmp_fd, deadline
        )

        try:
            image_bytes = _read_snapshot_fd(tmp_fd)
        except OSError:
            raise CameraOperationError("Decoded camera snapshot could not be read") from None

        dimensions = parse_image_dimensions(image_bytes, image_format)
        if dimensions is None:
            raise CameraOperationError(INVALID_SNAPSHOT_IMAGE_MSG)
        _verify_snapshot_decodable(ffmpeg_bin, image_format, image_bytes, deadline)
        width, height = dimensions
        digest = hashlib.sha256(image_bytes).hexdigest()

        os.close(tmp_fd)
        tmp_fd = None
        _publish_snapshot_at(parent_handle, tmp_name, dest_name, overwrite=overwrite)
        tmp_name = None
    finally:
        response.close()
        conn.close()
        if tmp_fd is not None:
            os.close(tmp_fd)
        if tmp_name is not None and parent_handle is not None:
            try:
                fs.unlink_entry(parent_handle, tmp_name)
            except OSError:
                pass
        if parent_handle is not None:
            parent_handle.close()
        if start_capture_used:
            stop_capture_sent = _best_effort_stop_capture(config)

    return {
        "output_path": str(dest),
        "format": image_format,
        "bytes": len(image_bytes),
        "sha256": digest,
        "width": width,
        "height": height,
        "capture_mode": capture_mode,
        "start_capture_used": start_capture_used,
        "stop_capture_sent": stop_capture_sent,
        "experimental": True,
        "hardware_camera_validated": is_camera_hardware_validated(config.type_id, firmware),
    }


def validate_pipe_options(*, timeout=None, max_bytes=None):
    """Validate optional camera pipe timeout and max-bytes bounds before network access."""
    if timeout is not None and (type(timeout) is not int or not (1 <= timeout <= MAX_PIPE_TIMEOUT)):
        raise CameraArgumentError(
            f"Pipe --timeout accepts whole seconds from 1 to {MAX_PIPE_TIMEOUT}"
        )
    if max_bytes is not None and (type(max_bytes) is not int or not (1 <= max_bytes <= MAX_PIPE_BYTES)):
        raise CameraArgumentError(
            f"Pipe --max-bytes accepts whole bytes from 1 to {MAX_PIPE_BYTES}"
        )


def _stream_fileno(output_stream):
    fileno = getattr(output_stream, "fileno", None)
    if fileno is None:
        return None
    try:
        fd = fileno()
    except (OSError, ValueError):
        return None
    return fd if isinstance(fd, int) and fd >= 0 else None


def _write_stream_all(output_stream, chunk):
    view = memoryview(chunk)
    total = 0
    try:
        while view:
            written = output_stream.write(view)
            if type(written) is not int or written <= 0 or written > len(view):
                raise CameraOperationError("Camera pipe output stream made no progress")
            total += written
            view = view[written:]
        output_stream.flush()
    except BrokenPipeError:
        raise _PartialBrokenPipe(total) from None
    return total, True


def _write_pipe_chunk(output_stream, chunk, max_bytes, written, *, deadline=None):
    if max_bytes is not None:
        remaining_bytes = max_bytes - written
        if remaining_bytes <= 0:
            return 0, True
        chunk = chunk[:remaining_bytes]
    if not chunk:
        return 0, True
    fd = _stream_fileno(output_stream)
    if fd is not None:
        return _write_fd_with_deadline(fd, chunk, deadline)
    return _write_stream_all(output_stream, chunk)


def _read_next_pipe_chunk(conn, response, deadline, to_read):
    if deadline is not None:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return b""
        _set_response_timeout(conn, response, remaining)
    else:
        _set_response_timeout(conn, response, None)
    try:
        return response.read1(to_read)
    except TimeoutError:
        if deadline is not None and time.monotonic() >= deadline:
            return b""
        raise CameraOperationError("Camera stream timed out") from None
    except (OSError, http.client.HTTPException):
        raise CameraOperationError("Camera stream connection failed") from None


def _stream_flv_to_output(conn, response, first_chunk, output_stream, deadline, max_bytes):
    bytes_written = 0
    try:
        count, ok = _write_pipe_chunk(output_stream, first_chunk, max_bytes, bytes_written, deadline=deadline)
        bytes_written += count
        if not ok:
            return bytes_written, False
        while max_bytes is None or bytes_written < max_bytes:
            to_read = CHUNK_SIZE if max_bytes is None else min(CHUNK_SIZE, max_bytes - bytes_written)
            chunk = _read_next_pipe_chunk(conn, response, deadline, to_read)
            if not chunk:
                break
            count, ok = _write_pipe_chunk(output_stream, chunk, max_bytes, bytes_written, deadline=deadline)
            bytes_written += count
            if not ok:
                break
        return bytes_written, False
    except _PartialBrokenPipe as error:
        return bytes_written + error.bytes_written, True
    except BrokenPipeError:
        return bytes_written, True


def camera_pipe(
    config,
    output_stream,
    *,
    timeout=None,
    max_bytes=None,
    allow_start_capture=True,
):
    """Stream raw validated HTTP-FLV bytes directly to output_stream without ffmpeg."""
    validate_pipe_options(timeout=timeout, max_bytes=max_bytes)
    deadline = (time.monotonic() + timeout) if timeout is not None else None
    conn, response, first_chunk, firmware, capture_mode, start_capture_used = _acquire_camera_stream(
        config, allow_start_capture=allow_start_capture, deadline=deadline
    )
    stop_capture_sent = False
    try:
        bytes_written, broken_pipe = _stream_flv_to_output(
            conn, response, first_chunk, output_stream, deadline, max_bytes
        )
    finally:
        response.close()
        conn.close()
        if start_capture_used:
            stop_capture_sent = _best_effort_stop_capture(config)

    return {
        "bytes_written": bytes_written,
        "capture_mode": capture_mode,
        "start_capture_used": start_capture_used,
        "stop_capture_sent": stop_capture_sent,
        "broken_pipe": broken_pipe,
        "hardware_camera_validated": is_camera_hardware_validated(config.type_id, firmware),
    }
