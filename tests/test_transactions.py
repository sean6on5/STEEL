import tempfile
import unittest
from pathlib import Path

from editor import fields as f
from editor.player_form import EditError
from editor.roster import Roster
from tests.make_roster import write_roster

EDMONTON, OULU, SKA = 0, 1, 2
GRETZKY, PALFFY, HASEK, LOST = 100, 200, 300, 400


def move(player, start, end):
    return {"player": player, "from": start, "to": end}


class TransactionsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = write_roster(Path(folder.name) / "Roster.db")
        self.roster = Roster(str(self.path))
        self.deals = self.roster.transactions

    def on(self, team, roster=None):
        return sorted(m["player"] for m in (roster or self.roster).memberships if m["team"] == team)

    def bio(self, pid, *codes):
        return [self.roster.find(pid).get_int(code) for code in codes]

    def everything(self):
        return [bytes(r.raw) for t in self.roster.db.tables for r in t.records]

    def reopened(self):
        self.roster.db.save()
        return Roster(str(self.path))

    def test_trade_survives_saving(self):
        self.deals.make([move(HASEK, OULU, SKA), move(GRETZKY, EDMONTON, SKA)])
        after = self.reopened()
        self.assertEqual([self.on(team, after) for team in (EDMONTON, OULU, SKA)], [[], [GRETZKY], [GRETZKY, HASEK]])
        self.assertEqual({p["id"]: p["team"] for p in after.players}, {GRETZKY: SKA, PALFFY: None, HASEK: SKA, LOST: None})

    def test_only_the_club_row_moves_and_the_letter_goes(self):
        self.deals.make([move(GRETZKY, EDMONTON, SKA)])
        rows = {m["team"]: m for m in self.roster.memberships if m["player"] == GRETZKY}
        self.assertEqual((rows[SKA]["captaincy"], rows[SKA]["jersey"], rows[OULU]["captaincy"]), (None, 99, "A"))
        self.assertIn("wore the C", self.deals.state()["log"][0]["notes"][0])

    def test_release(self):
        self.roster.edit(GRETZKY, {"proTeam": 1, "status": 1, "length": 3, "capHit": 5000000})
        self.deals.make([move(GRETZKY, EDMONTON, None)])
        self.assertEqual(self.on(EDMONTON), [])
        self.assertEqual(self.bio(GRETZKY, "dXSB", "kKhd"), [0, 1000])
        gretzky = next(p for p in self.reopened().players if p["id"] == GRETZKY)
        self.assertEqual((gretzky["team"], gretzky["freeAgent"]), (None, True))
        self.assertEqual(self.deals.state()["freeAgents"], [GRETZKY, PALFFY])

    def test_sign_a_free_agent(self):
        self.deals.make([move(PALFFY, None, EDMONTON)])
        self.assertEqual(self.on(EDMONTON), [GRETZKY, PALFFY])
        self.assertEqual(self.bio(PALFFY, "dXSB"), [1])
        self.assertEqual(self.deals.state()["freeAgents"], [])
        self.assertEqual(self.roster.db.get_table(f.FREE_AGENTS).records, [])

    def test_a_taken_number_changes(self):
        self.roster.edit(HASEK, {"jersey:1": 99})
        self.deals.make([move(HASEK, OULU, EDMONTON)])
        self.assertEqual(self.roster.player(HASEK)["jerseys"], {EDMONTON: 98})
        self.assertEqual(self.bio(HASEK, "sVRt"), [98])

    def test_a_number_freed_in_the_same_trade_is_kept(self):
        self.roster.edit(HASEK, {"jersey:1": 99})
        self.deals.make([move(HASEK, OULU, EDMONTON), move(GRETZKY, EDMONTON, SKA)])
        self.assertEqual(self.roster.player(HASEK)["jerseys"], {EDMONTON: 99})

    def test_refused_moves_change_nothing(self):
        before = self.everything()
        for moves in ([], [move(GRETZKY, OULU, OULU)], [move(GRETZKY, None, SKA)], [move(PALFFY, EDMONTON, SKA)],
                      [move(GRETZKY, EDMONTON, OULU)], [move(LOST, None, EDMONTON)], [move(GRETZKY, EDMONTON, 77)],
                      [move(HASEK, OULU, SKA), move(GRETZKY, EDMONTON, "2")],
                      [move(HASEK, OULU, SKA), move(HASEK, OULU, None)]):
            with self.assertRaises(EditError):
                self.deals.make(moves)
        self.assertEqual(self.everything(), before)
        self.assertFalse(self.roster.db.dirty)

    def test_undo_puts_everything_back(self):
        before, players = self.everything(), self.roster.index()["players"]
        self.deals.make([move(GRETZKY, EDMONTON, None), move(PALFFY, None, EDMONTON)])
        self.deals.make([move(HASEK, OULU, EDMONTON)])
        self.deals.undo()
        self.deals.undo()
        self.assertEqual((self.everything(), self.roster.index()["players"]), (before, players))
        with self.assertRaises(EditError):
            self.deals.undo()

    def test_undo_wont_drop_later_changes(self):
        self.deals.make([move(GRETZKY, EDMONTON, SKA)])
        self.roster.edit(GRETZKY, {"jersey": 11})
        with self.assertRaises(EditError):
            self.deals.undo()
        self.assertEqual(self.on(SKA), [GRETZKY])

    def test_lines_are_left_and_filled(self):
        self.roster.fill_lines(EDMONTON)
        self.roster.fill_lines(OULU)
        self.deals.make([move(HASEK, OULU, EDMONTON), move(GRETZKY, EDMONTON, SKA)])
        spots = self.roster.lines(EDMONTON)
        self.assertEqual((spots["players"], spots["dressed"]), ([HASEK], [HASEK]))
        self.assertNotIn(GRETZKY, spots["spots"].values())
        self.assertEqual(self.roster.lines(SKA)["dressed"], [GRETZKY])
