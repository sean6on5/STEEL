"""Safe saving for EA .DB files, on top of the reader in eadb.py."""

import os
import shutil
import struct
import zlib

from eadb import INFO_SIZE, EADatabase, EARecord

MAX_RECORDS = 0xFFFF
_REVERSED = bytes(int(f"{i:08b}"[::-1], 2) for i in range(256))


class SaveError(Exception):
    """Nothing was saved. The message is written for the person."""


class ChangedOnDisk(SaveError):
    pass


def crc(data):
    """The same checksum as eadb.calc_crc, done by zlib so big files save quickly."""
    value = zlib.crc32(bytes(data).translate(_REVERSED)) ^ 0xFFFFFFFF
    return int(f"{value:032b}"[::-1], 2)


def _stamp(path):
    info = os.stat(path)
    return info.st_mtime_ns, info.st_size


class DbFile(EADatabase):
    def load(self, path):
        stamp = _stamp(path)
        super().load(path)
        self.stamp = stamp
        self.dirty = False

    def new_record(self, table):
        return EARecord(table.fields, bytes(table.len_bytes))

    def replace_records(self, table, records):
        """Sets a table's records, making room in the file if there are more than fit."""
        if len(records) > MAX_RECORDS:
            raise SaveError("That table can't hold any more records.")
        if len(records) > table.max_records:
            self._grow(table, min(MAX_RECORDS, len(records) + 256))
        table.records = records
        self.dirty = True

    def _grow(self, table, capacity):
        extra = (capacity - table.max_records) * table.len_bytes
        end = table.data_start + table.max_records * table.len_bytes
        self.data[end:end] = bytes(extra)
        table.max_records = capacity
        self.db_size += extra
        for other in self.tables:
            if other.offset_from_index > table.offset_from_index:
                other.offset_from_index += extra
                other.field_start += extra
                other.data_start += extra

    def to_bytes(self):
        data = self.data
        struct.pack_into(">I", data, 8, self.db_size)
        for i, table in enumerate(self.tables):
            struct.pack_into(">I", data, 24 + i * 8 + 4, table.offset_from_index)
            start = self.start_data + table.offset_from_index
            struct.pack_into(">HH", data, start + 20, table.max_records, len(table.records))
            body = b"".join(record.raw for record in table.records)
            unused = max(0, table.cur_records - len(table.records)) * table.len_bytes
            data[table.data_start:table.data_start + len(body) + unused] = body + bytes(unused)
            table.cur_records = len(table.records)
        self._checksums()
        return bytes(data)

    def _checksums(self):
        data = self.data
        struct.pack_into(">I", data, 20, crc(data[:20]))
        # Each table's header starts with the checksum of the block before it.
        previous = crc(data[24:24 + self.table_count * 8])
        for i, table in enumerate(self.tables):
            start = self.start_data + table.offset_from_index
            end = (self.start_data + self.tables[i + 1].offset_from_index
                   if i + 1 < len(self.tables) else self.db_size - 4)
            struct.pack_into(">I", data, start, previous)
            struct.pack_into(">I", data, start + INFO_SIZE - 4, crc(data[start + 4:start + INFO_SIZE - 4]))
            previous = crc(data[start + INFO_SIZE:end])
        struct.pack_into(">I", data, self.db_size - 4, previous)

    def save(self, path=None, force=False):
        """Writes the whole file next to the old one, then swaps it in, so a crash can't
        leave half a roster. The first save keeps the original as a .bak file."""
        path = path or self.path
        name = os.path.basename(path)
        same = os.path.abspath(path) == os.path.abspath(self.path)
        partial = path + ".saving"
        try:
            if same and not force and os.path.exists(path) and _stamp(path) != self.stamp:
                raise ChangedOnDisk(f"{name} was changed by another program after you opened it.")
            backup = path + ".bak"
            if os.path.exists(path) and not os.path.exists(backup):
                shutil.copy2(path, backup)
            with open(partial, "wb") as out:
                out.write(self.to_bytes())
                out.flush()
                os.fsync(out.fileno())
            os.replace(partial, path)
            self.stamp = _stamp(path)
        except OSError as ex:
            try:
                os.remove(partial)
            except OSError:
                pass
            raise SaveError(f"Couldn't save {name}: {ex.strerror or ex}. "
                            "Check that it isn't open in another program.") from ex
        self.path = path
        self.dirty = False
