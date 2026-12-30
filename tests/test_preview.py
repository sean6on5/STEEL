import json
import os
import struct
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from editor import images, menuart, preview, rpsgl
from editor.gamefiles import ART, GameFiles
from editor.server import Editor
from editor.player_form import EditError
from editor.settings import Settings
from tests.make_roster import write_roster
from tests.test_teamart import CLEAR, menu, packed

BLUE = (10, 20, 200, 255)


def tga(width, height, color, top_first=False):
    """What Blender writes: the lowest line first. The first line of the picture is see-through."""
    red, green, blue, alpha = color
    lines = [bytes(width * 4)] + [bytes((blue, green, red, alpha)) * width] * (height - 1)
    head = struct.pack("<BBB5xHHHHBB", 0, 0, 2, 0, 0, width, height, 32, 0x28 if top_first else 8)
    return head + b"".join(lines if top_first else lines[::-1])


class PreviewTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.mod, self.original = self.folder / "mod", self.folder / "original"
        for root in (self.mod, self.original):
            (root / "rendering").mkdir(parents=True)
        self.put_file(self.mod, "rendering/jersey/texlib_1_4_0.rpsgl", rpsgl.single("jersey_1_4_0_cm", packed("DXT1", 16, 16)))
        self.put_file(self.original, "rendering/jersey/texlib_0_4_1.rpsgl", rpsgl.single("jersey_0_4_1_cm", packed("DXT1", 16, 16)))
        self.put_file(self.original, f"{ART}/jerseys/jersey_1_4_0.big", menu(8, CLEAR))
        self.jobs = []

    @staticmethod
    def put_file(root, path, data):
        path = root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def blender(self, blender, scene, jobs, folder):
        for job in jobs:
            self.jobs.append({**job, "dds": Path(job["color"]).read_bytes()[:4]})
            Path(job["to"]).write_bytes(tga(*job["size"], BLUE))

    def editor(self):
        settings = Settings(self.folder / "settings.json")
        settings.set_folder("mod", str(self.mod))
        settings.set_folder("original", str(self.original))
        for kind in ("blender", "scene"):
            (self.folder / kind).write_bytes(b"")
            settings.set_tool(kind, str(self.folder / kind))
        return Editor(settings, picker=lambda *args: None)

    def make(self, *jerseys):
        with mock.patch.object(preview, "_run", self.blender):
            return self.editor().make_previews(list(jerseys))

    def test_pictures_go_into_the_mod(self):
        answer = self.make((1, 4, 0), (0, 4, 1), (1, 9, 9))
        self.assertEqual([m["file"] for m in answer["made"]], ["jersey_1_4_0.big", "jersey_0_4_1.big"])
        self.assertEqual(list(answer["problems"]), ["1_9_9"])
        edge, classic = self.jobs
        self.assertEqual((edge["classic"], edge["size"], edge["dds"], edge["folds"]), (False, (8, 8), b"DDS ", None))
        self.assertTrue(classic["classic"])
        made = menuart.picture((self.mod / f"{ART}/jerseys/jersey_1_4_0.big").read_bytes())
        self.assertEqual((made.pixels[:4], made.pixels[-4:]), (bytes(4), bytes((200, 20, 10, 255))))

    def test_either_order_of_lines(self):
        self.assertEqual(preview._tga(tga(4, 4, BLUE)).pixels, preview._tga(tga(4, 4, BLUE, True)).pixels)

    def test_the_gap_in_a_classic_collar_is_filled(self):
        jersey, neck, clear = (bytes((9, 9, 9, 255)), bytes((0, 0, 0, 200)), bytes(4))
        lines = [[clear] * 100 + [neck] * 60 + [clear] * 96 for _ in range(60)]
        lines += [[clear] * 90 + [jersey] * 10 + [clear] * 60 + [jersey] * 10 + [clear] * 86 for _ in range(196)]
        filled = preview._fill_neck(images.Texture("BGRA", 256, 256, b"".join(map(b"".join, lines)))).pixels
        def at(x, y): return filled[(y * 256 + x) * 4:(y * 256 + x) * 4 + 4]
        self.assertEqual([at(130, 70), at(95, 70), at(50, 70), at(130, 200)], [neck, jersey, clear, clear])

    def test_a_second_picture_keeps_the_first_old_one(self):
        self.make((1, 4, 0))
        answer = self.make((1, 4, 0))
        self.assertTrue(answer["made"][0]["replaced"])
        self.assertTrue((self.mod / f"{ART}/jerseys/jersey_1_4_0.big.bak").exists())

    def test_many_are_drawn_in_batches(self):
        sizes = []
        with mock.patch.object(preview, "_run", lambda b, s, jobs, folder: (sizes.append(len(jobs)), self.blender(b, s, jobs, folder))), \
                mock.patch.object(preview, "BATCH", 1):
            made, _ = preview.draw(GameFiles(self.mod, self.original), [(1, 4, 0), (0, 4, 1)], "", "")
        self.assertEqual((sizes, len(made)), ([1, 1], 2))

    @unittest.skipIf(os.name == "nt", "needs a script that can run")
    def test_what_blender_says_is_passed_on(self):
        program = self.folder / "old-blender"
        for says, expected in (("Blender 4.2.0", "needs Blender 5.2 or newer, and this is 4.2"),
                               ("Blender 5.2.0\nError: No camera found in scene", "No camera found")):
            program.write_text(f"#!/bin/sh\nprintf '%s\\n' '{says}'\nexit 1\n")
            program.chmod(0o755)
            with self.assertRaisesRegex(preview.PreviewError, expected):
                preview.draw(GameFiles(self.mod, self.original), [(1, 4, 0)], str(program), "scene.blend")

    def test_the_scene_is_found_beside_the_editor(self):
        home = self.folder / "Modding" / "STEEL"
        home.mkdir(parents=True)
        self.assertIsNone(preview.find_scene(home))
        scene = home.parent / "GraphicsEditing" / preview.FOLDER / "Generator.blend"
        scene.parent.mkdir(parents=True)
        scene.write_bytes(b"")
        self.assertEqual(preview.find_scene(home), str(scene))

    def test_missing_tools_are_named(self):
        editor = self.editor()
        with mock.patch.object(editor, "preview_tools", lambda: {"blender": None, "scene": "x"}):
            with self.assertRaisesRegex(EditError, "Blender wasn't found"):
                editor.make_previews([(1, 4, 0)])

    def test_chosen_tools_are_remembered(self):
        self.editor()
        stored = json.loads((self.folder / "settings.json").read_text())
        self.assertEqual(stored["tools"]["scene"], str(self.folder / "scene"))
        self.assertEqual(Settings(self.folder / "settings.json").tool("scene"), str(self.folder / "scene"))
        (self.folder / "scene").unlink()
        self.assertIsNone(Settings(self.folder / "settings.json").tool("scene"))

    def test_the_teams_jerseys_say_where_their_textures_are_from(self):
        editor = self.editor()
        editor.open(str(write_roster(self.folder / "Roster.db")))
        with mock.patch.object(editor.roster.team_data, "page", lambda team: {"jerseys": [
                {"cut": 1, "art": 4, "variant": 0}, {"cut": 0, "art": 4, "variant": 1}, {"cut": 1, "art": 9, "variant": 9}]}):
            self.assertEqual(editor.previews(0)["jerseys"], {"1_4_0": "mod", "0_4_1": "original", "1_9_9": None})


if __name__ == "__main__":
    unittest.main()
