"""Turns Franchise Hockey Manager ratings into the game's, skill by skill.

A 15 in FHM is an 85 here, and that is the middle. Each point below it is worth STEP, and each
point above it ABOVE, so the best players stand out and a 20 is a 99. Both were measured on 67
skaters who had been updated by hand. FHM puts a few skills on another scale: a good NHL player
can have 6 for shooting range. Those have their own middle and a single step, measured the
same way.

Some ratings depend on a player's reputation, which FHM doesn't know. They get a fixed
number to adjust by hand.

What is here is only the start. People change it on the Settings page, and what they changed is
kept in the editor's settings (see `read` and `changes`).
"""

import math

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


# What a rating can be made from, by the names FHM itself uses.
SHARED_SKILLS = {
    "aggression": "Aggression", "bravery": "Bravery", "determination": "Determination", "leadership": "Leadership",
    "temperament": "Temperament", "mentaltoughness": "Mental toughness"}
SKATER_SKILLS = {
    "acceleration": "Acceleration", "agility": "Agility", "balance": "Balance", "speed": "Speed",
    "stamina": "Stamina", "strength": "Strength", "fighting": "Fighting", "gettingopen": "Getting open",
    "passing": "Passing", "puckhandling": "Puck handling", "shootingaccuracy": "Shooting accuracy",
    "shootingrange": "Shooting range", "offensiveread": "Offensive read", "checking": "Checking",
    "hitting": "Hitting", "positioning": "Positioning", "shotblocking": "Shot blocking",
    "stickchecking": "Stickchecking", "defensiveread": "Defensive read", "faceoffs": "Faceoffs", **SHARED_SKILLS}
GOALIE_SKILLS = {
    "glove": "Glove", "blocker": "Blocker", "lowshots": "Low shots", "gpositioning": "Positioning",
    "rebound": "Rebound control", "recovery": "Recovery", "reflexes": "Reflexes", "gskating": "Skating",
    "gpokecheck": "Poke check", "gpassing": "Passing", "gpuckhandling": "Puck handling",
    "goaliestamina": "Stamina", **SHARED_SKILLS}
SKILL_NAMES = {"skater": SKATER_SKILLS, "goalie": GOALIE_SKILLS}

# The numbers of a formula, with the lowest and highest each can be.
SCALE = {"middle": (36, 99), "below": (0, 20), "above": (0, 20)}
PENALTIES = {"clean": (36, 130), "perMinute": (0, 50)}


def _default_rule(sources, middle=None, step=None):
    return {"from": sources.split(), "middle": middle, "below": step, "above": step}


def default_formula():
    """How each rating is made. A rule has one of: "fixed", the same number for everyone; "from", the FHM
    skills it's the average of, with a scale of its own where that isn't None; or "clean" and "perMinute",
    for penalty minutes."""
    return {
        "middle": MIDDLE, "below": STEP, "above": ABOVE,
        "skater": {**{code: _default_rule(*how) for code, how in SKATER.items()},
                   **{code: {"fixed": value} for code, value in SKATER_FIXED.items()},
                   DISCIPLINE: {"clean": CLEAN, "perMinute": PER_MINUTE}},
        "goalie": {**{code: _default_rule(*how) for code, how in GOALIE.items()},
                   **{code: {"fixed": value} for code, value in GOALIE_FIXED.items()}},
    }


def _number(value, limits):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError("Type a number.")
    if not limits[0] <= value <= limits[1]:
        raise ValueError(f"Use a number from {limits[0]} to {limits[1]}.")
    return value


def _rule(role, code, rule):
    if "fixed" in rule:
        return {"fixed": round(_number(rule["fixed"], (36, 99)))}
    if "clean" in rule:
        if (role, code) != ("skater", DISCIPLINE):
            raise ValueError("Only discipline can come from penalty minutes.")
        return {name: _number(rule[name], limits) for name, limits in PENALTIES.items()}
    sources = list(dict.fromkeys(rule["from"]))
    if not 1 <= len(sources) <= 2 or not set(sources) <= SKILL_NAMES[role].keys():
        raise ValueError("Choose one or two FHM ratings.")
    return {"from": sources, **{name: None if rule.get(name) is None else _number(rule[name], limits)
                                for name, limits in SCALE.items()}}


def read(changed, strict=True):
    """A whole formula from one that can leave out what is as it was. What makes no sense raises a
    ValueError, or is passed over if not `strict`, as in a settings file someone edited."""
    formula = default_formula()

    def take(place, name, check):
        try:
            place[name] = check()
        except (ValueError, TypeError, KeyError, AttributeError) as ex:
            if strict:
                raise ValueError(str(ex) if type(ex) is ValueError else "That formula makes no sense.") from ex

    if not isinstance(changed, dict):
        return formula
    for name, limits in SCALE.items():
        if name in changed:
            take(formula, name, lambda: _number(changed[name], limits))
    for role in SKILL_NAMES:
        rules = changed.get(role)
        for code, rule in rules.items() if isinstance(rules, dict) else ():
            if code in formula[role]:
                take(formula[role], code, lambda: _rule(role, code, rule))
    return formula


def changes(formula):
    """Only what differs from the start, so the rest follows the editor when that gets better."""
    start = default_formula()
    found = {name: formula[name] for name in SCALE if formula[name] != start[name]}
    for role in SKILL_NAMES:
        if rules := {code: rule for code, rule in formula[role].items() if rule != start[role][code]}:
            found[role] = rules
    return found


def _rating(rule, formula, skills, penalties):
    if "fixed" in rule:
        return rule["fixed"]
    if "clean" in rule:
        return formula["middle"] if penalties is None else rule["clean"] - rule["perMinute"] * penalties
    level = sum(skills[source] for source in rule["from"]) / len(rule["from"])
    middle, step = (formula[name] if rule[name] is None else rule[name]
                    for name in ("middle", "above" if level > 15 else "below"))
    return middle + step * (level - 15)


def _shown(rating):
    return min(99, max(36, round(rating)))


def examples(formula, levels):
    """What each rating would be for someone with the same number in every FHM skill, for each of `levels`.
    None for the ratings that don't come from one."""
    return {role: {code: [_shown(_rating(rule, formula, dict.fromkeys(SKILL_NAMES[role], level), None))
                          for level in levels] if "from" in rule else None
                   for code, rule in formula[role].items()} for role in SKILL_NAMES}


def convert(skills, penalties=None, formula=None):
    """The game's values for one player, by the editor's names for them.
    `penalties` is their penalty minutes per game, if known."""
    formula = formula or default_formula()
    place = position(skills)
    values = {f"rating:{code}": _shown(_rating(rule, formula, skills, penalties))
              for code, rule in formula["goalie" if place == 4 else "skater"].items()}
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
