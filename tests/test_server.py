import base64
import http.client
import json
import re
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

from editor import images, menuart, rings, rpsgl
from editor.gamefiles import CARDS
from editor.server import Editor, make_server
from editor.settings import Settings
from tests.make_roster import write_career_file, write_roster
from tests.test_arenas import FILE as BUILDING
from tests.test_gamefiles import card, language
from tests.test_logos import square
from tests.test_masks import PATH, dds
from tests.test_music import ORIGINAL, bank, song
from tests.test_namemaps import drawn
from tests.test_namemaps import file as name_map
from tests.test_teamart import menu, packed


class ServerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.roster = str(write_roster(self.folder / "Roster.db"))
        self.picked = None
        self.settings_path = self.folder / "settings.json"
        editor = Editor(Settings(self.settings_path), picker=lambda *args: self.picked)
        self.server = make_server(editor)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.port = self.server.server_address[1]
        page = self.request("GET", "/", token=None)[1].decode()
        self.token = re.search(r'editor-token" content="([^"]+)"', page).group(1)

    def request(self, method, path, body=None, token="ours", host=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        self.addCleanup(connection.close)
        headers = {"Host": host or f"127.0.0.1:{self.port}"}
        if token:
            headers["X-Editor-Token"] = self.token if token == "ours" else token
        connection.request(method, path, body, headers)
        response = connection.getresponse()
        return response.status, response.read()

    def json(self, *args, **kwargs):
        status, body = self.request(*args, **kwargs)
        return status, json.loads(body)

    def test_open_then_browse(self):
        self.assertEqual(self.json("GET", "/api/index")[0], 422)
        status, state = self.json("POST", "/api/open", json.dumps({"path": self.roster}))
        self.assertEqual((status, state["file"]["name"]), (200, "Roster.db"))
        self.assertEqual(len(self.json("GET", "/api/index")[1]["players"]), 4)
        self.assertEqual(self.json("GET", "/api/player/100")[0], 200)
        self.assertEqual(self.json("GET", "/api/player/999")[0], 422)
        self.assertEqual(self.json("GET", "/api/player/x")[0], 400)
        self.assertEqual(Settings(self.settings_path).recent(), [self.roster])

    def test_songs(self):
        self.assertFalse(self.json("GET", "/api/songs")[1]["ready"])
        for part in ("mod", "original"):
            (self.folder / part / "fe").mkdir(parents=True)
            self.assertEqual(self.post(f"/api/folder/{part}", {"path": str(self.folder / part)})[0], 200)
        folder = self.folder / "original/audio/music"
        folder.mkdir(parents=True)
        for name, data in zip(("music_samples.sbs", "music_samples.sbr"), bank(ORIGINAL)):
            (folder / name).write_bytes(data)
        self.assertEqual(len(self.json("GET", "/api/songs")[1]["songs"]), 3)
        self.assertEqual(self.request("POST", "/api/song?slots=1", song("n"), token=None)[0], 403)
        self.assertEqual(self.json("POST", "/api/song?slots=x", song("n"))[0], 400)
        self.assertEqual(self.json("POST", "/api/song?slots=1", b"nothing")[0], 422)
        status, page = self.json("POST", "/api/song?slots=1&title=A%20%26%20B&artist=Me", song("n"))
        self.assertEqual((status, page["unsaved"], page["songs"][1]["waiting"]["title"]), (200, ["music_samples.sbs"], "A & B"))
        self.assertEqual(self.post("/api/folder/mod", {"path": ""})[0], 422)  # not with unsaved songs
        self.assertEqual(self.post("/api/songs/undo", {"slots": [1]})[1]["unsaved"], [])
        self.json("POST", "/api/song?slots=1", song("n"))
        self.assertEqual(self.post("/api/save", {})[1]["unsaved"], [])
        self.assertIn(song("n"), (self.folder / "mod/audio/music/music_samples.sbs").read_bytes())
        with mock.patch("editor.music.Player.wav", lambda player, data: b"RIFF" + data):
            self.assertEqual(self.request("GET", "/api/song/1/original"), (200, b"RIFF" + ORIGINAL[1] + bytes(4)))
            self.assertEqual(self.request("GET", "/api/song/1", token=None)[0], 403)

    def test_other_textures(self):
        path = "rendering/referee/shirt_0_cm.rpsgl"
        self.assertEqual(self.json("GET", "/api/texture-files")[1], {"folders": [], "has": []})
        for part in ("mod", "original"):
            (self.folder / part / "rendering/referee").mkdir(parents=True)
            self.assertEqual(self.post(f"/api/folder/{part}", {"path": str(self.folder / part)})[0], 200)
        (self.folder / "original" / path).write_bytes(BUILDING)
        self.assertEqual(self.json("GET", "/api/texture-files")[1],
                         {"folders": [["rendering/referee", [["shirt_0_cm.rpsgl", 2]]]], "has": ["mod", "original"]})
        status, page = self.json("GET", f"/api/texture-file?path={path}&from=")
        self.assertEqual((status, page["from"], len(page["textures"])), (200, "original", 2))
        self.assertEqual(self.request("GET", f"/picture/file?path={path}&item=1&solid=1")[1][:4], b"\x89PNG")
        for query in ("", "?path=../x/y.rpsgl&item=1", f"?path={path}&item=77"):
            self.assertEqual(self.request("GET", f"/picture/file{query}")[0], 404)
        self.assertEqual(self.json("GET", "/api/texture-file?path=../x/y.rpsgl")[0], 404)
        self.assertEqual(self.json("GET", "/api/texture-file")[0], 400)
        body = {"path": path, "item": "1", "from": ""}
        self.assertEqual(self.post("/api/texture-file/import", body), (200, {"done": False}))
        self.picked = str(self.folder / "new.dds")
        Path(self.picked).write_bytes(dds(side=128, copies=8))
        status, answer = self.post("/api/texture-file/import", body)
        self.assertEqual((status, answer["file"], answer["replaced"]), (200, "shirt_0_cm.rpsgl", False))
        self.assertEqual(self.json("GET", f"/api/texture-file?path={path}")[1]["textures"][0]["width"], 128)
        self.assertEqual(self.json("GET", f"/api/texture-file?path={path}&from=original")[1]["textures"][0]["width"], 64)
        self.picked = str(self.folder / "out.dds")
        self.assertEqual(self.post("/api/texture-file/export", {**body, "from": "original"}), (200, {"done": True, "file": "out.dds"}))
        self.assertEqual(images.read(Path(self.picked).read_bytes()).width, 64)

    def test_name_maps(self):
        for part in ("mod", "original"):
            (self.folder / part / "rendering/jersey").mkdir(parents=True)
            self.assertEqual(self.post(f"/api/folder/{part}", {"path": str(self.folder / part)})[0], 200)
        self.assertEqual(self.json("GET", "/api/name-map/1_4_0")[0], 422)
        self.assertEqual(self.json("GET", "/api/name-map/4")[0], 404)
        (self.folder / "original/rendering/jersey/name_1_4_0_cm.rpsgl").write_bytes(
            name_map("name_1_4_0_cm", drawn(64, (1, 20, 4, 24, 12))))
        status, page = self.json("GET", "/api/name-map/1_4_0")
        self.assertEqual((status, len(page["areas"]), page["jersey"], page["letters"]), (200, 1, False, {}))
        area = {"kind": 1, "x": 0, "y": 0, "w": 24, "h": 12, "shape": None}
        self.assertEqual(self.post("/api/name-map/1_4_0", {"stamp": page["stamp"], "areas": [{**area, "x": 50}]})[0], 400)
        self.assertEqual(self.post("/api/name-map/1_4_0", {"stamp": page["stamp"], "areas": [area]}),
                         (200, {"file": "name_1_4_0_cm.rpsgl", "replaced": False}))
        self.assertEqual(self.json("GET", "/api/name-map/1_4_0")[1]["areas"][0]["x"], 0)
        self.assertEqual(self.post("/api/name-map/1_4_0", {"stamp": page["stamp"], "areas": []})[0], 422)
        self.assertEqual(self.request("GET", "/picture/largeuniformplaces/1_4_0")[0], 200)

    def test_lines(self):
        self.post("/api/open", {"path": self.roster})
        self.assertEqual(self.json("GET", "/api/lines/0")[1]["players"], [100])
        status, answer = self.post("/api/lines/0", {"spots": {"PKtc": 100}})
        self.assertEqual((status, answer["spots"]["PKtc"], answer["dressed"], answer["unsaved"]),
                         (200, 100, [100], ["Roster.db"]))
        answer = self.post("/api/lines/0", {"dressed": {"100": False}})[1]
        self.assertEqual((answer["spots"]["PKtc"], answer["dressed"]), (None, []))
        self.assertEqual(self.post("/api/lines/0/fill", {})[1]["spots"]["PKtc"], 100)
        self.assertEqual(self.post("/api/lines/0", {"spots": {"PKtc": 300}})[0], 422)
        self.assertEqual(self.post("/api/lines/0", {"spots": []})[0], 200)
        self.assertEqual(self.post("/api/lines/0", {"spots": 5})[0], 400)
        self.assertEqual(self.json("GET", "/api/lines/999")[0], 422)

    def test_team_data(self):
        mod = self.folder / "mod"
        for path, content in {"fe/loc/nhl_eng_us.db": language({"NHLTeamName_EDM": "Oilers of old", "VINTAGE_0_11_4": "Heritage"}),
                              "fe/ion/artassets/jerseys/jersey_0_11_4.big": card((10, 20, 30, 255))}.items():
            (mod / path).parent.mkdir(parents=True, exist_ok=True)
            (mod / path).write_bytes(content)
        self.post("/api/open", {"path": self.roster})
        self.post("/api/folder/mod", {"path": str(mod)})
        self.assertEqual(self.json("GET", "/api/schema")[1]["pictures"]["jersey"], ["0_11_4"])
        page = self.json("GET", "/api/team/0")[1]
        self.assertEqual(page["jerseyNames"], {"0_11_4": "Heritage"})
        self.assertEqual(page["loc"]["texts"][0], {"key": "NHLTeamName_EDM", "what": "Full name", "of": "NHLTeamName", "text": "Oilers of old"})
        self.assertEqual((page["loc"]["texts"][1]["text"], page["loc"]["ready"]), (None, True))
        self.assertEqual(self.json("GET", "/api/jerseys")[1]["owners"]["1_400_0"], [1])
        self.assertEqual((self.request("GET", "/picture/jersey/0_11_4")[0], self.request("GET", "/picture/jersey/0_11_5")[0],
                          self.request("GET", "/picture/gloves/0_11_4")[0]), (200, 404, 404))

        status, answer = self.post("/api/team/0/loc", {"changes": {"NHLTeamName_EDM": "Oilers"}})
        self.assertEqual((status, answer["loc"]["texts"][0]["text"], answer["unsaved"]), (200, "Oilers", ["nhl_eng_us.db"]))
        self.assertEqual(self.post("/api/loc", {"changes": {"vintage_0_11_4": "Old"}})[1]["texts"], [["VINTAGE_0_11_4", "Old"]])
        self.assertIn(["NHLTeamName_EDM", "Oilers"], self.json("GET", "/api/loc")[1]["texts"])
        self.assertEqual(self.post("/api/folder/mod", {"path": ""})[0], 422)  # it would lose the changes
        self.request("GET", "/", token=None)  # so would reading the folders again
        self.assertEqual(self.post("/api/save", {})[1]["unsaved"], [])
        self.assertEqual(self.json("GET", "/api/team/0")[1]["loc"]["texts"][0]["text"], "Oilers")

        status, answer = self.post("/api/team/0", {"changes": {"name": "Oilers"}})
        self.assertEqual((status, answer["team"]["name"], answer["unsaved"]), (200, "Oilers", ["Roster.db"]))
        self.assertEqual(self.post("/api/team/0/strategy", {"changes": {"line1:0": 6}})[1]["strategy"]["line1:0"], 6)
        self.assertEqual(self.post("/api/team/0/strategy", {"changes": {"line1:0": 9}})[0], 422)
        row = answer["jerseys"][0]["row"]
        self.assertEqual(len(self.post("/api/team/0/jersey", {"cut": 1, "art": 11, "variant": 9})[1]["jerseys"]), 4)
        self.assertTrue(self.post(f"/api/team/0/jersey/{row}", {"changes": {"laces": True}})[1]["jerseys"][0]["laces"])
        self.assertEqual(self.post(f"/api/team/0/jersey/{row}/move", {"step": 1})[1]["jerseys"][1]["row"], row)
        own = self.post("/api/team/0/gear/gloves", {"jersey": row})[1]["gear"]["gloves"]["jerseys"][str(row)]
        sets = self.post(f"/api/team/0/gear/gloves/{own}", {"colors": {"0": "#010203"}})[1]["gear"]["gloves"]["sets"]
        self.assertEqual(sets[-1]["colors"][0], "#010203")
        self.assertEqual(len(self.post("/api/team/0/gear/gloves/remove", {"rows": [own]})[1]["gear"]["gloves"]["sets"]), len(sets) - 1)
        self.assertEqual(len(self.post(f"/api/team/0/jersey/{row}/remove", {})[1]["jerseys"]), 3)
        self.assertEqual([self.post(path, body)[0] for path, body in (
            ("/api/team/0", {"changes": {"name": ""}}), ("/api/team/0", {}), ("/api/team/99", {"changes": {}}),
            ("/api/team/0/jersey/x", {"changes": {}}), ("/api/team/0/gear/pads", {}), ("/api/team/0/jersey/1/fold", {}))],
            [422, 400, 422, 400, 422, 404])

    def test_copy_a_teams_look(self):
        mod = self.folder / "mod"
        (mod / "fe").mkdir(parents=True)
        self.post("/api/open", {"path": self.roster})
        self.post("/api/folder/mod", {"path": str(mod)})
        groups = self.json("GET", "/api/team/1/look/0?keep=1")[1]["groups"]
        self.assertTrue(next(item for group in groups for item in group["items"] if item["key"] == "colors")["on"])
        status, answer = self.post("/api/team/1/look", {"from": 0, "keep": True, "items": ["colors"]})
        self.assertEqual((status, answer["values"]["color:0"], answer["copied"], answer["unsaved"]),
                         (200, "#ff6603", {"files": 0, "replaced": 0, "notes": []}, ["Roster.db"]))
        self.assertEqual(self.post("/api/team/1/look", {"from": 0, "items": ["banner"]})[0], 422)
        self.assertEqual(self.post("/api/team/1/look", {"items": ["colors"]})[0], 400)
        self.assertEqual(self.json("GET", "/api/team/1/look/1")[0], 422)

    def test_copy_a_player(self):
        self.post("/api/open", {"path": self.roster})
        body = {"from": 100, "to": [200], "keys": ["bio", "contract", "career"]}
        self.assertEqual(self.post("/api/copy", body)[0], 422)  # no nhlng.db yet
        self.assertEqual(self.json("GET", "/api/player/200")[1]["values"]["last"], "Pálffy")
        self.post("/api/career-file", {"path": str(write_career_file(self.folder / "nhlng.db"))})
        status, answer = self.post("/api/copy", body)
        self.assertEqual((status, answer["copied"], answer["players"][0]["player"]["last"], answer["unsaved"]),
                         (200, 1, "Gretzky", ["Roster.db", "nhlng.db"]))
        self.assertEqual(len(answer["kept"]), 1)  # the contract, as 200 is a free agent
        self.assertEqual(self.json("GET", "/api/career/200")[1]["rows"]["season"][0]["g"], 51)
        self.assertEqual(self.post("/api/copy", {**body, "to": [300]})[0], 422)
        status, answer = self.post("/api/copy", {"from": 400, "to": [100], "keys": ["career"]})
        self.assertEqual((status, answer["kept"]), (200, ["There were no career stats to copy."]))
        self.assertEqual(len(self.json("GET", "/api/career/100")[1]["rows"]["season"]), 1)

    def test_team_players(self):
        self.post("/api/open", {"path": self.roster})
        status, answer = self.post("/api/team/0/player/100", {"number": 12, "captaincy": "A"})
        self.assertEqual((status, answer["members"][0]["jersey"], answer["members"][0]["captaincy"], answer["unsaved"]),
                         (200, 12, "A", ["Roster.db"]))
        self.assertEqual(self.post("/api/team/0/player/100", {"captaincy": []})[0], 400)

    def test_team_gear(self):
        self.post("/api/open", {"path": self.roster})
        status, answer = self.json("GET", "/api/team-gear/0")
        self.assertEqual((status, sorted(answer), answer["gloves"][0]), (200, ["gloves", "helmet"], "#030405"))

    def test_transactions(self):
        self.post("/api/open", {"path": self.roster})
        status, answer = self.post("/api/transactions", {"moves": [{"player": 100, "from": 0, "to": None}]})
        self.assertEqual((status, answer["freeAgents"], answer["unsaved"]), (200, [100, 200], ["Roster.db"]))
        self.assertEqual(self.json("GET", "/api/transactions")[1]["log"], answer["log"])
        self.assertEqual(self.post("/api/transactions/undo", {})[1]["freeAgents"], [200])
        self.assertEqual(self.post("/api/transactions/undo", {})[0], 422)
        self.assertEqual(self.post("/api/transactions", {"moves": [{}]})[0], 400)

    def test_pick(self):
        self.assertFalse(self.json("POST", "/api/pick", "{}")[1]["opened"])
        self.picked = self.roster
        self.assertTrue(self.json("POST", "/api/pick", "{}")[1]["opened"])

    def test_failed_open_keeps_the_current_roster(self):
        self.json("POST", "/api/open", json.dumps({"path": self.roster}))
        bad = self.folder / "bad.db"
        bad.write_bytes(b"nope")
        status, answer = self.json("POST", "/api/open", json.dumps({"path": str(bad)}))
        self.assertEqual(status, 422)
        self.assertIn("isn't a roster", answer["error"])
        self.assertEqual(self.json("GET", "/api/state")[1]["file"]["name"], "Roster.db")

    def post(self, path, body):
        return self.json("POST", path, json.dumps(body))

    def test_edit_and_save(self):
        self.post("/api/open", {"path": self.roster})
        self.assertEqual(self.json("GET", "/api/schema")[0], 200)
        status, answer = self.post("/api/player/100", {"changes": {"first": "Walter"}})
        self.assertEqual((status, answer["player"]["first"], answer["unsaved"]), (200, "Walter", ["Roster.db"]))
        self.assertEqual(self.post("/api/player/100", {"changes": {"weight": 5}})[0], 422)
        # Opening another file would lose the change, so it takes a yes.
        status, answer = self.post("/api/open", {"path": self.roster})
        self.assertEqual((status, answer["confirm"]), (409, True))
        self.assertEqual(self.post("/api/save", {})[1]["unsaved"], [])
        self.post("/api/open", {"path": self.roster})
        self.assertEqual(self.json("GET", "/api/player/100")[1]["values"]["first"], "Walter")

    def test_career_file(self):
        self.post("/api/open", {"path": self.roster})
        self.assertIsNone(self.json("GET", "/api/career/100")[1]["file"])
        self.assertEqual(self.post("/api/career-file", {"path": self.roster})[0], 422)
        career = str(write_career_file(self.folder / "nhlng.db"))
        self.assertEqual(self.json("GET", "/api/career/100")[1]["suggestion"]["path"], career)
        self.assertTrue(self.post("/api/career-file", {"path": career})[1]["chosen"])
        answer = self.json("GET", "/api/career/100")[1]
        self.assertEqual((answer["otherName"], len(answer["rows"]["season"])), (None, 1))
        self.assertEqual(self.json("GET", "/api/career/200")[1]["otherName"], "")
        status, answer = self.post("/api/career/100", {"season": []})
        self.assertEqual((status, answer["rows"]["season"], answer["unsaved"]), (200, [], ["nhlng.db"]))
        self.assertEqual(Settings(self.settings_path).career(), career)

    def make_projects(self):
        """Two mods with a roster, mod folder and career stats each. The first is in the settings, as before projects."""
        files = {}
        for name in ("classic", "ncaa"):
            (self.folder / name / "mod/fe").mkdir(parents=True)
            files[name] = {"roster": str(write_roster(self.folder / name / "Roster.db")), "mod": str(self.folder / name / "mod"),
                           "career": str(write_career_file(self.folder / name / "nhlng.db"))}
        return files["classic"], files["ncaa"]

    def test_projects(self):
        classic, ncaa = self.make_projects()
        self.post("/api/folder/original", {"path": ncaa["mod"]})
        self.post("/api/folder/mod", {"path": classic["mod"]})
        self.post("/api/open", {"path": classic["roster"]})
        self.post("/api/career-file", {"path": classic["career"]})
        self.post("/api/player/100", {"changes": {"first": "Bo"}})
        # What is open becomes a project, with its unsaved changes.
        first = self.post("/api/project", {"name": " Classic ", **classic})[1]
        self.assertEqual((first["project"], first["reopen"], first["unsaved"]), (first["saved"], False, ["Roster.db"]))
        second = self.post("/api/project", {"name": "NCAA", **ncaa})[1]
        self.assertEqual((second["project"], second["reopen"]), (first["saved"], True))

        status, answer = self.post(f"/api/project/{second['saved']}/open", {})
        self.assertEqual((status, answer["confirm"]), (409, True))
        self.post("/api/save", {})
        answer = self.post(f"/api/project/{second['saved']}/open", {})[1]
        self.assertEqual((answer["file"]["path"], answer["folders"][0]["path"], answer["career"], answer["project"]),
                         (ncaa["roster"], ncaa["mod"], ncaa["career"], second["saved"]))
        self.assertEqual(answer["folders"][1]["path"], ncaa["mod"])  # the original is shared
        self.assertEqual(self.json("GET", "/api/career/100")[1]["file"]["path"], ncaa["career"])
        # Opening the file opens its project.
        answer = self.post("/api/open", {"path": classic["roster"]})[1]
        self.assertEqual((answer["project"], answer["folders"][0]["path"]), (first["saved"], classic["mod"]))
        self.assertEqual([p["name"] for p in Settings(self.settings_path).projects()], ["Classic", "NCAA"])

    def test_formula_by_project(self):
        classic, ncaa = self.make_projects()
        first = self.post("/api/project", {"name": "Classic", **classic})[1]["saved"]
        second = self.post("/api/project", {"name": "NCAA", **ncaa})[1]["saved"]

        self.post(f"/api/project/{first}/open", {"discard": True})

        def middle(**change):
            if change:
                about = self.post("/api/settings", {"formula": {"middle": change["to"]}})[1]
            else:
                about = self.json("GET", "/api/settings")[1]
            return about["formula"]["middle"], about["project"]
        self.assertEqual(middle(), (85, {"name": "Classic", "own": False}))
        self.assertEqual(middle(to=80), (80, {"name": "Classic", "own": True}))
        self.post(f"/api/project/{second}/open", {"discard": True})
        self.assertEqual(middle(), (85, {"name": "NCAA", "own": False}))
        self.assertEqual([c["id"] for c in self.json("GET", "/api/settings")[1]["copies"]], ["", first])
        about = self.post("/api/settings", {"copy": first})[1]
        self.assertEqual((about["formula"]["middle"], about["project"]["own"]), (80, True))
        self.assertEqual(middle(to=70)[0], 70)
        self.post(f"/api/project/{first}/open", {"discard": True})
        self.assertEqual(middle()[0], 80)
        # Renaming a project keeps its formula. Removing it takes the formula along, and the shared one is back.
        self.post("/api/project", {"id": first, "name": "Old", **classic})
        self.assertEqual(middle(), (80, {"name": "Old", "own": True}))
        self.post(f"/api/project/{first}/remove", {})
        self.assertEqual(middle(), (85, None))
        self.assertEqual(Settings(self.settings_path).formula(second), {"middle": 70})
        self.assertFalse(Settings(self.settings_path).has_formula(first))
        self.assertEqual(self.post("/api/settings", {"copy": "gone"})[0], 422)

    def test_files_chosen_in_a_project_are_its_own(self):
        classic, ncaa = self.make_projects()
        self.post("/api/folder/mod", {"path": classic["mod"]})
        number = self.post("/api/project", {"name": "NCAA", "roster": ncaa["roster"]})[1]["saved"]
        self.assertEqual(self.post(f"/api/project/{number}/open", {})[1]["folders"][0]["path"], "")
        self.assertIsNone(self.json("GET", "/api/career/100")[1]["file"])
        self.post("/api/folder/mod", {"path": ncaa["mod"]})
        self.post("/api/career-file", {"path": ncaa["career"]})
        self.picked = str(self.folder / "ncaa/New.db")
        self.post("/api/save-as", {})
        project = Settings(self.settings_path).projects()[0]
        self.assertEqual((project["roster"], project["mod"], project["career"]), (self.picked, ncaa["mod"], ncaa["career"]))
        self.assertEqual((Settings(self.settings_path).folders(), Settings(self.settings_path).career()),
                         ({"mod": classic["mod"]}, None))
        # A roster outside it uses the settings' own folder.
        answer = self.post("/api/open", {"path": classic["roster"]})[1]
        self.assertEqual((answer["project"], answer["folders"][0]["path"]), (None, classic["mod"]))

    def test_change_and_remove_a_project(self):
        classic, ncaa = self.make_projects()
        number = self.post("/api/project", {"name": "Classic", **classic})[1]["saved"]
        for wrong in ({"name": ""}, {"name": "CLASSIC"}, {"roster": ""}, {"roster": classic["roster"] + "x"},
                      {"mod": str(self.folder)}, {"career": ncaa["roster"]}):
            self.assertEqual(self.post("/api/project", {"name": "NCAA", **ncaa, **wrong})[0], 422, wrong)
        self.post(f"/api/project/{number}/open", {})
        self.post("/api/player/100", {"changes": {"first": "Bo"}})
        change = {"id": number, "name": "Renamed", **classic}
        self.assertFalse(self.post("/api/project", change)[1]["reopen"])
        self.assertEqual(self.post("/api/project", {**change, "mod": ncaa["mod"]})[0], 422)  # changes aren't saved
        self.post("/api/save", {})
        self.assertTrue(self.post("/api/project", {**change, "mod": ncaa["mod"]})[1]["reopen"])
        # Nothing about the open files changes when their project is removed.
        answer = self.post(f"/api/project/{number}/remove", {})[1]
        self.assertEqual((answer["projects"], answer["project"], answer["folders"][0]["path"], answer["career"]),
                         ([], None, ncaa["mod"], classic["career"]))
        self.assertTrue(Path(classic["roster"]).is_file())
        self.assertEqual(self.post(f"/api/project/{number}/open", {})[0], 422)

    def test_a_project_whose_roster_is_gone(self):
        classic, ncaa = self.make_projects()
        number = self.post("/api/project", {"name": "NCAA", **ncaa})[1]["saved"]
        self.post("/api/open", {"path": classic["roster"]})
        Path(ncaa["roster"]).unlink()
        self.assertEqual(self.json("GET", "/api/state")[1]["projects"][0]["away"], ["roster"])
        self.assertEqual(self.post(f"/api/project/{number}/open", {})[0], 422)
        self.assertEqual(self.json("GET", "/api/state")[1]["file"]["path"], classic["roster"])

    def test_two_windows_keep_each_others_projects(self):
        one, two = Settings(self.settings_path), Settings(self.settings_path)
        one.put_project({"id": "a", "name": "A", "roster": "a.db", "mod": "", "career": ""})
        two.add_recent("b.db")
        self.assertEqual([p["name"] for p in Settings(self.settings_path).projects()], ["A"])

    def test_save_as(self):
        self.post("/api/open", {"path": self.roster})
        self.post("/api/player/100", {"changes": {"first": "Copy"}})
        original = Path(self.roster).read_bytes()
        self.picked = str(self.folder / "New.db")
        status, answer = self.post("/api/save-as", {})
        self.assertEqual((status, answer["file"]["name"], answer["unsaved"]), (200, "New.db", []))
        self.assertEqual(Path(self.roster).read_bytes(), original)

    def test_arena_data(self):
        self.post("/api/open", {"path": self.roster})
        page = self.json("GET", "/api/arena/7/data")[1]
        self.assertEqual((page["values"]["goal"], page["files"]["goal"]["from"], page["ready"]), (5, None, False))
        self.assertIn("goal", self.json("GET", "/api/schema")[1]["arena"]["fields"])
        status, answer = self.post("/api/arena/7", {"changes": {"goal": 6, "name": "Rogers Place"}})
        self.assertEqual((status, answer["values"]["goal"], answer["arena"]["name"], answer["unsaved"]),
                         (200, 6, "Rogers Place", ["Roster.db"]))
        self.assertEqual(self.post("/api/arena/7", {"changes": {"goal": 5000}})[0], 422)

    def test_import_and_export_an_arena_texture(self):
        self.assertEqual(self.json("GET", "/api/arena/7")[0], 422)  # no roster open
        self.post("/api/open", {"path": str(self.roster)})
        self.assertEqual(self.json("GET", "/api/arena/7")[1]["ready"], False)
        self.assertEqual(self.json("GET", "/api/arena/99")[0], 404)
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "fe").mkdir()
            self.post("/api/folder/mod", {"path": folder})
            picture = Path(folder) / "logo.dds"
            picture.write_bytes(dds(side=64, copies=7))
            self.assertFalse(self.post("/api/arena/import/center/11/new", {})[1]["done"])  # cancelled
            self.picked = str(picture)
            answer = self.post("/api/arena/import/center/11/new", {})[1]
            self.assertEqual((answer["file"], answer["replaced"]), ("centerlogo_11_cm.rpsgl", False))
            self.assertTrue(self.post("/api/arena/import/center/11/1", {})[1]["replaced"])
            self.assertEqual(self.request("GET", "/picture/arena/center/11/1", token=None)[0], 200)
            self.assertEqual(self.request("GET", "/picture/arena/center/11/0", token=None)[0], 404)
            self.assertEqual(self.request("GET", "/picture/arena/other/11/1", token=None)[0], 404)
            self.picked = str(Path(folder) / "out.dds")
            self.assertTrue(self.post("/api/arena/export/center/11/1", {})[1]["done"])
            self.assertEqual(Path(self.picked).read_bytes()[128:], picture.read_bytes()[128:])
            self.assertEqual(self.post("/api/arena/import/other/11/1", {})[0], 404)

    def test_power_rings(self):
        self.post("/api/open", {"path": self.roster})
        mod = self.folder / "mod"
        (mod / "fe").mkdir(parents=True)
        self.post("/api/folder/mod", {"path": str(mod)})
        self.assertEqual(self.json("GET", "/api/arena/99/ring")[0], 404)
        pixels = base64.b64encode(bytes(rings.PACKED)).decode()
        status, answer = self.post("/api/ring/140", {"rings": {str(i): pixels for i in range(7)}, "design": {"word": "WHALERS"}})
        self.assertEqual((status, len(answer["files"])), (200, 14))
        self.assertEqual(self.post("/api/arena/7", {"changes": {"ring": 140}})[0], 200)
        page = self.json("GET", "/api/arena/7/ring")[1]
        self.assertEqual((page["number"], page["design"], page["rings"][6]["from"]), (140, {"word": "WHALERS"}, "mod"))
        self.assertEqual(self.request("GET", "/picture/ring/140/6", token=None)[0], 200)
        self.assertEqual(self.request("GET", "/picture/ring/141/6", token=None)[0], 404)
        self.assertEqual(self.request("GET", "/fonts/anton-latin-400-normal.woff2", token=None)[0], 200)
        fonts = self.folder / "ring fonts"
        fonts.mkdir()
        (fonts / "My Font.ttf").write_bytes(b"font")
        with mock.patch.object(rings, "FONTS", fonts):
            self.assertEqual(self.json("GET", "/api/arena/7/ring")[1]["fonts"], [{"file": "My Font.ttf", "name": "My Font"}])
            self.assertEqual(self.request("GET", "/ringfont/My%20Font.ttf", token=None)[0], 200)
            self.assertEqual(self.request("GET", "/ringfont/..%2Froster.db", token=None)[0], 404)
        self.assertFalse(self.post("/api/ring/import/140/0", {})[1]["done"])  # cancelled
        self.picked = str(self.folder / "out.dds")
        self.assertTrue(self.post("/api/ring/export/140/0", {})[1]["done"])
        self.assertTrue(self.post("/api/ring/import/140/1", {})[1]["done"])
        for wrong in ({"rings": {"7": pixels}, "design": {}}, {"rings": {"0": "AAAA"}, "design": {}}, {"rings": {}, "design": {}}):
            self.assertEqual(self.post("/api/ring/140", wrong)[0], 400)

    def test_import_and_export_a_mask(self):
        mod = self.folder / "mod"
        (mod / "rendering").mkdir(parents=True)
        self.assertEqual(self.post("/api/mask/export/0/7", {})[0], 422)
        self.assertFalse(self.post("/api/mask/import/0/7", {})[1]["done"])
        self.picked = str(self.folder / "mine.dds")
        Path(self.picked).write_bytes(dds())
        self.assertEqual(self.post("/api/mask/import/0/7", {})[0], 422)  # no mod folder yet
        self.post("/api/folder/mod", {"path": str(mod)})
        for replaced in (False, True):
            status, answer = self.post("/api/mask/import/0/7", {})
            self.assertEqual((status, answer), (200, {"done": True, "file": "goaliehelmet_0_7_cm.rpsgl", "replaced": replaced, "note": None}))
        self.assertTrue((mod / PATH.format(0, 7)).is_file())
        self.picked = str(self.folder / "out.dds")
        self.assertTrue(self.post("/api/mask/export/0/7", {})[1]["done"])
        self.assertEqual(Path(self.picked).read_bytes()[128:], dds()[128:])
        Path(self.picked).write_bytes(dds(copies=1))
        status, answer = self.post("/api/mask/import/0/7", {})
        self.assertEqual((status, "no mipmaps" in answer["error"]), (422, True))
        self.assertEqual(self.post("/api/mask/import/-1/7", {})[0], 404)

    def test_import_and_export_a_logo(self):
        mod, logo = self.folder / "mod", "fe/ion/artassets/teamlogos/t7.big"
        (mod / logo).parent.mkdir(parents=True)
        (mod / logo).write_bytes(card((255, 0, 0, 255)))
        self.post("/api/folder/mod", {"path": str(mod)})
        slots = self.json("GET", "/api/art/logo/7")[1]["slots"]
        self.assertEqual([slot["key"] for slot in slots if slot["from"] == "mod"], ["logomain"])
        self.assertEqual(self.request("GET", "/picture/logomain/7")[0], 200)
        self.assertEqual(self.request("GET", "/picture/logomain/7_1_1")[0], 404)
        self.picked = str(self.folder / "out.dds")
        self.assertTrue(self.post("/api/art/export/logomain/7", {})[1]["done"])
        self.assertEqual(self.post("/api/art/import/logomain/7", {})[1]["replaced"], True)
        self.assertEqual(self.post("/api/art/import/logowide/7", {})[0], 422)  # nothing to start from
        self.assertEqual(self.post("/api/art/import/logomain/7_1_0", {})[0], 404)
        self.assertEqual(self.json("GET", "/api/art/nothing/7")[0], 404)

    def test_copies_a_crowd_texture(self):
        self.post("/api/open", {"path": self.roster})
        mod = self.folder / "mod"
        (mod / "rendering/crowd").mkdir(parents=True)
        (mod / "rendering/crowd/team_7_1_cm.rpsgl").write_bytes(rpsgl.single("team_7_1_cm", packed("DXT1", 16, 8)))
        self.post("/api/folder/mod", {"path": str(mod)})
        self.assertEqual(self.json("GET", "/api/crowds")[1]["have"], {"7": ["crowdjerseys"]})
        self.assertEqual(self.request("GET", "/picture/crowdjerseys/7")[0], 200)
        self.assertEqual(self.post("/api/art/copy/crowdjerseys/3", {"from": "7"}), (200, {"done": True, "file": "team_3_1_cm.rpsgl", "replaced": False}))
        self.assertEqual(self.post("/api/art/copy/crowdprops/3", {"from": "7"})[0], 422)

    def test_makes_all_logos_from_one(self):
        mod, art = self.folder / "mod", "fe/ion/artassets"
        for path, side in ((f"{art}/teamlogos/t7.big", 256), (f"{art}/teamlogosdynasty/d3.big", 128)):
            (mod / path).parent.mkdir(parents=True)
            (mod / path).write_bytes(menu(side, (0, 0, 0, 0)))
        self.post("/api/folder/mod", {"path": str(mod)})
        blue = {"color": "#011fc9"}
        self.assertEqual(self.post("/api/logos/7/small", blue)[0], 422)  # none chosen
        self.assertEqual(self.request("GET", "/picture/made/logosmall")[0], 404)
        self.assertEqual(self.post("/api/logos/7/choose", blue), (200, {"done": False}))
        self.picked = str(self.folder / "mine.png")
        Path(self.picked).write_bytes(images.png(images.rows(square())))
        status, answer = self.post("/api/logos/7/choose", blue)
        self.assertEqual((status, answer["name"], len(answer["logos"])), (200, "mine.png", 7))
        self.assertEqual({logo["from"] for logo in answer["logos"]}, {"mod", None})
        before = self.request("GET", "/picture/made/logosmall")
        self.assertEqual(before[0], 200)
        self.assertEqual(self.post("/api/logos/7/small", {"color": "#ff0000"})[0], 200)
        self.assertNotEqual(self.request("GET", "/picture/made/logosmall")[1], before[1])
        red = self.request("GET", "/picture/made/logosmall")[1]
        self.assertEqual(self.post("/api/logos/7/small", {"color": "#ff0000", "zoom": 250, "across": 10, "down": -5})[0], 200)
        self.assertNotEqual(self.request("GET", "/picture/made/logosmall")[1], red)
        self.assertEqual(self.post("/api/logos/7/small", {"color": "#ff0000", "zoom": 9000})[0], 400)
        self.assertFalse((mod / art / "teamlogosdynasty/d7.big").exists())  # nothing is written until it's saved
        for bad in ([], ["uniformsocks"]):
            self.assertEqual(self.post("/api/logos/7/save", {"keys": bad})[0], 400)
        self.assertEqual(self.post("/api/logos/8/save", {"keys": ["logomain"]})[0], 422)  # made for another
        status, answer = self.post("/api/logos/7/save", {"keys": ["logomain", "logodynasty", "logowide"]})
        self.assertEqual((status, answer["made"]), (200, [{"file": "t7.big", "replaced": True}, {"file": "d7.big", "replaced": False}]))
        self.assertEqual(len(answer["problems"]), 1)  # there is no wide logo to start a new one from
        self.assertTrue((mod / art / "teamlogos/t7.big.bak").is_file())
        self.assertEqual(menuart.picture((mod / art / "teamlogos/t7.big").read_bytes()).pixels, square().pixels)
        self.assertEqual(self.post("/api/logos/7/other", {})[0], 404)

    def test_player_cards(self):
        cards = self.folder / "mod" / CARDS
        for folder in (cards, cards.with_name("playerheadssmall")):
            (folder / "p0_4000").mkdir(parents=True)
            (folder / "p0_4000" / "p7.big").write_bytes(card((255, 0, 0, 255)))
        self.post("/api/open", {"path": self.roster})
        photo = {"width": 600, "height": 800, "pixels": base64.b64encode(bytes((0, 0, 255, 255)) * 480000).decode()}
        self.assertEqual(self.post("/api/card/100", photo)[0], 422)  # no mod folder yet
        self.post("/api/folder/mod", {"path": str(self.folder / "mod")})
        status, answer = self.post("/api/card/100", photo)
        self.assertEqual((status, answer["card"], answer["values"]["hasCard"], answer["unsaved"]), (
            200, {"number": 7, "given": False, "replaced": True, "shared": ["Dominik Hasek"]}, True, ["Roster.db"]))
        self.assertEqual(menuart.picture((cards / "p0_4000/p7.big").read_bytes()).kind, "DXT5")
        self.assertTrue((cards / "p0_4000/p7.big.bak").is_file())
        # Someone without a number gets a free one.
        answer = self.post("/api/card/200", photo)[1]
        self.assertEqual((answer["card"], answer["values"]["card"]), ({"number": 1, "given": True, "replaced": False, "shared": []}, 1))
        self.assertEqual(self.json("GET", "/api/schema")[1]["pictures"]["card"], [1, 7])
        for bad in ({**photo, "width": 601}, {**photo, "pixels": "?"}, {"width": 1}):
            self.assertIn(self.post("/api/card/100", bad)[0], (400, 422))
        self.assertEqual(self.post("/api/card/999", photo)[0], 422)

    def test_game_folders(self):
        root = self.folder / "game" / "USRDIR"
        file = root / CARDS / "p0_4000" / "p7.big"
        file.parent.mkdir(parents=True)
        file.write_bytes(card((255, 0, 0, 255)))
        (root / "fe" / "loc").mkdir()
        (root / "fe" / "loc" / "nhl_eng_us.db").write_bytes(
            language({"NHL": "2020s", "SMLIIGA": "Unavailable", "QMJHL": "Unavailable"}))
        self.post("/api/open", {"path": self.roster})
        self.assertEqual(self.request("GET", "/picture/card/7")[0], 404)
        self.assertEqual(self.post("/api/folder/mod", {"path": str(self.folder)})[0], 422)
        self.assertEqual(self.post("/api/folder/csv", {"path": str(root)})[0], 404)
        status, answer = self.post("/api/folder/mod", {"path": f'"{root.parent}"'})  # as Windows copies a path
        self.assertEqual((status, answer["chosen"], answer["folders"][0]["found"]["cards"]), (200, True, 1))
        self.assertEqual(self.request("GET", "/picture/card/7")[0], 200)
        self.assertEqual(self.json("GET", "/api/schema")[1]["pictures"]["card"], [7])
        names = {league["number"]: league["name"] for league in self.json("GET", "/api/index")[1]["leagues"]}
        self.assertEqual([names[n] for n in (0, 1, 3, 10, 22)],
                         ["2020s", "AHL", "Unavailable (Liiga)", "Unavailable (QMJHL)", "Added league 22"])
        self.assertEqual(Settings(self.settings_path).folders(), {"mod": str(root.parent)})
        # A folder that went away is still remembered.
        file.parents[6].rename(self.folder / "away")
        mod = self.json("GET", "/api/state")[1]["folders"][0]
        self.assertEqual((mod["path"], mod["found"], bool(mod["problem"])), (str(root.parent), None, True))
        self.assertFalse(self.post("/api/folder/mod", {})[1]["chosen"])  # the dialog was cancelled
        self.assertEqual(self.post("/api/folder/mod", {"path": ""})[1]["folders"][0]["path"], "")
        self.assertEqual(Settings(self.settings_path).folders(), {})

    def test_bad_requests(self):
        for body in ("", "[]", "{}", "not json", '{"path": 5}'):
            self.assertEqual(self.json("POST", "/api/open", body)[0], 400, body)

    def test_other_sites_are_refused(self):
        self.assertEqual(self.request("GET", "/api/state", token=None)[0], 403)
        self.assertEqual(self.request("GET", "/api/state", token="wrong")[0], 403)
        self.assertEqual(self.request("GET", "/", host="evil.example")[0], 403)

    def test_only_listed_files_are_served(self):
        self.assertEqual(self.request("GET", "/app.js")[0], 200)
        self.assertEqual(self.request("GET", "/gear3d.js")[0], 200)
        for path in ("/../server.py", "/picture/head/..", "/picture/../1", "/picture/head/x", "/picture/mask/1_", "/picture/head",
                     "/api/texture/stick/x", "/api/texture/csv/1", "/api/model/../pads", "/api/model/pads_2",
                     "/api/layers/pads/x", "/api/layers/uniformjersey/1_0_0", "/api/layers/pads/1_0_0", "/api/layers/skate/1", "/api/layers/pads/999", "/api/nothing"):
            self.assertEqual(self.request("GET", path)[0], 404, path)


if __name__ == "__main__":
    unittest.main()
