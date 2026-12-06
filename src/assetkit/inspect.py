"""``assetkit inspect``: dispatch by file type and render human summaries."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from . import audio, glb, png
from .errors import InspectError, human_bytes, human_duration

SUPPORTED = {
    ".glb": "3d",
    ".gltf": "3d",
    ".png": "2d",
    ".ogg": "audio",
    ".oga": "audio",
    ".opus": "audio",
    ".wav": "audio",
}


def inspect_file(path: str | Path) -> dict[str, Any]:
    """Return a JSON-serialisable summary of one asset file."""
    p = Path(path)
    if not p.exists():
        raise InspectError(f"no such file: {p}")
    if not p.is_file():
        raise InspectError(f"not a file: {p}")
    suffix = p.suffix.lower()
    if suffix not in SUPPORTED:
        raise InspectError(
            f"unsupported asset type {suffix or '(no extension)'}: supported are "
            + ", ".join(sorted(SUPPORTED))
        )
    try:
        if suffix in (".glb", ".gltf"):
            result = glb.inspect(p)
            clashes = glb.name_clashes(result)
            if clashes:
                result["warnings"].append("duplicate node names: " + ", ".join(clashes))
        elif suffix == ".png":
            result = png.inspect(p)
        else:
            result = audio.inspect(p)
    except (glb.GltfParseError, png.PngParseError, audio.AudioParseError) as exc:
        raise InspectError(str(exc)) from exc
    result["kind"] = SUPPORTED[suffix]
    return result


def _fmt_vec(values: list[float]) -> str:
    return "[" + ", ".join(f"{v:g}" for v in values) + "]"


def _plural(count: int, singular: str, plural: str | None = None) -> str:
    return f"{count} {singular if count == 1 else (plural or singular + 's')}"


def render(result: dict[str, Any]) -> str:
    """Human-readable multi-line summary of one inspected file."""
    lines: list[str] = []
    name = Path(result["path"]).name
    lines.append(f"{name}  ({result['kind']}, {human_bytes(result['size'])})")

    if result["format"] in ("glb", "gltf"):
        scene = result.get("defaultScene")
        lines.append(
            f"  glTF {result['containerVersion']} · {_plural(result['nodeCount'], 'node')} · "
            f"{_plural(result['meshCount'], 'mesh', 'meshes')} · "
            f"{_plural(result['materialCount'], 'material')} · "
            f"{_plural(result['animationCount'], 'animation')} · "
            f"{_plural(result['skinCount'], 'skin')}"
        )
        if result.get("generator"):
            lines.append(f"  generator: {result['generator']}")
        if scene is not None:
            label = result["scenes"][scene]["name"] if 0 <= scene < len(result["scenes"]) else str(scene)
            lines.append(f"  scene: {label}")
        bbox = result.get("bbox")
        if bbox:
            lines.append(f"  bbox: min {_fmt_vec(bbox['min'])}  max {_fmt_vec(bbox['max'])}")
            lines.append(f"        size {_fmt_vec(bbox['size'])} m")
        if result["nodeCount"]:
            lines.append("  nodes:")
            nodes = result["nodes"]
            scene_index = result.get("defaultScene")
            if scene_index is not None and 0 <= scene_index < len(result["scenes"]):
                roots = []
                for root in result["scenes"][scene_index]["rootNodes"]:
                    # Some exporters leave an unlisted parent above a scene root
                    # (Unity's "tmpParent"); show the model from its real top.
                    while 0 <= root < len(nodes) and nodes[root].get("parent") is not None:
                        root = nodes[root]["parent"]
                    if root not in roots:
                        roots.append(root)
            else:
                roots = [node["index"] for node in nodes if node.get("parent") is None]
            budget = 24
            shown = 0

            def walk(index: int, depth: int) -> None:
                nonlocal budget, shown
                if budget <= 0 or index >= len(nodes):
                    return
                node = nodes[index]
                extra = f" -> {node['meshName']}" if node.get("meshName") else ""
                lines.append("    " + "  " * min(depth, 6) + f"{node['name']}{extra}")
                budget -= 1
                shown += 1
                for child in node.get("children") or []:
                    walk(child, depth + 1)

            for root in roots:
                walk(root, 0)
            if shown < result["nodeCount"]:
                lines.append(f"      … {result['nodeCount'] - shown} more (use --json for all)")
        if result["animations"]:
            lines.append("  animations:")
            for anim in result["animations"]:
                lines.append(
                    f"    {anim['name']}  {anim['channels']} channels, {anim['durationSec']:g}s"
                )
        if result.get("externalTextures"):
            lines.append("  external textures: " + ", ".join(result["externalTextures"]))
        elif result.get("textures"):
            lines.append("  textures: embedded")
        for warning in result.get("warnings") or []:
            lines.append(f"  ! {warning}")
        return "\n".join(lines)

    if result["format"] == "png":
        alpha = "alpha" if result["hasAlpha"] else "no alpha"
        lines.append(
            f"  {result['width']}×{result['height']} px · {result['colorMode']} "
            f"{result['bitDepth']}-bit · {alpha}"
        )
        if result.get("dpi"):
            lines.append(f"  dpi: {result['dpi']['x']:g}×{result['dpi']['y']:g}")
        return "\n".join(lines)

    if result["format"] in ("ogg", "wav"):
        duration = result.get("durationSec")
        lines.append(
            f"  {result['codec']} · {result['channels']} ch · {result['sampleRate']} Hz · "
            + (human_duration(duration) if duration is not None else "duration unknown")
        )
        bits: list[str] = []
        if result.get("bitrateKbps"):
            bits.append(f"{result['bitrateKbps']:g} kbps nominal")
        if result.get("bitrateKbpsEffective"):
            bits.append(f"{result['bitrateKbpsEffective']:g} kbps average")
        if result.get("bitsPerSample"):
            bits.append(f"{result['bitsPerSample']}-bit")
        if bits:
            lines.append("  " + " · ".join(bits))
        return "\n".join(lines)

    return "\n".join(lines)
