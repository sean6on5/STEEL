"""Turns Franchise Hockey Manager ratings into the game's, skill by skill.

A 15 in FHM is an 85 here, and that is the middle. Each point below it is worth STEP, and each
point above it ABOVE, so the best players stand out and a 20 is a 99. Both were measured on 67
skaters who had been updated by hand. FHM puts a few skills on another scale: a good NHL player
can have 6 for shooting range. Those have their own middle and a single step, measured the
same way.

Some ratings depend on a player's reputation, which FHM doesn't know. They get a fixed
number to adjust by hand.
"""

from .overall import estimate

MIDDLE, STEP, ABOVE = 85, 1.5, 2.75

# rating: the FHM skills it is the average of, and the rating at 15 and the step if not the usual
SKATER = {
    "AdEb": ("speed",),
    "Fxkc": ("acceleration",),
    "qYyp": ("agility",),
    "XOqY": ("balance",),
    "DjIk": ("stamina",),  # Endurance
    "EebO": ("shootingaccuracy",),  # Wrist shot accuracy
    "BBQK": ("shootingaccuracy",),  # Slap shot accuracy
    "ejvH": ("shootingrange", 87, 0.25),  # Wrist shot power
    "JvCD": ("shootingrange", 87, 0.25),  # Slap shot power
    "zXqY": ("puckhandling strength",),  # Puck control
    "NvCi": ("puckhandling",),  # Deking
    "dURo": ("passing",),
    "dLlV": ("offensiveread",),  # Offensive awareness
    "pvTO": ("defensiveread",),  # Defensive awareness
    "ytUT": ("stickchecking",),
    "wsio": ("checking",),  # Body checking
    "rYOP": ("strength",),
    "SrRz": ("shotblocking", 86, 0.55),
    "VwrK": ("faceoffs", 79, 2.4),
    "yBUg": ("fighting", 80, 1.5),
    "Okso": ("aggression", 88, 0.85),
}
GOALIE = {
    "qrTD": ("glove",),  # Glove high
    "xuje": ("glove lowshots",),  # Glove low
    "lIcv": ("blocker",),  # Stick high
    "mhsm": ("blocker lowshots",),  # Stick low
    "RNMn": ("lowshots",),  # Five hole
    "AdEb": ("gskating",),  # Speed
    "qYyp": ("gskating",),  # Agility
    "jxLo": ("recovery",),
    "Bgdf": ("gpositioning",),
    "HXim": ("reflexes",),  # Vision
    "HKiS": ("rebound",),
    "dURo": ("gpassing",),
    "Okso": ("aggression", 90, 0.85),  # 2 more than a skater
}
SKATER_FIXED = {"Wcju": 85, "ZaRf": 85, "BUes": 85}  # Hand-eye, poise and durability
# Breakaway, poise, poke check, endurance and durability
GOALIE_FIXED = {"quhN": 85, "ZaRf": 85, "PhqU": 85, "DjIk": 88, "BUes": 85}

# Discipline falls with penalty minutes per game. An average NHL player, with half a minute, gets 85.
DISCIPLINE = "XqhS"
CLEAN, PER_MINUTE = 89.5, 9

GOALIE_FROM = 15  # playing goal rated at least this

# Habits, fitted to the original game's players: (start, per skill)
FORWARD_HABITS = {
    "shootPass": (16.89, {"gettingopen": -0.48, "shootingaccuracy": -0.18, "passing": 0.06}),
    "defOff": (5.06, {"offensiveread": 0.46, "checking": -0.12}),
    "passCarry": (4.75, {"speed": 0.11, "agility": 0.17, "hitting": -0.13}),
    "fights": (0.10, {"fighting": 0.15, "temperament": -0.05}),
}
DEFENSEMAN_HABITS = {
    "shootPass": (17.72, {"gettingopen": -0.42, "shootingaccuracy": -0.33}),
    "defOff": (1.40, {"offensiveread": 0.30, "puckhandling": 0.34, "checking": -0.25}),
    "passCarry": (4.54, {"speed": 0.06, "puckhandling": 0.25, "hitting": -0.22}),
    "fights": (0.63, {"fighting": 0.11, "temperament": -0.06}),
}

# The highest score wins. This agrees with the original game about half the time, as
# many players fit two styles.
FORWARD_STYLES = {
    5: (0.463, {"shootingaccuracy": -0.042, "passing": 0.002, "hitting": 0.047, "offensiveread": -0.026, "faceoffs": -0.013, "strength": 0.009}),
    6: (-0.528, {"shootingaccuracy": 0.009, "passing": 0.045, "hitting": -0.011, "offensiveread": 0.031, "faceoffs": 0.014, "strength": -0.037}),
    7: (0.801, {"shootingaccuracy": 0.029, "passing": -0.014, "hitting": -0.030, "offensiveread": 0.035, "faceoffs": -0.052, "strength": -0.017}),
    8: (-0.422, {"shootingaccuracy": 0.012, "passing": -0.017, "hitting": -0.007, "offensiveread": 0.007, "faceoffs": -0.007, "strength": 0.049}),
    9: (0.687, {"shootingaccuracy": -0.008, "passing": -0.016, "hitting": 0.002, "offensiveread": -0.046, "faceoffs": 0.058, "strength": -0.004}),
}
DEFENSEMAN_STYLES = {
    1: (0.611, {"offensiveread": -0.085, "passing": -0.026, "hitting": 0.064, "strength": 0.025, "ability": 0.005}),
    2: (0.443, {"offensiveread": 0.068, "passing": 0.003, "hitting": -0.022, "strength": -0.062, "ability": -0.013}),
    4: (-0.054, {"offensiveread": 0.017, "passing": 0.022, "hitting": -0.043, "strength": 0.037, "ability": 0.008}),
}
ENFORCER, ENFORCER_FROM = 10, 17  # fighting and aggression of at least this


def position(skills):
    """0 to 4, as the game numbers them: center, left wing, right wing, defense, goalie."""
    if skills["g"] >= GOALIE_FROM:
        return 4
    best = max(("c", "lw", "rw", "ld", "rd"), key=lambda place: skills[place])
    return {"c": 0, "lw": 1, "rw": 2}.get(best, 3)


def _sum(start, weights, skills):
    return start + sum(weight * skills[skill] for skill, weight in weights.items())


def _rating(skills, sources, middle=MIDDLE, step=None):
    sources = sources.split()
    level = sum(skills[source] for source in sources) / len(sources)
    if step is None:
        step = ABOVE if level > 15 else STEP
    return middle + step * (level - 15)


def convert(skills, penalties=None):
    """The game's values for one player, by the editor's names for them.
    `penalties` is their penalty minutes per game, if known."""
    place = position(skills)
    table, fixed = (GOALIE, GOALIE_FIXED) if place == 4 else (SKATER, SKATER_FIXED)
    ratings = {**fixed, **{code: _rating(skills, *how) for code, how in table.items()}}
    if place != 4:
        ratings[DISCIPLINE] = MIDDLE if penalties is None else CLEAN - PER_MINUTE * penalties
    values = {f"rating:{code}": min(99, max(36, round(rating))) for code, rating in ratings.items()}
    # Both games show potential as half stars, but the game hardly goes below 2.5 or above 4.5.
    hope = skills["potential"]
    shown = 2.5 if hope <= 1 else 3 if hope <= 2 else 3.5 if hope <= 2.5 else 4 if hope <= 3.5 else 4.5
    values["potential"] = round(11 - 2 * shown)
    if place == 4:
        return values
    for key, (start, weights) in (DEFENSEMAN_HABITS if place == 3 else FORWARD_HABITS).items():
        values[key] = min(3 if key == "fights" else 15, max(0, round(_sum(start, weights, skills))))
    styles = DEFENSEMAN_STYLES if place == 3 else FORWARD_STYLES
    values["style"] = max(styles, key=lambda style: _sum(*styles[style], skills))
    if place != 3 and min(skills["fighting"], skills["aggression"]) >= ENFORCER_FROM:
        values["style"] = ENFORCER
    return values


def overall(values, place):
    return estimate(lambda code: values.get(f"rating:{code}"), place)
