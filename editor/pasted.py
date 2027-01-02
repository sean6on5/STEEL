"""Reads a table of season stats that someone copied from a web page, such as a player's page on Elite Prospects.

Nothing here visits a page. Sites like Elite Prospects don't let programs read theirs without a licence,
so the person copies the table of the player they're looking at."""

import re

from .career import PHASES, with_totals
from .fhm import fold
from .player_form import EditError

HEADINGS = {
    "season": "season", "year": "season", "team": "team", "league": "league", "lg": "league", "lge": "league",
    "gp": "gp", "g": "g", "a": "a", "pim": "pim", "pims": "pim", "+/-": "pm", "sog": "sog", "ppg": "ppg", "shg": "shg",
    "gwg": "gwg", "gaa": "gaa", "sv%": "svp", "svp": "svp", "ga": "ga", "svs": "saves", "sv": "saves", "sa": "sa",
    "so": "so", "w": "w", "l": "l", "t": "t", "wlt": "record", "w-l-t": "record", "record": "record",
    "toi": "min", "min": "min", "mins": "min",
}
SKATER = ("gp", "g", "a", "pm", "pim", "sog", "ppg", "shg", "gwg")
GOALIE = ("gp", "w", "l", "t", "so", "ga", "sa", "min", "g", "a", "pim")
COLLEGE = re.compile(r"ncaa|big ten|b1g|hockey east|h-east|ecac|nchc|ccha|wcha|atlantic hockey|aha|acha|u sports|usports", re.I)
WAYS = ("NHL", "AHL", "")
TEAM_BYTES = 11  # what the game keeps for a season
MOST_ROWS, MOST_CELLS, LONGEST = 2000, 60, 200


def _heading(cells):
    """Where each stat is, as {column: (phase, key)}, if this row is the heading of a table with games played."""
    names = [cell.strip().lower() for cell in cells]
    if "gp" not in names:
        return None
    where, phases, seen = {}, iter(PHASES), None
    for column, name in enumerate(names):
        if name == "s":  # Elite Prospects' word for the season, and others' for shots
            key = "sog" if seen else "season"
        else:
            key = HEADINGS.get(name)
        if key == "gp":  # the playoffs are further along in the same row
            seen = next(phases, None)
            if seen is None:
                break
        if key in ("season", "team", "league"):
            where.setdefault((None, key), column)
        elif key and seen:
            where.setdefault((seen, key), column)
    return {column: place for place, column in where.items()} if (None, "season") in where else {}


def _year(text):
    """The year a season ended: 2024 for 2023-24, 2023/24 or 2023-2024."""
    found = re.fullmatch(r"(\d{4})\s*[-/–]\s*(\d{4}|\d{2})", text)
    if found and int(found[2]) % 100 == (int(found[1]) + 1) % 100:
        return int(found[1]) + 1
    return None


def _number(key, text):
    text = text.replace("−", "-").replace("–", "-")
    text = re.sub(r"[\s,%]", "", text)
    if key == "min" and (clock := re.fullmatch(r"(\d+):(\d\d)", text)):
        return int(clock[1]) + (int(clock[2]) >= 30)
    if not re.fullmatch(r"[+-]?(\d+(\.\d*)?|\.\d+)", text):
        return None
    value = float(text)
    if key == "svp":
        return value if value <= 1 else value / 100 if value <= 100 else value / 1000
    return value if key == "gaa" else round(value)


def _stats(found):
    """The stats of one season as this editor names them, from what the table had."""
    row = {key: _number(key, text) for key, text in found.items() if key != "record"}
    record = re.fullmatch(r"(\d+)\s*[-–]\s*(\d+)(?:\s*[-–]\s*(\d+))?", found.get("record", ""))
    if record:
        row.update(w=int(record[1]), l=int(record[2]), t=int(record[3] or 0))
    saves = row.pop("saves", None)
    ga, svp, gaa = row.get("ga"), row.get("svp"), row.get("gaa")
    if row.get("sa") is None and ga is not None:
        if saves is not None:
            row["sa"] = ga + saves
        elif svp is not None and svp < 1:
            row["sa"] = round(ga / (1 - svp))
    if row.get("min") is None and ga and gaa:
        row["min"] = round(ga * 60 / gaa)
    return {key: value for key, value in row.items() if value is not None}


def read(table):
    """Every season in a copied table, as (phase, goalie, row) in the table's order. Rows are lists of the cells' text."""
    if (not isinstance(table, list) or len(table) > MOST_ROWS
            or not all(isinstance(cells, list) and all(isinstance(cell, str) for cell in cells) for cells in table)):
        raise EditError("That's too much to read. Copy just the table with the player's seasons.")
    where, year, headed, found = None, None, False, []
    for cells in table:
        cells = [" ".join(cell.split())[:LONGEST] for cell in cells[:MOST_CELLS]]
        heading = _heading(cells)
        if heading is not None:
            where, year, headed = heading, None, headed or bool(heading)
            continue
        if not where:
            continue
        values = {place: cells[column] for column, place in where.items() if column < len(cells)}
        season, team = values.get((None, "season"), ""), values.get((None, "team"), "")
        # A second team in the same season has no season of its own.
        year = _year(season) if season else year
        if year is None or not team or re.match(r"totals?\b", team, re.I):
            continue
        team = re.sub(r"\s*[\"“”'‘’][AC][\"“”'‘’]\s*$", "", team)  # a captain
        for phase in PHASES:
            row = _stats({key: text for (part, key), text in values.items() if part == phase})
            if row.get("gp"):
                one = (phase, any((phase, key) in where.values() for key in ("gaa", "svp")),
                       {"year": year, "league": values.get((None, "league"), "") or "No league", "team": team, **row})
                if one not in found:  # some pages have their tables twice, for wide and narrow screens
                    found.append(one)
    if not headed:
        raise EditError("There's no stats table in that. Copy it together with its headings, from Season to the last column.")
    if not found:
        raise EditError("There are no seasons with games played in that table.")
    return found


def _league_ways(games):
    """What each league starts as. The game has just two, so one that isn't the NHL or AHL has to stand in or stay out."""
    ways = {name: name if name in ("NHL", "AHL") else "" for name in games}
    if "NHL" not in games:
        college = [name for name in games if COLLEGE.match(name)]
        for name in college:
            ways[name] = "NHL"
        if not any(ways.values()):
            ways[max(games, key=games.get)] = "NHL"
    return ways


SCHOOL = {"univ": "university", "univ.": "university", "u": "university", "coll": "college", "coll.": "college", "st": "state", "st.": "state"}
# Words that make it another school, as Michigan Tech isn't Michigan.
OTHER = {"state", "tech", "northern", "southern", "eastern", "western", "central", "north", "south", "east", "west",
         "college", "university", "duluth", "omaha", "lowell", "dearborn"}


def _words(name):
    words = [SCHOOL.get(word, word) for word in re.findall(r"[^\s/,()-]+", fold(name))]
    return [word for word in words if word not in ("of", "the", "at")]


def short_name(name, teams):
    """A team as the game would write it: as the open roster does if it has the team, or else the name's initials."""
    words = _words(name)
    of = words[:1] == ["university"]
    words = words[1:] if of else words
    tries = [words]
    fewer = [word for word in words if word not in ("university", "college")]
    if len(fewer) > 1:
        tries.append(fewer)
    for wanted in tries:
        abbreviations = set()
        for team in teams:
            has = set(_words(team["name"]))
            if wanted and team.get("abbr") and set(wanted) <= has and not (has - set(wanted)) & OTHER:
                abbreviations.add(team["abbr"])
        if len(abbreviations) == 1:
            return abbreviations.pop()
    if len(words) > 1:
        return (("U" if of else "") + "".join(word[0] for word in words)).upper()[:5]
    return "".join(words)[:4].upper() or "-"


def _join(teams):
    joined = ""
    for team in dict.fromkeys(teams):
        longer = f"{joined}-{team}" if joined else team
        if len(longer.encode("utf-8")) <= TEAM_BYTES:
            joined = longer
    return joined


def _merge(rows, goalie):
    """One row for the seasons a player had with several teams."""
    first = dict(rows[0], team=_join(row["team"] for row in rows))
    if len(rows) > 1:
        for key in GOALIE if goalie else SKATER:
            first[key] = sum(row.get(key, 0) for row in rows)
        first.pop("svp", None)
        first.pop("gaa", None)
    given = {key: first[key] for key in ("svp", "gaa") if key in first}
    return {**with_totals(first, goalie), **given}


def career(table, goalie, teams, leagues=None, names=None):
    """The seasons of a copied table as rows for the career stats. `leagues` says which of the game's two leagues each
    league is saved as, or "" to leave it out, and `names` has short team names. What they don't have gets a first guess."""
    for choices in (leagues, names):
        if choices is not None and not (isinstance(choices, dict) and all(isinstance(x, str) for x in choices.values())):
            raise EditError("Bad request.")
    found = read(table)
    mine = [(phase, row) for phase, role, row in found if role == goalie]
    if not mine:
        raise EditError("That's a skater's table, and this player is a goalie." if goalie
                        else "That's a goalie's table, and this player is a skater.")
    games = {}
    for _, row in mine:
        games[row["league"]] = games.get(row["league"], 0) + row["gp"]
    ways = _league_ways(games)
    ways.update({name: way for name, way in (leagues or {}).items() if name in ways and way in WAYS})
    shorts, groups = {}, {phase: {} for phase in PHASES}
    for phase, row in mine:
        if not ways[row["league"]]:
            continue
        name = row["team"]
        if name not in shorts:
            shorts[name] = (names or {}).get(name, "").strip() or short_name(name, teams)
        row = {**row, "league": ways[row["league"]], "team": shorts[name]}
        groups[phase].setdefault((row["year"], row["league"]), []).append(row)
    rows = {phase: sorted((_merge(same, goalie) for same in groups[phase].values()),
                          key=lambda row: (-row["year"], row["league"] != "NHL")) for phase in PHASES}
    return {**rows, "leagues": [{"name": name, "gp": gp, "as": ways[name]} for name, gp in games.items()],
            "teams": [{"name": name, "short": short} for name, short in shorts.items()]}
