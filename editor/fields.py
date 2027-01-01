"""Names for the roster's four-letter table and field codes, and value labels.

The codes come from the roster XML used with EA DB Editor.
"""

# Tables
BIOS = "ubPc"
PLAYER_INDEX = "ZBac"
SKATER_AI = "dSvy"
GOALIE_AI = "mHuy"
ROSTERS = "eGlu"
FREE_AGENTS = "VoEQ"
TEAMS = "kOtt"
ARENAS = "StEO"
STRATEGIES = "EeYo"
SEASON_STRATEGIES = "JUfQ"  # the same for a season in progress. Empty in a roster

REQUIRED_TABLES = {
    BIOS: "Player Bios",
    PLAYER_INDEX: "Player Index",
    SKATER_AI: "Skater AI",
    GOALIE_AI: "Goalie AI",
    ROSTERS: "Rosters And Lines",
    FREE_AGENTS: "Free Agents",
    TEAMS: "Teams",
    ARENAS: "Arenas",
}

# Stored value + offset = the value the game shows.
RATING_OFFSET = 36
HEIGHT_OFFSET = 54   # inches
WEIGHT_OFFSET = 120  # pounds
YEAR_OFFSET = 1900

POSITIONS = {0: "C", 1: "LW", 2: "RW", 3: "D", 4: "G"}
CAPTAINCY = {1: "C", 2: "A"}

SKATER_RATINGS = [
    ("Skating", [("AdEb", "Speed"), ("Fxkc", "Acceleration"), ("qYyp", "Agility"),
                 ("XOqY", "Balance"), ("DjIk", "Endurance")]),
    ("Shooting", [("EebO", "Wrist shot accuracy"), ("ejvH", "Wrist shot power"),
                  ("BBQK", "Slap shot accuracy"), ("JvCD", "Slap shot power")]),
    ("Puck skills", [("zXqY", "Puck control"), ("dURo", "Passing"), ("NvCi", "Deking"),
                     ("Wcju", "Hand-eye")]),
    ("Senses", [("dLlV", "Offensive awareness"), ("ZaRf", "Poise"), ("XqhS", "Discipline")]),
    ("Defense", [("pvTO", "Defensive awareness"), ("ytUT", "Stick checking"),
                 ("SrRz", "Shot blocking"), ("VwrK", "Faceoffs")]),
    ("Physical", [("wsio", "Body checking"), ("rYOP", "Strength"), ("Okso", "Aggression"),
                  ("BUes", "Durability"), ("yBUg", "Fighting skill")]),
]

GOALIE_RATINGS = [
    ("Saves", [("qrTD", "Glove high"), ("xuje", "Glove low"), ("lIcv", "Stick high"),
               ("mhsm", "Stick low"), ("RNMn", "Five hole")]),
    ("Movement", [("AdEb", "Speed"), ("qYyp", "Agility"), ("jxLo", "Shot recovery"),
                  ("DjIk", "Endurance"), ("BUes", "Durability")]),
    ("Reads", [("Bgdf", "Positioning"), ("HXim", "Vision"), ("quhN", "Breakaway"),
               ("ZaRf", "Poise"), ("Okso", "Aggression")]),
    ("Puck handling", [("HKiS", "Rebound control"), ("PhqU", "Poke check"),
                       ("dURo", "Passing")]),
]

# The game's mask styles, by their number in Goalie Equipment and in the names of the mask files.
MASK_STYLES = {0: "Standard", 1: "Hasek-style", 2: "Tretiak-style", 3: "Classic 1", 4: "Classic 2", 5: "Classic 3",
               6: "Bird cage", 7: "Special", 8: "No mask"}
# Which paint a team's starter and backup wear in each style, in Teams. The table has none for the last two styles.
TEAM_MASKS = {0: ("nNHq", "qWuA"), 1: ("UObF", "SYuC"), 2: ("NbjQ", "gvtV"), 3: ("yoDb", "gJtT"), 4: ("OVie", "Wskq"),
              5: ("luWt", "makw"), 6: ("gjKM", "MRnf")}

# Teams.iIBl, which the XML calls League Group. In the original game each one is a league, and the first
# twelve are in the order of Teams.xMjj (League), from 0. The game goes by xMjj, but some converters renumber it.
LEAGUES = {
    0: ("NHL", "NHL"),
    7: ("AHL", "AHL"),
    18: ("SHL", "Sweden (SHL)"),
    16: ("Liiga", "Finland (Liiga)"),
    17: ("DEL", "Germany (DEL)"),
    14: ("ELH", "Czech Republic (ELH)"),
    15: ("NLA", "Switzerland (NLA)"),
    19: ("CHL", "Champions Hockey League"),
    38: ("INTL", "International"),
    20: ("OHL", "OHL"),
    27: ("QMJHL", "QMJHL"),
    31: ("WHL", "WHL"),
    35: ("SPEC", "Special teams"),
    48: ("CUST", "Custom and EASHL"),
}
LEAGUE_ORDER = list(LEAGUES)
GAME_LEAGUES = LEAGUE_ORDER[:12]
# The values of Teams.xMjj after those. Their teams are in the groups of other leagues. The last one, 15, has the
# two EASHL teams, and mods put the teams they don't use there.
MORE_GAME_LEAGUES = {12: ("PROS", "Top Prospects"), 13: ("CUSTOM", "Custom teams"), 14: ("WC", "Winter Classic")}
NO_LEAGUE = 15
OTHER_TEAMS = (35, 48)  # special and custom teams
# Teams.xMjj values from here up are leagues added by mods.
FIRST_ADDED_LEAGUE = 16

# Country codes as labelled by Puck's NHL Modding Studio (nationality.toml, MIT).
NATIONALITIES = {
    0: "Canada", 14: "United States", 66: "Denmark", 67: "Finland", 68: "Norway",
    69: "Sweden", 70: "Belarus", 71: "Estonia", 72: "Kazakhstan", 74: "Latvia",
    75: "Lithuania", 76: "Russia", 77: "Ukraine", 78: "Austria", 81: "Croatia",
    82: "Czech Republic", 83: "England", 84: "France", 85: "Germany", 86: "Hungary",
    87: "Italy", 89: "Netherlands", 91: "Poland", 92: "Romania", 93: "Scotland",
    95: "Slovakia", 96: "Slovenia", 97: "Switzerland", 98: "Australia", 109: "Japan",
    110: "Liberia",
}
NO_NATIONALITY = 127

SKATER_GEAR = "xmja"
GOALIE_GEAR = "fMVl"

# Red, green and blue fields for each color zone of a goalie's gear.
# The file has them the other way round, blue first. Team colors are red first.
GOALIE_COLORS = {
    "pads": [
        ("UiLD", "prrg", "xRvH"),
        ("CVIo", "zIwv", "Husc"),
        ("GHIO", "zGwt", "jssK"),
        ("QORH", "tzFU", "dNBD"),
        ("wgRx", "JxFS", "RLBl"),
        ("azSK", "fayF", "ncCO"),
        ("iFSc", "TMyz", "DmCo"),
        ("vlEQ", "qskT", "SGUg"),
        ("vTEK", "mukx", "qIUi"),
    ],
    "blocker": [
        ("MfNM", "tidD", "RwdQ"),
        ("aIGv", "fJeU", "DjWj"),
        ("WGGJ", "fTeS", "bVWF"),
        ("QvzQ", "peXr", "lEPM"),
        ("kBzm", "ZQXx", "xOPa"),
        ("CKEF", "zDUe", "XpUJ"),
        ("ucEj", "LBUY", "HnUv"),
        ("PwSn", "SVic", "KTCD"),
        ("PqSp", "Wjim", "mJCN"),
    ],
    "trapper": [
        ("JuEb", "ATQo", "kVoD"),
        ("rRHg", "KALj", "uirw"),
        ("TfHu", "muLh", "ukrS"),
        ("dmyD", "gnCE", "oFib"),
        ("lcyZ", "UpCK", "Ezip"),
        ("PLxS", "qCJR", "aghu"),
        ("vNxw", "GQJL", "OOhg"),
        ("ihfE", "DkrL", "Huvs"),
        ("Grfy", "bird", "DAvu"),
    ],
    "stick": [
        ("BKnV", "EDzu", "MhDJ"),
        ("Xdkm", "ioEd", "qyAq"),
        ("nnkA", "OmEb", "yEAM"),
    ],
}

# What each team's gear looks like, with a row for each kind (jJpM), variant (FccT) and era (VhbR). TKWL is
# the brand, which is 0 in the rows for every brand.
TEAM_GEAR = "hHbv"
TEAM_GEAR_KINDS = {"gloves": 5, "helmet": 8}
# Red, green and blue fields for each of the nine zones. This table has blue first, too.
TEAM_GEAR_COLORS = [
    ("VaOV", "QnCG", "IByh"),
    ("Tssg", "OZgb", "GHIQ"),
    ("SCSn", "PLSw", "HZib"),
    ("PVgG", "SwoV", "KuQC"),
    ("OjCJ", "TeyG", "LIml"),
    ("QBEw", "VQkn", "NOUA"),
    ("RLCb", "UCSg", "MgSz"),
    ("WbNC", "LmNh", "DYdG"),
    ("Xtnl", "KYzW", "CiDJ"),
]

# Teams.iIBl of the three junior leagues, and the Player Bios "CHL League" value of each.
JUNIOR_LEAGUES = {20: 10, 27: 11, 31: 12}
NO_JUNIOR_LEAGUE = 1

# A team's jerseys, in the order the game lists them (tYnx). The team (mCXg) is Teams.vfEq.
JERSEYS = "xjgw"
# What the game calls a jersey (UuZg), and the keys of those names in its language file.
JERSEY_CALLED = {0: "Home", 1: "Away", 2: "Alternate", 3: "2006-07 Home", 4: "2006-07 Away", 5: "2006-07 2nd Home",
                 6: "Its own name"}
HOME_JERSEY, OWN_NAME = 0, 6
JERSEY_CUTS = {0: "Classic", 1: "Reebok Edge"}
