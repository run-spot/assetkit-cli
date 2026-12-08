#!/usr/bin/env python3
"""Render docs/assets/demo.svg from a real ``assetkit`` session.

The point of the picture is that nothing in it is staged: the script runs the
CLI, captures stdout, and types it into a terminal SVG.

    python scripts/make_demo_svg.py
"""

from __future__ import annotations

import html
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG_PATH = ROOT / "docs" / "assets" / "demo.svg"

FONT = "ui-monospace, SFMono-Regular, Menlo, Consolas, 'Liberation Mono', monospace"
COLORS = {
    "bg": "#0B1020",
    "chrome": "#151B2E",
    "border": "#232B45",
    "text": "#E6EDF3",
    "dim": "#8B949E",
    "prompt": "#7EE787",
    "accent": "#79C0FF",
    "warn": "#FFA657",
}


def run(args: list[str], env: dict[str, str], cwd: Path) -> str:
    result = subprocess.run(
        [sys.executable, "-m", "assetkit_cli", *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    return result.stdout.rstrip("\n")


CACHE_RE = re.compile(r"[^\s]*/zips/")


def tidy(line: str, out_dir: str) -> str:
    """Show the paths a reader recognizes, not this machine's temp folders."""
    line = line.replace(out_dir, "assets")
    return CACHE_RE.sub("~/.cache/assetkit/zips/", line)


def main() -> int:
    env = dict(os.environ)
    env["PYTHONPATH"] = str(ROOT / "src")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        search = run(["search", "rocket"], env, work).splitlines()
        fetch = run(["fetch", "space-kit", "rocket_top", "--out", "assets"], env, work).splitlines()
        model = work / "assets" / "rocket_topA.glb"
        inspect = run(["inspect", "assets/rocket_topA.glb"], env, work).splitlines()
        out_dir = str(work / "assets")

    lines: list[tuple[str, str]] = []
    max_chars = 96
    for command, output in (
        ("assetkit search rocket", search),
        ("assetkit fetch space-kit rocket_top --out assets", fetch),
        ("assetkit inspect assets/rocket_topA.glb", inspect),
    ):
        if lines:
            lines.append(("", "text"))
        lines.append((f"$ {command}", "prompt"))
        for raw in output:
            line = tidy(raw, out_dir)
            color = "text"
            if line.startswith("3d") or line.startswith("2d"):
                color = "accent"
            elif line.startswith("  bbox") or line.startswith("        size"):
                color = "warn"
            elif line.startswith("assetkit:"):
                color = "dim"
            if len(line) > max_chars:
                line = line[: max_chars - 1] + "…"
            lines.append((line, color))

    font_size = 13.0
    line_height = 20.0
    pad_x = 26.0
    pad_top = 64.0
    pad_bottom = 24.0
    char_width = font_size * 0.62
    usable = [line for line, _ in lines]
    longest = max(len(line) for line in usable) if usable else 60
    width = int(pad_x * 2 + min(longest, max_chars) * char_width + 24)
    height = int(pad_top + len(lines) * line_height + pad_bottom)

    body: list[str] = []
    y = pad_top
    for line, color in lines:
        y += line_height
        if not line:
            continue
        text = html.escape(line)
        weight = "600" if line.startswith("$") else "400"
        body.append(
            f'<text x="{pad_x:g}" y="{y:g}" fill="{COLORS[color]}" font-weight="{weight}" '
            f'xml:space="preserve">{text}</text>'
        )

    svg = f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="assetkit terminal session: search, fetch, and inspect a CC0 rocket model">
  <rect width="{width}" height="{height}" rx="14" fill="{COLORS['bg']}"/>
  <path d="M0 14a14 14 0 0 1 14-14h{width - 28}a14 14 0 0 1 14 14v26H0z" fill="{COLORS['chrome']}"/>
  <circle cx="22" cy="20" r="5.5" fill="#FF5F57"/>
  <circle cx="41" cy="20" r="5.5" fill="#FEBC2E"/>
  <circle cx="60" cy="20" r="5.5" fill="#28C840"/>
  <text x="{width / 2:g}" y="24" fill="{COLORS['dim']}" font-family="{FONT}" font-size="11.5" text-anchor="middle">assetkit — real CC0 assets, zero AI</text>
  <rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" rx="14" fill="none" stroke="{COLORS['border']}"/>
  <g font-family="{FONT}" font-size="{font_size:g}">
{chr(10).join('    ' + line for line in body)}
  </g>
</svg>
"""
    # collapse any leftover long cache path so the card stays readable
    svg = re.sub(r"~/[^\s<]*?/zips/[^\s<]+", "~/.cache/assetkit/zips/…", svg)
    SVG_PATH.parent.mkdir(parents=True, exist_ok=True)
    SVG_PATH.write_text(svg, encoding="utf-8")
    print(f"wrote {SVG_PATH} ({width}×{height}, {len(lines)} lines)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
