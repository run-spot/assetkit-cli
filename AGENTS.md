# AGENTS.md

Guidelines for coding agents working in `assetkit-cli`.

## Environment & Commands

- Python **3.11+**, standard library only. Never add a runtime dependency.
- Verification (run all of these after any change):

  ```bash
  PYTHONPATH=src python -m unittest discover -s tests -t . -v
  PYTHONPATH=src python -m compileall -q src scripts
  PYTHONPATH=src python -m assetkit_cli packs --json > /dev/null
  PYTHONPATH=src python -m assetkit_cli search rocket --json > /dev/null
  ```

- Live network test (downloads ~30 MB from kenney.nl on a cold cache):

  ```bash
  ASSETKIT_LIVE=1 PYTHONPATH=src python -m unittest tests.test_live -v
  ```

- `scripts/build_catalog.py` needs `kenney.nl` unless every pack is already in
  `~/.cache/assetkit/zips`; `--verify` re-checks the committed catalog.

## Core invariants

1. **CC0 assets only.** The catalog may only contain packs that are CC0 1.0
   (currently Kenney). Never add a pack whose licence is unclear, "free for
   personal use", or requires attribution beyond CC0. Every fetch must keep
   writing `CREDITS.md`.
2. **No AI-generated or placeholder art.** `assetkit` exists so agents stop
   inventing "AI slop". Never add a code path that synthesises assets.
3. **The catalog is generated, not hand-edited.** `src/assetkit_cli/data/catalog.json`
   comes from `scripts/build_catalog.py`, which downloads every pack and records
   real sizes, format counts, and asset names. Curate by editing `CURATED` in the
   script, then run `--write`.
4. **No corpus clones.** Fetch is per-pack, into `--out`, from a cached ZIP.
   Never add a "download everything" default, and never commit assets or ZIPs.
5. **glTF relative URIs must keep working.** Extracted paths preserve the
   relationship between a `.glb`/`.gltf` and the textures/buffers it references.
   `_common_base` may strip a shared folder, but never re-root a texture away
   from its model.
6. **Stdout stays clean.** With `--json`, stdout is exactly one JSON document;
   human/progress text goes to stderr. Exit codes: `0` ok, `1` assetkit error,
   `2` argparse usage error.
7. **`inspect` stays dependency-free.** GLB parsing is a pure-Python container
   read; do not shell out to Blender/assimp or import a glTF library.

## Source map (`src/assetkit_cli/`)

- `cli.py` — argparse CLI (`packs`, `search`, `fetch`, `inspect`, `cache`), human vs `--json`
  rendering, exit codes.
- `catalog.py` — `Pack`/`Catalog` dataclasses, kind aliases, search scoring,
  `ASSETKIT_CATALOG` override.
- `source.py` — `download_id` → signed URL resolution, ZIP download, cache
  layout (`~/.cache/assetkit/{zips,resolve}`), `--offline` behaviour.
- `fetch.py` — junk filtering, pattern matching, referenced-texture expansion,
  path planning, extraction, `CREDITS.md` and `assetkit.manifest.json` writers.
- `glb.py` — pure-Python GLB/glTF parser: chunks, node hierarchy, world-space
  bbox from POSITION accessors, animations, materials, images, `external_uris`.
- `png.py` — PNG chunk stream reader (IHDR/tRNS/pHYs), colour mode and alpha.
- `audio.py` — WAV RIFF chunks and OGG Vorbis/Opus headers; duration from the
  last Ogg page granule.
- `inspect.py` — dispatch by extension, human summaries.
- `data/catalog.json` — generated catalog (84 packs); keep it under 1 MB.

## Tests

- `tests/fixtures.py` builds real PNG/GLB/WAV/OGG bytes and a synthetic pack ZIP,
  so unit tests never touch the network.
- `tests/test_glb.py` locks container parsing, node hierarchy, world-space bbox
  (translation/scale), BIN fallback bounds and duplicate-name detection.
- `tests/test_fetch.py` locks selection (referenced textures only, junk skipped),
  path planning and idempotent credits/manifest.
- `tests/test_cli.py` drives `main()` end-to-end against a synthetic catalog via
  `ASSETKIT_CATALOG`; keep the JSON keys stable — agents depend on them.
- `tests/test_live.py` is the only test allowed to hit kenney.nl; it runs only
  with `ASSETKIT_LIVE=1`.
