"""Estimated overalls.

The game works out overalls from the ratings while it runs and ignores the one stored in
the file, so the editor doesn't show that one. These weights were fitted to the ratings and
overalls of the original game's players. They land within 1 point for about three skaters
in four and two goalies in three, and within 2 points for most of the rest.
"""

FORWARD = (-75.7105, {
    "AdEb": 0.1055, "Fxkc": 0.0874, "qYyp": 0.0963, "XOqY": 0.0872, "DjIk": 0.0309,
    "EebO": 0.0961, "ejvH": 0.0843, "BBQK": 0.0385, "JvCD": 0.0344, "zXqY": 0.0746,
    "dURo": 0.1378, "NvCi": 0.0338, "Wcju": 0.0174, "dLlV": 0.2308, "ZaRf": 0.0915,
    "XqhS": 0.0046, "pvTO": 0.2812, "ytUT": 0.1405, "SrRz": 0.0446, "VwrK": 0.0127,
    "wsio": 0.0479, "rYOP": 0.081, "Okso": -0.0041, "BUes": 0.0014, "yBUg": 0.018,
})
DEFENSEMAN = (-73.1457, {
    "AdEb": 0.0439, "Fxkc": 0.0416, "qYyp": 0.0465, "XOqY": 0.0528, "DjIk": 0.0318,
    "EebO": 0.0181, "ejvH": 0.0001, "BBQK": 0.0473, "JvCD": 0.0849, "zXqY": 0.0266,
    "dURo": 0.0901, "NvCi": 0.0045, "Wcju": 0.0174, "dLlV": 0.0681, "ZaRf": 0.1295,
    "XqhS": 0.0083, "pvTO": 0.5239, "ytUT": 0.2249, "SrRz": 0.1121, "VwrK": 0.0098,
    "wsio": 0.1097, "rYOP": 0.1346, "Okso": 0.0004, "BUes": 0.0009, "yBUg": 0.0182,
})
GOALIE = (-74.1654, {
    "qrTD": 0.1904, "xuje": 0.1794, "lIcv": 0.1267, "mhsm": 0.1922, "RNMn": 0.1162,
    "AdEb": 0.0502, "qYyp": 0.0708, "jxLo": 0.1713, "DjIk": 0.0909, "BUes": 0.0558,
    "Bgdf": 0.1578, "HXim": 0.0424, "quhN": 0.1171, "ZaRf": 0.0174, "Okso": 0.0626,
    "HKiS": 0.1366, "PhqU": -0.0122, "dURo": 0.0702,
})


def estimate(ratings, position):
    """The likely overall for a position, given a function from rating code to rating."""
    base, weights = GOALIE if position == 4 else DEFENSEMAN if position == 3 else FORWARD
    total = base
    for code, weight in weights.items():
        rating = ratings(code)
        if rating is None:
            return None  # another game, with other ratings
        total += weight * rating
    return min(99, max(1, round(total)))
