"""Builds a small roster file in EA's DB format, so tests need no game data."""

import struct

from editor import fields as f
from eadb import FTYPE_STRING, FTYPE_UINT, EAField

TEXT = {"HdeP": 32, "QbMR": 32, "MFzJ": 32, "YmkJ": 48, "QNTI": 32, "xsnn": 8, "bAFc": 48, "bhQD": 48}
AI = {code for _, items in f.SKATER_RATINGS + f.GOALIE_RATINGS for code, _ in items} | {"wBIz", "eWUF"}
LAYOUT = {
    f.BIOS: ["wBIz", "dXSB", "HdeP", "QbMR", "vjla", "GRkp", "sVRt", "ypBQ", "sNZW", "qFnd", "JKLp",
             "Kswi", "MFzJ", "Lelh"],
    f.PLAYER_INDEX: ["vfEq", "ykFq"],
    f.SKATER_AI: sorted(AI),
    f.GOALIE_AI: sorted(AI),
    f.ROSTERS: ["dXSB", "XSWT", "sVRt", "mCcl"],
    f.FREE_AGENTS: ["XSWT"],
    f.TEAMS: ["vfEq", "YmkJ", "QNTI", "xsnn", "xMjj", "iIBl", "buDa", "ZXmA", "Mqej", "EUWQ", "XLfd",
              "iCHm", "qEvF"],
    f.ARENAS: ["vfEq", "bAFc", "bhQD", "wCAJ", "TiNo"],
}


def _table(codes, rows):
    fields, offset = [], 0
    for code in codes:
        bits = TEXT[code] * 8 if code in TEXT else 24
        fields.append(EAField(code, FTYPE_STRING if code in TEXT else FTYPE_UINT, offset, bits))
        offset += bits
    size = offset // 8
    out = bytearray(40)
    struct.pack_into(">I", out, 8, size)
    struct.pack_into(">HH", out, 20, len(rows), len(rows))
    out[28] = len(fields)
    for field in fields:
        out += struct.pack(">II", field.ftype, field.bit_offset)
        out += field.name[::-1].encode() + struct.pack(">I", field.bit_count)
    for row in rows:
        raw = bytearray(size)
        for field in fields:
            field.write(raw, row.get(field.name, "" if field.name in TEXT else 0))
        out += raw
    return out


def write_roster(path, skip=()):
    rows = {
        f.BIOS: [
            {"wBIz": 100, "dXSB": 1, "HdeP": "Wayne", "QbMR": "Gretzky", "vjla": 0, "sVRt": 99, "ypBQ": 18,
             "sNZW": 65, "qFnd": 61, "JKLp": 0, "Kswi": 25, "MFzJ": "Brantford", "Lelh": 0},
            {"wBIz": 200, "dXSB": 0, "HdeP": "Žigmund", "QbMR": "Pálffy", "vjla": 2, "GRkp": 0, "ypBQ": 16,
             "sNZW": 0, "Lelh": 95},
            {"wBIz": 300, "dXSB": 2, "HdeP": "Dominik", "QbMR": "Hasek", "vjla": 4, "Lelh": 82},
            {"wBIz": 400, "dXSB": 0, "HdeP": "Lost", "QbMR": "Player", "vjla": 3, "Lelh": 127},
            {"wBIz": 500},  # unused created-player slot
        ],
        f.PLAYER_INDEX: [{"vfEq": 1, "ykFq": 100}, {"vfEq": 2, "ykFq": 200}, {"vfEq": 3, "ykFq": 300}],
        f.SKATER_AI: [{"wBIz": 100, "eWUF": 63, "dURo": 62}, {"wBIz": 200, "eWUF": 50}],
        f.GOALIE_AI: [{"wBIz": 300, "eWUF": 60, "qrTD": 40}],
        f.ROSTERS: [{"dXSB": 0, "XSWT": 1, "sVRt": 99, "mCcl": 1}, {"dXSB": 1, "XSWT": 3, "sVRt": 39},
                    {"dXSB": 1, "XSWT": 1, "sVRt": 9, "mCcl": 2}],
        f.FREE_AGENTS: [{"XSWT": 2}],
        f.TEAMS: [
            {"vfEq": 0, "YmkJ": "Edmonton Oilers", "QNTI": "Edmonton", "xsnn": "EDM", "iIBl": 0, "buDa": 7,
             "ZXmA": 255, "Mqej": 102, "EUWQ": 3},
            {"vfEq": 1, "YmkJ": "Oulun Kärpät", "QNTI": "Oulu", "xsnn": "KÄR", "xMjj": 15, "iIBl": 16, "buDa": 99},
            {"vfEq": 2, "YmkJ": "SKA", "xMjj": 22, "iIBl": 48, "buDa": 7},
        ],
        f.ARENAS: [{"vfEq": 7, "bAFc": "Northlands Coliseum", "bhQD": "Edmonton, AB", "wCAJ": 17100, "TiNo": 100}],
    }
    tables = {name: _table(codes, rows[name]) for name, codes in LAYOUT.items() if name not in skip}
    directory, body = bytearray(), bytearray()
    for name, data in tables.items():
        directory += name[::-1].encode() + struct.pack(">I", len(body))
        body += data
    size = 24 + len(directory) + len(body) + 4
    header = struct.pack(">2sHIIIII", b"DB", 8, 0, size, 0, len(tables), 0)
    path.write_bytes(header + directory + body + bytes(4))
    return path
