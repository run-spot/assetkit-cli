"""Resolving and downloading CC0 pack ZIPs from kenney.nl, with a local cache.

kenney.nl does not expose stable ZIP URLs: a pack page carries a download id
(the hex of ``assets/<slug>``) and the site hands out a short-lived signed URL
from ``/download-link/<id>``. assetkit keeps that id in the catalog, asks for a
fresh signed URL only when the cached one is about to expire, and caches the
downloaded ZIP under ``~/.cache/assetkit/zips`` so later fetches never touch the
network.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Callable

from . import __version__
from .catalog import Pack
from .errors import FetchError

USER_AGENT = (
    f"assetkit/{__version__} (+https://github.com/run-spot/assetkit-cli) "
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)
SITE = "https://kenney.nl"
DOWNLOAD_ID_RE = re.compile(r"data-download-id='([0-9a-f]+)'")
ZIP_MAGIC = b"PK\x03\x04"
CHUNK = 1 << 16


def default_cache_dir() -> Path:
    override = os.environ.get("ASSETKIT_CACHE")
    if override:
        return Path(override).expanduser()
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "assetkit"
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "assetkit" / "Cache"
    return Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "assetkit"


def cache_dir(path: str | Path | None = None) -> Path:
    target = Path(path).expanduser() if path else default_cache_dir()
    target.mkdir(parents=True, exist_ok=True)
    return target


def _request(url: str, *, referer: str | None = None, timeout: float = 30.0) -> urllib.request.Request:
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if referer:
        headers["Referer"] = referer
    return urllib.request.Request(url, headers=headers)


def _json_get(url: str, *, referer: str | None = None) -> dict:
    try:
        with urllib.request.urlopen(_request(url, referer=referer), timeout=30.0) as response:
            payload = response.read()
    except urllib.error.HTTPError as exc:
        raise FetchError(f"kenney.nl returned HTTP {exc.code} for {url}") from exc
    except urllib.error.URLError as exc:
        raise FetchError(f"cannot reach kenney.nl ({exc.reason}); check the network or use a warm cache") from exc
    try:
        return json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise FetchError(f"unexpected response from kenney.nl for {url}") from exc


def _expires_from_url(url: str) -> int:
    query = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    try:
        return int(query.get("expires", ["0"])[0])
    except ValueError:
        return 0


def download_id_for(pack: Pack) -> str:
    # The site's download id is literally hex("assets/<slug>").
    return pack.download_id or f"assets/{pack.slug}".encode().hex()


def resolve_download_url(pack: Pack, cache: Path, *, refresh: bool = False, offline: bool = False) -> str:
    """Return a signed ZIP URL for ``pack``, reusing the cache until it expires."""
    record_path = cache / "resolve" / f"{download_id_for(pack)}.json"
    now = int(time.time())
    if not refresh and record_path.exists():
        try:
            record = json.loads(record_path.read_text(encoding="utf-8"))
            url = record.get("url", "")
            if url and int(record.get("expires", 0)) - now > 60:
                return url
        except (OSError, ValueError, TypeError):
            pass
    if offline:
        raise FetchError(f"{pack.slug} is not cached and --offline was given")

    download_id = download_id_for(pack)
    try:
        payload = _json_get(f"{SITE}/download-link/{download_id}", referer=pack.page)
        url = payload.get("url")
    except FetchError:
        # The id in the catalog may be stale; ask the pack page for the current one.
        try:
            with urllib.request.urlopen(_request(pack.page), timeout=30.0) as response:
                html = response.read().decode("utf-8", "replace")
        except (urllib.error.URLError, OSError) as exc:
            raise FetchError(f"cannot read the {pack.slug} page on kenney.nl: {exc}") from exc
        match = DOWNLOAD_ID_RE.search(html)
        if not match:
            raise FetchError(f"kenney.nl no longer offers a download for {pack.slug} (no download id on {pack.page})")
        payload = _json_get(f"{SITE}/download-link/{match.group(1)}", referer=pack.page)
        url = payload.get("url")

    if not isinstance(url, str) or not url.startswith(SITE + "/download/"):
        raise FetchError(f"kenney.nl returned an unexpected download URL for {pack.slug}: {url!r}")
    record_path.parent.mkdir(parents=True, exist_ok=True)
    record = {"pack": pack.slug, "url": url, "expires": _expires_from_url(url), "resolvedAt": now}
    tmp = record_path.with_suffix(".part")
    tmp.write_text(json.dumps(record, indent=1), encoding="utf-8")
    tmp.replace(record_path)
    return url


def cached_zip(pack: Pack, cache: Path) -> Path | None:
    target = cache / "zips" / f"{pack.slug}-{pack.bytes}.zip"
    if not target.exists():
        return None
    if pack.bytes and target.stat().st_size != pack.bytes:
        return None
    return target


def _download(url: str, target: Path, *, referer: str, log: Callable[[str], None] | None = None) -> int:
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_suffix(".part")
    total = 0
    try:
        with urllib.request.urlopen(_request(url, referer=referer), timeout=60.0) as response:
            expected = response.headers.get("Content-Length")
            with part.open("wb") as handle:
                while True:
                    block = response.read(CHUNK)
                    if not block:
                        break
                    handle.write(block)
                    total += len(block)
            if expected and int(expected) != total:
                raise FetchError(f"download truncated: expected {expected} bytes, got {total}")
    except urllib.error.HTTPError as exc:
        raise FetchError(f"download failed with HTTP {exc.code} (a signed link may have expired)") from exc
    except urllib.error.URLError as exc:
        raise FetchError(f"download failed: {exc.reason}") from exc
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise FetchError(f"cannot write to {target}: {exc}") from exc
    with part.open("rb") as handle:
        magic = handle.read(4)
    if magic != ZIP_MAGIC:
        part.unlink(missing_ok=True)
        raise FetchError("kenney.nl served something that is not a ZIP archive")
    part.replace(target)
    if log:
        log(f"downloaded {pack_label(target.name)} ({total} bytes)")
    return total


def pack_label(name: str) -> str:
    return name.rsplit("-", 1)[0] if "-" in name else name


def fetch_archive(pack: Pack, cache: Path, *, refresh: bool = False, offline: bool = False, log: Callable[[str], None] | None = None) -> tuple[Path, bool]:
    """Return ``(zip_path, was_cached)`` for ``pack``, downloading once if needed."""
    if not refresh:
        hit = cached_zip(pack, cache)
        if hit is not None:
            return hit, True
    if offline:
        raise FetchError(f"{pack.slug} is not cached and --offline was given")
    target = cache / "zips" / f"{pack.slug}-{pack.bytes}.zip"
    url = resolve_download_url(pack, cache, refresh=refresh, offline=offline)
    try:
        _download(url, target, referer=pack.page, log=log)
    except FetchError:
        url = resolve_download_url(pack, cache, refresh=True)
        _download(url, target, referer=pack.page, log=log)
    size = target.stat().st_size
    if pack.bytes and size != pack.bytes:
        if log:
            log(f"note: {pack.slug} is {size} bytes now (catalog says {pack.bytes}); the pack was updated upstream")
    return target, False


def prune(cache: Path) -> list[Path]:
    """Delete cached ZIPs and resolved links."""
    removed: list[Path] = []
    for folder in (cache / "zips", cache / "resolve"):
        if not folder.exists():
            continue
        for item in folder.iterdir():
            if item.is_file():
                item.unlink()
                removed.append(item)
    return removed
