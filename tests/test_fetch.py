import json
import tempfile
import unittest
import zipfile
from pathlib import Path

from assetkit_cli.catalog import Pack
from assetkit_cli.errors import FetchError, NoMatchError
from assetkit_cli.fetch import (
    extract_pack,
    is_junk,
    matches,
    parse_formats,
    select_members,
    write_credits,
    write_manifest,
)
from tests.fixtures import write_pack_zip

PACK = Pack(
    slug="demo-pack",
    title="Demo Pack",
    kind="3d",
    page="https://kenney.nl/assets/demo-pack",
    download_id="",
    bytes=0,
    entries=9,
    formats={"glb": 2, "fbx": 1, "obj": 1, "png": 4, "txt": 1, "url": 1},
    names=("car", "truck"),
    tags=("vehicle",),
    keywords=("car", "demo"),
)


class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.zip_path = write_pack_zip(self.dir / "demo.zip")

    def tearDown(self):
        self.tmp.cleanup()

    def test_junk(self):
        for name in ["Pack/Preview.png", "Pack/License.txt", "Pack/Kenney.url", "__MACOSX/x.png", "a/.DS_Store"]:
            self.assertTrue(is_junk(name), name)
        self.assertFalse(is_junk("Pack/Models/GLB format/car.glb"))

    def test_matching(self):
        self.assertTrue(matches("Models/GLB format/car.glb", "car"))
        self.assertTrue(matches("Models/GLB format/car.glb", "*.glb"))
        self.assertTrue(matches("Models/GLB format/car.glb", "GLB"))
        self.assertFalse(matches("Models/GLB format/car.glb", "*.fbx"))

    def test_default_selection_is_glb_plus_referenced_textures_only(self):
        with zipfile.ZipFile(self.zip_path) as zf:
            members = select_members(zf, PACK, [], ("glb",))
        names = [m.member for m in members]
        self.assertEqual(
            names,
            [
                "Pack/Models/GLB format/Textures/colormap.png",
                "Pack/Models/GLB format/car.glb",
                "Pack/Models/GLB format/truck.glb",
            ],
        )

    def test_unreferenced_texture_is_not_pulled(self):
        with zipfile.ZipFile(self.zip_path) as zf:
            members = select_members(zf, PACK, [], ("glb",))
        self.assertNotIn("Pack/Models/GLB format/Textures/unused.png", [m.member for m in members])

    def test_pattern_narrows_selection(self):
        with zipfile.ZipFile(self.zip_path) as zf:
            members = select_members(zf, PACK, ["car"], ("glb",))
        self.assertEqual(
            [m.member for m in members],
            ["Pack/Models/GLB format/Textures/colormap.png", "Pack/Models/GLB format/car.glb"],
        )

    def test_glob_pattern(self):
        with zipfile.ZipFile(self.zip_path) as zf:
            members = select_members(zf, PACK, ["*.glb"], ("glb",))
        self.assertEqual(len([m for m in members if m.member.endswith(".glb")]), 2)

    def test_all_formats_skips_bloat_and_junk(self):
        with zipfile.ZipFile(self.zip_path) as zf:
            members = select_members(zf, PACK, [], None)
        names = [m.member for m in members]
        self.assertIn("Pack/Models/FBX format/car.fbx", names)
        self.assertNotIn("Pack/Preview.png", names)
        self.assertNotIn("Pack/License.txt", names)
        self.assertEqual(len(names), 6)

    def test_no_match_raises_with_hint(self):
        with zipfile.ZipFile(self.zip_path) as zf:
            with self.assertRaises(NoMatchError) as ctx:
                select_members(zf, PACK, ["spaceship"], ("glb",))
        self.assertIn("no files in demo-pack matched", str(ctx.exception))

    def test_parse_formats(self):
        self.assertEqual(parse_formats(None, PACK), ("glb",))
        self.assertEqual(parse_formats("glb,obj", PACK), ("glb", "obj"))
        self.assertIsNone(parse_formats("all", PACK))
        with self.assertRaises(FetchError):
            parse_formats("ogg", PACK)


class ExtractionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.zip_path = write_pack_zip(self.dir / "demo.zip")
        self.out = self.dir / "out"

    def tearDown(self):
        self.tmp.cleanup()

    def test_writes_relative_paths_without_format_folder(self):
        with zipfile.ZipFile(self.zip_path) as zf:
            members = select_members(zf, PACK, [], ("glb",))
            files, warnings = extract_pack(zf, PACK, members, self.out, ("glb",))
        self.assertEqual([f["path"] for f in files], ["Textures/colormap.png", "car.glb", "truck.glb"])
        self.assertTrue((self.out / "car.glb").is_file())
        self.assertTrue((self.out / "Textures" / "colormap.png").is_file())
        self.assertEqual(warnings, [])
        self.assertTrue(all(f["bytes"] > 0 for f in files))

    def test_all_formats_keeps_pack_root_out_of_paths(self):
        with zipfile.ZipFile(self.zip_path) as zf:
            members = select_members(zf, PACK, [], None)
            files, _ = extract_pack(zf, PACK, members, self.out, None)
        paths = [f["path"] for f in files]
        self.assertIn("FBX format/car.fbx", paths)
        self.assertIn("GLB format/car.glb", paths)

    def test_unsafe_member_paths_are_skipped(self):
        evil = self.dir / "evil.zip"
        with zipfile.ZipFile(evil, "w") as zf:
            zf.writestr("Pack/../../evil.glb", b"glTF-bytes")
            zf.writestr("Pack/Models/GLB format/ok.glb", b"glTF-bytes")
        with zipfile.ZipFile(evil) as zf:
            members = select_members(zf, PACK, [], ("glb",))
            files, warnings = extract_pack(zf, PACK, members, self.out, ("glb",))
        self.assertEqual([f["path"] for f in files], ["ok.glb"])
        self.assertTrue(any("unsafe" in warning for warning in warnings))
        self.assertFalse((self.out.parent / "evil.glb").exists())

    def test_credits_are_idempotent(self):
        with zipfile.ZipFile(self.zip_path) as zf:
            members = select_members(zf, PACK, [], ("glb",))
            files, _ = extract_pack(zf, PACK, members, self.out, ("glb",))
        write_credits(self.out, PACK, files, fetched="2026-12-06")
        write_credits(self.out, PACK, files, fetched="2026-12-06")
        text = (self.out / "CREDITS.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("## Demo Pack"), 1)
        self.assertIn("CC0 1.0 Universal", text)
        self.assertIn("https://kenney.nl/assets/demo-pack", text)
        self.assertIn("2 .glb", text)

    def test_manifest_merges_packs(self):
        other = Pack(
            slug="other-pack",
            title="Other",
            kind="2d",
            page="https://kenney.nl/assets/other-pack",
            download_id="",
            bytes=0,
            entries=1,
            formats={"png": 1},
        )
        files = [{"path": "a.png", "bytes": 10, "source": "a.png"}]
        write_manifest(self.out, PACK, files, fetched="2026-12-06")
        write_manifest(self.out, other, files, fetched="2026-12-06")
        data = json.loads((self.out / "assetkit.manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(data["packs"]), ["demo-pack", "other-pack"])
        self.assertEqual(data["packs"]["demo-pack"]["license"], "CC0-1.0")


if __name__ == "__main__":
    unittest.main()
