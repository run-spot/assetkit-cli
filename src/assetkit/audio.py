"""Metadata for OGG (Vorbis/Opus) and WAV audio, using only the standard library.

Duration is read from the file itself: WAV from its ``data`` chunk size, OGG
from the granule position of the last page (no full decode).
"""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any


class AudioParseError(ValueError):
    """Raised when an audio file's metadata cannot be read."""


def _round(value: float, ndigits: int = 3) -> float:
    return round(value, ndigits)


def inspect_wav(path: Path) -> dict[str, Any]:
    size = path.stat().st_size
    with path.open("rb") as handle:
        riff = handle.read(12)
        if len(riff) < 12 or riff[:4] != b"RIFF" or riff[8:12] != b"WAVE":
            raise AudioParseError(f"{path.name} is not a RIFF/WAVE file")
        fmt: dict[str, Any] | None = None
        data_size = None
        while True:
            head = handle.read(8)
            if len(head) < 8:
                break
            chunk_id, chunk_size = struct.unpack("<4sI", head)
            if chunk_id == b"fmt ":
                payload = handle.read(chunk_size)
                if len(payload) < 16:
                    raise AudioParseError("truncated fmt chunk")
                audio_format, channels, sample_rate, byte_rate, _block_align, bits = struct.unpack("<HHIIHH", payload[:16])
                fmt = {
                    "audioFormat": audio_format,
                    "channels": channels,
                    "sampleRate": sample_rate,
                    "byteRate": byte_rate,
                    "bitsPerSample": bits,
                }
                if chunk_size % 2:
                    handle.seek(1, 1)
            elif chunk_id == b"data":
                data_size = chunk_size
                handle.seek(chunk_size + (chunk_size % 2), 1)
            else:
                handle.seek(chunk_size + (chunk_size % 2), 1)
    if fmt is None:
        raise AudioParseError("WAV has no fmt chunk")
    duration = data_size / fmt["byteRate"] if data_size and fmt["byteRate"] else None
    codec = {1: "pcm", 3: "pcm_float", 0xFFFE: "pcm_extensible"}.get(fmt["audioFormat"], f"format{fmt['audioFormat']}")
    result: dict[str, Any] = {
        "path": str(path),
        "format": "wav",
        "codec": codec,
        "size": size,
        "channels": fmt["channels"],
        "sampleRate": fmt["sampleRate"],
        "bitsPerSample": fmt["bitsPerSample"],
        "durationSec": _round(duration) if duration is not None else None,
    }
    if duration:
        result["bitrateKbps"] = _round(fmt["byteRate"] * 8 / 1000, 1)
    return result


def _parse_ogg_first_packet(payload: bytes) -> dict[str, Any]:
    if payload.startswith(b"\x01vorbis"):
        if len(payload) < 30:
            raise AudioParseError("truncated Vorbis identification header")
        _version, channels, sample_rate, bmax, bnom, bmin = struct.unpack("<IBIiii", payload[7:28])
        return {
            "codec": "vorbis",
            "channels": channels,
            "sampleRate": sample_rate,
            "bitrateKbps": _round(bnom / 1000, 1) if bnom > 0 else None,
            "preSkip": 0,
        }
    if payload.startswith(b"OpusHead"):
        if len(payload) < 19:
            raise AudioParseError("truncated OpusHead header")
        _version, channels, pre_skip, input_rate = struct.unpack("<BBHI", payload[8:16])
        return {
            "codec": "opus",
            "channels": channels,
            "sampleRate": input_rate or 48000,
            "opusSampleRate": 48000,
            "bitrateKbps": None,
            "preSkip": pre_skip,
        }
    raise AudioParseError("unsupported OGG codec (expected Vorbis or Opus)")


def _last_granule(handle, file_size: int) -> int | None:
    """Find the granule position of the last Ogg page without decoding audio."""
    window = min(file_size, 65_536)
    handle.seek(file_size - window)
    tail = handle.read(window)
    index = tail.rfind(b"OggS")
    if index < 0 or index + 14 > len(tail):
        return None
    granule = struct.unpack_from("<q", tail, index + 6)[0]
    return granule if granule >= 0 else None


def inspect_ogg(path: Path) -> dict[str, Any]:
    size = path.stat().st_size
    with path.open("rb") as handle:
        header = handle.read(27)
        if len(header) < 27 or header[:4] != b"OggS":
            raise AudioParseError(f"{path.name} is not an OGG file")
        seg_count = header[26]
        lacing = handle.read(seg_count)
        if not lacing:
            raise AudioParseError("truncated OGG page")
        packet_len = lacing[0]  # first packet is always <= 255 bytes for Vorbis/Opus ID headers
        payload = handle.read(packet_len)
        info = _parse_ogg_first_packet(payload)
        granule = _last_granule(handle, size)
    rate = info.get("opusSampleRate") or info["sampleRate"]
    duration = None
    if granule is not None and rate:
        duration = (granule - info.get("preSkip", 0)) / rate
    result: dict[str, Any] = {
        "path": str(path),
        "format": "ogg",
        "codec": info["codec"],
        "size": size,
        "channels": info["channels"],
        "sampleRate": info["sampleRate"],
        "durationSec": _round(duration) if duration and duration > 0 else None,
        "vbr": True,
    }
    if info.get("bitrateKbps"):
        result["bitrateKbps"] = info["bitrateKbps"]
    if duration and duration > 0:
        result["bitrateKbpsEffective"] = _round(size * 8 / duration / 1000, 1)
    return result


def inspect(path: str | Path) -> dict[str, Any]:
    """Inspect an ``.ogg``, ``.oga`` or ``.wav`` file."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".wav":
        return inspect_wav(path)
    if suffix in (".ogg", ".oga", ".opus"):
        return inspect_ogg(path)
    raise AudioParseError(f"not an audio file assetkit understands: {path.name}")
