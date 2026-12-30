import shutil
import tempfile
import unittest
from pathlib import Path

from editor.fhm import Library

MASTER = "PlayerId;First Name;Last Name;Date Of Birth;Nationality_One\n"
SKATER = "PlayerId;Year;TeamId;LeagueId;GP;G;A;PIM;+/-;PP G;SH G;GWG;SOG\n"
GOALIE = "PlayerId;Year;TeamId;LeagueId;GP;GS;Min;W;L;T/OL;SO;GA;SA\n"


def export(folder, name, master, teams, encoding="utf-8-sig", **stats):
    place = folder / name
    place.mkdir()
    files = {"player_master": MASTER + master, "team_data": "TeamId;LeagueId;Abbr\n" + teams,
             "league_data": "LeagueId;Name;Abbr\n0;National;NHL\n1;American;AHL\n72;World;WHA\n"}
    for key, rows in stats.items():
        role, phase = key.split("_")
        files[f"player_{role}_retired_career_stats_{phase}"] = (GOALIE if role == "goalie" else SKATER) + rows
    for file, text in files.items():
        (place / f"{file}.csv").write_text(text, encoding=encoding)


class FhmTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        root = Path(cls.folder.name)
        cls.exports = root / "exports"
        cls.exports.mkdir()
        export(cls.exports, "2026-2027.lg",
               "1;Dominik;Hašek;1965-1-29;Czechia\n2;Marián;Gáborík;1982-02-14;Slovakia\n3;Euro;Only;1990-01-01;Finland\n"
               "4;Wayne;Gretzky;1961-01-26;Canada\n5;Alex;Ovechkin;1985-09-17;Russia\n",
               "22;0;WAS\n34;0;CBJ\n10;0;NYR\n17;0;BUF\n19;0;CGY\n9;0;DET\n",
               # Two teams in 2012-13, the last one first.
               skater_rs="2;2012;34;0;12;3;5;0;1;1;0;1;20\n2;2012;10;0;35;9;10;8;-8;2;0;3;100\n3;2010;50;9;60;1;1;1;1;0;0;0;1\n"
                         "4;1978;99;72;72;43;61;19;23;9;0;0;253\n4;1979;19;0;79;51;86;21;15;13;1;6;284\n"
                         "5;2005;22;0;81;52;54;52;2;21;3;5;425\n5;2004;60;1;5;1;0;0;0;0;0;0;3\n",
               skater_po="4;1978;99;0;13;10;10;2;6;0;0;1;0\n",
               goalie_rs="1;1998;17;0;64;64;229020;30;18;14;9;119;1877\n1;2006;9;0;56;56;200460;38;11;6;8;114;1309\n")
        export(cls.exports, "1979-1980.lg",
               "77;Wayne;Gretzky;1961-01-26;Canada\n78;Old;Timer;1940-05-05;Canada\n", "19;0;ATL\n", encoding="cp1252",
               skater_rs="77;1979;19;0;1;1;1;1;1;1;1;1;1\n78;1960;19;0;70;20;30;4;0;0;0;0;0\n")
        cls.library = cls.read(root / "careers.db")

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    @classmethod
    def read(cls, cache):
        library = Library(cls.exports, cache)
        library.start()
        library.thread.join(30)
        return library

    def career(self, first, last, born="", goalie=False):
        return self.library.stats(self.library.suggest(first, last, born, goalie)[0]["id"])

    def test_people_are_found_once(self):
        self.assertEqual(self.library.status()["state"], "ready", self.library.status())
        # The one without an NHL or AHL career is left out, and the newest Gretzky wins.
        self.assertEqual(sorted(p["last"] for p in self.library.people),
                         ["Gretzky", "Gáborík", "Hašek", "Ovechkin", "Timer"])

    def test_seasons_are_joined_and_named_like_the_game(self):
        season, = self.career("Marian", "Gaborik")["season"]
        self.assertEqual((season["year"], season["team"], season["gp"], season["g"], season["pts"], season["pm"]),
                         (2013, "NYR-CBJ", 47, 12, 27, -7))
        ahl, nhl = self.career("Alexander", "Ovechkin")["season"]
        self.assertEqual((ahl["league"], ahl["team"], nhl["league"], nhl["team"]), ("AHL", "", "NHL", "WSH"))

    def test_team_names_are_the_ones_of_the_time(self):
        self.assertEqual(self.career("Wayne", "Gretzky")["season"][0]["team"], "ATL")

    def test_wha_playoffs_are_left_out(self):
        self.assertEqual(self.career("Wayne", "Gretzky")["playoffs"], [])

    def test_goalies(self):
        tied, overtime = self.career("Dominik", "Hasek", goalie=True)["season"]
        self.assertEqual((tied["l"], tied["t"], tied["min"], tied["svp"], tied["gaa"]), (18, 14, 3817, 0.937, 1.87))
        self.assertEqual((overtime["l"], overtime["t"]), (17, 0))

    def test_suggestions(self):
        def why(*args, **kwargs):
            return [(p["last"], p["why"]) for p in self.library.suggest(*args, **kwargs)]
        self.assertEqual(why("DOMINIK", "HASEK", "1965-01-29", True), [("Hašek", "Same name and birth date")])
        self.assertEqual(why("Dominik", "Hasek", "", False), [])  # skaters and goalies stay apart
        self.assertEqual(why("Alexander", "Ovechkin", "", False), [("Ovechkin", "Similar name")])
        self.assertEqual(why("Brent", "Gretzky", "1972-02-20", False), [("Gretzky", "Same last name")])
        self.assertEqual(why("Nobody", "Here", "", False), [])
        self.assertEqual(why("Nobody", "Here", "", False, query="gret way"), [("Gretzky", "")])

    def test_second_start_uses_what_was_read(self):
        again = self.read(self.library.cache)
        self.assertEqual((again.status()["state"], again.status()["total"]), ("ready", 0))
        self.assertEqual(len(again.people), 5)

    def test_the_prepared_file_works_alone(self):
        library = Library(Path(self.folder.name) / "none", self.library.cache)
        library.start()
        library.thread.join(10)
        self.assertEqual((library.status()["state"], len(library.people)), ("ready", 5))

    def test_added_seasons_are_read(self):
        with tempfile.TemporaryDirectory() as folder:
            place = Path(folder)
            def people():
                library = Library(place, place / "players.db")
                library.start()
                library.thread.join(10)
                return library.status()["total"], sorted(p["last"] for p in library.people)
            export(place, "2000-2001.lg", "1;One;First;1980-01-01;Canada\n", "", skater_rs="1;2000;5;0;9;1;1;1;1;0;0;0;1\n")
            self.assertEqual(people(), (1, ["First"]))
            export(place, "2001-2002.lg", "2;Two;Second;1981-01-01;Canada\n", "", skater_rs="2;2001;5;0;9;1;1;1;1;0;0;0;1\n")
            self.assertEqual(people(), (2, ["First", "Second"]))
            # One season alone doesn't push out the others.
            shutil.rmtree(place / "2000-2001.lg")
            (place / "2001-2002.lg" / "player_master.csv").write_text("PlayerId;First Name;Last Name;Date Of Birth\n")
            self.assertEqual(people(), (0, ["First", "Second"]))

    def test_no_exports(self):
        library = Library(Path(self.folder.name) / "none", Path(self.folder.name) / "none.db")
        library.start()
        library.thread.join(10)
        self.assertEqual(library.status()["state"], "missing")


if __name__ == "__main__":
    unittest.main()
