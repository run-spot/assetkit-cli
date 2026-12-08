"""Pure-Python glTF 2.0 inspection for ``.glb`` (binary) and ``.gltf`` (JSON).

No Blender, no native glTF library: the GLB container is read straight from
its 12-byte header and length-prefixed chunks, and the JSON chunk is the same
document ``.gltf`` files carry. That is enough for the questions an agent
actually has before binding a model in an engine:

* which nodes exist and what they are called (Bevy binds wheels/parts by name),
* which meshes/materials/animations are in the file,
* how big the model is (world-space min/max/size, in glTF metres).

The bounding box is computed from each mesh primitive's POSITION accessor
(``min``/``max`` when present, otherwise decoded from the BIN chunk) and
transformed by the node's world matrix, so rotated/translated/scaled nodes are
accounted for.
"""

from __future__ import annotations

import json
import math
import struct
from pathlib import Path
from typing import Any

GLB_MAGIC = b"glTF"
CHUNK_JSON = 0x4E4F534A
CHUNK_BIN = 0x004E4942

COMPONENT_FORMATS = {
    5120: ("b", 1),
    5121: ("B", 1),
    5122: ("h", 2),
    5123: ("H", 2),
    5125: ("I", 4),
    5126: ("f", 4),
}
TYPE_COMPONENTS = {
    "SCALAR": 1,
    "VEC2": 2,
    "VEC3": 3,
    "VEC4": 4,
    "MAT2": 4,
    "MAT3": 9,
    "MAT4": 16,
}


class GltfParseError(ValueError):
    """Raised when a GLB/glTF file cannot be parsed."""


def _read_glb(data: bytes) -> tuple[dict[str, Any], bytes | None, dict[str, Any]]:
    if len(data) < 12:
        raise GltfParseError("file is shorter than a GLB header (12 bytes)")
    magic, version, length = struct.unpack_from("<4sII", data, 0)
    if magic != GLB_MAGIC:
        raise GltfParseError("not a GLB file (missing 'glTF' magic)")
    if version != 2:
        raise GltfParseError(f"unsupported GLB version {version} (only glTF 2.0 is supported)")
    if length > len(data):
        raise GltfParseError(f"GLB header declares {length} bytes but only {len(data)} are present")

    doc: dict[str, Any] | None = None
    bin_chunk: bytes | None = None
    offset = 12
    chunks = 0
    while offset + 8 <= length:
        chunk_len, chunk_type = struct.unpack_from("<II", data, offset)
        offset += 8
        if offset + chunk_len > length:
            raise GltfParseError(f"chunk at byte {offset - 8} overruns the file")
        payload = data[offset : offset + chunk_len]
        offset += chunk_len
        chunks += 1
        if chunk_type == CHUNK_JSON and doc is None:
            try:
                doc = json.loads(payload.decode("utf-8").rstrip("\x00 \t\r\n"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise GltfParseError(f"JSON chunk is not valid glTF JSON: {exc}") from exc
        elif chunk_type == CHUNK_BIN and bin_chunk is None:
            bin_chunk = payload
    if doc is None:
        raise GltfParseError("GLB has no JSON chunk")
    meta = {
        "container": "glb",
        "containerVersion": version,
        "declaredLength": length,
        "chunks": chunks,
        "binChunkBytes": len(bin_chunk) if bin_chunk else 0,
    }
    return doc, bin_chunk, meta


def _read_gltf(path: Path) -> tuple[dict[str, Any], bytes | None, dict[str, Any]]:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise GltfParseError(f"invalid glTF JSON: {exc}") from exc
    bin_chunk: bytes | None = None
    buffers = doc.get("buffers") or []
    if buffers and isinstance(buffers[0].get("uri"), str) and buffers[0]["uri"].startswith("data:"):
        bin_chunk = _decode_data_uri(buffers[0]["uri"])
    meta = {
        "container": "gltf",
        "containerVersion": 2,
        "declaredLength": None,
        "chunks": 1,
        "binChunkBytes": len(bin_chunk) if bin_chunk else 0,
    }
    return doc, bin_chunk, meta


def _decode_data_uri(uri: str) -> bytes | None:
    import base64

    header, _, payload = uri.partition(",")
    if ";base64" not in header:
        return None
    try:
        return base64.b64decode(payload)
    except ValueError:
        return None


# --- matrix helpers (column-major, as glTF stores them) ---------------------


def _identity() -> list[float]:
    return [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0]


def _mat_mul(a: list[float], b: list[float]) -> list[float]:
    out = [0.0] * 16
    for col in range(4):
        for row in range(4):
            out[col * 4 + row] = (
                a[0 * 4 + row] * b[col * 4 + 0]
                + a[1 * 4 + row] * b[col * 4 + 1]
                + a[2 * 4 + row] * b[col * 4 + 2]
                + a[3 * 4 + row] * b[col * 4 + 3]
            )
    return out


def _trs_matrix(node: dict[str, Any]) -> list[float]:
    if "matrix" in node and isinstance(node["matrix"], list) and len(node["matrix"]) == 16:
        return [float(v) for v in node["matrix"]]
    t = node.get("translation") or [0.0, 0.0, 0.0]
    r = node.get("rotation") or [0.0, 0.0, 0.0, 1.0]
    s = node.get("scale") or [1.0, 1.0, 1.0]
    x, y, z, w = (float(v) for v in r)
    xx, yy, zz = x * x, y * y, z * z
    xy, xz, yz = x * y, x * z, y * z
    wx, wy, wz = w * x, w * y, w * z
    m = [
        1 - 2 * (yy + zz),
        2 * (xy + wz),
        2 * (xz - wy),
        0.0,
        2 * (xy - wz),
        1 - 2 * (xx + zz),
        2 * (yz + wx),
        0.0,
        2 * (xz + wy),
        2 * (yz - wx),
        1 - 2 * (xx + yy),
        0.0,
        float(t[0]),
        float(t[1]),
        float(t[2]),
        1.0,
    ]
    sx, sy, sz = (float(v) for v in s)
    for row in range(3):
        m[0 + row] *= sx
        m[4 + row] *= sy
        m[8 + row] *= sz
    return m


def _transform_point(m: list[float], p: tuple[float, float, float]) -> tuple[float, float, float]:
    x, y, z = p
    return (
        m[0] * x + m[4] * y + m[8] * z + m[12],
        m[1] * x + m[5] * y + m[9] * z + m[13],
        m[2] * x + m[6] * y + m[10] * z + m[14],
    )


# --- accessor bounds -------------------------------------------------------


def _accessor_bounds(doc: dict[str, Any], bin_chunk: bytes | None, index: int) -> tuple[list[float], list[float]] | None:
    accessors = doc.get("accessors") or []
    if index < 0 or index >= len(accessors):
        return None
    accessor = accessors[index]
    mn, mx = accessor.get("min"), accessor.get("max")
    if isinstance(mn, list) and isinstance(mx, list) and len(mn) >= 3 and len(mx) >= 3:
        return [float(v) for v in mn[:3]], [float(v) for v in mx[:3]]
    if bin_chunk is None:
        return None
    view_index = accessor.get("bufferView")
    if view_index is None:
        return None
    views = doc.get("bufferViews") or []
    if view_index >= len(views):
        return None
    view = views[view_index]
    component = accessor.get("componentType")
    if component not in COMPONENT_FORMATS:
        return None
    fmt, size = COMPONENT_FORMATS[component]
    ncomp = TYPE_COMPONENTS.get(accessor.get("type", ""), 0)
    if ncomp < 3:
        return None
    count = int(accessor.get("count") or 0)
    stride = int(view.get("byteStride") or (size * ncomp))
    base = int(view.get("byteOffset") or 0) + int(accessor.get("byteOffset") or 0)
    span = count * stride
    if base + span > len(bin_chunk):
        return None
    lo = [math.inf, math.inf, math.inf]
    hi = [-math.inf, -math.inf, -math.inf]
    for i in range(count):
        vals = struct.unpack_from("<" + fmt * ncomp, bin_chunk, base + i * stride)
        for axis in range(3):
            value = float(vals[axis])
            if value < lo[axis]:
                lo[axis] = value
            if value > hi[axis]:
                hi[axis] = value
    return lo, hi


def _round(value: float, ndigits: int = 4) -> float:
    if not math.isfinite(value):
        return 0.0
    rounded = round(value, ndigits)
    return 0.0 if rounded == 0 else rounded


def _vec3(values: Any, ndigits: int = 4) -> list[float]:
    return [_round(float(v), ndigits) for v in values]


def _bbox_payload(lo: list[float], hi: list[float]) -> dict[str, list[float]]:
    return {
        "min": _vec3(lo),
        "max": _vec3(hi),
        "size": _vec3([hi[i] - lo[i] for i in range(3)]),
    }


def inspect_gltf(path: Path, doc: dict[str, Any], bin_chunk: bytes | None, meta: dict[str, Any]) -> dict[str, Any]:
    """Summarize a parsed glTF document (see :func:`inspect` for the public API)."""
    asset = doc.get("asset") or {}
    nodes_raw = doc.get("nodes") or []
    meshes_raw = doc.get("meshes") or []
    accessors = doc.get("accessors") or []
    animations_raw = doc.get("animations") or []
    materials_raw = doc.get("materials") or []
    images_raw = doc.get("images") or []
    skins_raw = doc.get("skins") or []

    parent_of: dict[int, int] = {}
    for i, node in enumerate(nodes_raw):
        for child in node.get("children") or []:
            if isinstance(child, int):
                parent_of[child] = i

    world: dict[int, list[float]] = {}

    def world_matrix(index: int, seen: frozenset[int] = frozenset()) -> list[float]:
        if index in world:
            return world[index]
        if index in seen or index >= len(nodes_raw):
            return _identity()
        m = _trs_matrix(nodes_raw[index])
        parent = parent_of.get(index)
        if parent is not None:
            m = _mat_mul(world_matrix(parent, seen | {index}), m)
        world[index] = m
        return m

    scenes_raw = doc.get("scenes") or []
    default_scene = doc.get("scene")
    if default_scene is None and scenes_raw:
        default_scene = 0

    scenes: list[dict[str, Any]] = []
    for i, scene in enumerate(scenes_raw):
        scenes.append(
            {
                "index": i,
                "name": scene.get("name") or f"Scene{i}",
                "rootNodes": list(scene.get("nodes") or []),
            }
        )

    if scenes_raw and default_scene is not None and 0 <= default_scene < len(scenes_raw):
        scene_nodes: list[int] = []
        stack = list(scenes_raw[default_scene].get("nodes") or [])
        while stack:
            index = stack.pop(0)
            if index in scene_nodes or index >= len(nodes_raw):
                continue
            scene_nodes.append(index)
            stack.extend(nodes_raw[index].get("children") or [])
    else:
        scene_nodes = [i for i in range(len(nodes_raw)) if i not in parent_of]

    mesh_bounds: dict[int, tuple[list[float], list[float]]] = {}
    meshes: list[dict[str, Any]] = []
    for mi, mesh in enumerate(meshes_raw):
        vertex_count = 0
        prims_out: list[dict[str, Any]] = []
        prim_lo = [math.inf, math.inf, math.inf]
        prim_hi = [-math.inf, -math.inf, -math.inf]
        for prim in mesh.get("primitives") or []:
            attrs = prim.get("attributes") or {}
            position = attrs.get("POSITION")
            bounds = _accessor_bounds(doc, bin_chunk, position) if isinstance(position, int) else None
            count = int(accessors[position].get("count") or 0) if isinstance(position, int) and position < len(accessors) else 0
            vertex_count += count
            if bounds:
                for axis in range(3):
                    prim_lo[axis] = min(prim_lo[axis], bounds[0][axis])
                    prim_hi[axis] = max(prim_hi[axis], bounds[1][axis])
            prims_out.append(
                {
                    "mode": prim.get("mode", 4),
                    "material": prim.get("material"),
                    "vertices": count,
                    "bbox": _bbox_payload(*bounds) if bounds else None,
                }
            )
        bbox = None
        if prim_lo[0] != math.inf:
            bbox = _bbox_payload(prim_lo, prim_hi)
            mesh_bounds[mi] = (prim_lo, prim_hi)
        meshes.append(
            {
                "index": mi,
                "name": mesh.get("name") or f"Mesh{mi}",
                "primitiveCount": len(mesh.get("primitives") or []),
                "vertexCount": vertex_count,
                "bbox": bbox,
            }
        )

    nodes: list[dict[str, Any]] = []
    for i, node in enumerate(nodes_raw):
        mesh_index = node.get("mesh") if isinstance(node.get("mesh"), int) else None
        entry: dict[str, Any] = {
            "index": i,
            "name": node.get("name") or f"Node{i}",
            "parent": parent_of.get(i),
            "children": list(node.get("children") or []),
            "mesh": mesh_index,
            "meshName": meshes[mesh_index]["name"] if mesh_index is not None and mesh_index < len(meshes) else None,
        }
        if node.get("skin") is not None:
            entry["skin"] = node["skin"]
        nodes.append(entry)

    lo = [math.inf, math.inf, math.inf]
    hi = [-math.inf, -math.inf, -math.inf]
    for index in scene_nodes:
        mesh_index = nodes_raw[index].get("mesh")
        if not isinstance(mesh_index, int) or mesh_index not in mesh_bounds:
            continue
        m = world_matrix(index)
        mlo, mhi = mesh_bounds[mesh_index]
        for cx in (mlo[0], mhi[0]):
            for cy in (mlo[1], mhi[1]):
                for cz in (mlo[2], mhi[2]):
                    px, py, pz = _transform_point(m, (cx, cy, cz))
                    lo = [min(lo[0], px), min(lo[1], py), min(lo[2], pz)]
                    hi = [max(hi[0], px), max(hi[1], py), max(hi[2], pz)]
    bbox = _bbox_payload(lo, hi) if lo[0] != math.inf else None

    animations: list[dict[str, Any]] = []
    for ai, anim in enumerate(animations_raw):
        duration = 0.0
        for sampler in anim.get("samplers") or []:
            input_index = sampler.get("input")
            if not isinstance(input_index, int) or input_index >= len(accessors):
                continue
            accessor = accessors[input_index]
            mx = accessor.get("max")
            if isinstance(mx, list) and mx:
                duration = max(duration, float(mx[0]))
        animations.append(
            {
                "index": ai,
                "name": anim.get("name") or f"Animation{ai}",
                "channels": len(anim.get("channels") or []),
                "durationSec": _round(duration, 3),
            }
        )

    materials: list[dict[str, Any]] = []
    for mi, material in enumerate(materials_raw):
        pbr = material.get("pbrMetallicRoughness") or {}
        materials.append(
            {
                "index": mi,
                "name": material.get("name") or f"Material{mi}",
                "alphaMode": material.get("alphaMode", "OPAQUE"),
                "doubleSided": bool(material.get("doubleSided", False)),
                "baseColorFactor": _vec3(pbr["baseColorFactor"], 3) if pbr.get("baseColorFactor") else None,
                "baseColorTexture": (pbr.get("baseColorTexture") or {}).get("index"),
            }
        )

    images: list[dict[str, Any]] = []
    for ii, image in enumerate(images_raw):
        uri = image.get("uri")
        images.append(
            {
                "index": ii,
                "name": image.get("name") or f"Image{ii}",
                "uri": uri if isinstance(uri, str) and not uri.startswith("data:") else None,
                "embedded": "bufferView" in image or (isinstance(uri, str) and uri.startswith("data:")),
                "mimeType": image.get("mimeType"),
            }
        )

    result: dict[str, Any] = {
        "path": str(path),
        "format": meta["container"],
        "size": path.stat().st_size,
        **meta,
        "generator": asset.get("generator"),
        "copyright": asset.get("copyright"),
        "sceneCount": len(scenes_raw),
        "defaultScene": default_scene,
        "scenes": scenes,
        "nodeCount": len(nodes_raw),
        "nodes": nodes,
        "nodeNames": [n["name"] for n in nodes],
        "meshCount": len(meshes),
        "meshes": meshes,
        "materialCount": len(materials),
        "materials": materials,
        "skinCount": len(skins_raw),
        "animationCount": len(animations),
        "animations": animations,
        "imageCount": len(images),
        "images": images,
        "bbox": bbox,
        "unit": "meter",
        "warnings": [],
    }
    if bbox is None:
        result["warnings"].append("no POSITION bounds found; bbox unavailable")
    if any(image["embedded"] for image in images) and meta["container"] == "glb":
        result["textures"] = "embedded in GLB"
    ext_uris = sorted({image["uri"] for image in images if image["uri"]})
    if ext_uris:
        result["externalTextures"] = ext_uris
    return result


def inspect(path: str | Path) -> dict[str, Any]:
    """Inspect a ``.glb`` or ``.gltf`` file and return a JSON-serialisable dict."""
    path = Path(path)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise GltfParseError(f"cannot read {path}: {exc}") from exc
    if path.suffix.lower() == ".glb":
        doc, bin_chunk, meta = _read_glb(data)
    elif path.suffix.lower() == ".gltf":
        doc, bin_chunk, meta = _read_gltf(path)
    else:
        raise GltfParseError(f"not a glTF file: {path.name}")
    return inspect_gltf(path, doc, bin_chunk, meta)


def external_uris(path: str | Path) -> list[str]:
    """Return relative URIs (textures/buffers) a glTF file references.

    Used by ``fetch`` to pull the textures a ``.glb`` needs beside it. Data
    URIs and absolute URLs are not returned: nothing local to copy.
    """
    path = Path(path)
    if path.suffix.lower() == ".glb":
        doc, _, _ = _read_glb(path.read_bytes())
    elif path.suffix.lower() == ".gltf":
        doc, _, _ = _read_gltf(path)
    else:
        return []
    uris: list[str] = []
    for section in ("images", "buffers"):
        for entry in doc.get(section) or []:
            uri = entry.get("uri")
            if not isinstance(uri, str) or uri.startswith("data:"):
                continue
            if "://" in uri:
                continue
            uris.append(uri)
    return uris


def name_clashes(result: dict[str, Any]) -> list[str]:
    """Duplicate node names: engines that bind by name will hit these first."""
    seen: dict[str, int] = {}
    for name in result.get("nodeNames") or []:
        seen[name] = seen.get(name, 0) + 1
    return sorted(name for name, count in seen.items() if count > 1)
