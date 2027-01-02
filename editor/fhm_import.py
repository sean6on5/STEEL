"""Puts a person from the FHM exports into a roster: bio, attributes and career stats."""

from . import convert
from . import fields as f
from . import gear
from .fhm import GAME_TEAMS, fold

PARTS = ("bio", "attributes", "career")

# What the import starts with, which the Settings page can change: the parts that are ticked, the
# season the ratings are from, and whether the birth year moves.
CHOICES = {"bio": (True, False), "attributes": (True, False), "career": (True, False),
           "sameAge": (True, False), "season": ("best", "latest")}

# Where FHM calls a country something else than fields.NATIONALITIES does.
NATION_NAMES = {"Czechia": "Czech Republic"}
NATIONS = {name: number for number, name in f.NATIONALITIES.items()}
# Birthplace codes for provinces and states. For the rest of the world the game only has countries.
REGIONS = {
    "AB": 1, "BC": 2, "MB": 3, "NB": 4, "NL": 5, "NT": 6, "NS": 7, "NU": 8, "ON": 9, "PE": 10, "QC": 11, "SK": 12,
    "YT": 13, "AL": 15, "AK": 16, "AZ": 17, "AR": 18, "CA": 19, "CO": 20, "CT": 21, "DE": 22, "DC": 23, "FL": 24,
    "GA": 25, "HI": 26, "ID": 27, "IL": 28, "IN": 29, "IA": 30, "KS": 31, "KY": 32, "LA": 33, "ME": 34, "MD": 35,
    "MA": 36, "MI": 37, "MN": 38, "MS": 39, "MO": 40, "MT": 41, "NE": 42, "NV": 43, "NH": 44, "NJ": 45, "NM": 46,
    "NY": 47, "NC": 48, "ND": 49, "OH": 50, "OK": 51, "OR": 52, "PA": 53, "RI": 54, "SC": 55, "SD": 56, "TN": 57,
    "TX": 58, "UT": 59, "VT": 60, "VA": 61, "WA": 62, "WV": 63, "WI": 64, "WY": 65,
    "ENG": 83,
}
GAME_SEASON = 2016  # the game takes place in 2015-16, and works out ages from that
NORTH_AMERICA = {0, 14}
NOWHERE = 127


def choices(stored):
    """All the import's starting choices, from some that were stored."""
    stored = stored if isinstance(stored, dict) else {}
    return {name: ways[ways.index(stored[name])] if stored.get(name) in ways else ways[0] for name, ways in CHOICES.items()}


def _nation(name):
    return NATIONS.get(NATION_NAMES.get(name, name))


def _state(person, known):
    """The game's birthplace list has provinces and states, and whole countries elsewhere."""
    nations = [_nation(name) for name in person["nations"]]
    region = REGIONS.get(person["region"])
    # "SK" is Saskatchewan for a Canadian, but could be anything for a Swede.
    if region is not None and (region == REGIONS["ENG"] or NORTH_AMERICA & set(nations)):
        return region
    abroad = [n for n in nations if n not in NORTH_AMERICA and n in known]
    return abroad[0] if abroad else NOWHERE


def _draft(pick, teams):
    if not pick:
        return {"draftTeam": 0, "draftYear": None, "draftRound": None, "draftPick": None}
    names = {pick["team"], GAME_TEAMS.get(pick["team"], pick["team"])}
    team = next((option["value"] for option in reversed(teams) if option["abbr"] in names), 0) if pick["team"] else 0
    # FHM writes 10000 when it doesn't know.
    return {"draftTeam": team, "draftYear": pick["year"],
            "draftRound": pick["round"] if 1 <= pick["round"] <= 15 else None,
            "draftPick": pick["pick"] if 1 <= pick["pick"] <= 511 else None}


def _born(born, season):
    """A birth date that makes someone as old in the game's season as they were in theirs."""
    year, _, day = born.partition("-")
    year = int(year) + GAME_SEASON - season
    return f"{year}-{'02-28' if day == '02-29' and year % 4 else day}"


def _between(value, field):
    return min(max(value, field["min"]), field["max"])


def _cut(text, size):
    return text.encode("utf-8")[:size].decode("utf-8", errors="ignore").strip()


def bio(person, fields, teams, season=None):
    """The Personal Data and draft values FHM knows, by the editor's names for them.
    With a season, the birth year is moved so the age fits it."""
    values = {key: _cut(person[key], fields[key]["bytes"]) for key in ("first", "last", "city") if key in fields}
    if person["born"]:
        values["born"] = _born(person["born"], season) if season else person["born"]
    for key in ("height", "weight"):
        if person[key]:
            values[key] = _between(person[key], fields[key])
    if person["hand"] in ("Left", "Right"):
        values["hand"] = int(person["hand"] == "Right")
    nations = [n for name in person["nations"] if (n := _nation(name)) is not None]
    values["nation"] = nations[0] if nations else f.NO_NATIONALITY
    if "state" in fields:
        values["state"] = _state(person, {option["value"] for option in fields["state"]["options"]})
    values.update(_draft(person["draft"], teams))
    return {key: value for key, value in values.items() if key == "born" or key in fields}


# What the game's own goalies mostly have where FHM has nothing. An empty slot has zeros.
NEW_GOALIE = {"style": 1, "consistency": 1, "puckPlaying": 42, "paddleDown": True}


def looks(person, fields):
    """Name audio and a head for someone new, if there are any under that name."""
    name, last = fold(f"{person['first']} {person['last']}"), fold(person["last"])
    own = [a["value"] for a in gear.audio() if a["first"] and fold(f"{a['first']} {a['last']}") == name]
    general = [a["value"] for a in gear.audio() if not a["first"] and fold(a["last"]) == last]
    values = {"audio": (own + general + [0])[0]}
    head = next((n for n, label in gear.face_names().items() if fold(label) == name), None)
    if head is not None:
        values["head"] = head
    return {key: value for key, value in values.items() if key in fields}


def penalties(person, year):
    """Penalty minutes per game that season, or in the last one before it with enough games."""
    minutes, games = {}, {}
    for row in person["stats"]["season"]:
        if not person["goalie"] and row["year"] <= year:
            minutes[row["year"]] = minutes.get(row["year"], 0) + row["pim"]
            games[row["year"]] = games.get(row["year"], 0) + row["gp"]
    enough = [season for season, played in games.items() if played >= 10]
    return minutes[max(enough)] / games[max(enough)] if enough else None


def seasons(person, formula=None):
    """Each season FHM rated someone in, with the overall the converted ratings would have."""
    found = []
    for year, skills in person["ratings"].items():
        place = convert.position(skills)
        found.append({"year": year, "position": place, "ability": skills["ability"],
                      "overall": convert.overall(convert.convert(skills, penalties(person, year), formula), place)})
    return found


def first_season(rated, which="best"):
    """The year to start with: the "latest", or the one someone was at their best, the latest of several as good."""
    if which == "latest":
        return max((season["year"] for season in rated), default=None)
    return max(rated, key=lambda season: (season["overall"], season["year"]))["year"] if rated else None


def attributes(person, year, fields, formula=None):
    """The ratings, position, style and habits from one season."""
    skills = person["ratings"][year]
    values = {key: value for key, value in convert.convert(skills, penalties(person, year), formula).items()
              if key in fields}
    if "position" in fields and not person["goalie"]:
        values["position"] = convert.position(skills)
    return values
