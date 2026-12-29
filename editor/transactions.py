"""Moves players between teams and free agency, and takes moves back.

A player has a row in Rosters And Lines for their club and for each national or all-star team they're on. Only the
club's row moves. A free agent has a row in Free Agents, and a player with no club can still be on a national team."""

from itertools import count

from . import fields as f
from . import lines
from .player_form import EditError

NOT_CLUBS = (35, 38)  # Teams.iIBl of the special teams and the national teams
LAST_NHL_TEAM = 29    # these teams also hold a player's rights and contract
TOP_NUMBER = 99
KEPT = 50             # how many moves can be taken back

# What the free agents in the game's own rosters have in Player Bios: no rights, contract or extension.
# The last salary stays, as it does for some of them.
NO_CONTRACT = {"dbBW": 0, "GowQ": 0, "IhDG": 0, "tmHg": 0, "KlrI": 0, "vRzI": 0, "Jodx": 0}


class Transactions:
    def __init__(self, roster):
        self.roster = roster
        self.done = []

    # ── What the page needs ────────────────────────────────────────────────

    def clubs(self):
        return {t["id"] for t in self.roster.teams if t["group"] not in NOT_CLUBS}

    def club_of(self, pid):
        """The team in the player's bio, unless that is a national team."""
        team = (self.roster.find(pid).get_int("dXSB") or 0) - 1
        return team if team in self.clubs() else None

    def state(self):
        clubs = self.clubs()
        return {
            "clubs": sorted(clubs),
            "freeAgents": sorted(p["id"] for p in self.roster.players
                                 if self.roster.is_free(p["id"]) and p["team"] not in clubs),
            "log": [{"moves": entry["moves"], "notes": entry["notes"]} for entry in reversed(self.done)],
        }

    # ── Making moves ───────────────────────────────────────────────────────

    def make(self, moves):
        """Moves players: [{"player", "from", "to"}], where no team is free agency. If any is refused, none are made."""
        roster, notes = self.roster, []
        places = roster.places()
        indexes = roster.indexes()
        moves = self._checked(moves, places, indexes)
        before = self._tables()
        used = {r.get_int("toWX") for r in roster.db.get_table(f.ROSTERS).records}
        keys = (n for n in count() if n not in used)  # every row has a number of its own
        rows = {move["player"]: self._leave(move, places, indexes, keys, notes) for move in moves}
        self._arrive(moves, rows, notes)
        bios = [write for move in moves for write in self._bio_writes(move, rows[move["player"]])]
        for record, code, _, new in bios:
            record.set(code, str(new))
        for team in sorted({team for move in moves for team in (move["from"], move["to"])} - {None}):
            roster.fill_lines(team)
        self._update(moves)
        self.done = [*self.done, {
            "moves": [{**move, "name": roster.full_name(move["player"])} for move in moves],
            "notes": notes, "before": before, "after": self._tables(), "bios": bios}][-KEPT:]

    def undo(self):
        """Takes back the last move, along with the lines it changed."""
        if not self.done:
            raise EditError("There is nothing to undo.")
        entry = self.done[-1]
        if self._tables() != entry["after"] or any(record.get_int(code) != new for record, code, _, new in entry["bios"]):
            raise EditError("Lines, numbers or contracts were changed after this move, so it can't be undone. "
                            "Move the players back instead.")
        db = self.roster.db
        for name, rows in entry["before"].items():
            table = db.get_table(name)
            records = [db.new_record(table) for _ in rows]
            for record, raw in zip(records, rows):
                record.raw = bytearray(raw)
            db.replace_records(table, records)
        for record, code, old, _ in entry["bios"]:
            record.set(code, str(old))
        self.done.pop()
        self._update(entry["moves"])

    def _checked(self, moves, places, indexes):
        roster, clubs, found = self.roster, self.clubs(), []
        if not isinstance(moves, list) or not moves:
            raise EditError("Choose the players to move.")
        for move in moves:
            pid, start, end = move["player"], move["from"], move["to"]
            name = roster.full_name(pid)
            if start == end:
                raise EditError(f"{name} is already there.")
            if any(team is not None and team not in clubs for team in (start, end)):
                raise EditError("Players can only be moved between clubs and free agency.")
            if start is None and self.club_of(pid) is not None:
                raise EditError(f"{name} isn't a free agent.")
            if start is not None and (pid, start) not in places:
                raise EditError(f"{name} isn't on that team.")
            if end is not None and (pid, end) in places:
                raise EditError(f"{name} is already on that team.")
            if pid not in indexes:
                raise EditError(f"{name} isn't in the roster's player index, so no team can have them.")
            found.append({"player": pid, "from": start, "to": end})
        if len({move["player"] for move in found}) < len(found):
            raise EditError("A player can only move once at a time.")
        return found

    def _leave(self, move, places, indexes, keys, notes):
        """Takes the player off their club or the free agents. Returns their row."""
        roster, pid = self.roster, move["player"]
        table, free = roster.db.get_table(f.ROSTERS), roster.db.get_table(f.FREE_AGENTS)
        index = indexes[pid]
        roster.db.replace_records(free, [r for r in free.records if r.get_int("XSWT") != index])
        if move["from"] is None:
            row = roster.db.new_record(table)
            for code, value in {"XSWT": index, "toWX": next(keys), "QgFs": roster.style_of(pid),
                                "sVRt": roster.find(pid).get_int("sVRt")}.items():
                row.set(code, str(value or 0))
            return row
        row = places[pid, move["from"]]
        roster.db.replace_records(table, [r for r in table.records if r is not row])
        letter = f.CAPTAINCY.get(row.get_int("mCcl"))
        if letter:
            team = next(t["name"] for t in roster.teams if t["id"] == move["from"])
            notes.append(f"{roster.full_name(pid)} wore the {letter} for {team}.")
        row.set("mCcl", "0")
        lines.clear(row)
        return row

    def _arrive(self, moves, rows, notes):
        """Puts players on their new teams, or among the free agents, in the order the moves have."""
        roster = self.roster
        db, table = roster.db, roster.db.get_table(f.ROSTERS)
        for move in moves:
            pid, team, row = move["player"], move["to"], rows[move["player"]]
            if team is None:
                if self.club_of(pid) not in (move["from"], None):
                    continue  # they still have another club
                free = db.get_table(f.FREE_AGENTS)
                agent = db.new_record(free)
                agent.set("XSWT", row.get("XSWT"))
                db.replace_records(free, [*free.records, agent])
                continue
            taken = {r.get_int("sVRt") for r in table.records if r.get_int("dXSB") == team}
            number = row.get_int("sVRt")
            if number in taken:
                lowest = 1 if roster.is_goalie(pid) else 2  # skaters hardly ever wear 1
                new = min((n for n in range(lowest, TOP_NUMBER + 1) if n not in taken),
                          key=lambda n: (abs(n - number), n), default=number)
                notes.append(f"{roster.full_name(pid)} wears {new} now, because {number} was taken.")
                row.set("sVRt", str(new))
            row.set("dXSB", str(team))
            # The game keeps the rows of a team together.
            last = max((i for i, r in enumerate(table.records) if r.get_int("dXSB") == team), default=len(table.records) - 1)
            db.replace_records(table, [*table.records[:last + 1], row, *table.records[last + 1:]])

    def _bio_writes(self, move, row):
        """[(record, code, old, new)] for the player's bio."""
        bio, end = self.roster.find(move["player"]), move["to"]
        if move["from"] is not None and self.club_of(move["player"]) not in (move["from"], None):
            return []  # their bio is about another club
        values = {"dXSB": 0 if end is None else end + 1}
        if end is None:
            values.update(NO_CONTRACT)
        else:
            values["sVRt"] = row.get_int("sVRt")
            if end <= LAST_NHL_TEAM:
                values.update({"dbBW": end + 1, "GowQ": 1, "IhDG": max(1, bio.get_int("IhDG") or 0)})
        return [(bio, code, old, new) for code, new in values.items()
                if (old := bio.get_int(code)) is not None and old != new]

    # ── Keeping up ─────────────────────────────────────────────────────────

    def _tables(self):
        return {name: [bytes(r.raw) for r in self.roster.db.get_table(name).records] for name in (f.ROSTERS, f.FREE_AGENTS)}

    def _update(self, moves):
        self.roster.db.dirty = True
        self.roster.moved({move["player"] for move in moves})
