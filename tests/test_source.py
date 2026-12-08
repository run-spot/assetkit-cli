import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from assetkit_cli import source
from assetkit_cli.catalog import Pack
from assetkit_cli.errors import FetchError

PACK = Pack(
    slug="demo-pack",
    title="Demo",
    kind="3d",
    page="https://kenney.nl/assets/demo-pack",
    download_id="",
    bytes=1234,
    entries=3,
    formats={"glb": 3},
)


class CacheTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_env_override(self):
        with mock.patch.dict(os.environ, {"ASSETKIT_CACHE": str(self.dir / "c")}):
            self.assertEqual(source.default_cache_dir(), self.dir / "c")
            self.assertTrue(source.cache_dir().is_dir())

    def test_download_id_is_hex_of_site_path(self):
        self.assertEqual(source.download_id_for(PACK), "assets/demo-pack".encode().hex())

    def test_explicit_download_id_wins(self):
        pack = Pack(slug="x", title="X", kind="3d", page="p", download_id="abcdef", bytes=1, entries=1, formats={"glb": 1})
        self.assertEqual(source.download_id_for(pack), "abcdef")

    def test_expires_parsing(self):
        self.assertEqual(source._expires_from_url("https://kenney.nl/download/a/b?expires=1700000000"), 1700000000)
        self.assertEqual(source._expires_from_url("https://kenney.nl/download/a/b"), 0)

    def test_cached_zip_matches_size(self):
        (self.dir / "zips").mkdir()
        target = self.dir / "zips" / "demo-pack-1234.zip"
        target.write_bytes(b"x" * 1234)
        self.assertEqual(source.cached_zip(PACK, self.dir), target)
        target.write_bytes(b"x" * 10)
        self.assertIsNone(source.cached_zip(PACK, self.dir))

    def test_offline_without_cache_fails_fast(self):
        with self.assertRaises(FetchError) as ctx:
            source.fetch_archive(PACK, self.dir, offline=True)
        self.assertIn("not cached", str(ctx.exception))

    def test_prune_removes_archives_and_links(self):
        (self.dir / "zips").mkdir()
        (self.dir / "resolve").mkdir()
        (self.dir / "zips" / "a-1.zip").write_bytes(b"z")
        (self.dir / "resolve" / "a.json").write_text("{}", encoding="utf-8")
        removed = source.prune(self.dir)
        self.assertEqual(len(removed), 2)
        self.assertFalse((self.dir / "zips" / "a-1.zip").exists())


if __name__ == "__main__":
    unittest.main()
