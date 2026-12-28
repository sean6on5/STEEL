"""Turns Franchise Hockey Manager ratings into the game's.

FHM rates players from 1 to 20 (a few legends go higher), and its scale doesn't line up
with the game's. A third-liner has 13 for speed there and 83 here. So these weights were
fitted to the 3,192 players who are both in the original game and in FHM's 2015-16 season.
Each rating follows FHM's overall ability, moved up or down by the skills that belong to it.
For NHL players the result is about 2 points off on average, and FHM uses the same scale in
every season, so players from other years come out on the same footing.
"""

from .overall import estimate

# rating: (start, per star of ability, extra above 2 stars, extra above 3.5 stars, per skill)
FORWARD = {
    "AdEb": (73.08, 1.66, 0.22, -2.39, {"speed": 0.57}),  # Speed
    "Fxkc": (72.3, 1.65, 0.51, -2.6, {"acceleration": 0.05, "speed": 0.56}),  # Acceleration
    "qYyp": (73.22, 1.69, 0.66, -2.3, {"agility": 0.53}),  # Agility
    "XOqY": (58.02, 1.46, -0.42, 0.64, {"balance": 0.16, "strength": 0.94, "hitting": 0.49}),  # Balance
    "DjIk": (72.76, 1.95, 0.18, -0.26, {"stamina": 0.29}),  # Endurance
    "EebO": (62.77, 4.46, -0.25, -3.28, {"shootingaccuracy": 0.32, "offensiveread": 0.32}),  # Wrist shot accuracy
    "ejvH": (74.31, 1.88, 0.06, -0.66, {"strength": 0.44}),  # Wrist shot power
    "BBQK": (61.33, 4.77, -0.43, -3.76, {"shootingaccuracy": 0.34, "offensiveread": 0.29}),  # Slap shot accuracy
    "JvCD": (73.21, 2.0, -0.02, -1.09, {"strength": 0.55}),  # Slap shot power
    "zXqY": (63.53, 4.04, 0.32, -2.8, {"puckhandling": 0.17, "offensiveread": 0.49}),  # Puck control
    "dURo": (63.93, 4.0, 0.06, -2.59, {"passing": 0.1, "offensiveread": 0.54}),  # Passing
    "NvCi": (59.58, 4.2, -0.52, -2.43, {"puckhandling": 0.63, "agility": 0.31}),  # Deking
    "Wcju": (62.62, 4.33, 0.24, -3.03, {"puckhandling": 0.47, "gettingopen": 0.19}),  # Hand-eye
    "dLlV": (64.5, 4.04, 0.11, -2.64, {"offensiveread": 0.6}),  # Offensive awareness
    "ZaRf": (65.21, 2.17, 2.28, 0.14, {"leadership": 0.42}),  # Poise
    "XqhS": (76.78, 2.64, -1.44, -1.55, {"temperament": 0.6, "aggression": -0.53, "fighting": -0.69}),  # Discipline
    "pvTO": (62.22, 4.17, -0.9, -1.66, {"defensiveread": 0.34, "positioning": 0.14, "checking": 0.25}),  # Defensive awareness
    "ytUT": (62.26, 3.5, 0.04, -2.08, {"stickchecking": 0.28, "checking": 0.59}),  # Stick checking
    "SrRz": (55.62, 1.89, 0.64, -1.58, {"shotblocking": 0.01, "bravery": 0.27, "checking": 0.99}),  # Shot blocking
    "VwrK": (57.68, -1.58, 4.08, -0.09, {"faceoffs": 0.87, "center": 6.0}),  # Faceoffs
    "wsio": (49.48, -0.6, 1.17, 0.99, {"hitting": 0.87, "checking": 0.38, "strength": 1.05}),  # Body checking
    "rYOP": (57.54, 1.43, 0.16, -0.39, {"strength": 0.96, "hitting": 0.66}),  # Strength
    "Okso": (59.13, 0.86, 1.05, -0.72, {"aggression": 0.23, "hitting": 0.97, "fighting": 0.57}),  # Aggression
    "BUes": (71.81, 1.59, 0.26, -2.17, {"stamina": 0.09, "bravery": 0.19, "strength": 0.23}),  # Durability
    "yBUg": (55.04, -2.18, 2.17, 1.98, {"fighting": 0.8, "aggression": 0.28, "strength": 0.96}),  # Fighting skill
}
DEFENSEMAN = {
    "AdEb": (73.45, 2.03, 0.07, -2.04, {"speed": 0.44}),  # Speed
    "Fxkc": (72.47, 1.9, 0.28, -2.1, {"acceleration": 0.29, "speed": 0.24}),  # Acceleration
    "qYyp": (72.88, 1.52, 0.53, -1.99, {"agility": 0.54}),  # Agility
    "XOqY": (62.53, 1.93, -0.3, -1.14, {"balance": 0.03, "strength": 0.8, "hitting": 0.41}),  # Balance
    "DjIk": (71.41, 2.59, -0.6, -0.63, {"stamina": 0.4}),  # Endurance
    "EebO": (57.98, 3.22, 0.11, -3.43, {"shootingaccuracy": 0.29, "gettingopen": 0.09, "offensiveread": 0.55}),  # Wrist shot accuracy
    "ejvH": (70.35, 2.56, -0.69, -1.08, {"strength": 0.48, "shooting": 0.21}),  # Wrist shot power
    "BBQK": (55.78, 2.57, 0.62, -3.07, {"shootingaccuracy": 0.15, "shootingrange": 0.24, "offensiveread": 0.61}),  # Slap shot accuracy
    "JvCD": (71.59, 2.03, -0.19, -0.9, {"strength": 0.49, "shooting": 0.27}),  # Slap shot power
    "zXqY": (62.05, 4.41, 0.7, -4.09, {"puckhandling": 0.32, "offensiveread": 0.34}),  # Puck control
    "dURo": (64.39, 4.45, 0.82, -4.39, {"offensiveread": 0.51}),  # Passing
    "NvCi": (49.91, 1.95, 1.05, -3.88, {"puckhandling": 0.93, "agility": 0.67}),  # Deking
    "Wcju": (52.93, 2.2, 0.83, -2.85, {"puckhandling": 0.97, "gettingopen": 0.27}),  # Hand-eye
    "dLlV": (62.29, 4.33, 0.9, -4.32, {"offensiveread": 0.53, "gettingopen": 0.13}),  # Offensive awareness
    "ZaRf": (66.37, 2.13, 3.75, -3.21, {"leadership": 0.28, "determination": 0.01}),  # Poise
    "XqhS": (70.47, 1.71, -0.16, -2.26, {"temperament": 0.88, "aggression": -0.54, "fighting": -0.19}),  # Discipline
    "pvTO": (64.56, 4.1, 0.5, -3.14, {"positioning": 0.26, "checking": 0.34}),  # Defensive awareness
    "ytUT": (64.17, 4.5, -0.59, -2.82, {"stickchecking": 0.24, "checking": 0.39, "positioning": 0.04}),  # Stick checking
    "SrRz": (58.26, 3.59, -0.59, -2.22, {"shotblocking": 0.3, "bravery": 0.49, "checking": 0.42}),  # Shot blocking
    "VwrK": (56.75, -0.82, -0.09, 0.21, {"faceoffs": 0.31}),  # Faceoffs
    "wsio": (57.4, 1.24, 0.19, -1.02, {"hitting": 0.79, "checking": 0.04, "strength": 0.75}),  # Body checking
    "rYOP": (61.99, 2.17, -0.58, -0.8, {"strength": 0.8, "hitting": 0.44}),  # Strength
    "Okso": (60.63, 1.43, 0.37, -1.39, {"aggression": 0.14, "hitting": 1.11, "fighting": 0.2}),  # Aggression
    "BUes": (69.85, 1.85, -0.37, -0.27, {"stamina": 0.16, "bravery": 0.33, "strength": 0.14}),  # Durability
    "yBUg": (58.44, -1.5, 2.05, 0.66, {"fighting": 0.48, "aggression": 0.29, "strength": 0.84}),  # Fighting skill
}
GOALIE = {
    "qrTD": (64.25, 2.64, 1.33, -3.16, {"glove": 0.16, "reflexes": 0.51}),  # Glove high
    "xuje": (67.53, 2.93, 1.02, -1.91, {"glove": 0.24, "lowshots": 0.27}),  # Glove low
    "lIcv": (63.15, 2.42, 1.38, -2.75, {"blocker": 0.49, "reflexes": 0.28}),  # Stick high
    "mhsm": (65.7, 2.55, 1.44, -1.77, {"blocker": 0.55, "lowshots": 0.16}),  # Stick low
    "RNMn": (65.17, 2.99, 1.06, -2.03, {"lowshots": 0.21, "reflexes": 0.45}),  # Five hole
    "AdEb": (77.14, 1.5, 0.91, -1.0, {"gskating": 0.26}),  # Speed
    "qYyp": (76.11, 1.56, 0.94, -1.02, {"reflexes": 0.11, "gskating": 0.2}),  # Agility
    "jxLo": (66.36, 2.91, 1.29, -2.19, {"recovery": 0.61}),  # Shot recovery
    "DjIk": (74.01, 1.28, 1.65, 0.65, {"goaliestamina": 0.38}),  # Endurance
    "BUes": (76.9, 1.23, 0.67, -0.97, {"goaliestamina": 0.2}),  # Durability
    "Bgdf": (68.83, 2.88, 1.64, -2.0, {"gpositioning": 0.39}),  # Positioning
    "HXim": (65.34, 2.74, 1.22, -1.5, {"gpositioning": 0.31, "reflexes": 0.36}),  # Vision
    "quhN": (65.66, 2.31, 1.55, -1.68, {"reflexes": 0.42, "gpositioning": 0.27}),  # Breakaway
    "ZaRf": (69.71, 1.26, 4.11, 0.61, {"mentaltoughness": 0.09}),  # Poise
    "Okso": (66.37, 3.03, 1.27, -2.93, {"gpositioning": 0.55}),  # Aggression
    "HKiS": (68.57, 3.34, 0.98, -1.74, {"rebound": 0.36}),  # Rebound control
    "PhqU": (69.71, 2.29, 1.23, -2.4, {"gpokecheck": 0.4}),  # Poke check
    "dURo": (69.36, 1.27, 0.8, -3.82, {"gpassing": 0.31, "gpuckhandling": 0.34}),  # Passing
}
BENDS = (0, 2, 3.5)
GOALIE_FROM = 15  # playing goal rated at least this

# Habits, fitted the same way: (start, per skill)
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


def convert(skills):
    """The game's values for one player, by the editor's names for them."""
    place = position(skills)
    stars = skills["ability"]
    skills = {**skills, "center": place == 0}
    table = GOALIE if place == 4 else DEFENSEMAN if place == 3 else FORWARD
    values = {}
    for code, (start, *slopes, weights) in table.items():
        level = sum(slope * max(0, stars - bend) for slope, bend in zip(slopes, BENDS))
        values[f"rating:{code}"] = min(99, max(36, round(_sum(start + level, weights, skills))))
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
