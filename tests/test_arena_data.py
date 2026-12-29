import tempfile
import unittest
from pathlib import Path

from editor import arena_data
from editor import fields as f
from editor.gamefiles import GameFiles
from editor.player_form import EditError
from editor.roster import Roster
from tests.make_roster import write_roster


class ArenaDataTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.path = write_roster(self.folder / "Roster.db")
        self.roster = Roster(str(self.path))
        self.arenas = self.roster.arena_data

    def test_every_value_can_be_changed(self):
        stored = {x.name for x in self.roster.db.get_table(f.ARENAS).fields}
        self.assertEqual(stored - {field.code for field in arena_data.FIELDS.values()}, {"vfEq"})
        self.assertEqual(set(self.arenas.schema()["fields"]), set(arena_data.FIELDS))
        new = {"name": "Rogers Place", "city": "Montréal, QC", "capacity": 18347, "attendance": 95, "type": 1, "stanchion": True}
        new |= {key: 20 + i for i, key in enumerate(key for key in arena_data.FIELDS if key not in new)}
        self.assertEqual(self.arenas.edit(7, new), new)
        self.assertEqual(self.roster.arenas[0]["name"], "Rogers Place")
        self.roster.db.save()
        self.assertEqual(Roster(str(self.path)).arena_data.data(7), new)

    def test_refused_values_change_nothing(self):
        before = self.arenas.data(7)
        for wrong in ({"name": " "}, {"name": "x" * 60}, {"art": 1024}, {"goal": -1}, {"line": 64}, {"attendance": 101},
                      {"puck": "3"}, {"stanchion": 1}, {"vfEq": 3}, []):
            with self.assertRaises(EditError):
                self.arenas.edit(7, {"city": "New", **wrong} if isinstance(wrong, dict) else wrong)
        with self.assertRaises(EditError):
            self.arenas.edit(8, {"city": "New"})
        self.assertEqual(self.arenas.data(7), before)
        self.assertFalse(self.roster.db.dirty)

    def test_files(self):
        for path in ("original/audio/sfx/005_goal.abk", "original/rendering/puck/puck_0_cm.rpsgl", "mod/rendering/puck/puck_0_cm.rpsgl"):
            (self.folder / path).parent.mkdir(parents=True, exist_ok=True)
            (self.folder / path).write_bytes(b"x")
        game = GameFiles(*(str(self.folder / kind) for kind in ("mod", "original")))
        found = arena_data.files(game, self.arenas.data(7))
        self.assertEqual(found["goal"], {"name": "005_goal.abk", "from": "original"})
        self.assertEqual(found["puck"], {"name": "puck_0_cm.rpsgl", "from": "mod"})
        self.assertEqual(found["art"], {"name": "stadium_3_container_0.rpsgl", "from": None})


if __name__ == "__main__":
    unittest.main()
