"""Selecting, extracting, and crediting assets out of a cached pack ZIP."""

from __future__ import annotations

import fnmatch
import json
import posixpath
import re
import zipfile
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any, Iterable

from . import glb
from .catalog import Pack
from .errors import FetchError, NoMatchError

JUNK_BASENAMES = {"preview.png", "sample.png", "license.txt", "license.md", "license", "readme.txt", "readme.md"}
JUNK_SUFFIXES = (".url", ".webloc")
CREDITS_FILE = "CREDITS.md"
MANIFEST_FILE = "assetkit.manifest.json"
BEGIN = "<!-- assetkit:begin {slug} -->"
END = "<!-- assetkit:end {slug} -->"
CC0_URL = "https://creativecommons.org/publicdomain/zero/1.0/"


@dataclass(frozen=True)
class Selected:
    member: str
    size: int


def is_junk(name: str) -> bool:
    parts = name.split("/")
    if any(part == "__MACOSX" for part in parts):
        return True
    base = posixpath.basename(name).lower()
    if base in {".ds_store", "thumbs.db"} or base in JUNK_BASENAMES:
        return True
    return base.endswith(JUNK_SUFFIXES)


def _suffix(name: str) -> str:
    base = posixpath.basename(name)
    return base.rsplit(".", 1)[-1].lower() if "." in base else ""


def _has_glob(pattern: str) -> bool:
    return any(char in pattern for char in "*?[")


def matches(name: str, pattern: str) -> bool:
    """A pattern matches a member path.

    Plain text is a case-insensitive substring of the path; a pattern with
    glob characters is matched with fnmatch against the whole path and the
    basename (``*.glb`` works from anywhere).
    """
    low_name = name.lower()
    low_pattern = pattern.lower()
    if _has_glob(low_pattern):
        return fnmatch.fnmatch(low_name, low_pattern) or fnmatch.fnmatch(posixpath.basename(low_name), low_pattern)
    return low_pattern in low_name


def parse_formats(value: str | None, pack: Pack) -> tuple[str, ...] | None:
    """Resolve ``--format`` into a lower-case extension tuple (``None`` = all)."""
    if value is None:
        return pack.default_formats
    parts = [part.strip().lower().lstrip(".") for part in value.split(",") if part.strip()]
    if not parts:
        raise FetchError("--format needs at least one extension, or 'all'")
    if "all" in parts:
        return None
    unknown = [part for part in parts if part not in pack.formats]
    if unknown:
        available = ", ".join(f"{ext} ({count})" for ext, count in sorted(pack.formats.items()))
        raise FetchError(f"{pack.slug} has no {', '.join(unknown)} files; available: {available}")
    return tuple(dict.fromkeys(parts))


def _referenced_uris(data: bytes, suffix: str) -> list[str]:
    try:
        if suffix == ".glb":
            doc, _, _ = glb._read_glb(data)
        elif suffix == ".gltf":
            doc = json.loads(data.decode("utf-8"))
        else:
            return []
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError):
        return []
    uris: list[str] = []
    for section in ("images", "buffers"):
        for entry in doc.get(section) or []:
            uri = entry.get("uri")
            if not isinstance(uri, str) or uri.startswith("data:") or "://" in uri:
                continue
            uris.append(uri)
    return uris


def select_members(
    zf: zipfile.ZipFile,
    pack: Pack,
    patterns: Iterable[str],
    formats: tuple[str, ...] | None,
    *,
    include_referenced: bool = True,
) -> list[Selected]:
    """Pick the pack members a fetch should write."""
    patterns = [p for p in patterns if p]
    infos = [info for info in zf.infolist() if not info.is_dir() and not is_junk(info.filename)]
    if formats is not None:
        infos = [info for info in infos if _suffix(info.filename) in formats]
    if patterns:
        picked = [info for info in infos if any(matches(info.filename, pattern) for pattern in patterns)]
        if not picked:
            sample = sorted(info.filename for info in infos)[:6]
            scope = f" (formats: {', '.join(formats)})" if formats else ""
            hint = "; e.g. " + ", ".join(sample) if sample else ""
            raise NoMatchError(f"no files in {pack.slug} matched {' '.join(patterns)!r}{scope}{hint}")
    else:
        picked = infos

    by_name = {info.filename: info for info in zf.infolist()}
    selected: dict[str, Selected] = {info.filename: Selected(info.filename, info.file_size) for info in picked}

    if include_referenced:
        for info in list(picked):
            suffix = "." + _suffix(info.filename)
            if suffix not in (".glb", ".gltf"):
                continue
            try:
                data = zf.read(info)
            except (KeyError, OSError, zipfile.BadZipFile):
                continue
            folder = posixpath.dirname(info.filename)
            for uri in _referenced_uris(data, suffix.lower()):
                target = posixpath.normpath(posixpath.join(folder, uri))
                if target.startswith("..") or target in selected or target not in by_name:
                    continue
                ref = by_name[target]
                selected[target] = Selected(ref.filename, ref.file_size)

    return [selected[name] for name in sorted(selected)]


def _common_base(paths: list[str], primary: tuple[str, ...] | None) -> str:
    """The directory that selected paths are written relative to.

    ``primary`` names the formats the user asked for: files are written
    relative to those files' folder, so ``fetch space-kit rocket`` lands
    ``rocket_topA.glb`` in ``--out`` instead of ``GLTF format/rocket_topA.glb``.
    With ``primary=None`` (``--format all``) the common ancestor of everything wins.
    """
    primary_dirs = [posixpath.dirname(p) for p in paths if primary and _suffix(p) in primary]
    dirs = primary_dirs or [posixpath.dirname(p) for p in paths]
    if not dirs:
        return ""
    try:
        return posixpath.commonpath(dirs) if len(dirs) > 1 else dirs[0]
    except ValueError:  # different drives / weird roots
        return ""


def _write_member(zf: zipfile.ZipFile, member: str, target: Path) -> int:
    data = zf.read(member)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".assetkit-part")
    tmp.write_bytes(data)
    tmp.replace(target)
    return len(data)


def _safe_member(name: str) -> bool:
    norm = posixpath.normpath(name)
    return not (norm in ("..", ".") or norm.startswith("../") or norm.startswith("/") or "\\" in norm)


def plan_paths(members: list[Selected], formats: tuple[str, ...] | None) -> dict[str, str]:
    """Map ``member -> output-relative path`` for a selection.

    Paths are written relative to the folder of the files in the requested
    formats, so ``fetch space-kit rocket`` puts ``rocket_topA.glb`` at the root
    of ``--out``. Referenced textures keep their path relative to that folder,
    which is what the glTF URI expects.
    """
    base = _common_base([m.member for m in members if _safe_member(m.member)], formats)
    planned: dict[str, str] = {}
    used: set[str] = set()
    for member in members:
        rel = member.member
        if base and rel.startswith(base + "/"):
            rel = rel[len(base) + 1 :]
        rel = posixpath.normpath(rel)
        if rel == ".." or rel.startswith("../") or rel.startswith("/") or "\\" in rel:
            planned[member.member] = ""  # unsafe; callers skip empty targets
            continue
        if rel in used:
            rel = member.member.replace("/", "__")
        used.add(rel)
        planned[member.member] = rel
    return planned


def extract_pack(
    zf: zipfile.ZipFile,
    pack: Pack,
    members: list[Selected],
    out_dir: Path,
    formats: tuple[str, ...] | None = None,
) -> tuple[list[dict[str, Any]], list[str]]:
    planned = plan_paths(members, formats)
    warnings: list[str] = []
    files: list[dict[str, Any]] = []
    for member in members:
        rel = planned.get(member.member, "")
        if not rel:
            warnings.append(f"skipped unsafe path {member.member!r}")
            continue
        target = out_dir / rel
        written = _write_member(zf, member.member, target)
        files.append({"path": rel, "bytes": written, "source": member.member})
    files.sort(key=lambda item: item["path"])
    return files, warnings


def _formats_summary(files: list[dict[str, Any]]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in files:
        ext = _suffix(item["path"]) or "other"
        counts[ext] = counts.get(ext, 0) + 1
    return dict(sorted(counts.items()))


def credit_block(pack: Pack, files: list[dict[str, Any]], fetched: str) -> str:
    formats = _formats_summary(files)
    format_text = ", ".join(f"{count} .{ext}" for ext, count in formats.items())
    return "\n".join(
        [
            BEGIN.format(slug=pack.slug),
            f"## {pack.title} · {pack.author}",
            "",
            f"- Source: {pack.page}",
            f"- License: CC0 1.0 Universal (public domain) — {CC0_URL}",
            f"- Author: {pack.author} (https://kenney.nl)",
            f"- Files: {format_text}",
            f"- Fetched: {fetched}",
            END.format(slug=pack.slug),
        ]
    )


def write_credits(out_dir: Path, pack: Pack, files: list[dict[str, Any]], fetched: str | None = None) -> Path:
    """Insert or replace this pack's block in ``CREDITS.md`` (idempotent)."""
    fetched = fetched or date.today().isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / CREDITS_FILE
    block = credit_block(pack, files, fetched)
    if path.exists():
        text = path.read_text(encoding="utf-8")
    else:
        text = (
            "# Asset credits\n\n"
            "Assets in this directory were fetched with "
            "[assetkit-cli](https://github.com/run-spot/assetkit-cli) from CC0 packs.\n"
        )
    pattern = re.compile(
        re.escape(BEGIN.format(slug=pack.slug)) + r".*?" + re.escape(END.format(slug=pack.slug)),
        re.DOTALL,
    )
    if pattern.search(text):
        text = pattern.sub(block, text)
    else:
        text = text.rstrip("\n") + "\n\n" + block + "\n"
    path.write_text(text, encoding="utf-8")
    return path


def write_manifest(out_dir: Path, pack: Pack, files: list[dict[str, Any]], fetched: str | None = None) -> Path:
    """Merge this fetch into ``assetkit.manifest.json`` (idempotent per pack)."""
    fetched = fetched or date.today().isoformat()
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / MANIFEST_FILE
    data: dict[str, Any] = {"assetkit": 1, "packs": {}}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("packs"), dict):
                data = loaded
        except (OSError, json.JSONDecodeError):
            pass
    data["packs"][pack.slug] = {
        "title": pack.title,
        "author": pack.author,
        "license": pack.license,
        "licenseUrl": CC0_URL,
        "source": pack.page,
        "fetched": fetched,
        "formats": _formats_summary(files),
        "files": [item["path"] for item in files],
    }
    data["packs"] = dict(sorted(data["packs"].items()))
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return path
