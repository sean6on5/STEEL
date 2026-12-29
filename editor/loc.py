"""Reads and changes the game's language databases, such as fe/loc/nhl_eng_us.db, which modders call LOC files.

The file is an EA database with one table. Each row has the hash of a key, and where the key and its text start in the
block after the rows. The rows are in the order of the hashes, so the game can look them up. Keys and texts are packed
with one Huffman tree, which is at the start of that block. The tree is kept as it is, so a text can only have
characters that are in it. Everything that isn't changed is copied as it was.
"""

import os
import struct
import zlib

from . import masks
from .dbfile import ChangedOnDisk, _stamp, crc
from .player_form import EditError

KEY, TEXT, HASH = 13, 14, 3  # the kinds of columns
MOST_KEY, MOST_TEXT = 100, 4000  # bytes, from the columns' sizes in the game's meta XML
CHECKSUM = 4
NOTHING = 0xFFFFFFFF  # where an empty text is


def key_hash(key):
    """A CRC-32 that starts from 0, with one bit of each character ignored so that capitals don't matter."""
    return zlib.crc32(bytes(c & 0xDF for c in key.encode()), 0xFFFFFFFF) ^ 0xFFFFFFFF


class Loc:
    def __init__(self, data, path=None, stamp=None):
        """`path` is where it's saved, and `stamp` tells if the file there was changed since, or is None if there is none."""
        self.path, self.stamp = path, stamp
        self._read(data)

    def _read(self, data):
        if data[:2] != b"DB" or struct.unpack_from(">I", data, 16)[0] != 1:
            raise ValueError("not a language database")
        self.data = data
        self.start = 32 + struct.unpack_from(">I", data, 28)[0]
        self.size, = struct.unpack_from(">I", data, self.start + 8)
        packed, self.most, count = struct.unpack_from(">IHH", data, self.start + 16)
        columns = {}
        for i in range(data[self.start + 28]):
            kind, bit = struct.unpack_from(">II", data, self.start + 40 + i * 16)
            columns.setdefault(kind, bit // 8)
        self.columns = [columns[kind] for kind in (KEY, TEXT, HASH)]
        self.records = self.start + 40 + data[self.start + 28] * 16
        heap = self.records + self.most * self.size
        self.heap = data[heap:heap + packed]
        if len(self.heap) != packed or count > self.most:
            raise ValueError("damaged")
        self.rows = {}  # {hash: (where its key is, where its text is, the row)}
        for i in range(count):
            row = data[self.records + i * self.size:self.records + (i + 1) * self.size]
            key, text, number = (struct.unpack_from(">I", row, at)[0] for at in self.columns)
            self.rows[number] = key, text, row
        self.codes, self.steps = None, {}
        self.changed = {}  # {hash: (key, text)}, as bytes

    # ── Reading ────────────────────────────────────────────────────────────

    def _step(self, node, byte):
        """The letters that one packed byte finishes, and where in the tree it ends."""
        letters, tree = bytearray(), self.heap
        for bit in range(7, -1, -1):
            at = node * 4 + (byte >> bit & 1) * 2
            node = tree[at]
            if not node:
                letters.append(tree[at + 1])
        return bytes(letters), node

    def _unpack(self, at, prefix):
        if at == NOTHING:
            return b""
        length = int.from_bytes(self.heap[at:at + prefix], "big")
        at += prefix
        found, node, steps = bytearray(), 0, self.steps
        while len(found) < length:
            step = node << 8 | self.heap[at]
            if step not in steps:
                steps[step] = self._step(node, self.heap[at])
            letters, node = steps[step]
            found += letters
            at += 1
        return bytes(found[:length])

    def _get(self, number):
        """(key, text) as bytes, or None."""
        if number in self.changed:
            return self.changed[number]
        if number not in self.rows:
            return None
        key, text, _ = self.rows[number]
        return self._unpack(key, 1), self._unpack(text, 2)

    def find(self, keys):
        """{key: text} for the keys that are in the file. Keys match in any case."""
        found = {}
        for key in keys:
            entry = self._get(key_hash(key))
            if entry and entry[0].lower() == key.encode().lower():
                found[key] = entry[1].decode(errors="replace")
        return found

    def spelled(self, key):
        """A key the way the file has it."""
        entry = self._get(key_hash(key))
        return entry[0].decode(errors="replace") if entry else key

    def all(self):
        """[(key, text)]"""
        numbers = [*self.rows, *(n for n in self.changed if n not in self.rows)]
        return [tuple(part.decode(errors="replace") for part in self._get(n)) for n in numbers]

    # ── Changing ───────────────────────────────────────────────────────────

    @property
    def dirty(self):
        return bool(self.changed)

    def _code(self):
        if self.codes is None:
            self.codes, todo = {}, [(0, "")]
            while todo:
                node, bits = todo.pop()
                for side in (0, 1):
                    then, letter = self.heap[node * 4 + side * 2:node * 4 + side * 2 + 2]
                    if then:
                        todo.append((then, f"{bits}{side}"))
                    else:
                        self.codes.setdefault(letter, f"{bits}{side}")
        return self.codes

    def _pack(self, text, prefix):
        codes = self._code()
        bits = "".join(codes[byte] for byte in text)
        bits += "0" * (8 - len(bits) % 8)  # the game's own have a whole byte more if they'd fit exactly
        return len(text).to_bytes(prefix, "big") + int(bits, 2).to_bytes(len(bits) // 8, "big")

    def _checked(self, text, most, what):
        raw = text.encode()
        if len(raw) > most:
            raise EditError(f"That {what} is too long. The file has room for {most:,} characters.")
        lacking = dict.fromkeys(c for c in text if any(byte not in self._code() for byte in c.encode()))
        if lacking:
            raise EditError(f"The game's language file has no {' or '.join(lacking)} in it, so the {what} can't have that.")
        return raw

    def edit(self, changes):
        """Changes texts, or adds ones that aren't there yet: {key: text}. If any is refused, nothing is changed."""
        ready = {}
        for key, text in changes.items():
            if not isinstance(text, str) or not key.strip():
                raise EditError("Bad request.")
            number = key_hash(key)
            now = self._get(number)
            if now and now[0].lower() != key.encode().lower():
                raise EditError(f"The game can't tell {key} from {now[0].decode(errors='replace')}, so choose another name.")
            text = text.replace("\r\n", "\n")
            if now and b"\r" in now[1]:  # line breaks stay the kind they were
                text = text.replace("\n", "\r\n" if b"\r\n" in now[1] else "\r")
            ready[number] = now[0] if now else self._checked(key, MOST_KEY, "name"), self._checked(text, MOST_TEXT, "text")
        if len(self.rows) + sum(n not in self.rows for n in {**self.changed, **ready}) > 0xFFFF:
            raise EditError("The language file can't hold any more texts.")
        for number, entry in ready.items():
            stored = number in self.rows and self._unpack(self.rows[number][1], 2)
            if stored == entry[1] and stored is not False:
                self.changed.pop(number, None)
            else:
                self.changed[number] = entry

    # ── Saving ─────────────────────────────────────────────────────────────

    def to_bytes(self):
        """The whole file. The packed texts stay in their order, with new ones at the end."""
        places = sorted({at for key, text, _ in self.rows.values() for at in (key, text)} - {NOTHING})
        ends = dict(zip(places, [*places[1:], len(self.heap)]))
        texts = {self.rows[n][1]: n for n in self.changed if n in self.rows and self.rows[n][1] != NOTHING}
        heap = bytearray(self.heap[:places[0]] if places else self.heap)
        moved = {NOTHING: NOTHING}

        def add(value, prefix):
            if not value:
                return NOTHING
            heap.extend(self._pack(value, prefix))
            return len(heap) - len(self._pack(value, prefix))
        for at in places:
            if at in texts:
                moved[at] = add(self.changed[texts[at]][1], 2)
            else:
                moved[at] = len(heap)
                heap += self.heap[at:ends[at]]
        key_at, text_at, hash_at = self.columns
        rows = {}
        for number, (key, text, row) in self.rows.items():
            row = bytearray(row)
            struct.pack_into(">I", row, key_at, moved[key])
            struct.pack_into(">I", row, text_at, moved[text] if text != NOTHING or number not in self.changed
                             else add(self.changed[number][1], 2))
            rows[number] = row
        for number, (key, text) in self.changed.items():
            if number in rows:
                continue
            row = rows[number] = bytearray(self.size)
            struct.pack_into(">I", row, key_at, add(key, 1))
            struct.pack_into(">I", row, text_at, add(text, 2))
            struct.pack_into(">I", row, hash_at, number)
        most = max(self.most, len(rows))
        out = bytearray(self.data[:self.records])
        # New rows go where their hash belongs. Without any, the order stays what it was.
        order = rows if len(rows) == len(self.rows) else sorted(rows)
        out += b"".join(rows[n] for n in order) + bytes((most - len(rows)) * self.size) + heap
        out += bytes(4 - len(out) % 4) + bytes(CHECKSUM)  # at least one, like the game's own
        struct.pack_into(">I", out, 8, len(out))
        struct.pack_into(">IHH", out, self.start + 16, len(heap), most, len(rows))
        struct.pack_into(">I", out, 20, crc(out[:20]))
        struct.pack_into(">I", out, self.start, crc(out[24:32]))
        struct.pack_into(">I", out, self.start + 36, crc(out[self.start + 4:self.start + 36]))
        struct.pack_into(">I", out, len(out) - CHECKSUM, crc(out[self.start + 40:-CHECKSUM]))
        return bytes(out)

    def save(self, path=None, force=False):
        """Saves it in the mod. The first file that is replaced is kept as a .bak file."""
        path = path or self.path
        now = _stamp(path) if os.path.exists(path) else None
        if not force and now != self.stamp:
            raise ChangedOnDisk(f"{os.path.basename(path)} was changed by another program after you opened it.")
        data = self.to_bytes()
        masks.write(path, data, backup=True)
        self.stamp = _stamp(path)
        self._read(data)
