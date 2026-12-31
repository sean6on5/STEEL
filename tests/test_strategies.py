import tempfile
import unittest
from pathlib import Path

from editor import fields as f
from editor.player_form import EditError
from editor.roster import Roster
from editor.strategies import FIELDS
from tests.make_roster import write_roster


class StrategiesTest(unittest.TestCase):
    def open(self, skip=()):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = write_roster(Path(folder.name) / "Roster.db", skip)
        self.roster = Roster(str(self.path))
        return self.roster.team_data.strategies

    def raw(self, name):
        return [bytes(r.raw) for r in self.roster.db.get_table(name).records]

    def test_every_value_is_saved_in_its_own_field(self):
        strategies = self.open()
        self.assertEqual(len({field.code for field in FIELDS.values()}), len(FIELDS))
        before = self.raw(f.STRATEGIES)
        data = strategies.data(0)
        self.assertEqual([data[key] for key in ("forecheck", "offPressure", "line1:style", "line1:0", "pair2:1")], [1, 2, 2, 3, 8])
        wanted = {key: about.get("max") if about["kind"] == "dial" else about["options"][-1]["value"]
                  for key, about in strategies.schema().items()}
        strategies.edit(0, wanted)
        self.assertEqual(self.raw(f.STRATEGIES)[0], before[0])
        self.roster.db.save()
        again = Roster(str(self.path))
        self.assertEqual(again.team_data.strategies.data(0), wanted)
        # The copy for a season in progress follows.
        self.assertEqual(again.db.get_table(f.SEASON_STRATEGIES).records[0].get_int("RBGh"), 3)

    def test_every_choice_has_a_diagram(self):
        rinks = {rink.stem for rink in (Path(__file__).parent.parent / "editor/web/strategies").glob("*.webp")}
        counts = {"forecheck": 4, "neutral": 4, "defense": 3, "powerPlay": 3, "penaltyKill": 3, "offPressure": 5, "defPressure": 5, "style": 3}
        self.assertEqual(rinks, {f"{name}_{i}" for name, count in counts.items() for i in range(count)})

    def test_refused_changes_nothing(self):
        strategies = self.open()
        before = self.raw(f.STRATEGIES)
        for wrong in ({"forecheck": 4}, {"defense": 3}, {"offPressure": 5}, {"line1:0": 9}, {"line1:0": -1}, {"line1:0": "3"},
                      {"trap": True}, {"vfEq": 1}, []):
            with self.assertRaises(EditError):
                strategies.edit(0, {"neutral": 1, **wrong} if isinstance(wrong, dict) else wrong)
        self.assertEqual(self.raw(f.STRATEGIES), before)
        self.assertFalse(self.roster.db.dirty)

    def test_rosters_without_them(self):
        strategies = self.open()
        self.assertIsNone(strategies.data(174))
        with self.assertRaises(EditError):
            strategies.edit(174, {"forecheck": 1})
        strategies = self.open((f.STRATEGIES, f.SEASON_STRATEGIES))
        self.assertEqual((strategies.schema(), strategies.data(0)), ({}, None))
