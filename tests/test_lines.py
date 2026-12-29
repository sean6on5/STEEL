import tempfile
import unittest
from pathlib import Path

from eadb import FTYPE_UINT, EAField, EARecord
from editor import lines
from editor.lines import DRESSED, UNIT_OF, Lines
from editor.player_form import EditError
from editor.roster import Roster
from tests.make_roster import write_roster

CODES = [*UNIT_OF, DRESSED]
FIELDS = [EAField(code, FTYPE_UINT, i, 1) for i, code in enumerate(CODES)]
LW1, C1, RW1, LW2, C2, LD1, G1, PP1C = "XvAa", "PKtc", "vifp", "ZhGP", "EfuP", "rNpo", "fGPW", "BHsO"


def team(positions):
    """Rows for players numbered from 1, the best first."""
    return [(EARecord(FIELDS, bytes(9)), {"id": i, "pos": pos, "hand": "L", "overall": 99 - i})
            for i, pos in enumerate(positions, 1)]


def full():
    made = Lines(team(["C", "LW", "RW"] * 5 + ["D"] * 8 + ["G"] * 3), CODES)
    made.fill()
    return made


class LinesTest(unittest.TestCase):
    def test_every_spot_is_listed_once(self):
        codes = [slot["code"] for unit in lines.UNITS for slot in unit["slots"]]
        self.assertEqual((len(codes), len(set(codes))), (71, 71))

    def test_auto_lines(self):
        made = full()
        self.assertEqual([made.spots[c] for c in (LW1, C1, RW1, LW2, C2)], [2, 1, 3, 5, 4])
        self.assertEqual((made.spots[LD1], made.spots[G1]), (16, 24))
        self.assertNotIn(None, made.spots.values())
        self.assertEqual(made.dressed, {*range(1, 13), *range(16, 22), 24, 25})
        for unit in lines.UNITS:
            players = [made.spots[slot["code"]] for slot in unit["slots"]]
            self.assertEqual(len(set(players)), len(players), unit["name"])

    def test_filling_keeps_the_spots_that_are_taken(self):
        made = full()
        made.put({C1: 10, C2: None})
        before = dict(made.spots)
        made.fill()
        self.assertEqual({c for c in before if before[c] != made.spots[c]}, {C2})
        self.assertEqual(made.spots[C2], 1)  # the only center without a line

    def test_short_bench(self):
        made = Lines(team(["C", "D", "G"]), CODES)
        made.fill()
        self.assertEqual([made.spots[c] for c in (C1, C2, LD1, G1, "yzmI")], [1, 1, 2, 3, None])

    def test_same_unit_trades_places(self):
        made = full()
        made.put({LW1: 1})
        self.assertEqual((made.spots[LW1], made.spots[C1]), (1, 2))
        made.put({LW1: 5, LW2: 1})  # two lines swap
        self.assertEqual((made.spots[LW1], made.spots[LW2]), (5, 1))
        with self.assertRaises(EditError):
            made.put({LW1: 7, RW1: 7})

    def test_dressing(self):
        made = full()
        out = made.spots["VUOp"]  # fourth line left wing
        for code, player in list(made.spots.items()):
            if player == out and code != "VUOp":
                made.put({code: None})
        self.assertIn(out, made.dressed)
        made.put({"VUOp": 14})
        self.assertIn(14, made.dressed)
        self.assertNotIn(out, made.dressed)
        made.dress(14, False)
        self.assertIsNone(made.spots["VUOp"])

    def test_wrong_players(self):
        made = full()
        for spots in ({C1: 24}, {G1: 1}, {C1: 99}, {C1: True}, {"none": 1}):
            with self.assertRaises(EditError):
                made.put(spots)

    def test_someone_listed_twice_gets_one_flag(self):
        rows = team(["C", "C"])
        rows[1][1]["id"] = 1
        made = Lines(rows, CODES)
        made.put({C1: 1})
        self.assertTrue(made.store())
        self.assertEqual([row.get_int(C1) for row, _ in rows], [1, 0])
        self.assertFalse(made.store())

    def test_saved_lines_are_read_back(self):
        with tempfile.TemporaryDirectory() as folder:
            path = str(write_roster(Path(folder) / "Roster.db"))
            roster = Roster(path)
            roster.set_lines(1, {PP1C: 100, G1: 300})
            roster.db.save()
            again = Roster(path)
            self.assertEqual((again.lines(1)["spots"][PP1C], again.lines(1)["spots"][G1]), (100, 300))
            self.assertEqual(again.lines(0)["spots"][PP1C], None)
            self.assertEqual(again.memberships, roster.memberships)
            row = next(r for r in again.db.get_table("eGlu").records if r.get_int(G1))
            lines.clear(row)
            self.assertEqual(again.lines(1)["dressed"], [100])


if __name__ == "__main__":
    unittest.main()
