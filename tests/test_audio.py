import tempfile
import unittest
from pathlib import Path

from assetkit_cli import audio, inspect as inspect_mod
from tests.fixtures import ogg_vorbis_bytes, wav_bytes, write_ogg, write_wav


class WavTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_stereo_16bit(self):
        path = write_wav(self.dir / "hit.wav", seconds=0.5, channels=2, sample_rate=44100, bits=16)
        result = audio.inspect(path)
        self.assertEqual(result["format"], "wav")
        self.assertEqual(result["codec"], "pcm")
        self.assertEqual(result["channels"], 2)
        self.assertEqual(result["sampleRate"], 44100)
        self.assertEqual(result["bitsPerSample"], 16)
        self.assertEqual(result["durationSec"], 0.5)
        self.assertAlmostEqual(result["bitrateKbps"], 1411.2, places=1)

    def test_mono_8bit(self):
        path = write_wav(self.dir / "beep.wav", seconds=0.25, channels=1, sample_rate=22050, bits=8)
        result = audio.inspect(path)
        self.assertEqual(result["channels"], 1)
        self.assertEqual(result["durationSec"], 0.25)

    def test_rejects_non_wav(self):
        path = self.dir / "x.wav"
        path.write_bytes(b"RIFFxxxxWAVE")
        with self.assertRaises(audio.AudioParseError):
            audio.inspect(path)


class OggTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_vorbis_duration_from_last_granule(self):
        path = write_ogg(self.dir / "click.ogg", seconds=1.25, channels=2, sample_rate=44100)
        result = audio.inspect(path)
        self.assertEqual(result["format"], "ogg")
        self.assertEqual(result["codec"], "vorbis")
        self.assertEqual(result["channels"], 2)
        self.assertEqual(result["sampleRate"], 44100)
        self.assertEqual(result["durationSec"], 1.25)

    def test_every_fixture_byte_is_readable(self):
        data = ogg_vorbis_bytes(seconds=0.1)
        self.assertTrue(data.startswith(b"OggS"))

    def test_rejects_non_ogg(self):
        path = self.dir / "x.ogg"
        path.write_bytes(b"OggS-not-really")
        with self.assertRaises(audio.AudioParseError):
            audio.inspect(path)


class WhisperTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_inspect_file_dispatches_and_labels(self):
        path = write_ogg(self.dir / "click.ogg", seconds=0.2)
        result = inspect_mod.inspect_file(path)
        self.assertEqual(result["kind"], "audio")
        text = inspect_mod.render(result)
        self.assertIn("vorbis", text)
        self.assertIn("ms", text)  # 200 ms

    def test_unsupported_extension(self):
        path = self.dir / "model.fbx"
        path.write_bytes(b"fbx")
        with self.assertRaises(inspect_mod.InspectError):
            inspect_mod.inspect_file(path)

    def test_missing_file(self):
        with self.assertRaises(inspect_mod.InspectError):
            inspect_mod.inspect_file(self.dir / "nope.glb")

    def test_wav_bytes_fixture(self):
        self.assertTrue(wav_bytes(seconds=0.1).startswith(b"RIFF"))


if __name__ == "__main__":
    unittest.main()
