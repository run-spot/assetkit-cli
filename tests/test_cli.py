import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from assetkit_cli.cli import main
from tests.fixtures import write_pack_zip, write_png


def run_cli(argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.cache = self.dir / "cache"
        self.out = self.dir / "out"
        self.zip_path = write_pack_zip(self.dir / "demo.zip")
        size = self.zip_path.stat().st_size
        (self.cache / "zips").mkdir(parents=True)
        import shutil

        shutil.copyfile(self.zip_path, self.cache / "zips" / f"demo-pack-{size}.zip")
        self.catalog = {
            "version": 1,
            "source": "https://kenney.nl",
            "license": "CC0-1.0",
            "packs": [
                {
                    "slug": "demo-pack",
                    "title": "Demo Pack",
                    "kind": "3d",
                    "tags": ["vehicle"],
                    "keywords": ["car", "truck", "demo"],
                    "page": "https://kenney.nl/assets/demo-pack",
                    "download_id": "assets/demo-pack".encode().hex(),
                    "license": "CC0-1.0",
                    "author": "Kenney",
                    "bytes": size,
                    "entries": 8,
                    "formats": {"glb": 2, "fbx": 1, "obj": 1, "png": 4},
                    "names": ["car", "truck"],
                },
                {
                    "slug": "demo-2d",
                    "title": "Demo 2D",
                    "kind": "2d",
                    "tags": ["sprite"],
                    "keywords": ["sprite", "car"],
                    "page": "https://kenney.nl/assets/demo-2d",
                    "download_id": "assets/demo-2d".encode().hex(),
                    "bytes": 1000,
                    "entries": 10,
                    "formats": {"png": 10},
                    "names": ["car_red", "car_blue"],
                },
            ],
        }
        self.catalog_path = self.dir / "catalog.json"
        self.catalog_path.write_text(json.dumps(self.catalog), encoding="utf-8")
        self.env = mock.patch.dict(os.environ, {"ASSETKIT_CATALOG": str(self.catalog_path)})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()

    def test_packs_json(self):
        code, out, err = run_cli(["packs", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["count"], 2)
        self.assertEqual(payload["kinds"], {"3d": 1, "2d": 1})
        demo = next(pack for pack in payload["packs"] if pack["slug"] == "demo-pack")
        self.assertEqual(demo["defaultFormats"], ["glb"])
        self.assertEqual(demo["download_id"], "assets/demo-pack".encode().hex())

    def test_packs_human_and_kind_filter(self):
        code, out, _ = run_cli(["packs", "--kind", "2d"])
        self.assertEqual(code, 0)
        self.assertIn("demo-2d", out)
        self.assertNotIn("demo-pack", out)
        self.assertIn("1 packs", out)

    def test_search_json(self):
        code, out, _ = run_cli(["search", "car", "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["count"], 2)
        slugs = {result["slug"] for result in payload["results"]}
        self.assertEqual(slugs, {"demo-pack", "demo-2d"})

    def test_search_kind(self):
        code, out, _ = run_cli(["search", "car", "--kind", "2d", "--json"])
        payload = json.loads(out)
        self.assertEqual([result["slug"] for result in payload["results"]], ["demo-2d"])

    def test_fetch_json_offline_uses_cache(self):
        code, out, err = run_cli(
            [
                "fetch",
                "demo-pack",
                "car",
                "--out",
                str(self.out),
                "--offline",
                "--cache-dir",
                str(self.cache),
                "--manifest",
                "--json",
            ]
        )
        self.assertEqual(code, 0, err)
        payload = json.loads(out)
        self.assertTrue(payload["ok"])
        self.assertTrue(payload["cache"]["cached"])
        self.assertEqual([f["path"] for f in payload["files"]], ["Textures/colormap.png", "car.glb"])
        self.assertTrue((self.out / "car.glb").is_file())
        self.assertTrue((self.out / "CREDITS.md").is_file())
        self.assertTrue((self.out / "assetkit.manifest.json").is_file())
        self.assertEqual(payload["pack"]["slug"], "demo-pack")

    def test_fetch_format_all(self):
        code, out, _ = run_cli(
            ["fetch", "demo-pack", "--out", str(self.out), "--format", "all", "--offline", "--cache-dir", str(self.cache), "--json"]
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        paths = [f["path"] for f in payload["files"]]
        self.assertIn("FBX format/car.fbx", paths)
        self.assertNotIn("Preview.png", paths)

    def test_fetch_dry_run_writes_nothing(self):
        code, out, _ = run_cli(
            ["fetch", "demo-pack", "truck", "--out", str(self.out), "--offline", "--cache-dir", str(self.cache), "--dry-run", "--json"]
        )
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertTrue(payload["dryRun"])
        self.assertFalse(self.out.exists())
        self.assertEqual([f["path"] for f in payload["files"]], ["Textures/colormap.png", "truck.glb"])

    def test_fetch_no_credits(self):
        code, out, _ = run_cli(
            ["fetch", "demo-pack", "car", "--out", str(self.out), "--no-credits", "--offline", "--cache-dir", str(self.cache), "--json"]
        )
        self.assertEqual(code, 0)
        self.assertIsNone(json.loads(out)["credits"])
        self.assertFalse((self.out / "CREDITS.md").exists())

    def test_fetch_offline_cache_miss_errors(self):
        code, out, err = run_cli(["fetch", "demo-2d", "--out", str(self.out), "--offline", "--cache-dir", str(self.cache)])
        self.assertEqual(code, 1)
        self.assertIn("not cached", err)
        self.assertEqual(out, "")

    def test_unknown_pack_errors(self):
        code, _, err = run_cli(["fetch", "nope", "--out", str(self.out)])
        self.assertEqual(code, 1)
        self.assertIn("unknown pack", err)

    def test_unknown_kind_errors(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            with self.assertRaises(SystemExit) as ctx:
                main(["packs", "--kind", "textures"])
        self.assertEqual(ctx.exception.code, 2)
        self.assertIn("invalid choice", stderr.getvalue())

    def test_inspect_json(self):
        path = write_png(self.dir / "sprite.png", width=8, height=4)
        code, out, _ = run_cli(["inspect", str(path), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(payload["width"], 8)
        self.assertEqual(payload["kind"], "2d")

    def test_inspect_missing_file(self):
        code, _, err = run_cli(["inspect", str(self.dir / "missing.glb")])
        self.assertEqual(code, 1)
        self.assertIn("no such file", err)

    def test_bare_invocation_prints_help(self):
        code, out, _ = run_cli([])
        self.assertEqual(code, 0)
        self.assertIn("usage: assetkit", out)

    def test_cache_listing(self):
        code, out, _ = run_cli(["cache", "--cache-dir", str(self.cache), "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(out)
        self.assertEqual(len(payload["zips"]), 1)
        self.assertGreater(payload["totalBytes"], 0)


if __name__ == "__main__":
    unittest.main()
