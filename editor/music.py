"""The game's songs: the ones in the menus and everything the arenas play.

`audio/music/music_samples.sbs` has all songs one after another, and `music_samples.sbr` ends with the table of where
each one starts. `music_musicboxdata.bin` has the titles and artists the menus show. The PS3 and Xbox 360 games use the
same formats, and the same songs in the same order.

Based on the music page Sean made for the RinkSide launcher (MIT License, Copyright (c) 2026 RinkSide contributors). The
titles are written the way Heck's Music Replacer does it, which is made from Sean's work too.
"""

import hashlib
import json
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from .dbfile import SaveError
from .gamefiles import KINDS, FolderError, _Loose
from .gear import HOME
from .player_form import EditError

FOLDER = "audio/music"
SONGS, TABLE, TITLES = "music_samples.sbs", "music_samples.sbr", "music_musicboxdata.bin"
CATALOG = Path(__file__).with_name("songs.json")
CONVERTER = HOME / "tools" / "sx"
# Other settings made the game's own music player lock up.
SETTINGS = ["-sndplayer", "-fileformatversion1", "-ealayer3_int", "-playlocstream", "-vbr100", "input.wav", "-=output.sps"]
PLAYER = "vgmstream-cli.exe" if os.name == "nt" else "vgmstream-cli"
PLAYER_ZIP = "https://github.com/vgmstream/vgmstream/releases/latest/download/vgmstream-win64.zip"
HEADER = b"\x48\0\0\x0c"  # every song starts with it
EALAYER3 = 5
RATES = (32000, 44100, 48000)
CHUNK = 1 << 20
SECONDS = 180  # for one song, before a program must be stuck


@lru_cache(maxsize=1)
def catalog():
    """What each song of NHL Legacy is, in the order of the file: its kind, the original song, when it plays, its sizes
    in the original games, its number in the menus, and songs of known mods by their sizes."""
    return json.loads(CATALOG.read_text(encoding="utf-8"))


# ── The songs file ─────────────────────────────────────────────────────────

def read_table(data):
    """(where the table starts, [where each song starts])"""
    count = struct.unpack_from(">I", data, 0x1C)[0] if len(data) >= 0x20 and data[:4] == b"SBKR" else 0
    start = len(data) - count * 4
    if not count or start < 0x20:
        raise EditError(f"{TABLE} isn't the kind of file this editor knows.")
    starts = list(struct.unpack_from(f">{count}I", data, start))
    if starts != sorted(starts):
        raise EditError(f"{TABLE} isn't the kind of file this editor knows.")
    return start, starts


class Bank:
    """The songs of one game."""

    def __init__(self, songs, table):
        self.path = songs
        try:
            self.table = Path(table).read_bytes()
            size = os.path.getsize(songs)
        except OSError as ex:
            raise EditError(f"Couldn't read the songs: {ex.strerror or ex}.") from ex
        self.table_start, starts = read_table(self.table)
        if starts[-1] >= size:
            raise EditError(f"{SONGS} and {TABLE} don't belong together. Use both from the same mod.")
        self.spans = [(start, end - start) for start, end in zip(starts, [*starts[1:], size])]

    def read(self, song, most=None):
        start, size = self.spans[song]
        with open(self.path, "rb") as f:
            f.seek(start)
            return f.read(size if most is None else min(size, most))


def whole_song(data):
    """One converted song without anything after its end. Anything else is refused."""
    if data[:4] == HEADER and len(data) > 16:
        about, at = struct.unpack_from(">I", data, 4)[0], len(HEADER) + 8
        if about >> 24 & 15 == EALAYER3 and (about >> 18 & 63) < 2 and about & 0x3FFFF in RATES:
            while at + 4 <= len(data):
                kind, size = data[at], int.from_bytes(data[at + 1:at + 4], "big")
                if kind not in (0x44, 0x45) or size < 4:
                    break
                at += size
                if kind == 0x45 and at <= len(data):
                    return data[:at]
    raise EditError("That isn't a complete song in the game's format. Choose an .sps made for NHL Legacy, or any other sound file.")


def seconds(head):
    """How long a song is, from its first bytes."""
    about, samples = struct.unpack_from(">II", head, 4)
    rate = about & 0x3FFFF
    return round((samples & 0xFFFFFFF) / rate, 1) if head[:4] == HEADER and rate else None


def write_songs(bank, changes, songs_path):
    """Writes all songs to a new file, with `changes` ({song: its data}) in place. Returns the table for it."""
    starts = []
    with open(bank.path, "rb") as old, open(songs_path, "wb") as new:
        new.write(old.read(bank.spans[0][0]))
        for song, (start, size) in enumerate(bank.spans):
            new.write(b"\0" * (-new.tell() % 16))  # as in the original
            starts.append(new.tell())
            if song in changes:
                new.write(changes[song])
                continue
            old.seek(start)
            while size:
                piece = old.read(min(size, CHUNK))
                if not piece:
                    raise OSError(None, f"{SONGS} ended too early")
                new.write(piece)
                size -= len(piece)
        if new.tell() >= 1 << 32:
            raise EditError("With these songs the file gets bigger than 4 GB, which the game can't use.")
        new.flush()
        os.fsync(new.fileno())
    return bank.table[:bank.table_start] + struct.pack(f">{len(starts)}I", *starts)


# ── Titles in the menus ────────────────────────────────────────────────────

def _value(data, at):
    """(start, end, room) of the text after a field's name. The room goes up to the next field."""
    start = at
    while start < len(data) and not data[start]:
        start += 1
    end = data.find(b"\0", start)
    end = len(data) if end < 0 else end
    after = end
    while after < len(data) and not data[after]:
        after += 1
    return start, end, after - start


def _entries(data):
    """[{"artist": (start, end, room), "title": the same or None}] in the order of the file."""
    found, at = [], data.find(b"Artist\0")
    while at >= 0:
        artist = _value(data, at + 7)
        title = data.find(b"Title\0", artist[1], artist[1] + 512)
        found.append({"artist": artist, "title": _value(data, title + 6) if title >= 0 else None})
        at = data.find(b"Artist\0", at + 1)
    return found


def read_titles(data):
    """[(title, artist)] of the songs in the menus."""
    def text(value):
        return data[value[0]:value[1]].decode("utf-8", "replace") if value else ""
    return [(text(entry["title"]), text(entry["artist"])) for entry in _entries(data)]


def write_titles(data, changes):
    """Puts {number in the menus: (title, artist)} in. A text that doesn't fit gets more room, in steps of 4 bytes, and
    everything that points past it is moved along."""
    entries, now = _entries(data), read_titles(data)
    if not entries or any(number >= len(entries) for number in changes):
        raise EditError(f"{TITLES} isn't the kind of file this editor knows.")
    first, size = data.find(b"Artist\0"), len(data)
    words = list(struct.unpack_from(f">{size // 4}I", data))
    points = {word for word in words if first <= word < size}
    # Some point at the zero before the artist, and the game then shows none.
    early = {start - 1: start for start, _, _ in (entry["artist"] for entry in entries)
             if start not in points and start - 1 in points}
    words = [early.get(word, word) for word in words]
    edits = []  # (start, room, new bytes)
    for number, (title, artist) in changes.items():
        for key, text, old in (("title", title, now[number][0]), ("artist", artist, now[number][1])):
            if text == old or not entries[number][key]:
                continue
            start, _, room = entries[number][key]
            new = text.encode("utf-8") + b"\0"
            edits.append((start, room, new.ljust(room + max(0, -(-(len(new) - room) // 4) * 4), b"\0")))
    grown = sorted((start + room, len(new) - room) for start, room, new in edits)
    words = [word + sum(more for at, more in grown if at <= word) if first <= word < size else word for word in words]
    out = bytearray(struct.pack(f">{len(words)}I", *words) + data[len(words) * 4:])
    for start, room, new in sorted(edits, reverse=True):
        out[start:start + room] = new
    return bytes(out)


# ── Other programs ─────────────────────────────────────────────────────────

def _run(command, folder, **more):
    try:
        return subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=SECONDS, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), **more)
    except subprocess.TimeoutExpired as ex:
        raise EditError(f"{Path(command[0]).name} didn't finish within {SECONDS // 60} minutes, so it was stopped.") from ex
    except OSError as ex:
        raise EditError(f"Couldn't start {Path(command[0]).name}: {ex.strerror or ex}.") from ex


def can_convert():
    """Not with Wine, where it gets stuck on songs of more than half a minute or so."""
    return os.name == "nt" and (CONVERTER / "sx.exe").is_file()


def convert(wav):
    """A 16-bit .wav as a song for the game."""
    if not can_convert():
        raise EditError("Songs can only be converted on Windows. You can choose an .sps that is converted already."
                        if os.name != "nt" else f"The song converter is missing. It belongs in {CONVERTER}.")
    with tempfile.TemporaryDirectory(prefix="steel-song-", ignore_cleanup_errors=True) as folder:
        # It's picky about paths, so it runs beside the song.
        for file in (*CONVERTER.glob("*.exe"), *CONVERTER.glob("*.dll")):
            shutil.copy(file, folder)
        Path(folder, "input.wav").write_bytes(wav)
        # Python comes with a Windows library that the MP3 encoder needs.
        paths = os.pathsep.join([os.environ.get("PATH", ""), sys.base_prefix])
        done = _run([os.path.join(folder, "sx.exe"), "-noprogress", *SETTINGS], folder, env={**os.environ, "PATH": paths})
        made = [path.read_bytes() for path in Path(folder).glob("output*.sps")]  # it can add a second .sps to the name
    for data in made:
        if len(data) > 16:
            return whole_song(data)
    lines = [line.strip() for line in re.split(r"[\r\n]+", done.stdout.decode("utf-8", "replace")) if line.strip()]
    raise EditError(f"The song couldn't be converted. {lines[-1] if lines else ''}".strip())


class Player:
    """vgmstream, which turns the game's songs back into sound."""

    def __init__(self, folder):
        self.folder = Path(folder)

    def path(self):
        own = self.folder / PLAYER
        return str(own) if own.is_file() else shutil.which("vgmstream-cli")

    def download(self):
        if os.name != "nt":
            raise EditError("Install vgmstream-cli from vgmstream.org to listen to the game's songs.")
        try:
            with urllib.request.urlopen(PLAYER_ZIP, timeout=60) as answer:
                packed = answer.read()
            self.unpack(packed)
        except (OSError, zipfile.BadZipFile) as ex:
            raise EditError(f"Couldn't download vgmstream: {getattr(ex, 'reason', None) or ex}. You can also unpack it from "
                            f"vgmstream.org into {self.folder}.") from ex

    def unpack(self, packed):
        self.folder.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(BytesIO(packed)) as files:
            # The program comes last, so half a download is never taken for a whole one.
            for name in sorted(files.namelist(), key=lambda name: name.endswith(PLAYER)):
                if base := os.path.basename(name):
                    (self.folder / base).write_bytes(files.read(name))

    def wav(self, song):
        program = self.path()
        if not program:
            raise EditError("Listening to the game's songs needs vgmstream.")
        with tempfile.TemporaryDirectory(prefix="steel-song-", ignore_cleanup_errors=True) as folder:
            Path(folder, "song.sps").write_bytes(song)
            _run([program, "-i", "-o", "song.wav", "song.sps"], folder)
            try:
                return Path(folder, "song.wav").read_bytes()
            except OSError as ex:
                raise EditError("This song couldn't be played.") from ex


# ── The mod's songs, with changes that wait to be saved ────────────────────

def _file(game, kind, name):
    for which, place in game.places:
        if which == kind and isinstance(place, _Loose) and name in (found := place.list(FOLDER)):
            return found[name]
    return None


def _bank(game, kind):
    songs, table = _file(game, kind, SONGS), _file(game, kind, TABLE)
    return Bank(songs, table) if songs and table else None


def _mark(song):
    """Tells one song from another by its size and its start."""
    return f"{len(song) + -len(song) % 16}-{hashlib.sha1(song[:4096]).hexdigest()[:12]}"


class Music:
    """Songs that are put in wait here until the person saves, as every save writes the whole file again."""

    def __init__(self, folder):
        self.names_path = Path(folder) / "song names.json"  # of songs put in with this editor, for any mod that has them
        self.player = Player(Path(folder) / "vgmstream")
        self.game = None
        self.clear()

    def clear(self):
        self.waiting = {}  # {song: {"data", "title", "artist", "restored"}}

    @property
    def dirty(self):
        return bool(self.waiting)

    @property
    def path(self):
        return SONGS

    # ── Looking ────────────────────────────────────────────────────────────

    def _names(self):
        try:
            names = json.loads(self.names_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        return names if isinstance(names, dict) else {}

    def _banks(self):
        """(the songs as they are now, the original game's), each None if there are none."""
        original = _bank(self.game, "original")
        return _bank(self.game, "mod") or original, original

    def _titles(self, kind):
        path = _file(self.game, kind, TITLES)
        try:
            return read_titles(Path(path).read_bytes()) if path else []
        except OSError:
            return []

    def page(self):
        mod = bool(self.game.roots.get("mod"))
        answer = {"ready": False, "mod": mod, "songs": [], "player": bool(self.player.path()),
                  "canDownload": os.name == "nt", "canConvert": can_convert(), "original": False}
        try:
            now, original = self._banks()
        except EditError as ex:
            return {**answer, "problem": str(ex)}
        if not now:
            return {**answer, "problem": f"Neither game folder has {FOLDER}/{SONGS} and {TABLE}. Choose folders that have them under Game files."}
        known = catalog() if len(now.spans) == len(catalog()) else [{"kind": "Other", "song": ""}] * len(now.spans)
        menus = (self._titles("mod"), self._titles("original"))
        names, songs, by_menu = self._names(), [], {}
        for number, about in enumerate(known):
            one = self._song(number, about, now, original, names, menus)
            group = about.get("menu")
            if group in by_menu:  # the same song again, for another moment in the menus
                by_menu[group]["slots"].append(number)
                by_menu[group]["changed"] |= one["changed"]
                continue
            songs.append(one)
            if group is not None:
                by_menu[group] = one
        return {**answer, "ready": True, "problem": None, "songs": songs,
                "original": bool(original) and len(original.spans) == len(now.spans)}

    def _song(self, number, about, now, original, names, menus):
        size, head = now.spans[number][1], now.read(number, 4096)
        waiting = self.waiting.get(number)
        changed = size not in about.get("sizes", ())
        if changed and original and number < len(original.spans):
            changed = original.spans[number][1] != size or original.read(number, 4096) != head
        menu = about.get("menu")
        title, artist = "", ""
        in_mod, in_original = (titles[menu] if menu is not None and menu < len(titles) else None for titles in menus)
        first = " - ".join(filter(None, in_original or ())) or about["song"]
        if changed:
            own = names.get(f"{size + -size % 16}-{hashlib.sha1(head).hexdigest()[:12]}")
            guess = next((name for known, name in about.get("known", {}).items() if 0 <= size - int(known) < 16), None)
            if own:
                title, artist = own
            elif in_mod and in_original and in_mod != in_original:
                title, artist = in_mod
            elif guess:
                title, artist = (guess.rsplit(" - ", 1) + [""])[:2]
        else:
            title, artist = in_mod or in_original or (about["song"], "")
        answer = {"id": number, "slots": [number], "kind": about["kind"], "original": first, "plays": about.get("plays", ""),
                  "note": about.get("note", ""), "sound": about.get("id", ""), "menu": menu is not None, "changed": changed,
                  "title": title, "artist": artist, "seconds": seconds(head), "waiting": None}
        if waiting:
            answer["waiting"] = {key: waiting[key] for key in ("title", "artist", "restored")} | {"seconds": seconds(waiting["data"])}
        return answer

    def song(self, number, original=False):
        """A song's data: as it will be, or the original game's."""
        now, first = self._banks()
        bank = first if original else now
        if not original and number in self.waiting:
            return self.waiting[number]["data"]
        if not bank or not 0 <= number < len(bank.spans):
            raise EditError("Your original game files don't have this song." if original else "Your game files don't have this song.")
        return bank.read(number)

    # ── Changing ───────────────────────────────────────────────────────────

    def _check(self, slots):
        if not self.game.roots.get("mod"):
            raise FolderError(self.game.problems.get("mod") or "Choose the folder with your mod files first, under Game files.")
        now, original = self._banks()
        if not now or not slots or not all(0 <= slot < len(now.spans) for slot in slots):
            raise EditError("Your game files don't have this song.")
        return now, original

    def put(self, slots, data, title, artist):
        """Puts a converted song in some places. It's written when the person saves."""
        self._check(slots)
        data = whole_song(data)
        for slot in slots:
            self.waiting[slot] = {"data": data, "title": title, "artist": artist, "restored": False}

    def restore(self, slots):
        """Puts the original game's songs back."""
        now, original = self._check(slots)
        if not original or len(original.spans) != len(now.spans):
            raise EditError("This needs the songs of the original game. Choose its folder under Game files.")
        same, titles = len(now.spans) == len(catalog()), self._titles("original")
        for slot in slots:
            about = catalog()[slot] if same else {"song": f"Song {slot + 1}"}
            menu = about.get("menu")
            title, artist = titles[menu] if menu is not None and menu < len(titles) else (about["song"], "")
            self.waiting[slot] = {"data": original.read(slot), "title": title, "artist": artist, "restored": True}

    def undo(self, slots):
        for slot in slots:
            self.waiting.pop(slot, None)

    def _new_titles(self):
        """The menus' titles with those of the waiting songs, or None if they stay the same."""
        path = _file(self.game, "mod", TITLES) or _file(self.game, "original", TITLES)
        about, wanted = catalog(), {}
        if not path:
            return None
        data, original = Path(path).read_bytes(), self._titles("original")
        now = read_titles(data)
        for slot, song in self.waiting.items():
            menu = about[slot].get("menu") if slot < len(about) else None
            if menu is None or menu >= len(now):
                continue
            if song["restored"]:
                wanted[menu] = original[menu] if menu < len(original) else now[menu]
            elif song["title"] or song["artist"]:
                wanted[menu] = (song["title"], song["artist"])
        wanted = {menu: names for menu, names in wanted.items() if names != now[menu]}
        return write_titles(data, wanted) if wanted else None

    def save(self, force=False):
        """Writes the songs and the titles to the mod. The first time, the mod's old files are kept as .bak files."""
        now, _ = self._check(list(self.waiting))
        folder = self.game.roots["mod"] / FOLDER
        new, made = {}, []
        try:
            folder.mkdir(parents=True, exist_ok=True)
            # A mod's own files can be in another case, or in a title update's folder.
            paths = {name: _file(self.game, "mod", name) or str(folder / name) for name in (SONGS, TABLE, TITLES)}
            for name in (TITLES, SONGS, TABLE):
                made.append(f"{paths[name]}.saving")
                if name == SONGS:
                    table = write_songs(now, {slot: song["data"] for slot, song in self.waiting.items()}, made[-1])
                else:
                    data = table if name == TABLE else self._titles_to_write(now)
                    if data is None:
                        continue
                    Path(made[-1]).write_bytes(data)
                new[paths[name]] = made[-1]
            self._swap(new)
        except OSError as ex:
            raise SaveError(f"Couldn't save the songs: {ex.strerror or ex}. Check that there is room on the drive, and that "
                            "the game isn't running.") from ex
        finally:
            for path in made:
                try:
                    os.remove(path)
                except OSError:
                    pass
        self._remember()
        self.clear()

    def _titles_to_write(self, now):
        return self._new_titles() if len(now.spans) == len(catalog()) else None

    @staticmethod
    def _swap(new):
        """Puts all new files in place, or none of them, as they only work together."""
        done = []
        try:
            for path, made in new.items():
                kept = f"{path}.bak" if not os.path.exists(f"{path}.bak") else f"{path}.old"
                there = os.path.exists(path)
                if there:
                    os.replace(path, kept)
                done.append((path, kept if there else None))
                os.replace(made, path)
        except OSError:
            for path, kept in reversed(done):
                if kept:
                    os.replace(kept, path)
                elif os.path.exists(path):
                    os.remove(path)
            raise
        for _, kept in done:
            if kept and kept.endswith(".old"):
                try:
                    os.remove(kept)
                except OSError:
                    pass

    def _remember(self):
        names = self._names()
        names.update({_mark(song["data"]): [song["title"], song["artist"]] for song in self.waiting.values()
                      if not song["restored"] and (song["title"] or song["artist"])})
        try:
            self.names_path.parent.mkdir(parents=True, exist_ok=True)
            self.names_path.write_text(json.dumps(names, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass  # only the names in the list are lost
