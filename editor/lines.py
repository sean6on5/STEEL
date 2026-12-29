"""A team's lines. Each row of Rosters And Lines has a flag for every spot, and one for whether the player is dressed."""

from .player_form import EditError

DRESSED = "hSZj"
SKATERS, GOALIES = 18, 2  # how many the game's own teams dress
FORWARDS, DEFENSE = 12, 6


def _unit(name, short, *slots):
    # In `short`, # is the number of the spot.
    return {"name": name, "short": short, "slots": [{"code": code, "label": label} for code, label in slots]}


def _five(name, short, lw, c, rw, ld, rd):
    return _unit(name, short, (lw, "LW"), (c, "C"), (rw, "RW"), (ld, "LD"), (rd, "RD"))


def _four(name, short, lw, c, ld, rd):
    return _unit(name, short, (lw, "LW"), (c, "C"), (ld, "LD"), (rd, "RD"))


# The codes are from the roster XML, except that it calls kkGF a second "PP4-2 RD". It's the one PK4-2 lacks, and
# in the game's teams the players there kill penalties.
GROUPS = [
    {"name": "Even strength", "units": [
        _unit("Line 1", "L1", ("XvAa", "LW"), ("PKtc", "C"), ("vifp", "RW")),
        _unit("Line 2", "L2", ("ZhGP", "LW"), ("EfuP", "C"), ("xsdA", "RW")),
        _unit("Line 3", "L3", ("YTkI", "LW"), ("NELC", "C"), ("wGbT", "RW")),
        _unit("Line 4", "L4", ("VUOp", "LW"), ("CRxl", "C"), ("Bhxm", "RW")),
        _unit("Pair 1", "D1", ("rNpo", "LD"), ("bASb", "RD")),
        _unit("Pair 2", "D2", ("tDvB", "LD"), ("dOQO", "RD")),
        _unit("Pair 3", "D3", ("spxS", "LD"), ("ccmJ", "RD")),
        _unit("Goalies", "G#", ("fGPW", "Starter"), ("yzmI", "Backup")),
    ]},
    {"name": "Power play", "units": [
        _five("5 skaters, unit 1", "PP1", "tfXi", "BHsO", "RqIt", "NFKs", "xQxj"),
        _five("5 skaters, unit 2", "PP2", "rxlP", "WOnB", "PkyM", "LLYN", "vynO"),
        _four("4 skaters, unit 1", "4PP1", "bkMF", "WkPp", "zWBX", "XLGE"),
        _four("4 skaters, unit 2", "4PP2", "dauA", "BNoy", "BIja", "ZVcB"),
    ]},
    {"name": "Penalty kill", "units": [
        _four("4 skaters, unit 1", "PK1", "KVWB", "NgRa", "injb", "iaAA"),
        _four("4 skaters, unit 2", "PK2", "MLME", "mxmt", "kZZW", "kkGF"),
        _unit("3 skaters, unit 1", "3PK1", ("EDNb", "C"), ("MTrr", "LD"), ("wGQk", "RD")),
        _unit("3 skaters, unit 2", "3PK2", ("PKOo", "C"), ("KFtG", "LD"), ("uQSV", "RD")),
    ]},
    {"name": "Overtime and shootout", "units": [
        _four("Overtime, unit 1", "OT1", "ueNR", "rGnk", "OcAz", "qRHQ"),
        _four("Overtime, unit 2", "OT2", "wQvg", "gnQz", "QSii", "sfdh"),
        _four("Overtime, unit 3", "OT3", "xCxX", "pwhK", "REIF", "ttbW"),
        _unit("Shootout", "SO#", ("RMUX", "1"), ("UVxp", "2"), ("vOBv", "3"), ("JykA", "4"), ("SxAu", "5")),
        _unit("Extra attackers", "EX#", ("ycNs", "1"), ("zlku", "2")),
    ]},
]
UNITS = [unit for group in GROUPS for unit in group["units"]]
UNIT_OF = {slot["code"]: unit for unit in UNITS for slot in unit["slots"]}
LABELS = {slot["code"]: slot["label"] for unit in UNITS for slot in unit["slots"]}
GOALIE_SPOTS = {"fGPW", "yzmI"}


def layout(codes):
    """The groups, without the spots a file doesn't have."""
    def kept(unit):
        return {**unit, "slots": [slot for slot in unit["slots"] if slot["code"] in codes]}
    groups = [{**group, "units": [unit for unit in map(kept, group["units"]) if unit["slots"]]} for group in GROUPS]
    return [group for group in groups if group["units"]]


def clear(row):
    """Takes a player out of every spot and scratches them, such as when they leave the team."""
    for code in (*UNIT_OF, DRESSED):
        row.set(code, "0")


class Lines:
    """The lines of one team. `rows` is [(record, player)], with players as the roster lists them."""

    def __init__(self, rows, codes):
        self.rows = rows
        self.codes = [code for code in UNIT_OF if code in codes]
        self.players = {player["id"]: player for _, player in rows}
        self.dressed = {player["id"] for row, player in rows if row.get_int(DRESSED)}
        self.spots = {code: next((player["id"] for row, player in rows if row.get_int(code)), None)
                      for code in self.codes}

    def describe(self):
        return {"spots": self.spots, "dressed": sorted(self.dressed), "players": list(self.players)}

    def store(self):
        """Writes the lines into the rows. Returns whether anything changed."""
        changed = False
        for code, wanted in [*((code, {pid}) for code, pid in self.spots.items()), (DRESSED, self.dressed)]:
            seen = set()  # some rosters list a player twice, and one of the rows has the flag
            for row, player in sorted(self.rows, key=lambda pair: not pair[0].get_int(code)):
                pid = player["id"]
                on = pid in wanted and pid not in seen
                seen.add(pid)
                if bool(row.get_int(code)) != on:
                    row.set(code, str(int(on)))
                    changed = True
        return changed

    def _is_goalie(self, pid):
        return self.players[pid]["pos"] == "G"

    def _count(self, goalie):
        return sum(self._is_goalie(pid) == goalie for pid in self.dressed)

    def put(self, spots):
        """Changes who is in some spots, {code: player or None}. Someone who already has another spot in the same
        unit trades places with whoever was there."""
        for code, pid in spots.items():
            if code not in self.spots:
                raise EditError("This roster doesn't have that spot.")
            if pid is None:
                continue
            if type(pid) is not int or pid not in self.players:
                raise EditError("That player isn't on this team.")
            if self._is_goalie(pid) != (code in GOALIE_SPOTS):
                raise EditError("Only a goalie can go there." if code in GOALIE_SPOTS else "A goalie can't go there.")
        before = dict(self.spots)
        self.spots.update(spots)
        for code, pid in spots.items():
            for other in UNIT_OF[code]["slots"]:
                other = other["code"]
                if pid is None or other == code or self.spots.get(other) != pid:
                    continue
                if other in spots:
                    raise EditError("A player can't have two spots in the same unit.")
                self.spots[other] = before[code]
        placed = {pid for pid in self.spots.values() if pid is not None}
        self.dressed |= placed
        # Whoever lost their last spot sits out if there is one too many.
        for pid in dict.fromkeys(before[code] for code in spots):
            if pid is not None and pid not in placed:
                goalie = self._is_goalie(pid)
                if self._count(goalie) > (GOALIES if goalie else SKATERS):
                    self.dressed.discard(pid)

    def dress(self, pid, dressed):
        if pid not in self.players:
            raise EditError("That player isn't on this team.")
        if dressed:
            self.dressed.add(pid)
            return
        self.dressed.discard(pid)
        self.spots = {code: None if there == pid else there for code, there in self.spots.items()}

    def fill(self, start_over=False):
        """Puts the best players that fit in the empty spots, or makes all the lines again."""
        if start_over:
            self.dressed = set()
            self.spots = dict.fromkeys(self.spots)
        self._dress_best()
        for group in GROUPS:
            for unit in group["units"]:
                # Nobody plays on two units of the same size in a group, such as two power plays, unless they run out.
                same_kind = [u for u in group["units"] if len(u["slots"]) == len(unit["slots"])]
                for slot in sorted(unit["slots"], key=lambda s: s["label"] != "C"):  # centers are the hardest to replace
                    if self.spots.get(slot["code"], 0) is None:
                        self.spots[slot["code"]] = self._best(slot, unit, same_kind)

    def _dress_best(self):
        def best(fits):
            out = [pid for pid in self.players if pid not in self.dressed and fits(self.players[pid]["pos"])]
            return sorted(out, key=lambda pid: -(self.players[pid]["overall"] or 0))
        def have(positions):
            return sum(self.players[pid]["pos"] in positions for pid in self.dressed)
        self.dressed.update(best(lambda pos: pos == "G")[:max(0, GOALIES - self._count(True))])
        for positions, wanted in ((("C", "LW", "RW"), FORWARDS), (("D",), DEFENSE), (("C", "LW", "RW", "D"), SKATERS)):
            room = min(wanted - have(positions), SKATERS - self._count(False))
            self.dressed.update(best(lambda pos: pos in positions)[:max(0, room)])

    def _best(self, slot, unit, same_kind):
        goalie = slot["code"] in GOALIE_SPOTS
        here = {self.spots.get(s["code"]) for s in unit["slots"]}
        busy = {self.spots.get(s["code"]) for u in same_kind for s in u["slots"]}
        def score(pid):
            player = self.players[pid]
            return (player["overall"] or 0) - _misfit(player, slot["label"]) - (40 if pid in busy else 0)
        able = [pid for pid in self.players
                if pid in self.dressed and pid not in here and self._is_goalie(pid) == goalie]
        return max(able, key=score, default=None)


def _misfit(player, label):
    """How many points of overall it costs to play someone in a spot that isn't theirs."""
    pos = player["pos"]
    if label in ("LD", "RD"):
        return (0 if player["hand"] == label[0] else 1) if pos == "D" else 60
    if label in ("LW", "C", "RW"):
        if pos == "D":
            return 60
        return 0 if pos == label else 3 if "C" not in (pos, label) else 4 if pos == "C" else 6
    return 15 if pos == "D" else 0  # shootout and extra attackers
