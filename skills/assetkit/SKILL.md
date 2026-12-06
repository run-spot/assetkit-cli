---
name: assetkit
description: Get real CC0 game assets (3D .glb models, 2D sprites/tiles, particle and light FX, sound FX) instead of inventing placeholders, and inspect them before binding. Use whenever a game, demo, prototype, or visualization needs models, sprites, textures, particles, or sounds.
---

# assetkit — real CC0 assets, no AI slop

`assetkit` fetches files from a curated catalog of 84 CC0 packs (Kenney) on
demand: 47+ 3D model kits, 25 2D sprite/tile packs, 3 particle/light packs, and
8 sound-FX packs. It downloads one pack at a time into a cache, extracts only the
files you ask for, and writes the licence trail.

## Non-negotiables

- **Use real market assets.** Do not generate placeholder art, do not draw
  "programmer art" sprites, and do not produce AI-generated images or models for
  a game's visuals. If the catalog has no match, say so and ask — do not invent.
- **CC0 only.** Everything here is public domain; keep `CREDITS.md` with the
  assets it credits.
- **Never clone an asset corpus.** Do not `git clone` Kenney dumps or download
  whole libraries. `assetkit fetch` is the only download step.

## Workflow

```bash
# 1. find candidates (pack titles, tags, keywords and file names all match)
assetkit search "race car" --kind 3d
assetkit search explosion --kind fx
assetkit search "ui click" --kind audio --json

# 2. look before you download (shows the fetch command to run)
assetkit packs --kind 2d
assetkit fetch car-kit ambulance --out assets --dry-run

# 3. fetch exactly what you need
assetkit fetch car-kit ambulance --out assets            # .glb + referenced texture
assetkit fetch platformer-art-deluxe player --out assets/sprites
assetkit fetch particle-pack smoke --out assets/fx
assetkit fetch impact-sounds impactMetal --out assets/sfx --format ogg

# 4. inspect before wiring it up
assetkit inspect assets/ambulance.glb --json
```

Patterns are case-insensitive substrings; `'*.glb'`, `'wheel*'`, `'*_01'` are
globs. `--format` restricts extensions (`glb,png,ogg,wav`, or `all`).

## Binding a 3D model (Bevy, Godot, Unity, three.js)

`assetkit inspect model.glb --json` gives you what engines need:

- `nodeNames` / `nodes[].name` — bind wheels, turrets, muzzles, camera anchors by
  name instead of guessing indices. `nodes[].parent` gives the hierarchy.
- `bbox.size` in **metres** (glTF units) — scale the model to your world, place it
  on the ground (`bbox.min`), size colliders.
- `meshes[]`, `materials[]`, `animations[]` (`durationSec`), `skins`.
- `externalTextures` — those files were fetched beside the model, so the glTF
  resolves as-is; keep the folder layout when copying into your project.
- `warnings` — e.g. duplicate node names, which break name-based binding.

Kenney models are low-poly, flat-shaded, and typically 0.1–2 m; a car kit model
is roughly 4 m long. Node names often mirror the file name.

## Output contract

- Files land under `--out`, relative to the pack's format folder
  (`assets/ambulance.glb`, `assets/Textures/colormap.png`).
- `CREDITS.md` gets one idempotent block per pack (source URL, CC0, files).
  `--manifest` also writes `assetkit.manifest.json` for tooling.
- `--json` prints one JSON document on stdout (`files[]`, `outDir`, `pack`,
  `cache`). Exit `0` ok, `1` error, `2` usage.

## Cache and offline

ZIPs live in `~/.cache/assetkit/zips` (`ASSETKIT_CACHE` or `--cache-dir` to
change). A second fetch of the same pack is instant and offline:

```bash
assetkit fetch space-kit rocket --out assets --offline
assetkit cache                 # what is cached, how big
assetkit cache --prune         # reclaim space
```

## Troubleshooting

- `unknown pack 'x'; did you mean: …` — use the slug from `assetkit packs`.
- `no files in <pack> matched 'y' (formats: glb)` — the default format filtered
  your pattern; add `--format all` or a format the pack has.
- `kenney.nl returned HTTP 403` / `cannot reach kenney.nl` — the tool already
  sends a browser user agent; check the network or use `--offline` with a warm
  cache.
- `cached ZIP … is corrupt` — rerun with `--refresh`.

## Do not

- Do not commit the cache, ZIPs, or whole packs into the repository.
- Do not strip `CREDITS.md` from a shipped game.
- Do not assume a file exists because a pack has a similar name — `search`
  matches file names, and `--dry-run` confirms the exact list.
