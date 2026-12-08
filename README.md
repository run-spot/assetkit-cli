<div align="center">

# assetkit-cli

**Real CC0 game & FX assets on demand — 3D models, 2D sprites, particles, and sound FX for coding agents.**

[![CI](https://github.com/run-spot/assetkit-cli/actions/workflows/ci.yml/badge.svg)](https://github.com/run-spot/assetkit-cli/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white)](https://www.python.org)
[![Zero AI](https://img.shields.io/badge/AI-zero--AI-8B5CF6)](#why)
[![Assets: CC0](https://img.shields.io/badge/assets-CC0-2EA043)](https://creativecommons.org/publicdomain/zero/1.0/)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](./LICENSE)

<img src="https://raw.githubusercontent.com/run-spot/assetkit-cli/main/docs/assets/demo.svg" alt="assetkit terminal session: search for a rocket, fetch two .glb models with their credits, and inspect node names and bounding box" width="100%">

<sub>`search` → `fetch` → `inspect`, captured from a real session. No API keys, no AI, no 1.2 GB corpus clone.</sub>

</div>

`assetkit` is a small, dependency-free Python CLI over a curated catalog of **84 CC0 packs** (16,353 assets, 280 MB upstream) from [Kenney](https://kenney.nl). It downloads only the pack you ask for, extracts only the files you ask for — plus the textures a `.glb` actually references — and writes a `CREDITS.md` so the licence trail travels with the files.

## Why

Agents asked to "add a spaceship" tend to do one of three bad things: invent placeholder geometry, clone a multi-gigabyte asset dump, or generate "AI slop" that no artist signed off on. `assetkit` gives them a fourth option: **name a real, CC0, market-quality asset and get exactly that file**, with metadata an engine can bind to.

- **No corpus clone.** The catalog is 268 KB of JSON; the ZIPs stay on kenney.nl until you `fetch` one, then live in `~/.cache/assetkit/`.
- **Only what you asked for.** `--format glb` skips FBX/OBJ/DAE/STL bloat; textures referenced by the model's `images[].uri` are pulled alongside it and keep their relative paths, so the glTF still resolves.
- **Built for binding.** `inspect` reads the GLB container itself (no Blender, no native deps) and prints node names, meshes, animations, and a world-space bounding box in metres — the facts you need before attaching a wheel, muzzle, or camera.
- **Licence hygiene by default.** Every fetch writes/updates `CREDITS.md` (and optionally `assetkit.manifest.json`) with the pack, author, and CC0 dedication.
- **Honest catalog.** Every entry was generated from a real download by `scripts/build_catalog.py`, and `--verify` re-checks the whole catalog against live kenney.nl.

## Install

```bash
# run without installing (needs uv)
uvx --from git+https://github.com/run-spot/assetkit-cli assetkit packs

# or install the command
pipx install git+https://github.com/run-spot/assetkit-cli

# or from a checkout
git clone https://github.com/run-spot/assetkit-cli && cd assetkit-cli
pip install -e .
```

Python 3.11+. No runtime dependencies; the only network calls are to `kenney.nl` when a pack is not cached yet.

## Quick start

```bash
# 1. What is available? (kind: 3d | 2d | fx | audio)
assetkit packs
assetkit packs --kind audio

# 2. Find an asset by word — pack titles, tags, keywords, and file names
assetkit search rocket
assetkit search "impact metal" --kind audio
assetkit search wheel --pack car-kit

# 3. Fetch real files (patterns are substrings or globs)
assetkit fetch space-kit rocket --out assets           # rocket_*.glb (+ nothing else)
assetkit fetch car-kit ambulance --out assets          # .glb + Textures/colormap.png
assetkit fetch particle-pack smoke --out assets/fx     # smoke PNGs (transparent + black-bg variants)
assetkit fetch ui-audio click --out assets/audio       # click1..5.ogg

# 4. Read the file before you wire it up
assetkit inspect assets/rocket_topA.glb
assetkit inspect assets/fx/"PNG (Transparent)"/smoke_01.png
assetkit inspect assets/audio/click1.ogg

# 5. Machine-readable everything
assetkit search rocket --json
assetkit fetch space-kit rocket_top --out assets --json
assetkit inspect assets/rocket_topA.glb --json
```

### `inspect` on a GLB

```text
rocket_topA.glb  (3d, 6.4 KB)
  glTF 2 · 2 nodes · 1 mesh · 4 materials · 0 animations · 0 skins
  generator: UniGLTF-1.27
  scene: Scene0
  bbox: min [1.5, 0, 1]  max [2.5, 0.8, 2]
        size [1, 0.8, 1] m
  nodes:
    tmpParent
      rocket_topA -> Mesh rocket_topA
```

`--json` adds every node (with `parent`, `children`, `mesh`, `meshName`), per-mesh bboxes and vertex counts, materials, skins, animation durations, embedded vs external textures, and warnings such as duplicate node names.

## Commands

| Command | What it does |
|---|---|
| `assetkit packs [--kind 3d\|2d\|fx\|audio] [--json]` | List the curated packs with asset counts, sizes, and formats. |
| `assetkit search <query> [--kind …] [--pack <slug>] [--limit N] [--json]` | Rank packs and the asset names inside them; prints the `fetch` command to run. |
| `assetkit fetch <pack> [patterns…] --out <dir> [--format …] [--credits/--no-credits] [--manifest] [--dry-run] [--refresh] [--offline] [--cache-dir <dir>] [--json]` | Download (once), extract the selected files, write credits. |
| `assetkit inspect <path> [--json]` | `.glb`/`.gltf`, `.png`, `.ogg`, `.wav` metadata. |
| `assetkit cache [--prune] [--json]` | Show or clear `~/.cache/assetkit`. |

### Patterns and formats

| Argument | Meaning |
|---|---|
| `rocket` | Case-insensitive substring of the member path (`rocket_topA.glb`, `Textures/rocket.png`). |
| `'*.glb'` | Glob (`*`, `?`, `[]`) matched against the path and the basename. |
| `--format glb` | Keep only that extension. Comma-separate for several (`--format glb,png`), or `all`. |
| *(no `--format`)* | The pack's primary format: `.glb` (or `.gltf`) for 3D, `.png` for 2D/FX, `.ogg`/`.wav` for audio. |
| *(no patterns)* | Everything in the primary format — still minus previews, `License.txt`, `.url` links, and `__MACOSX`. |

Textures referenced by a selected `.glb`/`.gltf` (`images[].uri`, `buffers[].uri`) are added even when they don't match the pattern, and their path relative to the model is preserved.

### Output layout

```text
<out>/
├── rocket_topA.glb            # extracted relative to the pack's format folder
├── rocket_topB.glb
├── Textures/colormap.png      # only when the model references it
├── CREDITS.md                 # one idempotent block per pack
└── assetkit.manifest.json     # with --manifest
```

## For agents

`assetkit` is non-interactive and has a stable machine contract:

```bash
assetkit search "explosion" --kind fx --json
assetkit fetch particle-pack explosion --out assets/fx --format png --json
assetkit inspect assets/fx/explosion_01.png --json
```

- **Stdout is only the payload.** With `--json`, exactly one JSON document is printed; progress and warnings go to stderr.
- **Exit codes:** `0` success, `1` runtime/validation error (`assetkit: <message>` on stderr), `2` argparse usage error.
- **Deterministic ordering** of `files`, `packs`, and `results` in JSON.
- **Cache-aware:** `fetch` reports `cache: {zip, cached, downloadedBytes}`; `--offline` fails fast instead of touching the network; `--dry-run` lists the selection without writing.
- **Stable exits for agents:** `unknown pack 'x'; did you mean: …` and `no files in <pack> matched 'y' (formats: glb); e.g. …` tell the model how to correct itself.
- **Skill included:** [`skills/assetkit/SKILL.md`](skills/assetkit/SKILL.md) teaches a coding agent when and how to use the CLI, and forbids AI-generated placeholders.

## Catalog

| Kind | Packs | Assets | Picks |
|---|---:|---:|---|
| `3d` | 48 | 4,767 `.glb` | `space-kit`, `platformer-kit`, `racing-kit`, `car-kit`, `city-kit-*`, `nature-kit`, `furniture-kit`, `modular-dungeon-kit`, `animated-characters-protagonists` |
| `2d` | 25 | 10,250 `.png` | `platformer-art-deluxe`, `pixel-platformer`, `tiny-dungeon`, `roguelike-rpg-pack`, `isometric-tiles-landscape`, `ui-pack`, `game-icons`, `top-down-tanks` |
| `fx` | 3 | 725 `.png` | `particle-pack`, `smoke-particles`, `light-masks` |
| `audio` | 8 | 611 `.ogg` | `impact-sounds`, `ui-audio`, `interface-sounds`, `digital-audio`, `rpg-audio`, `sci-fi-sounds`, `music-jingles`, `casino-audio` |

The catalog is generated, never hand-edited:

```bash
python scripts/build_catalog.py --write     # resolve every pack, download, inventory, write catalog.json
python scripts/build_catalog.py --verify    # re-check sizes and format counts against live kenney.nl
```

`download_id` is the site's own pack id (hex of `assets/<slug>`); `fetch` exchanges it for a fresh signed ZIP URL, so no stale hashed URLs are baked in.

## Development

```bash
PYTHONPATH=src python -m unittest discover -s tests -t . -v     # offline unit tests
ASSETKIT_LIVE=1 PYTHONPATH=src python -m unittest tests.test_live -v   # real kenney.nl fetch + inspect
python -m compileall -q src scripts
```

See [`AGENTS.md`](AGENTS.md) for invariants (stdlib only, generated catalog, JSON contract, CC0 only).

## License

- **assetkit-cli**: [MIT](./LICENSE) — Copyright (c) 2026 Dong-Yeon Lee.
- **Assets**: all catalogued packs are by [Kenney](https://kenney.nl) under [CC0 1.0 Universal](https://creativecommons.org/publicdomain/zero/1.0/) (public domain). Each fetch writes the attribution into `CREDITS.md`; keeping it is good manners even where CC0 does not require it.
