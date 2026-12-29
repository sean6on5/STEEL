"""A jersey's name map: a small picture that says where the name, the numbers and the patches go on the jersey.

It covers the same surface as the jersey's own texture. The alpha of each pixel says what goes there, by the numbers in
KINDS, and is 255 where nothing does. The game puts each thing in the area that has its number. Most areas are
rectangles, but some names are curved, so an area keeps its shape when it moves.
"""

from collections import namedtuple

from . import images, masks, teamart
from .images import ImageError, Texture

# Where areas overlap, the later one here covers the other, like in the game's own maps.
KINDS = {0: "Name", 1: "Back number", 2: "Right arm number", 3: "Left arm number", 6: "Front number",
         7: "Stanley Cup Final patch", 5: "Captain’s letter"}
NOTHING = 255
MAP, JERSEY, FONT = "uniformplaces", "uniformjersey", "uniformfont"
SIDE = 256  # of the maps in the game
MOST = 32  # areas in one map
# Where the game's own jerseys mostly have each: left, top, width and height.
USUAL = {0: (90, 84, 76, 12), 1: (99, 36, 59, 46), 2: (58, 112, 17, 23), 3: (181, 112, 17, 23), 5: (143, 151, 15, 15),
         6: (112, 158, 18, 15), 7: (104, 153, 12, 12)}
FONT_SIDE = 512  # what the letters are looked for in, and shown from

# `rows` has [(start, end)] for each line, counted from the area's left. The end is the first pixel after it.
Area = namedtuple("Area", "kind x y w h rows")


def _pieces(lines):
    """The connected pieces in a picture given as {value: [(start, end)]} for each line: [(value, [(y, start, end)])]"""
    pieces, above = [], {}
    for y, line in enumerate(lines):
        now = {}
        for value, runs in line.items():
            for start, end in runs:
                piece = [value, [(y, start, end)]]
                for other_start, other_end, other in above.get(value, ()):
                    while len(other) == 1:  # it became part of another
                        other = other[0]
                    if other_start < end and start < other_end and other is not piece:
                        other[1] += piece[1]
                        piece[:] = [other]
                        piece = other
                now.setdefault(value, []).append((start, end, piece))
                pieces.append(piece)
        above = now
    found = {id(piece): (piece[0], piece[1]) for piece in pieces if len(piece) == 2}
    return list(found.values())


def _runs(values, wanted):
    """{value: [(start, end)]} for one line."""
    found, start = {}, 0
    for x in range(1, len(values) + 1):
        if x == len(values) or values[x] != values[start]:
            if values[start] in wanted:
                found.setdefault(values[start], []).append((start, x))
            start = x
    return found


def _bounds(spans):
    x, y = min(start for _, start, _ in spans), min(y for y, _, _ in spans)
    return x, y, max(end for _, _, end in spans) - x, max(y for y, _, _ in spans) + 1 - y


def _amount(spans):
    return sum(end - start for _, start, end in spans)


def areas(picture):
    """The areas in a map. Some maps were saved with soft edges, and those pixels have numbers that mean nothing or
    something else, so tiny pieces don't count."""
    alpha, width = picture.pixels[3::4], picture.width
    pieces = _pieces([_runs(alpha[y * width:(y + 1) * width], KINDS) for y in range(picture.height)])
    largest = {}
    for kind, spans in pieces:
        largest[kind] = max(largest.get(kind, 0), _amount(spans))
    least = 16 * width * picture.height // SIDE ** 2
    found = []
    for kind, spans in pieces:
        if _amount(spans) < max(4, least, largest[kind] / 20):
            continue
        x, y, w, h = _bounds(spans)
        rows = [[] for _ in range(h)]
        for line, start, end in sorted(spans):
            rows[line - y].append((start - x, end - x))
        found.append(Area(kind, x, y, w, h, rows))
    return sorted(found, key=lambda area: (area.kind, area.x, area.y))


def is_plain(area):
    """Whether it's a whole rectangle."""
    return all(row == [(0, area.w)] for row in area.rows)


def plain(kind, x, y, w, h):
    return Area(kind, x, y, w, h, [[(0, w)]] * h)


def moved(area, x, y, w, h):
    """An area with its shape in another place and size."""
    if (w, h) == (area.w, area.h):
        return area._replace(x=x, y=y)
    rows = []
    for line in range(h):
        row = area.rows[(2 * line + 1) * area.h // (2 * h)]
        inside = [any(start <= (2 * spot + 1) * area.w // (2 * w) < end for start, end in row) for spot in range(w)]
        rows.append(_runs(inside, (True,)).get(True, []))
    return Area(area.kind, x, y, w, h, rows)


def draw(width, height, wanted):
    """The map with these areas, with all its smaller copies. Later ones cover earlier ones."""
    alpha = bytearray([NOTHING]) * (width * height)
    for area in wanted:
        for line, row in enumerate(area.rows, area.y):
            for start, end in row:
                alpha[line * width + area.x + start:line * width + area.x + end] = bytes([area.kind]) * (end - start)
    pixels = bytearray(b"\xff") * (width * height * 4)
    pixels[3::4] = alpha
    # The game's own maps have averages in the smaller copies too, even where areas meet.
    return images.shrunk(Texture("BGRA", width, height, bytes(pixels)))


# ── Letters ────────────────────────────────────────────────────────────────

# Every font has the same rows: the top and bottom, where the first cell starts and how wide cells are, all in parts of
# 512, and {name: the middle of it, in cells}. Marks between the letters are here to keep them apart, with other names.
def _row(names, start=0):
    return {name: start + i + .5 for i, name in enumerate(names)}


_GRID = (
    (0, 48, 0, 32, {**_row("ABCDEFGH"), "I": 8.25, "(": 8.75, **_row("JKL", 9), "'": 12.25, "M": 13, ".": 13.75, **_row("NO", 14)}),
    (48, 104, 0, 32, {**_row("PQRSTUV"), "W": 8, ")": 8.75, **_row("XYZ", 9), "-": 12.75}),
    (112, 240, 0, 80, _row("01234")), (240, 368, 0, 80, _row("56789")),
    (368, 448, 0, 48, _row([f"small{i}" for i in range(10)])),
    (76, 192, 408, 104, _row(["patchC"])), (192, 312, 408, 104, _row(["patchA"])))
MARKS = "('.)-"
_SLACK = 6  # letters can go over the edges of a cell by about this much


def letters(picture):
    """Where each letter and digit is in a font texture: {name: [left, top, width, height]} in parts of its size.
    Names are "A" to "Z", "0" to "9" for the back, "small0" to "small9" for the arms, and "patchC" and "patchA"."""
    side, found = picture.width, {}
    ink = [[value > 96 for value in row[3::4]] for row in images.rows(picture)]
    if side != picture.height or side < 128:
        return found

    def cut(y, left, right):
        """The emptiest line near one between two rows."""
        near = range(max(0, (y - _SLACK) * side // FONT_SIDE), min(side, (y + _SLACK) * side // FONT_SIDE + 1))
        return min(near, key=lambda line: (sum(ink[line][left:right]), abs(line - y * side // FONT_SIDE)))

    for top, bottom, start, step, names in _GRID:
        wide = step * side / FONT_SIDE
        left = start * side // FONT_SIDE
        right = min(side, left + round(wide * (max(names.values()) + .5)))
        first, last = cut(top, left, right), cut(bottom, left, right)
        lines = [_runs(line[left:right], (True,)) for line in ink[first:last]]
        cells = {name: [] for name in names}
        for _, spans in _pieces(lines):
            x, y, w, h = _bounds(spans)
            if w > 1.5 * wide:  # letters that touch are cut at the edges of their cells
                for name, middle in names.items():
                    a, b = round((middle - .5) * wide), round((middle + .5) * wide)
                    cells[name] += [(line, max(a, x), min(b, end)) for line, x, end in spans if x < b and a < end]
            else:
                cells[min(names, key=lambda name: abs(names[name] - (x + w / 2) / wide))] += spans
        for name, spans in cells.items():
            if name not in MARKS and _amount(spans) >= 20 * side / FONT_SIDE:
                x, y, w, h = _bounds(spans)
                found[name] = [(left + x) / side, (first + y) / side, w / side, h / side]
    return found


# ── The game's files ───────────────────────────────────────────────────────

def _open(game, key, numbers, widest=None):
    slot = teamart.find(key, numbers)
    source = game.texture_file(slot.path.format(*numbers))
    data = source and game.bytes_of(source[1])
    try:
        return teamart._read(slot, data, widest) if data else None
    except ImageError:
        return None


def _start(game, numbers):
    """(the numbers of the jersey whose map this one has or starts from, the map), or None if there are no maps."""
    if game.texture_file(teamart.find(MAP, numbers).path.format(*numbers)):
        picture = _open(game, MAP, numbers)
        if not picture:
            raise ImageError("The name map of this jersey can't be read.")
        return numbers, picture
    near = teamart._nearest(game, teamart.find(MAP, numbers), numbers)
    picture = near and _open(game, MAP, near)
    return (list(near), picture) if picture else None


def read(game, numbers):
    """What the page needs to edit a map."""
    found = _start(game, numbers)
    if not found:
        raise ImageError("Neither game folder has a name map to start from.")
    source, picture = found
    font = _open(game, FONT, numbers, FONT_SIDE)
    return {
        "width": picture.width, "height": picture.height, "stamp": teamart.stamp(game, MAP, source),
        "from": None if source == numbers else "_".join(map(str, source)),
        "kinds": [{"kind": kind, "title": title, "usual": USUAL[kind]} for kind, title in KINDS.items()],
        "areas": [{"kind": a.kind, "x": a.x, "y": a.y, "w": a.w, "h": a.h, "rows": None if is_plain(a) else a.rows}
                  for a in areas(picture)],
        "jersey": bool(_open(game, JERSEY, numbers, 4)),
        "letters": letters(font) if font else {},
    }


def write(game, numbers, stamp, wanted):
    """Puts a map with these areas in the mod. Each has a "kind", "x", "y", "w" and "h", and "shape" is the place in
    the list from `read` of the area it takes its shape from, or None for a rectangle. Returns what teamart.put does."""
    found = _start(game, numbers)
    if not found or teamart.stamp(game, MAP, found[0]) != stamp:
        raise ImageError("The name map has changed since you opened it. Close it and open it again.")
    picture = found[1]
    old, new = areas(picture), []
    if len(wanted) > MOST:
        raise ValueError
    for one in wanted:
        kind, *place = (one[key] for key in ("kind", "x", "y", "w", "h"))
        shape = one.get("shape")
        if any(type(value) is not int for value in (kind, *place)) or kind not in KINDS:
            raise ValueError
        x, y, w, h = place
        if x < 0 or y < 0 or w < 1 or h < 1 or x + w > picture.width or y + h > picture.height:
            raise ValueError
        if shape is None:
            new.append(plain(kind, *place))
        elif type(shape) is int and 0 <= shape < len(old):
            new.append(moved(old[shape]._replace(kind=kind), *place))
        else:
            raise ValueError
    new.sort(key=lambda area: list(KINDS).index(area.kind))
    return teamart.put(game, MAP, numbers, masks.to_dds(draw(picture.width, picture.height, new)))
