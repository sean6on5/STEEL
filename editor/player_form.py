"""What can be edited on a player: where each value is stored, and what it may be.

Values go to and from the page the way the game shows them. Each field here turns
them into the stored number and back, and refuses anything that wouldn't fit.
"""

from datetime import date

from . import fields as f
from .states import STATES


class EditError(Exception):
    """The change was refused. The message is written for the person."""


class Number:
    """A stored number shown as raw * step + offset. `blank` is the raw value for "not set"."""

    def __init__(self, table, code, label, low, high, offset=0, step=1, blank=None):
        self.table, self.code, self.label = table, code, label
        self.low, self.high, self.offset, self.step, self.blank = low, high, offset, step, blank

    def describe(self, bits):
        top = ((1 << bits) - 1) * self.step + self.offset
        return {"kind": "number", "label": self.label, "min": self.low, "max": min(self.high, top),
                "step": self.step, "optional": self.blank is not None}

    def show(self, raw):
        return None if raw == self.blank else raw * self.step + self.offset

    def store(self, value, bits):
        if value is None and self.blank is not None:
            return self.blank
        about = self.describe(bits)
        if type(value) is not int or not about["min"] <= value <= about["max"]:
            raise EditError(f"{self.label} has to be from {about['min']:,} to {about['max']:,}.")
        if (value - self.offset) % self.step:
            raise EditError(f"{self.label} has to be a multiple of {self.step:,}.")
        return (value - self.offset) // self.step


class Choice:
    """A stored number with names. `options` is a dict, or the name of a list the roster provides."""

    def __init__(self, table, code, label, options):
        self.table, self.code, self.label, self.options = table, code, label, options

    def describe(self, bits):
        about = {"kind": "choice", "label": self.label, "max": (1 << bits) - 1}
        if isinstance(self.options, dict):
            about["options"] = [{"value": v, "label": name} for v, name in self.options.items()]
        else:
            about["list"] = self.options
        return about

    def show(self, raw):
        return raw

    def store(self, value, bits):
        if type(value) is not int or not 0 <= value < 1 << bits:
            raise EditError(f"{self.label} has to be a number from 0 to {(1 << bits) - 1:,}.")
        return value


class Flag(Choice):
    def __init__(self, table, code, label):
        super().__init__(table, code, label, {})

    def describe(self, bits):
        return {"kind": "flag", "label": self.label}

    def show(self, raw):
        return bool(raw)

    def store(self, value, bits):
        if type(value) is not bool:
            raise EditError(f"{self.label} has to be on or off.")
        return int(value)


class Text:
    def __init__(self, table, code, label):
        self.table, self.code, self.label = table, code, label

    def describe(self, bits):
        return {"kind": "text", "label": self.label, "bytes": bits // 8 - 1}

    def store(self, value, bits):
        if not isinstance(value, str) or any(ord(c) < 32 for c in value):
            raise EditError(f"{self.label} has to be plain text.")
        if len(value.encode("utf-8")) > bits // 8 - 1:
            raise EditError(f"{self.label} is too long. The game has room for {bits // 8 - 1} letters, "
                            "and accented letters take two.")
        return value.strip()


# ── The fields ─────────────────────────────────────────────────────────────

BIO, GEAR = f.BIOS, {False: f.SKATER_GEAR, True: f.GOALIE_GEAR}
AI = {False: f.SKATER_AI, True: f.GOALIE_AI}

PERSONAL = {
    "first": Text(BIO, "HdeP", "First Name"),
    "last": Text(BIO, "QbMR", "Last Name"),
    "hand": Choice(BIO, "GRkp", "Shoots", {0: "Left", 1: "Right"}),
    "height": Number(BIO, "ypBQ", "Height", f.HEIGHT_OFFSET, 99, f.HEIGHT_OFFSET),
    "weight": Number(BIO, "sNZW", "Weight", f.WEIGHT_OFFSET + 1, 375, f.WEIGHT_OFFSET, blank=0),
    "city": Text(BIO, "MFzJ", "Birth City"),
    "state": Choice(BIO, "QvxI", "Birth State", STATES),
    "nation": Choice(BIO, "Lelh", "Nationality", {**f.NATIONALITIES, f.NO_NATIONALITY: "None"}),
    "skin": Choice(BIO, "KTDQ", "Skin Color", {
        4: "Pale White", 1: "White 1", 2: "White 2", 3: "Tanned White", 6: "Light Brown",
        9: "Dark Brown", 10: "Black"}),
    "eyes": Choice(BIO, "Zufj", "Eye Color", {
        0: "Blue", 1: "Light Blue", 2: "Brown", 3: "Light Brown", 4: "Hazel", 5: "Green",
        6: "Yellow", 7: "Amber"}),
    "head": Number(BIO, "pPaD", "Head", 0, 65535),
    "card": Number(BIO, "lOnr", "Player Card", 0, 65535),
    "hasCard": Flag(BIO, "SvcL", "Has Player Card"),
    "audio": Number(BIO, "oazN", "Name Audio", 0, 65535),
}

CAREER = {
    "jersey": Number(BIO, "sVRt", "Jersey Number", 0, 99),
    "junior": Choice(BIO, "ZbNy", "Junior Team", "juniorTeams"),
    "ufa": Number(BIO, "GKKz", "Year UFA", 1901, 2155, f.YEAR_OFFSET, blank=0),
    "rookieNHL": Flag(BIO, "dCnv", "NHL"),
    "rookieAHL": Flag(BIO, "ywRO", "AHL"),
    "rookieCHL": Flag(BIO, "BQVU", "CHL"),
    "draftTeam": Choice(BIO, "vgWu", "Draft Team", "nhlTeams"),
    "draftYear": Number(BIO, "YKzW", "Draft Year", 1901, 2154, f.YEAR_OFFSET, blank=255),
    "draftRound": Number(BIO, "ccjU", "Draft Round", 1, 15, blank=0),
    "draftPick": Number(BIO, "tTfW", "Draft Pick", 1, 511, blank=0),
    "proTeam": Choice(BIO, "dbBW", "Pro Team", "nhlTeams"),
    "capHit": Number(BIO, "kKhd", "Cap Hit", 0, 40955000, step=5000),
    "length": Number(BIO, "IhDG", "Contract Length", 0, 15),
    "status": Choice(BIO, "GowQ", "Status", {0: "Unrestricted", 1: "Signed or restricted"}),
    "twoWay": Flag(BIO, "LoVD", "Two-way"),
    "multiYear": Flag(BIO, "tmHg", "Multi-year"),
    "extCapHit": Number(BIO, "vRzI", "Extension Cap Hit", 0, 40955000, step=5000),
    "extLength": Number(BIO, "KlrI", "Extension Length", 0, 15),
    "extTwoWay": Flag(BIO, "Jodx", "Two-way"),
}

POSITION = Choice(BIO, "vjla", "Position", {0: "Center", 1: "Left wing", 2: "Right wing", 3: "Defenseman"})


def _ratings(table, groups):
    return {f"rating:{code}": Number(table, code, label, 36, 99, f.RATING_OFFSET)
            for _, items in groups for code, label in items}


def _skill(goalie):
    table = AI[goalie]
    return {
        **_ratings(table, f.GOALIE_RATINGS if goalie else f.SKATER_RATINGS),
        "potential": Choice(table, "QoMA", "Potential", {
            0: "None", **{raw: f"{(11 - raw) / 2:g} stars" for raw in range(1, 11)}}),
        "accuracy": Choice(table, "mBef", "Potential Accuracy", {
            0: "None", 1: "High (1)", 2: "High (2)", 3: "Medium (3)", 4: "Medium (4)", 5: "Low (5)", 6: "Low (6)"}),
        "fights": Choice(table, "HJqY", "Fight Frequency", {0: "0 (never)", 1: "1", 2: "2", 3: "3 (often)"}),
    }


ATTRIBUTES = {
    False: {
        **_skill(False),
        "style": Choice(f.SKATER_AI, "QgFs", "Player Style", {
            1: "Defensive Defenseman", 2: "Offensive Defenseman", 3: "Enforcer Defenseman",
            4: "Two-Way Defenseman", 5: "Grinder", 6: "Playmaker", 7: "Sniper", 8: "Power Forward",
            9: "Two-Way Forward", 10: "Enforcer Forward"}),
        "shootPass": Number(f.SKATER_AI, "vslh", "Shoot / Pass", 0, 15),
        "defOff": Number(f.SKATER_AI, "YskE", "Defense / Offense", 0, 15),
        "passCarry": Number(f.SKATER_AI, "YRab", "Pass / Carry", 0, 15),
    },
    True: {
        **_skill(True),
        "style": Choice(f.GOALIE_AI, "QgFs", "Goalie Style", {0: "Standup", 1: "Hybrid", 2: "Butterfly"}),
        "consistency": Number(f.GOALIE_AI, "QvzK", "Consistency", 0, 63),
        "puckPlaying": Number(f.GOALIE_AI, "xNML", "Puck Playing", 0, 63),
        "paddleDown": Flag(f.GOALIE_AI, "IkVU", "Paddle Down"),
    },
}

TRAIT_SLOTS = ("wBhb juxV inAr dsEd zIti gLJw hSkO eRoU qSRN ZRhX WGBo tNFW oEgI nzwy dvlx mspz "
               "jBsh sCIr kFli vGpo BjuX egeN LpDr Aqzp CSGe dZqo IQnO DLjg vweV UrOb cIfK nDvA").split()

_S, _G = f.SKATER_GEAR, f.GOALIE_GEAR
EQUIPMENT = {
    False: {
        "stick": Choice(_S, "wXFx", "Stick", "stick"),
        "tape": Choice(_S, "NISO", "Stick Tape", "sticktape"),
        "skates": Choice(_S, "AOOe", "Skates", "skate"),
        "tongue": Choice(_S, "DUUx", "Skate Tongue / Sock", "tonguestyle"),
        "gloves": Choice(_S, "NmUR", "Gloves", "glove"),
        "helmet": Choice(_S, "YUZp", "Helmet", "helmet"),
        "visor": Choice(_S, "cnFB", "Visor", "visorstyle"),
        "tint": Choice(_S, "DBYQ", "Visor Tint", "visortint"),
        "tuck": Choice(_S, "Ypqj", "Jersey Tuck", "jerseytuck"),
        "pants": Choice(_S, "sQPG", "Pant Length", {0: "Short", 1: "Long"}),
    },
    True: {
        "pads": Choice(_G, "mIUA", "Pads", "goaliePads"),
        "blocker": Choice(_G, "Kmxz", "Blocker", "goalieBlocker"),
        "trapper": Choice(_G, "OTJR", "Trapper", "goalieTrapper"),
        "goalieStick": Choice(_G, "wXFx", "Stick", "goalieStick"),
        "tape": Choice(_G, "NISO", "Stick Tape", "sticktape"),
        "maskStyle": Choice(_G, "gcpj", "Mask Style", f.MASK_STYLES),
        "mask": Choice(_G, "JOlt", "Mask Paint", "goalieMask"),
        "neck": Flag(_G, "gfrc", "Neck protector"),
        "tuck": Choice(_G, "Ypqj", "Jersey Tuck", "jerseytuck"),
        "customColors": Flag(_G, "sNrJ", "Use custom gear colors"),
        "customStick": Flag(_G, "UoHf", "Use custom stick colors"),
        "keepGear": Flag(_G, "wowD", "Keep gear if traded"),
        "keepStick": Flag(_G, "YLAC", "Keep stick if traded"),
    },
}
# What can be copied between players as one: a name for each group of values. "colors" are a goalie's gear colors.
# The team a player's contract is with isn't here, as it goes with the team they're on.
GROUPS = {goalie: {
    "bio": ["first", "last", "born", "hand", "height", "weight", "city", "state", "nation", *([] if goalie else ["position"])],
    "card": ["card", "hasCard"],
    "appearance": ["head", "eyes", "skin", "card", "hasCard", "audio"],
    "ratings": [key for key in ATTRIBUTES[goalie] if key.startswith("rating:")],
    "potential": ["potential", "accuracy"],
    "style": ["style"],
    "habits": ["fights", *(["consistency", "puckPlaying", "paddleDown"] if goalie else ["shootPass", "defOff", "passCarry"])],
    "equipment": [*EQUIPMENT[goalie], "colors"],
    "draft history": ["junior", "draftTeam", "draftYear", "draftRound", "draftPick", "rookieNHL", "rookieAHL", "rookieCHL"],
    "contract": ["capHit", "length", "status", "twoWay", "multiYear", "ufa", "extCapHit", "extLength", "extTwoWay"],
} for goalie in (False, True)}
# Values that can also be copied alone.
COPIED_ALONE = {"head", "eyes", "skin", "audio", "jersey", "traits", "colors"}
# Goalie lists built from what the roster's goalies wear, as nobody has named these numbers.
WORN = {"goaliePads": "mIUA", "goalieBlocker": "Kmxz", "goalieTrapper": "OTJR", "goalieStick": "wXFx",
        "goalieMask": "JOlt"}
# The kind of picture that goes with each list. See gamefiles.py. Masks need two numbers, the style and the paint.
WORN_PICTURES = {"goaliePads": "pads", "goalieBlocker": "blocker", "goalieTrapper": "trapper",
                 "goalieStick": "goaliestick", "glove": "gloves", "helmet": "helmet", "stick": "stick", "skate": "skate"}
# The lists in csv with names for goalie gear. Blockers and trappers have the numbers of the pads they go with.
WORN_NAMES = {"goaliePads": "goaliepad", "goalieBlocker": "goaliepad", "goalieTrapper": "goaliepad",
              "goalieStick": "goaliestick"}


def schema_fields(goalie):
    fields = {**PERSONAL, **CAREER, **ATTRIBUTES[goalie], **EQUIPMENT[goalie]}
    return fields if goalie else {"position": POSITION, **fields}


def store_date(value):
    """ISO date to the stored year, month and day. Month and day count from 0."""
    try:
        day = date.fromisoformat(value)
    except (TypeError, ValueError):
        raise EditError("That birth date isn't a real date.") from None
    if not f.YEAR_OFFSET <= day.year <= f.YEAR_OFFSET + 255:
        raise EditError("The birth year has to be from 1900 to 2155.")
    return {"qFnd": day.year - f.YEAR_OFFSET, "JKLp": day.month - 1, "Kswi": day.day - 1}
