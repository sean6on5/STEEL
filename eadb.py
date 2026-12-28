"""
EA .DB file parser/writer for NHL: Legacy Edition roster files.

Pure Python — handles the big-endian TDB format used by EA games.
Based on the parser shared in the stock_team_equipment_editor tool.
"""

import struct


# ── CRC-32 calculation ────────────────────────────────────────────────────────

def _build_crc_table():
    POLY, table = 0x04C11DB7, [0] * 16
    crc = 0x80000000
    i = 1
    while i < 16:
        crc = (((crc << 1) ^ POLY) if (crc & 0x80000000) else (crc << 1)) & 0xFFFFFFFF
        for j in range(i):
            table[i + j] = (crc ^ table[j]) & 0xFFFFFFFF
        i <<= 1
    return table


_CRC_TABLE = _build_crc_table()


def _crc32_be_raw(data, length, start=0):
    crc = 0xFFFFFFFF
    for i in range(length):
        crc ^= data[start + i] << 24
        crc &= 0xFFFFFFFF
        crc = ((crc << 4) & 0xFFFFFFFF) ^ _CRC_TABLE[(crc >> 28) & 0xF]
        crc = ((crc << 4) & 0xFFFFFFFF) ^ _CRC_TABLE[(crc >> 28) & 0xF]
    return (crc ^ 0xFFFFFFFF) & 0xFFFFFFFF


def calc_crc(data, length, start=0):
    return (~_crc32_be_raw(data, length, start)) & 0xFFFFFFFF


# ── Bit-stream utilities (big-endian bit packing) ─────────────────────────────

def read_bits(data, bit_offset, bit_count):
    first = bit_offset >> 3
    last = (bit_offset + bit_count + 7) >> 3
    chunk = int.from_bytes(data[first:last], "big")
    spare = (last << 3) - (bit_offset + bit_count)
    return (chunk >> spare) & ((1 << bit_count) - 1)


def write_bits(data, bit_offset, bit_count, value):
    mask = 1 << (bit_count - 1)
    for i in range(bit_count):
        byte_idx = (bit_offset + i) >> 3
        bit_idx = 7 - ((bit_offset + i) & 7)
        if value & mask:
            data[byte_idx] |= (1 << bit_idx)
        else:
            data[byte_idx] &= ~(1 << bit_idx) & 0xFF
        mask >>= 1


# ── Field type constants ──────────────────────────────────────────────────────

FTYPE_STRING, FTYPE_BINARY, FTYPE_SINT, FTYPE_UINT, FTYPE_FLOAT = 0, 1, 2, 3, 4
INFO_SIZE = 40
FIELD_SIZE = 16


class EAField:
    def __init__(self, name, ftype, bit_offset, bit_count):
        self.name = name
        self.ftype = ftype
        self.bit_offset = bit_offset
        self.bit_count = bit_count

    def read(self, raw):
        if self.ftype == FTYPE_STRING:
            bo = self.bit_offset >> 3
            bc = self.bit_count >> 3
            # NHL Legacy stores names as UTF-8; fall back to latin-1 for any
            # field that turns out to be in another single-byte encoding.
            data = bytes(raw[bo:bo + bc]).rstrip(b'\x00')
            try:
                return data.decode('utf-8')
            except UnicodeDecodeError:
                return data.decode('latin-1', errors='replace')
        if self.ftype == FTYPE_BINARY:
            bo, bc = self.bit_offset >> 3, self.bit_count >> 3
            return ''.join(f'{raw[bo + i]:02X}' for i in range(bc))
        v = read_bits(raw, self.bit_offset, self.bit_count)
        if self.ftype == FTYPE_SINT:
            v = (v ^ (1 << (self.bit_count - 1))) - (1 << (self.bit_count - 1))
        return str(v)

    def write(self, raw, value):
        if self.ftype == FTYPE_STRING:
            bo, bc = self.bit_offset >> 3, self.bit_count >> 3
            # Encode as UTF-8, truncate to field byte width, pad with NUL.
            encoded = value.encode('utf-8')[:bc]
            for i in range(bc):
                raw[bo + i] = encoded[i] if i < len(encoded) else 0
            return
        if self.ftype == FTYPE_BINARY:
            bo, bc = self.bit_offset >> 3, self.bit_count >> 3
            v = value.ljust(bc * 2, '0')
            for i in range(bc):
                raw[bo + i] = int(v[i * 2:i * 2 + 2], 16)
            return
        try:
            iv = int(value)
        except ValueError:
            return
        iv = iv & ((1 << self.bit_count) - 1)
        write_bits(raw, self.bit_offset, self.bit_count, iv)


class EARecord:
    def __init__(self, fields, raw_bytes):
        self.fields = fields
        self._fmap = {f.name: f for f in fields}
        self.raw = bytearray(raw_bytes)

    def get(self, name):
        f = self._fmap.get(name)
        return f.read(self.raw) if f else ""

    def get_int(self, name):
        """Convenience: returns int, or None if field is missing/unparseable."""
        v = self.get(name)
        try:
            return int(v)
        except (ValueError, TypeError):
            return None

    def set(self, name, value):
        f = self._fmap.get(name)
        if f:
            f.write(self.raw, value)


class EATable:
    def __init__(self):
        self.name = ""
        self.offset_from_index = 0
        self.prior_crc = 0
        self.unknown_2 = 0
        self.len_bytes = 0
        self.len_bits = 0
        self.zero = 0
        self.max_records = 0
        self.cur_records = 0
        self.unknown_3 = 0
        self.num_fields = 0
        self.index_count = 0
        self.zero2 = 0
        self.zero3 = 0
        self.header_crc = 0
        self.field_start = 0
        self.data_start = 0
        self.fields = []
        self.records = []


class EADatabase:
    def __init__(self):
        self.data = bytearray()
        self.header_word = 0
        self.version = 0
        self.unknown_1 = 0
        self.db_size = 0
        self.zero = 0
        self.table_count = 0
        self.header_crc = 0
        self.start_data = 0
        self.tables = []
        self.path = ""

    def load(self, path):
        with open(path, "rb") as f:
            self.data = bytearray(f.read())
        self.path = path
        d = self.data

        if d[0] != ord('D') or d[1] != ord('B'):
            raise ValueError("Not a valid EA .DB file (missing 'DB' magic)")

        self.header_word = struct.unpack_from(">H", d, 0)[0]
        self.version = struct.unpack_from(">H", d, 2)[0]
        self.unknown_1 = struct.unpack_from(">I", d, 4)[0]
        self.db_size = struct.unpack_from(">I", d, 8)[0]
        self.zero = struct.unpack_from(">I", d, 12)[0]
        self.table_count = struct.unpack_from(">I", d, 16)[0]
        self.header_crc = struct.unpack_from(">I", d, 20)[0]

        pos = 24
        self.tables = []
        for _ in range(self.table_count):
            t = EATable()
            t.name = chr(d[pos + 3]) + chr(d[pos + 2]) + chr(d[pos + 1]) + chr(d[pos])
            t.offset_from_index = struct.unpack_from(">I", d, pos + 4)[0]
            self.tables.append(t)
            pos += 8

        self.start_data = pos

        for t in self.tables:
            hp = self.start_data + t.offset_from_index
            t.prior_crc = struct.unpack_from(">I", d, hp + 0)[0]
            t.unknown_2 = struct.unpack_from(">I", d, hp + 4)[0]
            t.len_bytes = struct.unpack_from(">I", d, hp + 8)[0]
            t.len_bits = struct.unpack_from(">I", d, hp + 12)[0]
            t.zero = struct.unpack_from(">I", d, hp + 16)[0]
            t.max_records = struct.unpack_from(">H", d, hp + 20)[0]
            t.cur_records = struct.unpack_from(">H", d, hp + 22)[0]
            t.unknown_3 = struct.unpack_from(">I", d, hp + 24)[0]
            t.num_fields = d[hp + 28]
            t.index_count = d[hp + 29]
            t.zero2 = struct.unpack_from(">H", d, hp + 30)[0]
            t.zero3 = struct.unpack_from(">I", d, hp + 32)[0]
            t.header_crc = struct.unpack_from(">I", d, hp + 36)[0]
            t.field_start = hp + INFO_SIZE
            t.data_start = t.field_start + t.num_fields * FIELD_SIZE

            t.fields = []
            for i in range(t.num_fields):
                fp = t.field_start + i * FIELD_SIZE
                ftype = struct.unpack_from(">I", d, fp + 0)[0]
                foff = struct.unpack_from(">I", d, fp + 4)[0]
                fname = chr(d[fp + 11]) + chr(d[fp + 10]) + chr(d[fp + 9]) + chr(d[fp + 8])
                fbits = struct.unpack_from(">I", d, fp + 12)[0]
                t.fields.append(EAField(fname, ftype, foff, fbits))

            t.records = []
            for i in range(t.cur_records):
                rs = t.data_start + i * t.len_bytes
                t.records.append(EARecord(t.fields, d[rs:rs + t.len_bytes]))

    def get_table(self, name):
        for t in self.tables:
            if t.name == name:
                return t
        return None

    def save(self, path=None):
        if path is None:
            path = self.path
        d = self.data

        for t in self.tables:
            hp = self.start_data + t.offset_from_index
            struct.pack_into(">I", d, hp + 0, t.prior_crc)
            struct.pack_into(">I", d, hp + 4, t.unknown_2)
            struct.pack_into(">I", d, hp + 8, t.len_bytes)
            struct.pack_into(">I", d, hp + 12, t.len_bits)
            struct.pack_into(">I", d, hp + 16, t.zero)
            struct.pack_into(">H", d, hp + 20, t.max_records)
            struct.pack_into(">H", d, hp + 22, t.cur_records)
            struct.pack_into(">I", d, hp + 24, t.unknown_3)
            d[hp + 28] = t.num_fields
            d[hp + 29] = t.index_count
            struct.pack_into(">H", d, hp + 30, t.zero2)
            struct.pack_into(">I", d, hp + 32, t.zero3)

            for i, f in enumerate(t.fields):
                fp = t.field_start + i * FIELD_SIZE
                struct.pack_into(">I", d, fp + 0, f.ftype)
                struct.pack_into(">I", d, fp + 4, f.bit_offset)
                enc = f.name.encode('ascii')
                d[fp + 8] = enc[3]
                d[fp + 9] = enc[2]
                d[fp + 10] = enc[1]
                d[fp + 11] = enc[0]
                struct.pack_into(">I", d, fp + 12, f.bit_count)

            for i, rec in enumerate(t.records):
                rs = t.data_start + i * t.len_bytes
                d[rs:rs + t.len_bytes] = rec.raw

        self._calc_checksums()

        with open(path, "wb") as f:
            f.write(d[:self.db_size])

        self.path = path

    def _calc_checksums(self):
        d = self.data

        struct.pack_into(">I", d, 20, calc_crc(d, 20, 0))

        prior = calc_crc(d, self.table_count * 8, 24)

        for i, t in enumerate(self.tables):
            hp = self.start_data + t.offset_from_index

            h_crc = calc_crc(d, INFO_SIZE - 8, hp + 4)
            struct.pack_into(">I", d, hp + 36, h_crc)

            struct.pack_into(">I", d, hp, prior)

            data_start = hp + INFO_SIZE
            data_end = (self.start_data + self.tables[i + 1].offset_from_index
                        if i < len(self.tables) - 1 else self.db_size - 4)
            prior = calc_crc(d, data_end - data_start, data_start)

        struct.pack_into(">I", d, self.db_size - 4, prior)
