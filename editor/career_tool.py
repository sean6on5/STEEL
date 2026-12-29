"""The Career Stat Update Tool: finds everyone in the roster in the FHM data and
gives them the NHL seasons FHM has. Other leagues are left out."""

from collections import defaultdict
from difflib import SequenceMatcher

from .career import PHASES
from .fhm import fold, nhl_span
from .player_form import EditError

BRIEF = ("id", "first", "last", "born")
SIMILAR = 0.85  # how alike two names are, from 0 to 1


class Matcher:
    """Finds people with a career by name. Birth years aren't compared, because rosters
    move them to change how old a player is. The month and day settle who is who."""

    def __init__(self, people):
        self.by_name, self.by_day = defaultdict(list), defaultdict(list)
        for person in people:
            if person["gp"] + person["playoffs"]:
                role = bool(person["goalie"])
                self.by_name[person["key"], role].append(person)
                self.by_day[person["born"][5:], role].append(person)

    def find(self, player):
        """(the person or None, why it needs a look or "", how many have the name)"""
        name = fold(f"{player['first']} {player['last']}")
        role, day = player["pos"] == "G", (player["born"] or "")[5:]
        named = self.by_name.get((name, role), [])
        same_day = [person for person in named if day and person["born"][5:] == day]
        if len(named) == 1:
            return named[0], "" if same_day else "birthday", 1
        if named:
            return same_day[0] if len(same_day) == 1 else None, "several", len(named)
        close = [person for person in self.by_day.get((day, role), []) if self._similar(person, player, name)] if day else []
        return (close[0], "similar", 0) if len(close) == 1 else (None, "none", 0)

    @staticmethod
    def _similar(person, player, name):
        # Alex and Alexander, or two ways to spell the same name. Brothers and strangers with
        # the same last name are common, so the first name has to start the same way.
        return person["key"][:2] == name[:2] and (
            person["lastKey"] == fold(player["last"]) or SequenceMatcher(None, person["key"], name).ratio() >= SIMILAR)


def _brief(person, stats):
    return {**{key: person[key] for key in BRIEF}, **nhl_span(stats)}


def overview(roster, career, library):
    """Everyone in the roster with their match, and whether their stats already are what FHM has."""
    matcher = Matcher(library.people)
    found = [(player, *matcher.find(player)) for player in roster.players]
    stats = library.nhl_stats({person["id"] for _, person, _, _ in found if person})
    stored, names = career.everyone(), career.names()
    players = []
    for player, person, why, count in found:
        goalie = player["pos"] == "G"
        there = names.get(player["id"])
        nhl = person is not None and any(stats[person["id"]].values())
        same = nhl and all(
            stored[goalie, phase].get(player["id"], []) == career.stored_form(stats[person["id"]][phase], goalie, phase)
            for phase in PHASES)
        players.append({
            "player": player["id"], "why": why, "count": count, "same": same,
            "person": _brief(person, stats[person["id"]]) if nhl else None,
            "stored": any(player["id"] in rows for rows in stored.values()),
            "notNhl": person is not None and not nhl,  # only played in the AHL, so there is nothing to copy
            # The same ID can be someone else if the two files don't belong together.
            "otherName": there if there and fold(there) != fold(f"{player['first']} {player['last']}") else None,
        })
    return {"players": players, "stored": room(career)}


def room(career):
    """How many seasons are stored, and how many fit before the file has to grow."""
    return {f"{'goalie' if goalie else 'skater'} {phase}": {"now": len(table.records), "room": table.max_records}
            for (goalie, phase), table in career.tables.items()}


def update(roster, career, library, picks):
    """Replaces the career stats of the players in `picks`, {player ID: FHM person}, with their NHL seasons.
    Returns the numbers that were too big for the game."""
    if not isinstance(picks, dict) or not picks:
        raise EditError("Choose at least one player to update.")
    picks = {int(pid): int(number) for pid, number in picks.items()}
    roles = {person["id"]: bool(person["goalie"]) for person in library.people}
    stats = library.nhl_stats(set(picks.values()))
    careers, notes = {}, []
    for pid, number in picks.items():
        roster.find(pid)
        goalie = roster.is_goalie(pid)
        if number not in stats:
            raise EditError("That player isn't in the FHM data any more. Open the tool again.")
        if roles[number] != goalie:
            raise EditError(f"{roster.full_name(pid)} can't be matched. A goalie only fits a goalie, and a skater a skater.")
        if not any(stats[number].values()):
            raise EditError(f"The match for {roster.full_name(pid)} never played in the NHL.")
        careers[pid, goalie] = {}
        for phase in PHASES:
            careers[pid, goalie][phase], cut = career.fit(stats[number][phase], goalie, phase)
            notes += [f"{roster.full_name(pid)}, {note}" for note in cut]
    career.set_careers(careers)
    return notes


def clear(roster, career, players):
    """Deletes all career stats of the players given, whether stored as a skater's or a goalie's."""
    if not isinstance(players, list) or not players or not all(type(pid) is int for pid in players):
        raise EditError("Choose at least one player to clear.")
    for pid in players:
        roster.find(pid)
    career.set_careers({(pid, goalie): {phase: [] for phase in PHASES} for pid in players for goalie in (False, True)})
