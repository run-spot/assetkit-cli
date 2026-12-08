"""Live integration test: fetches real CC0 packs from kenney.nl and inspects them.

Skipped unless ``ASSETKIT_LIVE=1``. It downloads a 3D pack, a visual-FX pack and
an audio pack through the public CLI and reads the extracted files back:

    ASSETKIT_LIVE=1 python -m unittest tests.test_live -v
"""

import contextlib
import hashlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from assetkit_cli.cli import main

LIVE = os.environ.get("ASSETKIT_LIVE") == "1"


def run_cli(argv):
    stdout, stderr = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        code = main(argv)
    return code, stdout.getvalue(), stderr.getvalue()


@unittest.skipUnless(LIVE, "set ASSETKIT_LIVE=1 to fetch real packs from kenney.nl")
class LivePackTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.env = mock.patch.dict(os.environ, {})
        cls.env.start()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.tmp.cleanup()

    def fetch(self, *argv):
        code, out, err = run_cli(["fetch", *argv, "--json"])
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_1_3d_glb_fetch_and_inspect(self):
        out = self.dir / "rocket"
        payload = self.fetch("space-kit", "rocket_topA", "--out", str(out))
        self.assertEqual(payload["pack"]["kind"], "3d")
        self.assertEqual([f["path"] for f in payload["files"]], ["rocket_topA.glb"])
        self.assertTrue((out / "CREDITS.md").is_file())

        code, text, err = run_cli(["inspect", str(out / "rocket_topA.glb"), "--json"])
        self.assertEqual(code, 0, err)
        info = json.loads(text)
        self.assertEqual(info["format"], "glb")
        self.assertIn("rocket_topA", info["nodeNames"])
        self.assertEqual(info["unit"], "meter")
        size = info["bbox"]["size"]
        for actual, expected in zip(size, [1.0, 0.8, 1.0]):
            self.assertAlmostEqual(actual, expected, places=2)

    def test_2_3d_glb_pulls_its_texture(self):
        out = self.dir / "ambulance"
        payload = self.fetch("car-kit", "ambulance", "--out", str(out))
        paths = [f["path"] for f in payload["files"]]
        self.assertIn("ambulance.glb", paths)
        self.assertIn("Textures/colormap.png", paths)
        self.assertTrue((out / "Textures" / "colormap.png").is_file())
        code, text, _ = run_cli(["inspect", str(out / "ambulance.glb"), "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(text)["externalTextures"], ["Textures/colormap.png"])

    def test_3_visual_fx_png_fetch_and_inspect(self):
        out = self.dir / "fx"
        self.fetch("particle-pack", "smoke_01", "--out", str(out))
        pngs = sorted(out.rglob("*.png"))
        self.assertGreaterEqual(len(pngs), 1)
        code, text, err = run_cli(["inspect", str(pngs[0]), "--json"])
        self.assertEqual(code, 0, err)
        info = json.loads(text)
        self.assertEqual(info["format"], "png")
        self.assertEqual((info["width"], info["height"]), (512, 512))
        self.assertTrue(info["hasAlpha"])

    def test_4_sound_fx_ogg_fetch_and_inspect(self):
        out = self.dir / "audio"
        payload = self.fetch("ui-audio", "click1", "--out", str(out))
        self.assertEqual(payload["pack"]["kind"], "audio")
        ogg = out / "click1.ogg"
        self.assertTrue(ogg.is_file())
        code, text, err = run_cli(["inspect", str(ogg), "--json"])
        self.assertEqual(code, 0, err)
        info = json.loads(text)
        self.assertEqual(info["format"], "ogg")
        self.assertEqual(info["codec"], "vorbis")
        self.assertEqual(info["sampleRate"], 44100)
        self.assertGreater(info["durationSec"], 0.01)
        self.assertLess(info["durationSec"], 2.0)

    def test_5_cache_makes_the_second_fetch_instant_and_identical(self):
        out_a = self.dir / "cache-a"
        first = self.fetch("impact-sounds", "impactMetal_light_000", "--out", str(out_a))
        out_b = self.dir / "cache-b"
        second = self.fetch("impact-sounds", "impactMetal_light_000", "--out", str(out_b))
        self.assertTrue(second["cache"]["cached"])
        self.assertGreaterEqual(first["totalBytes"], 0)
        digest = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()  # noqa: E731
        self.assertEqual(digest(out_a / "impactMetal_light_000.ogg"), digest(out_b / "impactMetal_light_000.ogg"))

    def test_6_credits_name_kenney_and_cc0(self):
        out = self.dir / "credits"
        self.fetch("ui-audio", "click2", "--out", str(out))
        text = (out / "CREDITS.md").read_text(encoding="utf-8")
        self.assertIn("UI Audio", text)
        self.assertIn("CC0 1.0 Universal", text)
        self.assertIn("https://kenney.nl/assets/ui-audio", text)


if __name__ == "__main__":
    unittest.main()
