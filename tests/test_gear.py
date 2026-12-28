import tempfile
import unittest
from pathlib import Path

from editor import gear


class GearTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def test_audio(self):
        (self.home / "audio.txt").write_bytes(
            "10 - Abou-Assaly, Andrew\r\n70 - Ahlén, Mikael\r\n34034 - Zucker, Jason\r\nnot a line\r\n".encode())
        (self.home / "audiocustom.txt").write_bytes("34034 - Zucker\r\n30988 - Erkgärds\r\n".encode())
        self.assertEqual([(a["value"], a["first"], a["last"]) for a in gear.audio(self.home)], [
            (10, "Andrew", "Abou-Assaly"), (70, "Mikael", "Ahlén"), (34034, "", "Zucker"), (30988, "", "Erkgärds")])

    def test_audio_files_are_optional(self):
        self.assertEqual(gear.audio(self.home), [])

    def test_names_with_commas(self):
        (self.home / "csv").mkdir()
        (self.home / "csv" / "tonguestyle.csv").write_text("ID,Name\n2, Tongue Out, Back In\n")
        self.assertEqual(gear.items("tonguestyle", self.home), [{"value": 2, "label": "Tongue Out, Back In"}])


if __name__ == "__main__":
    unittest.main()
