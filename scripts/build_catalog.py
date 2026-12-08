#!/usr/bin/env python3
"""Build (or verify) ``src/assetkit_cli/data/catalog.json`` from live kenney.nl.

Every catalog entry is produced from a real download: the script resolves the
pack's signed ZIP URL through the same code path ``assetkit fetch`` uses,
downloads the ZIP into the assetkit cache, and records what is actually inside
(file counts per format and the asset-name stems used by ``assetkit search``).

    python scripts/build_catalog.py --write          # regenerate the catalog
    python scripts/build_catalog.py --verify         # re-check every entry
    python scripts/build_catalog.py --write --only space-kit,ui-audio

No third-party dependencies. Network access to kenney.nl is required unless
every pack is already in the cache.
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import posixpath
import re
import sys
import time
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from assetkit_cli import source  # noqa: E402
from assetkit_cli.catalog import CATALOG_PATH, Pack, load_catalog  # noqa: E402
from assetkit_cli.fetch import is_junk  # noqa: E402

NAME_CAP = {"3d": 400, "2d": 250, "fx": 250, "audio": 250}

# slug, kind, tags, extra search words
CURATED: list[tuple[str, str, list[str], str]] = [
    # --- 3D models ---------------------------------------------------------
    ("platformer-kit", "3d", ["platformer", "modular"], "platform jump level block ground character obstacle coin spike"),
    ("space-kit", "3d", ["space", "sci-fi", "modular"], "spaceship rocket station corridor craft asteroid planet astronaut rover laser satellite hangar"),
    ("racing-kit", "3d", ["racing", "vehicle", "modular"], "race track car road checkpoint barrier grandstand traffic cone"),
    ("car-kit", "3d", ["vehicle", "car"], "automobile sedan taxi van truck police ambulance wheel tire headlight"),
    ("city-kit-suburban", "3d", ["city", "modular"], "house home building street neighborhood fence garden tree road"),
    ("city-kit-commercial", "3d", ["city", "modular"], "shop store office skyscraper building street downtown"),
    ("city-kit-industrial", "3d", ["city", "modular"], "factory warehouse industrial building chimney pipe container"),
    ("city-kit-roads", "3d", ["city", "road", "modular"], "road street intersection crossing pavement sidewalk lane"),
    ("nature-kit", "3d", ["nature", "outdoor"], "tree rock plant flower grass bush mushroom log terrain outdoor forest"),
    ("furniture-kit", "3d", ["furniture", "interior"], "chair table sofa bed desk shelf lamp cabinet interior room"),
    ("fantasy-town-kit", "3d", ["fantasy", "modular"], "medieval town house tavern market castle village roof wall"),
    ("tower-defense-kit", "3d", ["tower-defense", "modular"], "tower turret enemy path cannon defense base"),
    ("mini-dungeon", "3d", ["dungeon", "mini"], "dungeon room corridor chest barrel skeleton monster trap"),
    ("mini-arcade", "3d", ["arcade", "mini"], "arcade cabinet machine claw coin pinball game"),
    ("mini-characters", "3d", ["character", "mini"], "character person player human chibi avatar"),
    ("blocky-characters", "3d", ["character", "voxel"], "character voxel blocky person player human"),
    ("modular-dungeon-kit", "3d", ["dungeon", "modular"], "dungeon wall floor door corridor stairs modular"),
    ("modular-space-kit", "3d", ["space", "modular"], "space station corridor room modular sci-fi airlock"),
    ("modular-cave-kit", "3d", ["cave", "modular"], "cave rock tunnel modular underground"),
    ("prototype-kit", "3d", ["prototype", "blockout"], "prototype blockout greybox primitive box ramp platform"),
    ("castle-kit", "3d", ["castle", "modular"], "castle wall tower gate medieval knight"),
    ("food-kit", "3d", ["food", "prop"], "food fruit vegetable burger pizza drink plate kitchen"),
    ("pirate-kit", "3d", ["pirate", "modular"], "pirate ship island dock palm treasure cannon"),
    ("survival-kit", "3d", ["survival", "prop"], "survival camp tent fire tool axe rock wood crafting"),
    ("train-kit", "3d", ["train", "vehicle", "modular"], "train rail track locomotive wagon station"),
    ("watercraft-kit", "3d", ["vehicle", "water"], "boat ship watercraft sail yacht raft buoy"),
    ("hexagon-kit", "3d", ["hex", "modular", "strategy"], "hexagon hex tile terrain strategy board"),
    ("toy-car-kit", "3d", ["vehicle", "car", "racing"], "toy car race track vehicle kart"),
    ("building-kit", "3d", ["building", "modular"], "building block wall window door roof"),
    ("brick-kit", "3d", ["brick", "modular"], "brick block construction toy wall"),
    ("graveyard-kit", "3d", ["halloween", "graveyard"], "graveyard tombstone grave skeleton coffin fence"),
    ("holiday-kit", "3d", ["holiday", "christmas"], "christmas tree gift santa snowman decoration holiday"),
    ("factory-kit", "3d", ["factory", "modular"], "factory machine conveyor crate pipe industrial robot"),
    ("marble-kit", "3d", ["marble", "modular", "puzzle"], "marble ball track ramp puzzle"),
    ("mini-forest", "3d", ["nature", "mini"], "forest tree rock bush outdoor mini"),
    ("mini-shop", "3d", ["shop", "mini"], "shop market store shelf counter food mini"),
    ("mini-skate", "3d", ["skate", "mini"], "skateboard park ramp rail mini"),
    ("cube-pets", "3d", ["character", "pet"], "pet character cube animal"),
    ("blaster-kit", "3d", ["weapon", "sci-fi"], "gun blaster weapon sci-fi laser shoot"),
    ("space-station-kit", "3d", ["space", "modular"], "space station module laboratory solar panel airlock"),
    ("retro-fantasy-kit", "3d", ["fantasy", "retro"], "fantasy dungeon retro low-poly monster chest"),
    ("retro-urban-kit", "3d", ["city", "retro"], "urban city retro street building car low-poly"),
    ("modular-buildings", "3d", ["building", "modular"], "building modular block city office apartment"),
    ("coaster-kit", "3d", ["coaster", "modular"], "roller coaster track cart theme park"),
    ("minigolf-kit", "3d", ["minigolf", "modular"], "minigolf golf ball hole course obstacle"),
    ("3d-road-tiles", "3d", ["road", "tile"], "road tile street intersection highway"),
    ("mini-arena", "3d", ["arena", "mini"], "arena character fight brawl"),
    ("animated-characters-protagonists", "3d", ["character", "animated", "rigged"], "animated character rigged walk run idle human player"),
    # --- 2D sprites & tiles ------------------------------------------------
    ("platformer-art-deluxe", "2d", ["platformer", "sprite"], "platformer player character enemy tile coin jump"),
    ("pixel-platformer", "2d", ["platformer", "pixel"], "pixel platformer player enemy tile"),
    ("tiny-dungeon", "2d", ["dungeon", "tiny", "tile"], "tiny dungeon rpg tile character monster chest"),
    ("tiny-town", "2d", ["town", "tiny", "tile"], "tiny town rpg tile building character"),
    ("tiny-battle", "2d", ["battle", "tiny", "tile"], "tiny battle rpg tile character monster"),
    ("1-bit-pack", "2d", ["1-bit", "monochrome", "tile"], "1-bit monochrome black white tile roguelike"),
    ("roguelike-rpg-pack", "2d", ["roguelike", "rpg", "tile"], "roguelike rpg tile dungeon character item"),
    ("rpg-base", "2d", ["rpg", "sprite"], "rpg character sprite hero npc enemy"),
    ("isometric-tiles-landscape", "2d", ["isometric", "tile"], "isometric landscape tile terrain water tree"),
    ("isometric-miniature-dungeon", "2d", ["isometric", "dungeon"], "isometric miniature dungeon tile room"),
    ("ui-pack", "2d", ["ui", "interface"], "ui button panel slider checkbox window interface hud"),
    ("ui-pack-rpg-expansion", "2d", ["ui", "rpg"], "ui rpg button panel frame inventory interface"),
    ("game-icons", "2d", ["icon", "ui"], "icon item weapon shield potion coin star heart"),
    ("boardgame-pack", "2d", ["boardgame", "ui"], "board game card dice token piece"),
    ("top-down-tanks", "2d", ["top-down", "tank", "shooter"], "tank top-down shooter bullet explosion"),
    ("space-shooter-remastered", "2d", ["space", "shooter", "sprite"], "space shooter ship laser enemy asteroid"),
    ("monster-builder-pack", "2d", ["character", "monster"], "monster builder character parts eyes arms"),
    ("physics-assets", "2d", ["physics", "prop"], "physics platform crate barrel box prop"),
    ("sketch-town", "2d", ["town", "hand-drawn"], "sketch town hand drawn building character"),
    ("puzzle-pack-1", "2d", ["puzzle"], "puzzle match block piece tile"),
    ("animal-pack-remastered", "2d", ["animal", "sprite"], "animal sprite cat dog bird fish character"),
    ("fantasy-ui-borders", "2d", ["ui", "fantasy"], "ui fantasy border frame panel decoration"),
    ("input-prompts", "2d", ["ui", "input"], "input keyboard mouse gamepad controller prompt button"),
    ("map-pack", "2d", ["map", "ui", "tile"], "map tile terrain world overworld"),
    ("minimap-pack", "2d", ["map", "ui"], "minimap marker icon map compass"),
    # --- visual FX ---------------------------------------------------------
    ("particle-pack", "fx", ["particle", "vfx"], "particle smoke explosion fire spark magic dust trail star circle"),
    ("smoke-particles", "fx", ["particle", "smoke", "vfx"], "smoke puff cloud steam dust particle"),
    ("light-masks", "fx", ["light", "mask", "vfx"], "light mask glow vignette gradient shadow radial"),
    # --- sound FX ----------------------------------------------------------
    ("impact-sounds", "audio", ["impact", "sfx"], "impact hit thud metal wood glass crash punch"),
    ("ui-audio", "audio", ["ui", "sfx"], "ui click button hover error confirm menu interface"),
    ("interface-sounds", "audio", ["ui", "sfx"], "interface click select toggle back error notification"),
    ("digital-audio", "audio", ["sfx", "digital"], "digital synth beep laser powerup computer"),
    ("rpg-audio", "audio", ["rpg", "sfx"], "rpg sword hit magic potion coin door chest"),
    ("sci-fi-sounds", "audio", ["sci-fi", "sfx"], "sci-fi laser engine alarm door spaceship robot"),
    ("music-jingles", "audio", ["music", "jingle"], "music jingle loop theme victory game over"),
    ("casino-audio", "audio", ["casino", "sfx"], "casino card chip slot dice win"),
]


@dataclass
class Inventory:
    slug: str
    title: str
    kind: str
    tags: list[str]
    keywords: list[str]
    page: str
    download_id: str
    bytes: int
    entries: int
    formats: dict[str, int]
    names: list[str]


def _probe_title(slug: str) -> str | None:
    try:
        with urllib.request.urlopen(source._request(f"https://kenney.nl/assets/{slug}"), timeout=30) as response:
            html = response.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError):
        return None
    match = re.search(r"<title>(.*?) &middot;", html)
    return match.group(1).strip() if match else None


def _download(slug: str, cache: Path, *, refresh: bool, log) -> Path:
    """Download the pack ZIP into ``<cache>/zips/<slug>-<bytes>.zip``."""
    page = f"https://kenney.nl/assets/{slug}"
    pack = Pack(slug=slug, title=slug, kind="3d", page=page, download_id="", bytes=0, entries=0)
    existing = sorted((cache / "zips").glob(f"{slug}-*.zip")) if (cache / "zips").exists() else []
    if existing and not refresh:
        return existing[0]
    url = source.resolve_download_url(pack, cache, refresh=refresh)
    tmp = cache / "zips" / f"{slug}.download"
    source._download(url, tmp, referer=page, log=None)
    size = tmp.stat().st_size
    target = cache / "zips" / f"{slug}-{size}.zip"
    tmp.replace(target)
    if log:
        log(f"  {slug}: {size / 1e6:.1f} MB")
    return target


def inventory_pack(slug: str, kind: str, tags: list[str], extra: str, cache: Path, *, refresh: bool, log) -> Inventory:
    zip_path = _download(slug, cache, refresh=refresh, log=log)
    formats: collections.Counter[str] = collections.Counter()
    entries = 0
    prefer = {"3d": ("glb", "gltf", "obj"), "2d": ("png",), "fx": ("png",), "audio": ("ogg", "wav")}[kind]
    stems: set[str] = set()
    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            entries += 1
            if is_junk(info.filename):
                continue
            base = posixpath.basename(info.filename)
            ext = base.rsplit(".", 1)[-1].lower() if "." in base else "none"
            formats[ext] += 1
            if ext in prefer:
                stems.add(base.rsplit(".", 1)[0] if "." in base else base)

    unique = sorted(stems)
    cap = NAME_CAP[kind]
    if len(unique) > cap:
        step = len(unique) / cap
        unique = [unique[int(i * step)] for i in range(cap)]
    title = _probe_title(slug) or slug.replace("-", " ").title()
    keywords = sorted(set([*extra.lower().split(), *title.lower().replace("-", " ").split(), *slug.replace("-", " ").split()]))
    return Inventory(
        slug=slug,
        title=title,
        kind=kind,
        tags=tags,
        keywords=[word for word in keywords if len(word) > 1],
        page=f"https://kenney.nl/assets/{slug}",
        download_id=f"assets/{slug}".encode().hex(),
        bytes=zip_path.stat().st_size,
        entries=entries,
        formats=dict(sorted(formats.items())),
        names=unique,
    )


def build(only: set[str] | None, cache: Path, *, refresh: bool) -> list[dict[str, Any]]:
    previous = {}
    if CATALOG_PATH.exists():
        try:
            previous = {p.slug: p for p in load_catalog().packs}
        except Exception:  # noqa: BLE001
            previous = {}
    packs: list[dict[str, Any]] = []
    failures: list[tuple[str, str]] = []
    for index, (slug, kind, tags, extra) in enumerate(CURATED, 1):
        if only and slug not in only:
            continue
        print(f"[{index}/{len(CURATED)}] {slug}", file=sys.stderr)
        try:
            inv = inventory_pack(slug, kind, tags, extra, cache, refresh=refresh, log=lambda m: print(m, file=sys.stderr))
        except Exception as exc:  # noqa: BLE001
            failures.append((slug, f"{type(exc).__name__}: {exc}"))
            print(f"  FAILED: {exc}", file=sys.stderr)
            if slug in previous:
                packs.append(_pack_to_json(previous[slug]))
            continue
        packs.append(
            {
                "slug": inv.slug,
                "title": inv.title,
                "kind": inv.kind,
                "tags": inv.tags,
                "keywords": inv.keywords,
                "page": inv.page,
                "download_id": inv.download_id,
                "license": "CC0-1.0",
                "author": "Kenney",
                "bytes": inv.bytes,
                "entries": inv.entries,
                "formats": inv.formats,
                "names": inv.names,
            }
        )
        if kind == "3d" and "glb" not in inv.formats:
            print(f"  WARNING: {slug} has no .glb in the ZIP", file=sys.stderr)
    if only:
        order = {slug: i for i, (slug, *_rest) in enumerate(CURATED)}
        seen = {p["slug"] for p in packs}
        for slug, pack in previous.items():
            if slug not in only and slug not in seen and slug in order:
                packs.append(_pack_to_json(pack))
        packs = [p for p in packs if p["slug"] in order]
        packs.sort(key=lambda item: order.get(item["slug"], len(order)))
    if failures and not only:
        raise SystemExit("some packs failed: " + "; ".join(f"{s} ({e})" for s, e in failures))
    return packs


def _pack_to_json(pack: Pack) -> dict[str, Any]:
    return {
        "slug": pack.slug,
        "title": pack.title,
        "kind": pack.kind,
        "tags": list(pack.tags),
        "keywords": list(pack.keywords),
        "page": pack.page,
        "download_id": pack.download_id,
        "license": pack.license,
        "author": pack.author,
        "bytes": pack.bytes,
        "entries": pack.entries,
        "formats": dict(pack.formats),
        "names": list(pack.names),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true", help="write the catalog file")
    parser.add_argument("--verify", action="store_true", help="compare the catalog with live downloads")
    parser.add_argument("--only", help="comma-separated slugs to process")
    parser.add_argument("--refresh", action="store_true", help="ignore cached ZIPs")
    parser.add_argument("--cache", default=os.environ.get("ASSETKIT_CACHE") or str(Path.home() / ".cache" / "assetkit"))
    args = parser.parse_args(argv)
    cache = Path(args.cache).expanduser()
    only = {part.strip() for part in args.only.split(",")} if args.only else None

    if not args.write and not args.verify:
        parser.error("choose --write or --verify")

    if args.verify:
        return verify(cache, only=only, refresh=args.refresh)

    started = time.time()
    packs = build(only, cache, refresh=args.refresh)
    catalog = {
        "version": 1,
        "generated": time.strftime("%Y-%m-%d"),
        "source": "https://kenney.nl",
        "license": "CC0-1.0",
        "author": "Kenney",
        "note": "Generated from live pack pages and real ZIP downloads by scripts/build_catalog.py",
        "packs": packs,
    }
    CATALOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_PATH.write_text(json.dumps(catalog, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    kinds = collections.Counter(p["kind"] for p in packs)
    print(
        f"wrote {CATALOG_PATH} · {len(packs)} packs "
        + ", ".join(f"{k}={v}" for k, v in sorted(kinds.items()))
        + f" · {time.time() - started:.1f}s"
    )
    return 0


def verify(cache: Path, *, only: set[str] | None, refresh: bool) -> int:
    catalog = load_catalog()
    problems: list[str] = []
    for pack in catalog.packs:
        if only and pack.slug not in only:
            continue
        print(f"verify {pack.slug}", file=sys.stderr)
        try:
            inv = inventory_pack(
                pack.slug,
                pack.kind,
                list(pack.tags),
                " ".join(pack.keywords),
                cache,
                refresh=refresh,
                log=None,
            )
        except Exception as exc:  # noqa: BLE001
            problems.append(f"{pack.slug}: download failed ({exc})")
            continue
        if inv.bytes and pack.bytes and abs(inv.bytes - pack.bytes) > 1024:
            problems.append(f"{pack.slug}: size {pack.bytes} -> {inv.bytes} (pack updated upstream)")
        if inv.formats != pack.formats:
            problems.append(f"{pack.slug}: formats changed {pack.formats} -> {inv.formats}")
    if problems:
        print(f"{len(problems)} problem(s):")
        for problem in problems:
            print("  " + problem)
        return 1
    print(f"ok: {len(catalog.packs)} packs verified against live kenney.nl ZIPs")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
