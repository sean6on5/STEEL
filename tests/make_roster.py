"""Builds a small roster file in EA's DB format, so tests need no game data."""

import struct

from editor import career, lines, player_form, strategies
from editor import fields as f
from eadb import FTYPE_STRING, FTYPE_UINT, EAField

TEXT = {"HdeP": 32, "QbMR": 32, "MFzJ": 32, "YmkJ": 48, "QNTI": 32, "xsnn": 8, "bAFc": 48, "bhQD": 48, "lyxL": 12, "rbPR": 8}
# Sizes that matter to a test. The rest are 24 bits, which holds anything.
BITS = {"sNZW": 8, "ypBQ": 5, "sVRt": 7, "kKhd": 13, "YKzW": 8, "GKKz": 8, **{code: 6 for code in player_form.TRAIT_SLOTS},
        **{code: 1 for code in (*lines.UNIT_OF, lines.DRESSED)},
        **{field.code: 3 if field.high < 8 else 5 for field in strategies.FIELDS.values() if isinstance(field, strategies.Dial)},
        **{field.code: 3 for field in strategies.FIELDS.values() if isinstance(field, strategies.Option)}}
STRATEGY = ["vfEq", *(field.code for field in strategies.FIELDS.values())]
AI = {code for _, items in f.SKATER_RATINGS + f.GOALIE_RATINGS for code, _ in items} | {"wBIz", "eWUF", "QgFs"}
LAYOUT = {
    f.BIOS: ["wBIz", "dXSB", "HdeP", "QbMR", "vjla", "GRkp", "sVRt", "ypBQ", "sNZW", "qFnd", "JKLp",
             "Kswi", "MFzJ", "Lelh", "pPaD", "YKzW", "kKhd", "ZbNy", "AEHM", "dCnv", "dbBW", "GowQ", "IhDG", "lOnr", "SvcL"],
    f.PLAYER_INDEX: ["vfEq", "ykFq"],
    f.SKATER_AI: sorted(AI) + player_form.TRAIT_SLOTS,
    f.GOALIE_AI: sorted(AI),
    f.SKATER_GEAR: ["wBIz", "wXFx", "AOOe", "NISO"],
    f.GOALIE_GEAR: ["wBIz", "mIUA", "sNrJ", "gcpj", "JOlt", *(code for zone in f.GOALIE_COLORS["pads"] for code in zone)],
    f.ROSTERS: ["dXSB", "XSWT", "sVRt", "mCcl", "QgFs", lines.DRESSED, *lines.UNIT_OF],
    f.FREE_AGENTS: ["XSWT"],
    f.TEAM_GEAR: ["vfEq", "dXSB", "jJpM", "TKWL", "VhbR", "FccT", *(code for zone in f.TEAM_GEAR_COLORS for code in zone)],
    f.TEAMS: ["vfEq", "YmkJ", "QNTI", "xsnn", "xMjj", "iIBl", "buDa", "ZXmA", "Mqej", "EUWQ", "XLfd",
              "iCHm", "qEvF", "lOnr", "rbPR", "erSL", "SqVn", "CsxT", "RREB", "OwTu", "CGMK", "kKYN", *(code for codes in f.TEAM_MASKS.values() for code in codes)],
    f.JERSEYS: ["mCXg", "tYnx", "cVLR", "GDQL", "FccT", "ddOX", "UuZg", "Ughr", "yFSM", "JpWa", "aEfN", "tWcJ", "vInP"],
    f.STRATEGIES: STRATEGY,
    f.SEASON_STRATEGIES: STRATEGY,
    f.ARENAS: ["vfEq", "bAFc", "bhQD", "wCAJ", "TiNo", "hDRl", "bEYE", "dxQr", "TeAh", "KFqt", "nyDr", "rgEi", "ZGZN", "UAEa", "ouSN", "psTs", "KRxJ", "ClpB"],
}


def _table(codes, rows, room=0):
    fields, offset = [], 0
    for code in codes:
        bits = TEXT[code] * 8 if code in TEXT else BITS.get(code, 24)
        if code in TEXT:
            offset = -(-offset // 8) * 8
        fields.append(EAField(code, FTYPE_STRING if code in TEXT else FTYPE_UINT, offset, bits))
        offset += bits
    size = -(-offset // 32) * 4
    out = bytearray(40)
    struct.pack_into(">I", out, 8, size)
    struct.pack_into(">HH", out, 20, len(rows) + room, len(rows))
    out[28] = len(fields)
    for field in fields:
        out += struct.pack(">II", field.ftype, field.bit_offset)
        out += field.name[::-1].encode() + struct.pack(">I", field.bit_count)
    for row in rows:
        raw = bytearray(size)
        for field in fields:
            field.write(raw, row.get(field.name, "" if field.name in TEXT else 0))
        out += raw
    return out + bytes(size * room)


def _write(path, tables, tail=b""):
    directory, body = bytearray(), bytearray()
    for name, data in tables.items():
        directory += name[::-1].encode() + struct.pack(">I", len(body))
        body += data
    size = 24 + len(directory) + len(body) + 4
    header = struct.pack(">2sHIIIII", b"DB", 8, 0, size, 0, len(tables), 0)
    path.write_bytes(header + directory + body + bytes(4) + tail)
    return path


def write_career_file(path):
    """A small nhlng.db with one old season for player 100."""
    tables = {f.BIOS: _table(["wBIz", "HdeP", "QbMR"], [{"wBIz": 100, "HdeP": "Wayne", "QbMR": "Gretzky"}])}
    sizes = {"wBIz": 14, "qFnd": 8, "xMjj": 1, "Uomt": 8, "ZMAR": 10, "beSh": 16, "oUlY": 6}
    for (goalie, phase), name in career.TABLES.items():
        columns = career.GOALIE if goalie else career.SKATER
        codes = ["wBIz", "qFnd", "xMjj", "lyxL", *(code for _, code, *_ in columns), "vNbh"]
        rows = [{"wBIz": 101, "qFnd": 80, "lyxL": "EDM", "VTsq": 79, "MERA": 51, "xEsZ": 86, "Yyym": 137,
                 "Uomt": 79, "vNbh": 3}] if (goalie, phase) == (False, "season") else []
        BITS.update(sizes)
        tables[name] = _table(codes, rows)
        for code in sizes:
            BITS.pop(code)
    return _write(path, tables)


def write_roster(path, skip=()):
    rows = {
        f.BIOS: [
            {"wBIz": 100, "dXSB": 1, "HdeP": "Wayne", "QbMR": "Gretzky", "vjla": 0, "sVRt": 99, "ypBQ": 18,
             "sNZW": 65, "qFnd": 61, "JKLp": 0, "Kswi": 25, "MFzJ": "Brantford", "Lelh": 0, "lOnr": 7},
            {"wBIz": 200, "dXSB": 0, "HdeP": "Žigmund", "QbMR": "Pálffy", "vjla": 2, "GRkp": 0, "ypBQ": 16,
             "sNZW": 0, "Lelh": 95},
            {"wBIz": 300, "dXSB": 2, "HdeP": "Dominik", "QbMR": "Hasek", "vjla": 4, "Lelh": 82, "lOnr": 7, "SvcL": 1},
            {"wBIz": 400, "dXSB": 0, "HdeP": "Lost", "QbMR": "Player", "vjla": 3, "Lelh": 127},
            {"wBIz": 500},  # unused created-player slot
        ],
        f.PLAYER_INDEX: [{"vfEq": 1, "ykFq": 100}, {"vfEq": 2, "ykFq": 200}, {"vfEq": 3, "ykFq": 300}],
        f.SKATER_AI: [{**{code: 60 for code in AI}, "wBIz": 100, "QgFs": 6, "dURo": 62, "wBhb": 3, "juxV": 12},
                      {"wBIz": 200}],
        f.GOALIE_AI: [{"wBIz": 300, "qrTD": 40}],
        f.SKATER_GEAR: [{"wBIz": 100, "wXFx": 61, "AOOe": 5, "NISO": 1}, {"wBIz": 200, "wXFx": 7}],
        f.GOALIE_GEAR: [{"wBIz": 300, "mIUA": 80, "JOlt": 9}],
        f.ROSTERS: [{"dXSB": 0, "XSWT": 1, "sVRt": 99, "mCcl": 1, "QgFs": 6}, {"dXSB": 1, "XSWT": 3, "sVRt": 39},
                    {"dXSB": 1, "XSWT": 1, "sVRt": 9, "mCcl": 2, "QgFs": 6}],
        f.FREE_AGENTS: [{"XSWT": 2}],
        f.TEAM_GEAR: [  # Edmonton's
            {"dXSB": 1, "jJpM": 5, "FccT": 2, "VaOV": 1}, {"dXSB": 1, "jJpM": 5, "TKWL": 12, "VaOV": 2},
            {"dXSB": 1, "jJpM": 5, "VaOV": 3, "QnCG": 4, "IByh": 5, "CiDJ": 6}, {"dXSB": 1, "jJpM": 5, "VhbR": 1, "VaOV": 7},
            {"dXSB": 1, "jJpM": 8, "FccT": 4, "VaOV": 8}, {"dXSB": 1, "jJpM": 8, "FccT": 1, "VaOV": 9},
            {"dXSB": 0, "jJpM": 5, "VaOV": 10}, {"vfEq": 7, "dXSB": 255}],
        f.TEAMS: [
            {"vfEq": 0, "YmkJ": "Edmonton Oilers", "QNTI": "Edmonton", "xsnn": "EDM", "iIBl": 0, "buDa": 7, "lOnr": 11, "rbPR": "EDM", "erSL": 2,
             "ZXmA": 255, "Mqej": 102, "EUWQ": 3, "nNHq": 11, "qWuA": 137},
            {"vfEq": 1, "YmkJ": "Oulun Kärpät", "QNTI": "Oulu", "xsnn": "KÄR", "xMjj": 15, "iIBl": 16, "buDa": 99, "nNHq": 12, "qWuA": 11},
            {"vfEq": 2, "YmkJ": "SKA", "xMjj": 22, "iIBl": 48, "buDa": 7},
            {"vfEq": 174, "YmkJ": "Acadie-Bathurst Titan", "xsnn": "BAT", "iIBl": 27},
        ],
        f.JERSEYS: [  # Edmonton's three, and the one of the second team
            {"mCXg": 0, "tYnx": 1, "cVLR": 1, "GDQL": 11, "FccT": 1, "ddOX": 1, "UuZg": 1, "Ughr": 1, "yFSM": 1, "JpWa": 1},
            {"mCXg": 0, "tYnx": 0, "cVLR": 1, "GDQL": 11, "yFSM": 1, "JpWa": 1},
            {"mCXg": 0, "tYnx": 2, "GDQL": 11, "FccT": 4, "ddOX": 4, "UuZg": 6},
            {"mCXg": 1, "cVLR": 1, "GDQL": 400, "yFSM": 1}],
        f.STRATEGIES: [{"vfEq": 1, "RBGh": 3}, {"vfEq": 0, "RBGh": 1, "TTVS": 2, "eRIF": 2, "CaPK": 3, "GwSz": 8}],
        f.SEASON_STRATEGIES: [{"vfEq": 0, "RBGh": 1}],
        f.ARENAS: [{"vfEq": 7, "bAFc": "Northlands Coliseum", "bhQD": "Edmonton, AB", "wCAJ": 17100, "TiNo": 100, "hDRl": 3, "bEYE": 11, "nyDr": 3, "KRxJ": 5}],
    }
    tables = {name: _table(codes, rows[name], 2 if name == f.JERSEYS else 0) for name, codes in LAYOUT.items() if name not in skip}
    return _write(path, tables, tail=b"\xdb" * 4)
