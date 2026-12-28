"""Reads the game's archives and undoes its compression. Nothing here writes to a file.

BIGF  small archives, such as one player card: p1082.big
EB    the big ones, such as cache.big, whose files are listed by folder
"""

import struct
import zlib

MAX_SIZE = 64 * 1024 * 1024
MAX_LIST = 64 * 1024 * 1024


class ArchiveError(ValueError):
    pass


def refpack(data):
    """Undoes EA's RefPack compression."""
    wide = 4 if data[0] & 0x80 else 3
    at = 2 + (wide if data[0] & 1 else 0)
    size = int.from_bytes(data[at:at + wide], "big")
    if size > MAX_SIZE:
        raise ArchiveError("too big")
    at += wide
    out = bytearray()
    while len(out) < size:
        first = data[at]
        if first < 0x80:
            literal, copy = first & 3, (first >> 2 & 7) + 3
            back = ((first & 0x60) << 3) + data[at + 1] + 1
            at += 2
        elif first < 0xC0:
            literal, copy = data[at + 1] >> 6, (first & 0x3F) + 4
            back = ((data[at + 1] & 0x3F) << 8) + data[at + 2] + 1
            at += 3
        elif first < 0xE0:
            literal, copy = first & 3, ((first & 0x0C) << 6) + data[at + 3] + 5
            back = ((first & 0x10) << 12) + (data[at + 1] << 8) + data[at + 2] + 1
            at += 4
        else:
            literal, copy, back = (first & 3 if first >= 0xFC else ((first & 0x1F) << 2) + 4), 0, 1
            at += 1
        out += data[at:at + literal]
        at += literal
        if copy:
            start = len(out) - back
            if start < 0:
                raise ArchiveError("damaged")
            # A copy can run into the bytes it is writing, which repeats them.
            piece = out[start:start + copy]
            out += (piece * (copy // len(piece) + 1))[:copy]
        if first >= 0xFC:
            break
    if len(out) < size:
        raise ArchiveError("damaged")
    return bytes(out[:size])


def chunkzip(data):
    first, second = struct.unpack_from(">II", data, 8)
    aligned = first <= 2
    if aligned:
        size, _, chunks = struct.unpack_from(">III", data, 12)
        offset = 40
    else:
        size, chunks, offset = first, -(-first // second), 16
    if size > MAX_SIZE:
        raise ArchiveError("too big")
    out = bytearray()
    for _ in range(chunks):
        if aligned:
            offset += (8 - offset) % 16
        length, = struct.unpack_from(">I", data, offset)
        offset += 8 if aligned else 4
        chunk = data[offset:offset + length]
        offset += length
        try:
            out += zlib.decompressobj(-15).decompress(chunk, MAX_SIZE)
        except zlib.error:
            out += zlib.decompressobj().decompress(chunk, MAX_SIZE)
    return bytes(out[:size])


def unpack(data):
    """The data without its compression, if it has one we know."""
    try:
        if data[:8] == b"chunkzip":
            return chunkzip(data)
        if len(data) > 5 and data[1] == 0xFB and data[0] & 0x3E == 0x10:
            return refpack(data)
    except (IndexError, struct.error, zlib.error) as ex:
        raise ArchiveError("damaged") from ex
    return data


def _bigf(head):
    count, = struct.unpack_from(">I", head, 8)
    at, files = 16, {}
    for _ in range(count):
        offset, size = struct.unpack_from(">II", head, at)
        end = head.index(b"\0", at + 8)
        files[head[at + 8:end].decode("latin-1").replace("\\", "/").lower()] = (offset, size)
        at = end + 1
    return files


def _eb(head):
    count, = struct.unpack_from(">I", head, 4)
    names, = struct.unpack_from(">I", head, 12)
    name_size, folder_size, folder_count = struct.unpack_from(">BBH", head, 20)
    folders_at = (names + count * name_size + 15) & ~15

    def text(raw):
        return raw.split(b"\0")[0].decode("latin-1").replace("\\", "/").lower()

    folders = [text(head[at:at + folder_size])
               for at in range(folders_at, folders_at + folder_count * folder_size, folder_size)]
    files = {}
    for i in range(count):
        raw = head[names + i * name_size:names + (i + 1) * name_size]
        folder, = struct.unpack_from(">H", raw)
        offset, _, size = struct.unpack_from(">III", head, 0x30 + i * 16)
        prefix = folders[folder].strip("/") if folder < len(folders) else ""
        files[f"{prefix}/{text(raw[2:])}".lstrip("/")] = (offset * 16, size)
    return files


def listing(head):
    """{path in lowercase: (offset, size)} from the start of an archive."""
    try:
        if head[:4] == b"BIGF":
            return _bigf(head)
        if head[:2] == b"EB":
            return _eb(head)
    except (ValueError, IndexError, struct.error) as ex:
        raise ArchiveError("damaged") from ex
    raise ArchiveError("not an archive")


def _listing_size(start):
    """How much of an archive to read to get its whole list of files."""
    if start[:4] == b"BIGF":
        return struct.unpack_from(">I", start, 12)[0]
    if start[:2] == b"EB":
        count, _, names = struct.unpack_from(">III", start, 4)
        name_size, folder_size, folder_count = struct.unpack_from(">BBH", start, 20)
        return names + count * name_size + 15 + folder_count * folder_size
    raise ArchiveError("not an archive")


def first(data, wanted):
    """The first file in a small archive that begins with one of `wanted`, without its compression."""
    for offset, size in listing(data).values():
        inside = data[offset:offset + size]
        if len(inside) > 5:
            inside = unpack(inside)
            if inside.startswith(wanted):
                return inside
    raise ArchiveError("nothing in it")


class Archive:
    """An archive on disk. Files are only read when asked for."""

    def __init__(self, path):
        self.path = path
        with open(path, "rb") as f:
            start = f.read(48)
            if len(start) < 48:
                raise ArchiveError("not an archive")
            # The size in a BIGF header can leave out the last name's end.
            self.files = listing(start + f.read(min(MAX_LIST, _listing_size(start) + 256)))

    def read(self, name):
        offset, size = self.files[name.lower()]
        if size > MAX_SIZE:
            raise ArchiveError("too big")
        with open(self.path, "rb") as f:
            f.seek(offset)
            return f.read(size)
