import tempfile
import unittest
from pathlib import Path

from assetkit_cli import inspect as inspect_mod
from assetkit_cli import png
from tests.fixtures import png_bytes, write_png


class PngTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_rgba(self):
        path = write_png(self.dir / "sprite.png", width=32, height=16, color_type=6)
        result = png.inspect(path)
        self.assertEqual(result["width"], 32)
        self.assertEqual(result["height"], 16)
        self.assertEqual(result["colorMode"], "RGBA")
        self.assertEqual(result["bitDepth"], 8)
        self.assertTrue(result["hasAlpha"])
        self.assertEqual(result["format"], "png")
        self.assertGreater(result["size"], 0)

    def test_rgb_has_no_alpha(self):
        path = write_png(self.dir / "tile.png", color_type=2)
        self.assertFalse(png.inspect(path)["hasAlpha"])

    def test_palette_with_trns_has_alpha(self):
        path = write_png(self.dir / "pal.png", color_type=3, bit_depth=8, palette_alpha=True)
        result = png.inspect(path)
        self.assertEqual(result["colorMode"], "Palette")
        self.assertTrue(result["hasAlpha"])

    def test_palette_without_trns_has_no_alpha(self):
        path = write_png(self.dir / "pal2.png", color_type=3, bit_depth=8, palette_alpha=False)
        self.assertFalse(png.inspect(path)["hasAlpha"])

    def test_grayscale(self):
        path = write_png(self.dir / "gray.png", color_type=0)
        result = png.inspect(path)
        self.assertEqual(result["colorMode"], "Gray")
        self.assertFalse(result["hasAlpha"])

    def test_rejects_non_png(self):
        path = self.dir / "fake.png"
        path.write_bytes(b"not a png at all")
        with self.assertRaises(png.PngParseError):
            png.inspect(path)

    def test_render_summary(self):
        path = write_png(self.dir / "sprite.png", width=64, height=32, color_type=6)
        text = inspect_mod.render(inspect_mod.inspect_file(path))
        self.assertIn("64×32 px", text)
        self.assertIn("RGBA", text)


if __name__ == "__main__":
    unittest.main()
