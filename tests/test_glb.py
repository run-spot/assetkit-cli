import struct
import tempfile
import unittest
from pathlib import Path

from assetkit_cli import glb
from tests.fixtures import glb_bytes, simple_gltf_doc, write_glb


class GlbContainerTests(unittest.TestCase):
    def test_reads_json_chunk_and_meta(self):
        doc = simple_gltf_doc()
        data = glb_bytes(doc, b"\x00" * 16)
        parsed, bin_chunk, meta = glb._read_glb(data)
        self.assertEqual(parsed["asset"]["generator"], "assetkit-tests")
        self.assertEqual(len(bin_chunk), 16)
        self.assertEqual(meta["container"], "glb")
        self.assertEqual(meta["chunks"], 2)

    def test_rejects_non_glb(self):
        with self.assertRaises(glb.GltfParseError):
            glb._read_glb(b"{\"asset\":{\"version\":\"2.0\"}}")

    def test_rejects_gltf_1(self):
        data = struct.pack("<4sII", b"glTF", 1, 12)
        with self.assertRaises(glb.GltfParseError):
            glb._read_glb(data)

    def test_rejects_truncated(self):
        data = glb_bytes(simple_gltf_doc())[:-10]
        with self.assertRaises(glb.GltfParseError):
            glb._read_glb(data)


class GlbInspectTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_nodes_meshes_animation_and_world_bbox(self):
        path = write_glb(self.dir / "car.glb")
        result = glb.inspect(path)

        self.assertEqual(result["format"], "glb")
        self.assertEqual(result["generator"], "assetkit-tests")
        self.assertEqual(result["nodeNames"], ["Car", "Wheel_FL"])
        self.assertEqual(result["nodes"][0]["meshName"], "Body")
        self.assertEqual(result["nodes"][0]["children"], [1])
        self.assertEqual(result["nodes"][1]["parent"], 0)
        self.assertEqual(result["meshes"][0]["name"], "Body")
        self.assertEqual(result["meshes"][0]["vertexCount"], 4)
        self.assertEqual([a["name"] for a in result["animations"]], ["WheelSpin"])
        self.assertEqual(result["animations"][0]["durationSec"], 2.5)
        # translation [1,2,0] applied to mesh bounds [-0.5,0,-0.25] .. [0.5,1,0.25]
        self.assertEqual(result["bbox"]["min"], [0.5, 2.0, -0.25])
        self.assertEqual(result["bbox"]["max"], [1.5, 3.0, 0.25])
        self.assertEqual(result["bbox"]["size"], [1.0, 1.0, 0.5])
        self.assertEqual(result["externalTextures"], ["Textures/colormap.png"])

    def test_scale_and_rotation_are_applied(self):
        doc = simple_gltf_doc(with_animation=False)
        doc["nodes"] = [{"name": "Spinner", "mesh": 0, "scale": [2.0, 2.0, 2.0]}]
        doc["scenes"] = [{"name": "Main", "nodes": [0]}]
        path = write_glb(self.dir / "scaled.glb", doc)
        result = glb.inspect(path)
        self.assertEqual(result["bbox"]["min"], [-1.0, 0.0, -0.5])
        self.assertEqual(result["bbox"]["max"], [1.0, 2.0, 0.5])
        self.assertEqual(result["bbox"]["size"], [2.0, 2.0, 1.0])

    def test_bounds_fallback_from_bin_chunk(self):
        doc = simple_gltf_doc(with_bounds=False, with_animation=False)
        points = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 2.0, 0.0), (0.0, 0.0, 3.0)]
        bin_chunk = b"".join(struct.pack("<3f", *p) for p in points)
        path = write_glb(self.dir / "bin.glb", doc, bin_chunk)
        result = glb.inspect(path)
        self.assertEqual(result["meshes"][0]["bbox"]["min"], [0.0, 0.0, 0.0])
        self.assertEqual(result["meshes"][0]["bbox"]["max"], [1.0, 2.0, 3.0])

    def test_missing_bounds_warns(self):
        doc = simple_gltf_doc(with_bounds=False, with_animation=False)
        doc["bufferViews"] = []
        doc["buffers"] = []
        path = write_glb(self.dir / "nobounds.glb", doc)
        result = glb.inspect(path)
        self.assertIsNone(result["bbox"])
        self.assertTrue(any("bbox" in warning for warning in result["warnings"]))

    def test_duplicate_node_names_are_reported(self):
        doc = simple_gltf_doc(with_animation=False)
        doc["nodes"] = [{"name": "Wheel", "mesh": 0}, {"name": "Wheel"}]
        doc["scenes"] = [{"name": "Main", "nodes": [0, 1]}]
        path = write_glb(self.dir / "dup.glb", doc)
        self.assertEqual(glb.name_clashes(glb.inspect(path)), ["Wheel"])

    def test_gltf_json_file(self):
        doc = simple_gltf_doc(with_animation=False)
        path = self.dir / "car.gltf"
        path.write_text(__import__("json").dumps(doc), encoding="utf-8")
        result = glb.inspect(path)
        self.assertEqual(result["format"], "gltf")
        self.assertEqual(result["nodeNames"], ["Car", "Wheel_FL"])

    def test_external_uris(self):
        path = write_glb(self.dir / "car.glb")
        self.assertEqual(glb.external_uris(path), ["Textures/colormap.png"])

    def test_render_shows_node_tree(self):
        path = write_glb(self.dir / "car.glb")
        from assetkit_cli import inspect as inspect_mod

        text = inspect_mod.render(inspect_mod.inspect_file(path))
        self.assertIn("\n  nodes:\n    Car -> Body\n      Wheel_FL\n", text)


if __name__ == "__main__":
    unittest.main()
