import json
import tempfile
import unittest
from pathlib import Path

from assetkit_cli.catalog import KINDS, load_catalog, normalize_kind
from assetkit_cli.errors import CatalogError, UnknownPackError


class RealCatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.catalog = load_catalog()

    def test_catalog_is_lightweight(self):
        from assetkit_cli.catalog import CATALOG_PATH

        self.assertLess(CATALOG_PATH.stat().st_size, 1_000_000, "catalog should stay well under 1 MB")

    def test_every_kind_is_covered(self):
        counts = {kind: len(self.catalog.by_kind(kind)) for kind in KINDS}
        for kind, count in counts.items():
            self.assertGreaterEqual(count, 3, f"{kind} packs missing: {counts}")
        self.assertGreaterEqual(len(self.catalog), 60)
        self.assertEqual(len(self.catalog), len({pack.slug for pack in self.catalog.packs}))

    def test_every_entry_is_fetchable_metadata(self):
        for pack in self.catalog.packs:
            with self.subTest(pack=pack.slug):
                self.assertTrue(pack.page.startswith("https://kenney.nl/assets/"))
                self.assertEqual(pack.download_id, f"assets/{pack.slug}".encode().hex())
                self.assertEqual(pack.license, "CC0-1.0")
                self.assertGreater(pack.bytes, 0)
                self.assertGreater(pack.entries, 0)
                self.assertTrue(pack.formats)
                self.assertTrue(pack.default_formats)
                for ext in pack.default_formats:
                    self.assertIn(ext, pack.formats)
                self.assertGreater(pack.asset_count, 0)
                self.assertTrue(pack.names, f"{pack.slug} has no searchable names")
                self.assertTrue(pack.keywords)

    def test_3d_packs_offer_glb_or_gltf(self):
        for pack in self.catalog.by_kind("3d"):
            with self.subTest(pack=pack.slug):
                self.assertTrue({"glb", "gltf"} & set(pack.formats), f"{pack.slug}: {pack.formats}")

    def test_audio_packs_are_ogg(self):
        for pack in self.catalog.by_kind("audio"):
            self.assertIn("ogg", pack.formats, pack.slug)

    def test_fx_packs_are_png(self):
        for pack in self.catalog.by_kind("fx"):
            self.assertIn("png", pack.formats, pack.slug)

    def test_get_by_slug_title_and_case(self):
        self.assertEqual(self.catalog.get("space-kit").title, "Space Kit")
        self.assertEqual(self.catalog.get("Space Kit").slug, "space-kit")
        self.assertEqual(self.catalog.get("  SPACE_KIT ").slug, "space-kit")

    def test_unknown_pack_suggests(self):
        with self.assertRaises(UnknownPackError) as ctx:
            self.catalog.get("spac-kit")
        self.assertIn("did you mean", str(ctx.exception))

    def test_search_rocket_finds_space_kit(self):
        results = self.catalog.search("rocket")
        self.assertEqual(results[0]["slug"], "space-kit")
        self.assertTrue(any("rocket" in name for name in results[0]["matchedNames"]))

    def test_search_kind_filter(self):
        results = self.catalog.search("car", kind="2d")
        self.assertTrue(results)
        self.assertTrue(all(result["kind"] == "2d" for result in results))

    def test_search_pack_filter(self):
        results = self.catalog.search("smoke", pack="particle-pack")
        self.assertTrue(results)
        self.assertTrue(all(result["slug"] == "particle-pack" for result in results))

    def test_search_empty_query(self):
        with self.assertRaises(CatalogError):
            self.catalog.search("   ")

    def test_kind_aliases(self):
        self.assertEqual(normalize_kind("sound"), "audio")
        self.assertEqual(normalize_kind("VFX"), "fx")
        with self.assertRaises(CatalogError):
            normalize_kind("texture")


class CatalogFileTests(unittest.TestCase):
    def test_missing_catalog(self):
        with self.assertRaises(CatalogError):
            load_catalog("/nonexistent/catalog.json")

    def test_malformed_catalog(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "bad.json"
            path.write_text("{not json", encoding="utf-8")
            with self.assertRaises(CatalogError):
                load_catalog(path)

    def test_env_override(self):
        import os

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "catalog.json"
            path.write_text(json.dumps({"packs": [{"slug": "x", "title": "X", "kind": "2d", "bytes": 1, "entries": 1, "formats": {"png": 1}}]}), encoding="utf-8")
            old = os.environ.get("ASSETKIT_CATALOG")
            os.environ["ASSETKIT_CATALOG"] = str(path)
            try:
                catalog = load_catalog()
                self.assertEqual(catalog.get("x").title, "X")
                self.assertEqual(catalog.get("x").download_id, "assets/x".encode().hex())
            finally:
                if old is None:
                    os.environ.pop("ASSETKIT_CATALOG", None)
                else:
                    os.environ["ASSETKIT_CATALOG"] = old


if __name__ == "__main__":
    unittest.main()
