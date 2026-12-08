"""Command-line interface: ``packs``, ``search``, ``fetch``, ``inspect``, ``cache``."""

from __future__ import annotations

import argparse
import json
import os
import sys
import zipfile
from pathlib import Path
from typing import Any

from . import __version__, inspect as inspect_mod, source
from .catalog import KINDS, Catalog, load_catalog
from .errors import AssetkitError, FetchError, human_bytes
from .fetch import (
    MANIFEST_FILE,
    extract_pack,
    parse_formats,
    plan_paths,
    select_members,
    write_credits,
    write_manifest,
)

PROGRAM = "assetkit"


def _emit_json(payload: Any) -> None:
    json.dump(payload, sys.stdout, indent=2, ensure_ascii=False, sort_keys=False)
    sys.stdout.write("\n")


def _stderr(message: str) -> None:
    print(f"{PROGRAM}: {message}", file=sys.stderr)


def _short(path: str | None) -> str:
    """Abbreviate the home directory so terminal output stays readable."""
    if not path:
        return ""
    home = str(Path.home())
    return "~" + path[len(home) :] if path.startswith(home + os.sep) else path


# --- packs -----------------------------------------------------------------


def cmd_packs(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    packs = catalog.by_kind(args.kind)
    if args.json:
        counts: dict[str, int] = {}
        for pack in catalog.packs:
            counts[pack.kind] = counts.get(pack.kind, 0) + 1
        _emit_json(
            {
                "count": len(packs),
                "kinds": counts,
                "catalog": {
                    "packs": len(catalog.packs),
                    "license": catalog.meta.get("license", "CC0-1.0"),
                    "source": catalog.meta.get("source"),
                    "generated": catalog.meta.get("generated"),
                },
                "packs": [pack.as_dict() for pack in packs],
            }
        )
        return 0
    if not packs:
        print(f"no {args.kind} packs in the catalog")
        return 0
    print(f"{'KIND':<6}{'SLUG':<28}{'TITLE':<28}{'ASSETS':>7}{'SIZE':>10}  FORMATS")
    for pack in packs:
        formats = ",".join(pack.default_formats)
        print(
            f"{pack.kind:<6}{pack.slug:<28}{pack.title[:27]:<28}"
            f"{pack.asset_count:>7}{human_bytes(pack.bytes):>10}  {formats}"
        )
    print(f"\n{len(packs)} packs · all CC0 · `{PROGRAM} fetch <slug> --out <dir>`")
    return 0


# --- search ----------------------------------------------------------------


def cmd_search(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    results = catalog.search(args.query, kind=args.kind, pack=args.pack, limit=args.limit)
    if args.json:
        _emit_json(
            {
                "query": args.query,
                "kind": args.kind,
                "pack": args.pack,
                "count": len(results),
                "results": results,
            }
        )
        return 0
    if not results:
        print(f"no packs matched {args.query!r}")
        return 0
    for result in results:
        print(f"{result['kind']:<5} {result['slug']:<26} {result['title']}")
        if result["matchedNames"]:
            names = ", ".join(result["matchedNames"][:4])
            more = result["matchedNameCount"] - min(4, len(result["matchedNames"]))
            print(f"      {names}" + (f" (+{more} more)" if more > 0 else ""))
            print(f"      → {PROGRAM} fetch {result['slug']} {result['matchedNames'][0]} --out assets")
    print(f"\n{len(results)} result(s) · patterns are substrings or globs (e.g. '*.glb')")
    return 0


# --- fetch -----------------------------------------------------------------


def _fetch_one(catalog: Catalog, args: argparse.Namespace) -> dict[str, Any]:
    pack = catalog.get(args.pack)
    formats = parse_formats(args.format, pack)
    cache = source.cache_dir(args.cache_dir)

    log = None if args.json or args.quiet else _stderr

    zip_path = None
    cached = False
    warnings: list[str] = []
    chosen_formats: tuple[str, ...] | None = formats
    if args.dry_run:
        # A dry run never downloads: it plans against the cache when present.
        zip_path = source.cached_zip(pack, cache)
        cached = zip_path is not None
    else:
        zip_path, cached = source.fetch_archive(
            pack, cache, refresh=args.refresh, offline=args.offline, log=log
        )

    if zip_path is None:
        # Dry run without a cached ZIP: the catalog's names are enough to preview.
        names = [name for name in pack.names]
        if args.patterns:
            from .fetch import matches

            names = [name for name in names if any(matches(name, pattern) for pattern in args.patterns)]
        if not names:
            raise FetchError(
                "--dry-run plans against the local cache, and this pack is not cached yet; "
                f"run `{PROGRAM} fetch {pack.slug} --out <dir> --dry-run` once the pack is cached"
            )
        return {
            "ok": True,
            "pack": pack.as_dict(),
            "outDir": str(Path(args.out).expanduser().resolve()),
            "files": [{"path": name, "bytes": None, "source": None} for name in sorted(names)],
            "credits": None,
            "manifest": None,
            "cache": {"dir": str(cache), "zip": None, "cached": None, "downloadedBytes": 0},
            "dryRun": True,
            "warnings": ["preview uses catalog name stems; exact paths are known after a real fetch"],
        }

    try:
        with zipfile.ZipFile(zip_path) as zf:
            members = select_members(zf, pack, args.patterns, formats)
            if args.dry_run:
                planned = plan_paths(members, formats)
                files = [
                    {"path": planned.get(item.member) or item.member, "bytes": item.size, "source": item.member}
                    for item in members
                ]
            else:
                out_dir = Path(args.out).expanduser()
                out_dir.mkdir(parents=True, exist_ok=True)
                files, warnings = extract_pack(zf, pack, members, out_dir, formats)
    except zipfile.BadZipFile as exc:
        raise FetchError(f"cached ZIP for {pack.slug} is corrupt; rerun with --refresh") from exc

    total_bytes = sum(item["bytes"] or 0 for item in files)
    result: dict[str, Any] = {
        "ok": True,
        "pack": pack.as_dict(),
        "outDir": str(Path(args.out).expanduser().resolve()),
        "files": files,
        "credits": None,
        "manifest": None,
        "cache": {
            "dir": str(cache),
            "zip": str(zip_path),
            "cached": cached,
            "downloadedBytes": 0 if cached else (pack.bytes or total_bytes),
        },
        "dryRun": bool(args.dry_run),
        "warnings": warnings,
        "formats": list(chosen_formats) if chosen_formats else ["all"],
        "totalBytes": total_bytes,
    }
    if not args.dry_run:
        out_dir = Path(args.out).expanduser()
        if args.credits:
            credits = write_credits(out_dir, pack, files)
            result["credits"] = str(credits)
        if args.manifest:
            manifest = write_manifest(out_dir, pack, files)
            result["manifest"] = str(manifest)
    return result


def cmd_fetch(args: argparse.Namespace) -> int:
    catalog = load_catalog()
    result = _fetch_one(catalog, args)
    if args.json:
        _emit_json(result)
        return 0

    files = result["files"]
    pack = catalog.get(args.pack)
    mode = " (dry run)" if result["dryRun"] else ""
    print(f"{pack.title} · {pack.slug} · CC0{mode}")
    cache = result["cache"]
    if cache.get("cached"):
        print(f"  cache hit: {_short(cache['zip'])}")
    elif cache.get("zip"):
        print(f"  cached to: {_short(cache['zip'])}")
    print(f"  {len(files)} file(s), {human_bytes(result['totalBytes'])} → {_short(result['outDir'])}")
    for entry in files[:20]:
        size = f"  {human_bytes(entry['bytes'])}" if entry.get("bytes") is not None else ""
        print(f"    {entry['path']}{size}")
    if len(files) > 20:
        print(f"    … {len(files) - 20} more (use --json for the full list)")
    for warning in result.get("warnings") or []:
        print(f"  ! {warning}")
    if result.get("credits"):
        print(f"  {os.path.relpath(result['credits'], result['outDir'])} updated")
    if result.get("manifest"):
        print(f"  {os.path.relpath(result['manifest'], result['outDir'])} updated")
    return 0


# --- inspect ---------------------------------------------------------------


def cmd_inspect(args: argparse.Namespace) -> int:
    result = inspect_mod.inspect_file(args.path)
    if args.json:
        _emit_json(result)
        return 0
    print(inspect_mod.render(result))
    return 0


# --- cache -----------------------------------------------------------------


def cmd_cache(args: argparse.Namespace) -> int:
    cache = source.cache_dir(args.cache_dir)
    zips = sorted((cache / "zips").glob("*.zip")) if (cache / "zips").exists() else []
    links = sorted((cache / "resolve").glob("*.json")) if (cache / "resolve").exists() else []
    if args.prune:
        removed = source.prune(cache)
        if args.json:
            _emit_json({"ok": True, "pruned": [str(p) for p in removed], "dir": str(cache)})
        else:
            print(f"removed {len(removed)} cached file(s) from {cache}")
        return 0
    total = sum(p.stat().st_size for p in zips)
    payload = {
        "dir": str(cache),
        "zips": [{"path": str(p), "bytes": p.stat().st_size} for p in zips],
        "resolvedLinks": len(links),
        "totalBytes": total,
    }
    if args.json:
        _emit_json(payload)
        return 0
    print(f"cache: {cache}")
    print(f"  {len(zips)} ZIPs, {human_bytes(total)}, {len(links)} resolved links")
    return 0


# --- parser ----------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="CC0 game & FX assets on demand: 3D models, 2D sprites, particles, and sound FX.",
    )
    parser.add_argument("--version", action="version", version=f"{PROGRAM} {__version__}")

    sub = parser.add_subparsers(dest="command", metavar="<command>")

    packs = sub.add_parser("packs", help="list curated CC0 packs")
    packs.add_argument("--kind", choices=KINDS, help="only 3d, 2d, fx, or audio packs")
    packs.add_argument("--json", action="store_true", help="machine-readable output")
    packs.set_defaults(func=cmd_packs)

    search = sub.add_parser("search", help="search packs and asset names")
    search.add_argument("query", help="words to look for, e.g. 'rocket' or 'impact metal'")
    search.add_argument("--kind", choices=KINDS)
    search.add_argument("--pack", help="restrict to one pack slug")
    search.add_argument("--limit", type=int, default=20)
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=cmd_search)

    fetch = sub.add_parser("fetch", help="download a pack and extract only what you ask for")
    fetch.add_argument("pack", help="pack slug (see `assetkit packs`)")
    fetch.add_argument("patterns", nargs="*", help="file name substrings or globs, e.g. rocket '*.wav'")
    fetch.add_argument("--out", required=True, help="directory to write assets into")
    fetch.add_argument("--format", help="comma-separated extensions (glb,png,ogg,wav,...) or 'all'")
    fetch.add_argument("--credits", action=argparse.BooleanOptionalAction, default=True, help="write CREDITS.md (default: on)")
    fetch.add_argument("--manifest", action="store_true", help=f"also write {MANIFEST_FILE}")
    fetch.add_argument("--dry-run", action="store_true", help="list what would be written, write nothing")
    fetch.add_argument("--refresh", action="store_true", help="ignore cached ZIPs and download again")
    fetch.add_argument("--offline", action="store_true", help="never touch the network; use the cache only")
    fetch.add_argument("--cache-dir", help="cache location (default: ~/.cache/assetkit)")
    fetch.add_argument("--quiet", action="store_true", help="no progress messages on stderr")
    fetch.add_argument("--json", action="store_true")
    fetch.set_defaults(func=cmd_fetch)

    inspect = sub.add_parser("inspect", help="read .glb/.gltf, .png, .ogg/.wav metadata")
    inspect.add_argument("path", help="asset file to inspect")
    inspect.add_argument("--json", action="store_true")
    inspect.set_defaults(func=cmd_inspect)

    cache = sub.add_parser("cache", help="show or clear the download cache")
    cache.add_argument("--prune", action="store_true", help="delete cached ZIPs and resolved links")
    cache.add_argument("--cache-dir")
    cache.add_argument("--json", action="store_true")
    cache.set_defaults(func=cmd_cache)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "command", None):
        parser.print_help(sys.stdout)
        return 0
    try:
        return int(args.func(args))
    except AssetkitError as exc:
        _stderr(str(exc))
        if os.environ.get("ASSETKIT_DEBUG"):
            raise
        return exc.exit_code
    except KeyboardInterrupt:
        _stderr("interrupted")
        return 130


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
