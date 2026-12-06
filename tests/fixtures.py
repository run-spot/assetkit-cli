"""Byte-level fixture builders: real PNG/GLB/WAV/OGG files without libraries."""

from __future__ import annotations

import json
import struct
import zipfile
import zlib
from pathlib import Path


# --- PNG -------------------------------------------------------------------


def _png_chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)


def png_bytes(width: int = 4, height: int = 3, color_type: int = 6, bit_depth: int = 8, *, palette_alpha: bool = True) -> bytes:
    if color_type == 3:
        ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 0)
        plte = b"".join(bytes([i, 255 - i, 128]) for i in range(4))
        trns = b"\x00\x80" if palette_alpha else b""
        raw = b"".join(b"\x00" + bytes(width) for _ in range(height))
        return (
            b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR", ihdr)
            + _png_chunk(b"PLTE", plte)
            + (_png_chunk(b"tRNS", trns) if trns else b"")
            + _png_chunk(b"IDAT", zlib.compress(raw))
            + _png_chunk(b"IEND", b"")
        )
    channels = {0: 1, 2: 3, 4: 2, 6: 4}[color_type]
    ihdr = struct.pack(">IIBBBBB", width, height, bit_depth, color_type, 0, 0, 0)
    raw = b"".join(b"\x00" + bytes([128] * (width * channels)) for _ in range(height))
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw))
        + _png_chunk(b"IEND", b"")
    )


def write_png(path: Path, **kwargs) -> Path:
    path.write_bytes(png_bytes(**kwargs))
    return path


# --- GLB -------------------------------------------------------------------


def glb_bytes(doc: dict, bin_chunk: bytes = b"") -> bytes:
    json_bytes = json.dumps(doc, separators=(",", ":")).encode("utf-8")
    json_bytes += b" " * ((4 - len(json_bytes) % 4) % 4)
    bin_chunk = bin_chunk + b"\x00" * ((4 - len(bin_chunk) % 4) % 4)
    total = 12 + 8 + len(json_bytes) + ((8 + len(bin_chunk)) if bin_chunk else 0)
    out = struct.pack("<4sII", b"glTF", 2, total) + struct.pack("<II", len(json_bytes), 0x4E4F534A) + json_bytes
    if bin_chunk:
        out += struct.pack("<II", len(bin_chunk), 0x004E4942) + bin_chunk
    return out


def simple_gltf_doc(*, with_bounds: bool = True, with_animation: bool = True) -> dict:
    accessor = {
        "bufferView": 0,
        "componentType": 5126,
        "count": 4,
        "type": "VEC3",
    }
    if with_bounds:
        accessor["min"] = [-0.5, 0.0, -0.25]
        accessor["max"] = [0.5, 1.0, 0.25]
    doc: dict = {
        "asset": {"version": "2.0", "generator": "assetkit-tests"},
        "scene": 0,
        "scenes": [{"name": "Main", "nodes": [0]}],
        "nodes": [
            {"name": "Car", "mesh": 0, "children": [1], "translation": [1.0, 2.0, 0.0]},
            {"name": "Wheel_FL", "translation": [0.5, 0.0, 0.0], "scale": [2.0, 2.0, 2.0]},
        ],
        "meshes": [
            {
                "name": "Body",
                "primitives": [{"attributes": {"POSITION": 0}, "material": 0}],
            }
        ],
        "materials": [{"name": "Paint", "pbrMetallicRoughness": {"baseColorFactor": [1, 0, 0, 1]}}],
        "accessors": [accessor],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": 48}],
        "buffers": [{"byteLength": 48}],
        "images": [{"name": "colormap", "uri": "Textures/colormap.png"}],
    }
    if with_animation:
        doc["animations"] = [
            {
                "name": "WheelSpin",
                "channels": [{"sampler": 0, "target": {"node": 1, "path": "rotation"}}],
                "samplers": [{"input": 1, "output": 1, "interpolation": "LINEAR"}],
            }
        ]
        doc["accessors"].append({"componentType": 5126, "count": 2, "type": "SCALAR", "min": [0.0], "max": [2.5]})
    return doc


def write_glb(path: Path, doc: dict | None = None, bin_chunk: bytes = b"") -> Path:
    path.write_bytes(glb_bytes(doc or simple_gltf_doc(), bin_chunk))
    return path


# --- WAV -------------------------------------------------------------------


def wav_bytes(seconds: float = 0.5, channels: int = 2, sample_rate: int = 44100, bits: int = 16) -> bytes:
    frames = int(seconds * sample_rate)
    data = b"\x00" * frames * channels * (bits // 8)
    byte_rate = sample_rate * channels * (bits // 8)
    fmt = struct.pack("<HHIIHH", 1, channels, sample_rate, byte_rate, channels * (bits // 8), bits)
    body = b"WAVE" + b"fmt " + struct.pack("<I", len(fmt)) + fmt + b"data" + struct.pack("<I", len(data)) + data
    return b"RIFF" + struct.pack("<I", len(body)) + body


def write_wav(path: Path, **kwargs) -> Path:
    path.write_bytes(wav_bytes(**kwargs))
    return path


# --- OGG (Vorbis) ----------------------------------------------------------


def _ogg_page(payload: bytes, granule: int, seq: int, flags: int = 0) -> bytes:
    header = b"OggS" + bytes([0, flags]) + struct.pack("<q", granule) + struct.pack("<I", 1234) + struct.pack("<I", seq)
    header += b"\x00\x00\x00\x00" + bytes([1]) + bytes([len(payload)])
    return header + payload


def ogg_vorbis_bytes(seconds: float = 1.25, channels: int = 2, sample_rate: int = 44100) -> bytes:
    ident = b"\x01vorbis" + struct.pack("<I", 0) + bytes([channels]) + struct.pack("<I", sample_rate)
    ident += struct.pack("<i", -1) + struct.pack("<i", 96000) + struct.pack("<i", -1) + bytes([0xB8, 0x01])
    granule = int(seconds * sample_rate)
    return _ogg_page(ident, 0, 0, flags=2) + _ogg_page(b"data" * 5, granule, 1, flags=4)


def write_ogg(path: Path, **kwargs) -> Path:
    path.write_bytes(ogg_vorbis_bytes(**kwargs))
    return path


# --- pack ZIP --------------------------------------------------------------


def write_pack_zip(path: Path, *, with_texture: bool = True) -> Path:
    doc = simple_gltf_doc()
    members = {
        "Pack/Models/GLB format/car.glb": glb_bytes(doc),
        "Pack/Models/GLB format/truck.glb": glb_bytes(doc),
        "Pack/Models/FBX format/car.fbx": b"FBX-bloat",
        "Pack/Models/OBJ format/car.obj": b"OBJ-bloat",
        "Pack/Preview.png": png_bytes(8, 8),
        "Pack/Sample.png": png_bytes(8, 8),
        "Pack/License.txt": b"CC0",
        "Pack/Kenney.url": b"[InternetShortcut]",
    }
    if with_texture:
        members["Pack/Models/GLB format/Textures/colormap.png"] = png_bytes(16, 16)
        members["Pack/Models/GLB format/Textures/unused.png"] = png_bytes(16, 16)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zf.writestr(name, data)
    return path
