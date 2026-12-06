"""PNG header inspection from the chunk stream (no image libraries)."""

from __future__ import annotations

import struct
from pathlib import Path
from typing import Any

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"

COLOR_MODES = {
    0: ("Gray", False),
    2: ("RGB", False),
    3: ("Palette", False),  # alpha only when a tRNS chunk is present
    4: ("GrayAlpha", True),
    6: ("RGBA", True),
}


class PngParseError(ValueError):
    """Raised when a file is not a readable PNG."""


def inspect(path: str | Path) -> dict[str, Any]:
    """Return dimensions, colour/alpha mode, bit depth and file size of a PNG."""
    path = Path(path)
    size = path.stat().st_size
    with path.open("rb") as handle:
        signature = handle.read(8)
        if signature != PNG_SIGNATURE:
            raise PngParseError(f"{path.name} is not a PNG file")

        width = height = bit_depth = color_type = interlace = None
        dpi: tuple[float, float] | None = None
        has_trns = False
        chunk_count = 0
        first_idat_offset: int | None = None
        offset = 8
        while True:
            head = handle.read(8)
            if len(head) < 8:
                break
            length, chunk_type = struct.unpack(">I4s", head)
            chunk_count += 1
            name = chunk_type.decode("latin-1")
            if name == "IHDR":
                payload = handle.read(length)
                if len(payload) < 13:
                    raise PngParseError("truncated IHDR chunk")
                width, height, bit_depth, color_type, _compression, _filter, interlace = struct.unpack(">IIBBBBB", payload[:13])
            elif name == "tRNS":
                has_trns = True
                handle.seek(length, 1)
            elif name == "pHYs":
                payload = handle.read(length)
                if len(payload) >= 9:
                    ppu_x, ppu_y, unit = struct.unpack(">IIB", payload[:9])
                    if unit == 1:  # pixels per metre
                        dpi = (round(ppu_x * 0.0254, 2), round(ppu_y * 0.0254, 2))
            elif name == "IDAT":
                if first_idat_offset is None:
                    first_idat_offset = offset
                handle.seek(length, 1)
            elif name == "IEND":
                break
            else:
                handle.seek(length, 1)
            offset += 12 + length
            handle.seek(4, 1)  # CRC

    if width is None or height is None or color_type is None:
        raise PngParseError("PNG has no IHDR chunk")

    mode_name, alpha = COLOR_MODES.get(color_type, (f"Unknown({color_type})", False))
    if color_type == 3 and has_trns:
        alpha = True

    result: dict[str, Any] = {
        "path": str(path),
        "format": "png",
        "size": size,
        "width": width,
        "height": height,
        "bitDepth": bit_depth,
        "colorType": color_type,
        "colorMode": mode_name,
        "hasAlpha": alpha,
        "interlaced": bool(interlace),
        "chunks": chunk_count,
    }
    if dpi:
        result["dpi"] = {"x": dpi[0], "y": dpi[1]}
    if first_idat_offset is not None:
        result["pixels"] = width * height
    return result
