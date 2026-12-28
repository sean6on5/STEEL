import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from editor import archives


def bigf(files):
    head = 16 + sum(9 + len(name) for name in files)
    table, body = b"", b""
    for name, data in files.items():
        table += struct.pack(">II", head + len(body), len(data)) + name.encode() + b"\0"
        body += data
    return b"BIGF" + struct.pack("<I", head + len(body)) + struct.pack(">II", len(files), head) + table + body


def eb(files):
    """files: {(folder, name): data}"""
    folders = sorted({folder for folder, _ in files})
    names = 0x30 + 16 * len(files)
    folders_at = (names + 32 * len(files) + 15) & ~15
    at = (folders_at + 32 * len(folders) + 15) & ~15
    entries, texts, body = b"", b"", b""
    for (folder, name), data in files.items():
        entries += struct.pack(">IIII", (at + len(body)) // 16, 0, len(data), 0)
        texts += (struct.pack(">H", folders.index(folder)) + name.encode()).ljust(32, b"\0")
        body += data + bytes(-len(data) % 16)
    head = b"EB\0\3" + struct.pack(">III", len(files), 0, names) + bytes(4) + struct.pack(">BBH", 32, 32, len(folders))
    out = (head.ljust(0x30, b"\0") + entries + texts).ljust(folders_at, b"\0")
    return (out + b"".join(f.encode().ljust(32, b"\0") for f in folders)).ljust(at, b"\0") + body


class ArchivesTest(unittest.TestCase):
    def test_refpack(self):
        # Three letters as they are, then nine more copied from three back.
        packed = b"\x10\xfb\x00\x00\x0d" + bytes([(9 - 3) << 2 | 3, 2]) + b"abc" + b"\xfd!"
        self.assertEqual(archives.unpack(packed), b"abcabcabcabc!")
        with self.assertRaises(archives.ArchiveError):
            archives.unpack(packed[:6])

    def test_chunkzip(self):
        chunk = zlib.compress(b"skates" * 50)
        packed = b"chunkzip" + struct.pack(">III", 300, 4096, len(chunk)) + chunk
        self.assertEqual(archives.unpack(packed), b"skates" * 50)

    def test_archives_on_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "a.big"
            path.write_bytes(bigf({"P1.apt": b"one", "tex": b"two"}))
            small = archives.Archive(path)
            self.assertEqual((small.read("p1.APT"), small.read("tex")), (b"one", b"two"))
            path.write_bytes(eb({("fe/cards", "p1.big"): b"card", ("db", "nhlng.db"): b"stats"}))
            big = archives.Archive(path)
            self.assertEqual(sorted(big.files), ["db/nhlng.db", "fe/cards/p1.big"])
            self.assertEqual(big.read("fe/cards/p1.big"), b"card")

    def test_other_files(self):
        with self.assertRaises(archives.ArchiveError):
            archives.listing(b"DB\0\0 not an archive")


if __name__ == "__main__":
    unittest.main()
