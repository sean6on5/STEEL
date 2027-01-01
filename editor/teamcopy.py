"""Copies how a team looks from another team: logos, jerseys, colors, and what its arena has.

Most of it is in files that go by a number, such as the team's art ID, so copying means putting the same files in the mod
under the numbers of the other team. If somebody else goes by those numbers too, the team or arena first gets a number of
its own, and nobody else changes. Tunnels, spotlights and some other small things only have a number, and get the same one.

What can be copied is worked out by `plan`, and `copy` works it out again, so both always agree.
"""

import re
from collections import namedtuple

from . import fields as f
from . import masks, rpsgl, teamart
from .gamefiles import ART, JERSEY_KEY, FolderError, _Loose
from .images import ImageError
from .player_form import EditError
from .teams import COLORS, FIELDS, MOST_JERSEYS, NO_TEAM

BIG, TEXTURE = ".big", ".rpsgl"
MOST_VARIANT = 31
# What goes by a team's art ID, and by an arena's art number. Files are (path, ending), with {} for the number.
File = namedtuple("File", "path ending")
ART_PARTS = {
    "logos": ("Logos in the menus", [File(slot.path.replace("{0}", "{}"), BIG) for slot in teamart.SLOTS[teamart.LOGO].values()]),
    "menus": ("Player backgrounds in the menus", [File(f"{ART}/playerbackgrounds/pb_{{}}", BIG),
                                                  File(f"{ART}/playermenubackgrounds/{{}}_0", BIG)]),
    "center": ("Center ice logo", [File("rendering/icesurface/centerlogo_{}_cm", TEXTURE)]),
    "banner": ("Championship banner", [File("rendering/banner/banner_{}_cm", TEXTURE), File("rendering/banner/year_{}_cm", TEXTURE)]),
    "crowd": ("Clothes and props of the crowd", [File(slot.path.replace("{0}", "{}"), TEXTURE) for slot in teamart.SLOTS[teamart.CROWD].values()]),
}
ARENA_PARTS = {
    "building": ("Building, with its boards, ads, seats and lights", [
        File("rendering/stadium/stadium_{}_container_0", TEXTURE), File("rendering/particle/stadium_{}", ".rvi")]),
    # Where the crowd sits in the building. The game needs both.
    "crowddata": ("Crowd data", [File("rendering/crowddata/crowd_{}", ".cwd"), File("rendering/crowddata/crowd_{}", ".dat")]),
    "enviro": ("Enviro, the arena's reflections on helmets", [File("rendering/enviro/helmet_{}", TEXTURE)]),
    "screens": ("Jumbotron, the scoreboard screens", [File("rendering/jumbotron/texlib_{}", TEXTURE)]),
}
# What belongs with a building, and what happens without it. These name their files, and all of them have to be there.
WITH_BUILDING = {
    "crowddata": "the crowd may not fit the building",
    "enviro": "helmets may not reflect the new building",
    "screens": "the scoreboard may not show the right screens",
}
# What is only a number: key: (title, table, field)
NUMBERS = {
    "tunnel": ("Tunnel to the ice", f.TEAMS, "StZX"),
    "spotlight": ("Spotlight", f.TEAMS, "TTmQ"),
    "ice": ("Ice from above (bounce map)", f.ARENAS, "nyDr"),
    "line": ("Center line", f.ARENAS, "bEYE"),
    "ring": ("Power ring", f.ARENAS, "rgEi"),
    "puck": ("Puck", f.ARENAS, "ZGZN"),
}
# What else there is to copy between arenas, as it is: key: (group, title, columns of Arenas)
ARENA_VALUES = {
    "kind": ("Arena", "Arena type and stanchions", ("dxQr", "TeAh")),
    "goal": ("Sound", "Goal horn", ("KRxJ",)),
    "period": ("Sound", "Period horn", ("ClpB",)),
    "chant": ("Sound", "Chant", ("psTs",)),
    "cityAudio": ("Sound", "City audio", ("UAEa",)),
    "arenaAudio": ("Sound", "Arena audio", ("ouSN",)),
}
# How the textures of a file are named, if that isn't like the file.
INSIDE = {"rendering/jumbotron/texlib_{}": r"^(jumbotron_screen_\d+_)\d+(?=_|$)"}
UNIFORM = ("uniformmenu", "uniformjersey", "uniformplaces", "uniformpants", "uniformsocks", "uniformhelmet")  # one for each file
CUT, ART_ID, VARIANT = "cVLR", "GDQL", "FccT"
COPIED = ("UuZg", "Ughr", "JpWa", "aEfN", "tWcJ")  # what a jersey takes along: its name, and what it has on it

Move = namedtuple("Move", "source target")  # both are (cut, art, variant)


def _list(names, most=2):
    names = sorted(names)
    return f"{', '.join(names[:most])} and {len(names) - most} more" if len(names) > most + 1 else ", ".join(
        names[:-1]) + (" and " if names[1:] else "") + "".join(names[-1:])


def _renumbered(file, data, number):
    """The file with the names of its textures changed to another number. Buildings don't have it in them."""
    if file.ending != TEXTURE or "stadium" in file.path:
        return data
    inside = INSIDE.get(file.path)
    if not inside:
        before, _, after = file.path.rpartition("/")[2].partition("{}")
        inside = rf"^({re.escape(before)})\d+(?={re.escape(after)})"
    return rpsgl.renamed(data, lambda name: re.sub(inside, rf"\g<1>{number}", name))


class Copier:
    """One copy from the team `source` to the team `target`. With `keep`, none of the target's own jerseys are replaced."""

    what = "team"

    def __init__(self, roster, game, source, target, keep=False):
        self.roster, self.game, self.keep = roster, game, bool(keep)
        self.teams, self.source, self.target = roster.team_data, source, target
        if source == target:
            raise EditError("Choose another team to copy from.")
        self.of = {f.TEAMS: [self.teams._team(team) for team in (source, target)]}
        self.names = {f.TEAMS: {t["id"]: t["name"] for t in roster.teams}, f.ARENAS: {a["id"]: a["name"] for a in roster.arenas}}
        by_id = {r.get_int("vfEq"): r for r in roster._records(f.ARENAS)}
        self.of[f.ARENAS] = [by_id.get(r.get_int("buDa")) for r in self.of[f.TEAMS]]
        self.art = self._number(f.TEAMS, "lOnr", ART_PARTS)
        self.arena = self._number(f.ARENAS, "hDRl", ARENA_PARTS)
        self.moves = self._moves()

    # ── Numbers ────────────────────────────────────────────────────────────

    def _others(self, table, code):
        """Who else has the number that the target has now."""
        _, mine = self.of[table]
        return [self.names[table].get(r.get_int("vfEq"), "an unnamed one") for r in self.roster._records(table)
                if r.get_int(code) == mine.get_int(code) and r.get_int("vfEq") != mine.get_int("vfEq")]

    def _number(self, table, code, parts):
        """{"from", "now", "to", "others"} for a number that files go by, or None if there is no such thing to copy."""
        theirs, mine = self.of[table]
        if theirs is None or mine is None or theirs is mine or mine.get_int(code) is None:
            return None
        others, now = self._others(table, code), mine.get_int(code)
        to = self._free(table, code, parts) if others else now
        return {"from": theirs.get_int(code), "now": now, "to": to, "others": others}

    def _free(self, table, code, parts):
        """The lowest number that no team or arena goes by, and no file of either game."""
        used = {r.get_int(code) for r in self.roster._records(table)}
        if table == f.TEAMS:
            used |= {r.get_int(ART_ID) for r in self.roster._records(f.JERSEYS)}
            for key in UNIFORM:
                pattern, order = teamart._pattern(teamart.ALL[key])
                used |= {have[order.index(1)] for have in self.game.numbers(pattern)}
        for file in (file for _, files in parts.values() for file in files):
            for _, place in self.game.places:
                used |= {n for n, in self.game._numbers(place, file.path, (file.ending,))}
        most = (1 << min(self.teams._bits(table)[code], 15)) - 1
        return next((n for n in range(1, most) if n not in used), None)

    # ── Jerseys ────────────────────────────────────────────────────────────

    @staticmethod
    def _key(r):
        return tuple(r.get_int(code) for code in (CUT, ART_ID, VARIANT))

    def _moves(self):
        """{row of a jersey of the source: Move}. Only numbers of the target's own jerseys are used again. Those of other
        teams' jerseys, of jerseys in storage and of any others that the mod has files for are never taken."""
        self.have = {self._key(r) for _, r in self.teams._own_jerseys(self.target)}
        theirs = self.teams._own_jerseys(self.source)
        if not self.art or self.art["to"] is None or self.teams._storage() in (self.source, self.target):
            return {}
        art = self.art["to"]
        taken = {self._key(r) for r in self.roster._records(f.JERSEYS) if r.get_int("mCXg") != self.target}
        for key in UNIFORM:
            pattern, order = teamart._pattern(teamart.ALL[key])
            files = {tuple(have[order.index(i)] for i in range(3)) for kind, place in self.game.places if kind == "mod"
                     for have in self.game._numbers(place, pattern, (BIG if pattern.startswith("fe/") else TEXTURE,))}
            taken |= files if self.keep else files - self.have
        if self.keep:
            taken |= self.have
        moves = {}
        # Those that keep their variant go first, so that no other one gets it.
        waiting = []
        for row, r in theirs:
            cut, was, variant = self._key(r)
            to = (cut, art, variant)
            if (cut, was, variant) in self.have:
                moves[row] = Move((cut, was, variant), (cut, was, variant))  # both teams have this very jersey
            elif to in taken:
                waiting.append((row, r))
            else:
                taken.add(to)
                moves[row] = Move((cut, was, variant), to)
        for row, r in waiting:
            cut, was, _ = self._key(r)
            to = next(((cut, art, n) for n in range(MOST_VARIANT + 1) if (cut, art, n) not in taken and (cut, art, n) not in self.have), None)
            if to:
                taken.add(to)
                moves[row] = Move((cut, was, r.get_int(VARIANT)), to)
        return {row: moves[row] for row, _ in theirs if row in moves}

    # ── What there is ──────────────────────────────────────────────────────

    def _found(self, files, number):
        return [file for file in files if self.game._file(file.path.format(number), (file.ending,))]

    def plan(self):
        """[{"title", "note", "items"}]. An item with `ready` false can't be copied, and `on` is whether it's ticked at first."""
        return [group for group in (self._team_group(), self._jersey_group(), self._color_group(), self._arena_group()) if group]

    def _file_items(self, parts, number, busy=False):
        items = []
        for key, (title, files) in parts.items():
            found = self._found(files, number["from"]) if number else []
            same = number and number["from"] == number["now"]
            about = ("Your game files don't have these." if not found else f"Both use the same files now. Copying gives this {self.what} its own."
                     if same else "")
            ready = bool(found) and number["to"] is not None
            if key == "crowd" and ready and number["to"] >= teamart.OWN_CROWDS:
                about = f"The game only uses these for art IDs 0 to {teamart.OWN_CROWDS - 1}, and this team has {number['to']}. {about}".strip()
            if key in WITH_BUILDING and number:
                about, ready = self._named(key, files, found, number, about), ready and len(found) == len(files)
            items.append({"key": key, "title": title, "about": about, "ready": ready,
                          "on": ready and not same and not busy, "files": len(found),
                          "with": "building" if key in WITH_BUILDING else None})
        return items

    def _named(self, key, files, found, number, about):
        """Names the files, so that it's clear which ones a building gets, and which ones are missing."""
        def names(some, of):
            return " and ".join(file.path.rpartition("/")[2].format(of) + file.ending for file in some)
        missing = [file for file in files if file not in found]
        if missing:
            advice = "" if self.game.roots.get("original") else " Choose the original game's folder under Game files, as it may have them."
            both = ", and the game needs both files" if len(files) > 1 else ""
            return f"Your game files don't have {names(missing, number['from'])}{both}. Without this, {WITH_BUILDING[key]}.{advice}"
        inside = ", and so are the names inside" if files[0].ending == TEXTURE else ""
        renamed = f"{names(files, number['from'])}, renamed to {names(files, number['to'])}{inside}."
        return " ".join(filter(None, [renamed if number["from"] != number["to"] else "", about]))

    def _number_items(self, table):
        items, (theirs, mine) = [], self.of[table]
        for key, (title, which, code) in NUMBERS.items():
            if which != table or theirs is None or mine is None or theirs is mine or mine.get_int(code) is None:
                continue
            new, old = theirs.get_int(code), mine.get_int(code)
            items.append({"key": key, "title": title, "about": f"Both use {new}." if new == old else f"Uses {new} too, in place of {old}.",
                          "ready": new != old, "on": new != old})
        return items

    def _team_group(self):
        art, note = self.art, ""
        if art and art["others"]:
            note = (f"{_list(art['others'])} {'has' if len(art['others']) == 1 else 'have'} art ID {art['now']} too, so this team gets "
                    f"one of its own, {art['to']}, and they stay as they are.")
        return {"title": "Logos and home ice", "note": note,
                "items": [*self._file_items(ART_PARTS, art), *self._number_items(f.TEAMS)]}

    def _jersey_group(self):
        items, called = [], f.JERSEY_CALLED
        rows = dict(self.teams._own_jerseys(self.source))
        names = self.game.jersey_names(["_".join(map(str, move.source)) for move in self.moves.values()])
        for row, move in self.moves.items():
            key = "_".join(map(str, move.source))
            name = names.get(key) if rows[row].get_int("UuZg") == f.OWN_NAME else called.get(rows[row].get_int("UuZg"))
            missing = [teamart.ALL[slot].title.lower() for slot in UNIFORM if not self._uniform_file(slot, move.source)]
            about = f"Replaces jersey_{'_'.join(map(str, move.target))}." if move.target in self.have else f"New, as jersey_{'_'.join(map(str, move.target))}."
            if len(missing) == len(UNIFORM):
                about = "Your game files don't have this jersey."
            elif missing:
                about += f" Your game files have no {_list(missing, 5)} for it."
            ready = len(missing) < len(UNIFORM) and move.source != move.target
            if move.source == move.target:
                about = "Both teams have this very jersey."
            items.append({"key": f"jersey:{row}", "title": name or "No name", "about": about, "jersey": key, "ready": ready, "on": ready})
        return {"title": "Jerseys", "note": "Each with its pants, socks, helmet logo, numbers, name map and menu picture.",
                "items": items} if items else None

    def _uniform_file(self, slot, numbers):
        return self.game.texture_file(teamart.ALL[slot].path.format(*numbers))

    def _color_group(self):
        items = []
        for kind, title in (("gloves", "Glove colors"), ("helmet", "Helmet colors")):
            there = bool(self.teams._gear_rows(self.source, kind))
            items.append({"key": kind, "title": title, "about": "The default, and those of the jerseys you copy." if there
                          else "That team has none.", "ready": there, "on": there})
        items.append({"key": "masks", "title": "Goalie masks", "about": "Which paint its starter and backup wear in each style.", "ready": True, "on": True})
        items.append({"key": "colors", "title": "Team colors", "about": "", "ready": True, "on": True})
        return {"title": "Equipment and colors", "note": "", "items": items}

    def _arena_group(self):
        theirs, mine = self.of[f.ARENAS]
        if theirs is None or mine is None:
            return {"title": "Arena", "note": "One of these teams has no arena.", "items": []}
        title, name = "Arena", self.names[f.ARENAS].get(mine.get_int("vfEq"), "")
        if theirs is mine:
            return {"title": title, "note": f"Both play in the same arena, {name}. To change it for one team only, choose another "
                                            "arena for this team on Team Data first.", "items": []}
        tenants = [self.names[f.TEAMS][r.get_int("vfEq")] for r in self.roster._records(f.TEAMS)
                   if r.get_int("buDa") == mine.get_int("vfEq") and r.get_int("vfEq") != self.target]
        notes = [f"From {self.names[f.ARENAS].get(theirs.get_int('vfEq'), 'their arena')} to {name}."]
        if self.arena and self.arena["others"]:
            notes.append(f"{_list(self.arena['others'])} {'has' if len(self.arena['others']) == 1 else 'have'} its building too, so it gets "
                         f"a number of its own, {self.arena['to']}, and the others stay as they are.")
        if tenants:
            notes.append(f"{_list(tenants)} {'plays' if len(tenants) == 1 else 'play'} there too, and would see the change.")
        items = [*self._file_items(ARENA_PARTS, self.arena), *self._number_items(f.ARENAS)]
        for item in items:
            item["on"] = item["on"] and not tenants
        return {"title": title, "note": " ".join(notes), "items": items}

    # ── Copying ────────────────────────────────────────────────────────────

    def copy(self, keys):
        """Copies the chosen items. The files are written right away, and the roster is only changed, not saved.
        Everything is read and checked first, so that nothing is written if any of it can't be done.
        Returns {"files": how many, "replaced": how many of them the mod had, "notes"}."""
        keys = self._chosen(keys)
        moves = {row: move for row, move in self.moves.items() if f"jersey:{row}" in keys}
        writes = [*self._part_files(ART_PARTS, self.art, keys), *self._part_files(ARENA_PARTS, self.arena, keys),
                  *(write for move in moves.values() for write in self._jersey_files(move))]
        self._check_room(moves)
        gear = {kind: self._gear(kind, moves) for kind in f.TEAM_GEAR_KINDS if kind in keys}
        self._check_gear(gear)
        ready = self._prepare(writes)
        replaced = sum(self._write(path, ending, data) for path, ending, data in ready)

        notes = self._list_jerseys(moves)
        for kind, sets in gear.items():
            self._store_gear(kind, *sets)
        self._store_numbers(keys)
        self.roster.renewed_teams()
        return {"files": len(ready), "replaced": replaced, "notes": notes}

    def _chosen(self, keys):
        """The keys as a set, if all of them can be copied."""
        ready = {item["key"] for group in self.plan() for item in group["items"] if item["ready"]}
        keys = set(keys)
        if not keys or not keys <= ready:
            raise EditError("Some of that can't be copied any more. Close this and open it again." if keys else "Choose what to copy.")
        return keys

    def _prepare(self, writes):
        """Reads the files of `_part_files` and the like, and returns [(path, ending, data)] for `_write`."""
        if writes and not self.game.roots.get("mod"):
            raise FolderError(self.game.problems.get("mod") or "Choose the folder with your mod files first, under Game files.")
        return [(path, ending, self._read(path_from, ending, change)) for path_from, path, ending, change in writes]

    def _part_files(self, parts, number, keys):
        """[(path to copy from, path, ending, change)]. A team or arena that gets a new number keeps what isn't copied."""
        chosen = [key for key in parts if key in keys]
        if not chosen:
            return []
        found = []
        for key, (_, files) in parts.items():
            start = number["from"] if key in chosen else number["now"]
            if start == number["to"]:
                continue
            for file in self._found(files, start):
                found.append((file.path.format(start), file.path.format(number["to"]), file.ending,
                              lambda data, file=file: _renumbered(file, data, number["to"])))
        return found

    def _jersey_files(self, move):
        found = []
        for key in UNIFORM:
            slot = teamart.ALL[key]
            if self._uniform_file(key, move.source):
                path = slot.path.format(*move.source)
                found.append((path, slot.path.format(*move.target), BIG if path.startswith("fe/") else TEXTURE,
                              lambda data, slot=slot: teamart._renumbered(slot, data, move.target)))
        return found

    def _read(self, path, ending, change):
        name = "/".join(path.split("/")[-2:]) + ending
        data = self.game.bytes_of(self.game._file(path, (ending,)))
        try:
            if data:
                return change(data)
        except ImageError as ex:
            raise EditError(f"{name} can't be copied, because it's damaged or of a kind this editor doesn't know. Nothing was changed.") from ex
        raise EditError(f"{name} couldn't be read, so nothing was changed.")

    def _write(self, path, ending, data):
        """Whether the mod had the file."""
        if ending in (BIG, TEXTURE):
            return self.game.write_texture(path, lambda old: data)[1]
        file = self.game._file(path, (ending,), "mod")
        loose = file and isinstance(file[0], _Loose)
        masks.write(file[0].list(file[1])[file[2]] if loose else str(self.game.roots["mod"] / (path + ending)), data, backup=True)
        return bool(loose)

    # ── The roster ─────────────────────────────────────────────────────────

    def _check_room(self, moves):
        new = [move for move in moves.values() if move.target not in self.have]
        if len(self.have) + len(new) > MOST_JERSEYS:
            raise EditError(f"A team can have {MOST_JERSEYS} jerseys at most. Choose fewer.")
        table = self.roster.db.get_table(f.JERSEYS)
        if table and len(table.records) + len(new) > table.max_records:
            raise EditError(f"The roster has room for {table.max_records} jerseys, which isn't enough for these. Choose fewer.")

    def _list_jerseys(self, moves):
        """Puts the jerseys in the target's list, or brings those that are there up to date."""
        teams, notes, names = self.teams, [], {}
        theirs = dict(teams._own_jerseys(self.source))
        spelled = self.game.jersey_names(["_".join(map(str, move.source)) for move in moves.values()])
        values = {row: [(code, theirs[row].get_int(code)) for code in (*COPIED, "yFSM") if theirs[row].get_int(code) is not None] for row in moves}
        for row, move in moves.items():
            if move.target not in self.have:
                teams.add_jersey(self.target, *move.target)
            mine = next(r for _, r in teams._own_jerseys(self.target) if self._key(r) == move.target)
            stored = dict(values[row])
            if stored.get("yFSM"):  # a team has one default jersey of each name
                for _, r in teams._own_jerseys(self.target):
                    if r is not mine and r.get_int("yFSM") and r.get_int("UuZg") == stored.get("UuZg"):
                        teams._write(r, [("yFSM", 0)])
            teams._write(mine, values[row])
            name = spelled.get("_".join(map(str, move.source)))
            if stored.get("UuZg") == f.OWN_NAME and name:
                names[JERSEY_KEY.format(*move.target).upper()] = name
        if names:
            try:
                self.game.editable_loc().edit(names)
            except (FolderError, EditError) as ex:
                notes.append(f"The names of the jerseys weren't copied: {ex}")
        return notes

    def _gear(self, kind, moves):
        """(rows of the target to replace, [values of the new rows])"""
        moves = [*moves.values(), *(move for move in self.moves.values() if move.source == move.target)]
        pairs = {(move.source[0], move.source[2]): (move.target[0], move.target[2]) for move in moves}
        fresh, seen, columns = [], set(), None
        for _, r in self.teams._gear_rows(self.source, kind):
            columns = columns or [x.name for x in r.fields if x.name not in ("vfEq", "dXSB", "FccT")]
            variant, era = r.get_int("FccT"), r.get_int("VhbR")
            goals = {0} if not variant else {to[1] + 1 for (cut, was), to in pairs.items() if was + 1 == variant and era in (0, cut + 1)}
            for goal in sorted(goals):
                values = {code: r.get_int(code) for code in columns}
                # The first of several for the same thing is the one that counts.
                if (goal, era, values["TKWL"]) not in seen:
                    seen.add((goal, era, values["TKWL"]))
                    fresh.append({**values, "FccT": goal, "dXSB": self.target + 1})
        cuts = {}
        for cut, variant in pairs.values():
            cuts.setdefault(variant + 1, set()).add(cut + 1)
        old = [r for _, r in self.teams._gear_rows(self.target, kind) if not r.get_int("FccT")
               or r.get_int("FccT") in cuts and r.get_int("VhbR") in {0, *cuts[r.get_int("FccT")]}]
        return old, fresh

    def _check_gear(self, gear):
        table = self.roster.db.get_table(f.TEAM_GEAR)
        if gear:
            room = table.max_records - len(table.records) + sum(r.get_int("jJpM") == 0 for r in table.records)
            if room < sum(len(fresh) - len(old) for old, fresh in gear.values()):
                raise EditError("The roster has no room for more equipment colors.")

    def _store_gear(self, kind, old, fresh):
        table, db = self.roster.db.get_table(f.TEAM_GEAR), self.roster.db
        for r in old:
            self.teams._write(r, [(x.name, 0) for x in r.fields if x.name != "vfEq"] + [("dXSB", NO_TEAM)])
        spare = [r for r in table.records if r.get_int("jJpM") == 0]
        while len(spare) < len(fresh):
            r = db.new_record(table)
            r.set("vfEq", str(max((x.get_int("vfEq") or 0 for x in table.records), default=-1) + 1))
            db.replace_records(table, [*table.records, r])
            spare.append(r)
        for r, values in zip(spare, fresh):
            self.teams._write(r, values.items())

    def _store_numbers(self, keys):
        for table in (f.TEAMS, f.ARENAS):
            theirs, mine = self.of[table]
            writes = [(code, theirs.get_int(code)) for key, (_, which, code) in NUMBERS.items() if which == table and key in keys]
            if table == f.TEAMS:
                if self.art and keys & set(ART_PARTS):
                    writes.append(("lOnr", self.art["to"]))
                codes = [*(field.code for key, field in FIELDS.items() if key.startswith("mask:") and "masks" in keys),
                         *(code for codes in COLORS.values() for code in codes if "colors" in keys)]
                writes += [(code, theirs.get_int(code)) for code in codes if theirs.get_int(code) is not None]
            elif self.arena and keys & set(ARENA_PARTS):
                writes.append(("hDRl", self.arena["to"]))
            if mine is not None:
                self.teams._write(mine, writes)


class ArenaCopier(Copier):
    """One copy from the arena `source` to the arena `target`, whoever plays there."""

    what = "arena"

    def __init__(self, roster, game, source, target):
        self.roster, self.game, self.teams = roster, game, roster.team_data
        if source == target:
            raise EditError("Choose another arena to copy from.")
        by_id = {r.get_int("vfEq"): r for r in roster._records(f.ARENAS)}
        if source not in by_id or target not in by_id:
            raise EditError("That arena isn't in this roster.")
        self.of = {f.TEAMS: [None, None], f.ARENAS: [by_id[source], by_id[target]]}
        self.names = {f.ARENAS: {a["id"]: a["name"] for a in roster.arenas}}
        self.source, self.target, self.art = source, target, None
        self.arena = self._number(f.ARENAS, "hDRl", ARENA_PARTS)

    def plan(self):
        arena, notes = self.arena, []
        if arena and arena["others"]:
            notes.append(f"{_list(arena['others'])} {'has' if len(arena['others']) == 1 else 'have'} Arena Art ID {arena['now']} too, so this "
                         + (f"arena gets one of its own, {arena['to']}, and they stay as they are." if arena["to"] is not None
                            else "arena needs one of its own, but none is left."))
        groups = {"Arena": self._file_items(ARENA_PARTS, arena) + self._number_items(f.ARENAS), "Sound": []}
        for key, (group, title, codes) in ARENA_VALUES.items():
            theirs, mine = ([r.get_int(code) for code in codes if r.get_int(code) is not None] for r in self.of[f.ARENAS])
            if mine:
                about = "Both have the same." if theirs == mine else f"{theirs[0]}, in place of {mine[0]}." if len(mine) == 1 else ""
                groups[group].append({"key": key, "title": title, "about": about, "ready": theirs != mine, "on": theirs != mine})
        return [{"title": title, "note": " ".join(notes) if title == "Arena" else "", "items": items}
                for title, items in groups.items() if items]

    def copy(self, keys):
        """Like that of a team."""
        keys = self._chosen(keys)
        ready = self._prepare(self._part_files(ARENA_PARTS, self.arena, keys))
        replaced = sum(self._write(path, ending, data) for path, ending, data in ready)
        self._store_numbers(keys)
        theirs, mine = self.of[f.ARENAS]
        self.teams._write(mine, [(code, theirs.get_int(code)) for key, (_, _, codes) in ARENA_VALUES.items() if key in keys
                                 for code in codes if theirs.get_int(code) is not None])
        self.roster.renewed_arenas()
        return {"files": len(ready), "replaced": replaced, "notes": []}
