"""
NHL: Legacy Edition Roster Editor
---------------------------------
Lightweight desktop tool for editing Player Traits and Player Equipment
settings in roster .db files.

Run:
    python3 nhl_roster_editor.py

Folder layout expected (all next to this script):
    eadb.py                — EA .DB parser/writer module
    stick.csv, skate.csv, glove.csv, helmet.csv
    sticktape.csv, tonguestyle.csv, visorstyle.csv, visortint.csv
    traits.csv
    stick/   skate/   glove/   helmet/   — folders with {id}.dds preview textures

Tables touched (read & write):
    ubPc  Player Bios         — read-only (name, team id lookup)
    kOtt  Teams               — read-only (team city lookup)
    dSvy  Skater AI           — write (32 trait slots)
    xmja  Skater Equipment    — write (stick, skates, gloves, helmet, etc.)
"""

import csv
import io
import os
import shutil
import struct
import sys
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, ttk

from eadb import EADatabase


# ───────────────────────────────────────────────────────────────────────────────
# Field code constants (4-char abbreviations from Roster.xml schema)
# ───────────────────────────────────────────────────────────────────────────────

# Tables
T_BIOS   = "ubPc"   # Player Bios
T_AI     = "dSvy"   # Skater AI (traits live here)
T_EQUIP  = "xmja"   # Skater Equipment
T_TEAMS  = "kOtt"   # Teams

# Player Bios fields
F_PID    = "wBIz"   # Player ID (also present in dSvy and xmja)
F_TEAMID = "dXSB"   # Team ID -> Teams.vfEq
F_FIRST  = "HdeP"   # First Name
F_LAST   = "QbMR"   # Last Name

# Teams fields
F_TEAM_IDX  = "vfEq"   # Team Index (matches Player Bios.dXSB)
F_TEAM_CITY = "QNTI"   # Team City

# Skater Equipment fields
F_STICK    = "wXFx"   # Stick
F_TAPE     = "NISO"   # Stick Tape Color
F_SKATES   = "AOOe"   # Skates
F_TONGUE   = "DUUx"   # Sock Tuck (tongue style in mockup)
F_GLOVES   = "NmUR"   # Gloves
F_HELMET   = "YUZp"   # Helmet Brand
F_VISOR    = "cnFB"   # Visor Style
F_TINT     = "DBYQ"   # Visor Tint
F_JERSEYTUCK = "Ypqj" # Jersey Tuck

# Skater AI trait fields — index → 4-char field code (from Roster.xml)
TRAIT_FIELDS = {
    0:  "wBhb", 1:  "juxV", 2:  "inAr", 3:  "dsEd",
    4:  "zIti", 5:  "gLJw", 6:  "hSkO", 7:  "eRoU",
    8:  "qSRN", 9:  "ZRhX", 10: "WGBo", 11: "tNFW",
    12: "oEgI", 13: "nzwy", 14: "dvlx", 15: "mspz",
    16: "jBsh", 17: "sCIr", 18: "kFli", 19: "vGpo",
    20: "BjuX", 21: "egeN", 22: "LpDr", 23: "Aqzp",
    24: "CSGe", 25: "dZqo", 26: "IQnO", 27: "DLjg",
    28: "vweV", 29: "UrOb", 30: "cIfK", 31: "nDvA",
}


# ───────────────────────────────────────────────────────────────────────────────
# CSV / image loading helpers
# ───────────────────────────────────────────────────────────────────────────────

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


def load_lookup_csv(filename):
    """Load a two-column ID,Name CSV. Returns list of (id:int, name:str) tuples,
    preserving file order. Strips whitespace from names."""
    path = os.path.join(SCRIPT_DIR, "csv", filename)
    items = []
    with open(path, "r", encoding="utf-8-sig", newline="") as f:
        reader = csv.reader(f)
        header = next(reader, None)  # skip header row "ID,Name"
        for row in reader:
            if len(row) < 2:
                continue
            try:
                item_id = int(row[0].strip())
            except (ValueError, IndexError):
                continue
            name = row[1].strip()
            items.append((item_id, name))
    return items


def format_option(item_id, name):
    """Format an (id, name) pair for display in a dropdown: '27 — CCM FT Ghost'."""
    return f"{item_id} — {name}"


def parse_option(label):
    """Inverse of format_option: extract the numeric ID from a dropdown label."""
    return int(label.split("—", 1)[0].strip())


# ───────────────────────────────────────────────────────────────────────────────
# DDS preview decoder
# ───────────────────────────────────────────────────────────────────────────────
#
# DDS files use various pixel formats. The most common ones in EA games are
# DXT1 / DXT3 / DXT5 (a.k.a. BC1/BC2/BC3). We decode just enough to get an
# RGB(A) image for preview. Pure Python, no external deps beyond Pillow (which
# ships with most distros but isn't guaranteed). If Pillow is missing we fall
# back gracefully.

try:
    from PIL import Image, ImageTk
    _PIL_OK = True
except ImportError:
    _PIL_OK = False


# DDS header constants (just what we need)
DDS_MAGIC = b"DDS "
DDPF_FOURCC = 0x4
DDPF_RGB    = 0x40
DDPF_ALPHA  = 0x2


def _unpack_565(c):
    r = ((c >> 11) & 0x1F) << 3
    g = ((c >> 5) & 0x3F) << 2
    b = (c & 0x1F) << 3
    # bit-replication for higher fidelity
    r |= r >> 5
    g |= g >> 6
    b |= b >> 5
    return r, g, b


def _decode_dxt1_block(block, has_alpha=False):
    """Decode a single 8-byte DXT1 block into 16 RGBA pixels (row-major)."""
    c0, c1 = struct.unpack("<HH", block[:4])
    bits = struct.unpack("<I", block[4:8])[0]
    r0, g0, b0 = _unpack_565(c0)
    r1, g1, b1 = _unpack_565(c1)
    if c0 > c1:
        colors = [
            (r0, g0, b0, 255),
            (r1, g1, b1, 255),
            ((2 * r0 + r1) // 3, (2 * g0 + g1) // 3, (2 * b0 + b1) // 3, 255),
            ((r0 + 2 * r1) // 3, (g0 + 2 * g1) // 3, (b0 + 2 * b1) // 3, 255),
        ]
    else:
        colors = [
            (r0, g0, b0, 255),
            (r1, g1, b1, 255),
            ((r0 + r1) // 2, (g0 + g1) // 2, (b0 + b1) // 2, 255),
            (0, 0, 0, 0 if has_alpha else 255),
        ]
    pixels = []
    for i in range(16):
        idx = (bits >> (2 * i)) & 0x3
        pixels.append(colors[idx])
    return pixels


def _decode_dxt5_alpha(block):
    """Decode 8-byte DXT5 alpha block into 16 alpha values."""
    a0 = block[0]
    a1 = block[1]
    if a0 > a1:
        alphas = [a0, a1,
                  (6 * a0 + 1 * a1) // 7,
                  (5 * a0 + 2 * a1) // 7,
                  (4 * a0 + 3 * a1) // 7,
                  (3 * a0 + 4 * a1) // 7,
                  (2 * a0 + 5 * a1) // 7,
                  (1 * a0 + 6 * a1) // 7]
    else:
        alphas = [a0, a1,
                  (4 * a0 + 1 * a1) // 5,
                  (3 * a0 + 2 * a1) // 5,
                  (2 * a0 + 3 * a1) // 5,
                  (1 * a0 + 4 * a1) // 5,
                  0, 255]
    indices_packed = int.from_bytes(block[2:8], "little")
    result = []
    for i in range(16):
        idx = (indices_packed >> (3 * i)) & 0x7
        result.append(alphas[idx])
    return result


def decode_dds_to_pil(path):
    """Decode a DDS file to a Pillow RGBA Image. Supports DXT1/DXT3/DXT5 and
    uncompressed RGB/RGBA. Returns None on failure."""
    if not _PIL_OK:
        return None
    try:
        with open(path, "rb") as f:
            data = f.read()
    except OSError:
        return None

    if len(data) < 128 or data[:4] != DDS_MAGIC:
        return None

    # DDS_HEADER is 124 bytes starting at offset 4
    height = struct.unpack_from("<I", data, 12)[0]
    width  = struct.unpack_from("<I", data, 16)[0]
    pf_flags = struct.unpack_from("<I", data, 80)[0]
    fourcc   = data[84:88]

    pixel_data = data[128:]

    img = Image.new("RGBA", (width, height))
    px = img.load()

    if pf_flags & DDPF_FOURCC and fourcc in (b"DXT1", b"DXT3", b"DXT5"):
        block_size = 8 if fourcc == b"DXT1" else 16
        blocks_w = (width + 3) // 4
        blocks_h = (height + 3) // 4
        offset = 0
        for by in range(blocks_h):
            for bx in range(blocks_w):
                block = pixel_data[offset:offset + block_size]
                offset += block_size
                if fourcc == b"DXT1":
                    rgba = _decode_dxt1_block(block, has_alpha=True)
                elif fourcc == b"DXT3":
                    # 8 bytes alpha (4-bit per pixel), 8 bytes color
                    alpha_bytes = block[:8]
                    color = _decode_dxt1_block(block[8:16], has_alpha=False)
                    alphas = []
                    for i in range(8):
                        b = alpha_bytes[i]
                        alphas.append((b & 0xF) * 17)
                        alphas.append((b >> 4) * 17)
                    rgba = [(c[0], c[1], c[2], a) for c, a in zip(color, alphas)]
                else:  # DXT5
                    alphas = _decode_dxt5_alpha(block[:8])
                    color = _decode_dxt1_block(block[8:16], has_alpha=False)
                    rgba = [(c[0], c[1], c[2], a) for c, a in zip(color, alphas)]
                for i, pixel in enumerate(rgba):
                    x = bx * 4 + (i % 4)
                    y = by * 4 + (i // 4)
                    if x < width and y < height:
                        px[x, y] = pixel
        return img

    # Uncompressed paths (RGB / BGRA). EA textures are usually DXT, but handle this too.
    if pf_flags & DDPF_RGB:
        bit_count = struct.unpack_from("<I", data, 88)[0]
        bpp = bit_count // 8
        if bpp in (3, 4):
            for y in range(height):
                for x in range(width):
                    i = (y * width + x) * bpp
                    if bpp == 4:
                        b, g, r, a = pixel_data[i], pixel_data[i + 1], pixel_data[i + 2], pixel_data[i + 3]
                    else:
                        b, g, r = pixel_data[i], pixel_data[i + 1], pixel_data[i + 2]
                        a = 255
                    px[x, y] = (r, g, b, a)
            return img

    return None


# ───────────────────────────────────────────────────────────────────────────────
# RPSGL / texlib helpers  (ported from texture_editor.py)
# ───────────────────────────────────────────────────────────────────────────────

import re
import zlib

_TEXLIB_GPU_START  = 0x0500
_TEXLIB_REC_BASE   = 0x03A0
_TEXLIB_REC_SIZE   = 0x30
_TEXLIB_REC_MAGIC  = b'\x00\x01\x00\x30'
_TEXLIB_DESC_DELTA = 0x18
_PS3_FMT           = {0x83F1: "DXT1", 0x83F2: "DXT3", 0x83F3: "DXT5",
                      0x6007: "A8R8G8B8"}

_DDS_HDR = bytearray(128)
struct.pack_into('<4s', _DDS_HDR,  0, b'DDS ')
struct.pack_into('<I',  _DDS_HDR,  4, 124)
struct.pack_into('<I',  _DDS_HDR,  8, 0x000A1007)
struct.pack_into('<I',  _DDS_HDR, 76, 32)
struct.pack_into('<I',  _DDS_HDR, 80, 0x4)
struct.pack_into('<4s', _DDS_HDR, 72, b'\x08\x00\x02\x00')
struct.pack_into('<I',  _DDS_HDR,108, 0x00401008)


def _mip_chain_size(w, h, fmt_id, mips):
    bpb = 8 if fmt_id == 0x83F1 else 16
    total = 0
    for m in range(max(1, mips)):
        mw, mh = max(1, w >> m), max(1, h >> m)
        total += max(1, (mw + 3) // 4) * max(1, (mh + 3) // 4) * bpb
    return total


def _decompress_chunkzip(data):
    off = 8
    dummy,      = struct.unpack_from(">I", data, off); off += 4
    chunk_size, = struct.unpack_from(">I", data, off); off += 4
    if dummy <= 2:
        fullsize,   = struct.unpack_from(">I", data, 12)
        chunk_size, = struct.unpack_from(">I", data, 16)
        n_chunks,   = struct.unpack_from(">I", data, 20)
        off = 40
    else:
        fullsize = dummy
        n_chunks = (fullsize + chunk_size - 1) // chunk_size
    out = bytearray()
    for _ in range(n_chunks):
        if dummy <= 2:
            while off % 16 != 8:
                off += 8
        zsize, = struct.unpack_from(">I", data, off); off += 4
        if dummy <= 2:
            off += 4
        chunk = data[off:off + zsize]; off += zsize
        try:
            out.extend(zlib.decompress(chunk, -15))
        except zlib.error:
            out.extend(zlib.decompress(chunk))
    return bytes(out[:fullsize])


def _load_raw_rpsgl(path):
    with open(path, "rb") as f:
        magic = f.read(8); f.seek(0); data = f.read()
    if magic == b"chunkzip":
        return _decompress_chunkzip(data)
    if magic == b"chunklzx":
        raise RuntimeError("chunklzx (LZX) compression is not yet supported.")
    return data


def _parse_first_texture_to_dds(data):
    if data[:4] == b'\x89RW4':
        gpu_start = struct.unpack_from('>I', data, 0x44)[0]
        rw4_mode  = True
    else:
        gpu_start = _TEXLIB_GPU_START
        rw4_mode  = False
    rec_base = _TEXLIB_REC_BASE
    if len(data) < rec_base + 4 or data[rec_base:rec_base + 4] != _TEXLIB_REC_MAGIC:
        rec_base = None
        for scan in range(0x100, min(len(data), 0x2000), 4):
            if data[scan:scan + 4] == _TEXLIB_REC_MAGIC:
                rec_base = scan; break
    if rec_base is None:
        return None
    prev_cumul = 0
    pos = rec_base
    while pos + _TEXLIB_REC_SIZE <= len(data):
        if data[pos:pos + 4] != _TEXLIB_REC_MAGIC:
            break
        desc_ptr  = struct.unpack_from(">I", data, pos + 0x04)[0]
        cumul_end = struct.unpack_from(">I", data, pos + 0x1C)[0]
        desc_off  = desc_ptr + _TEXLIB_DESC_DELTA
        if desc_off + 0x20 > len(data):
            prev_cumul = cumul_end; pos += _TEXLIB_REC_SIZE; continue
        desc   = data[desc_off:desc_off + 0x20]
        fmt_id = struct.unpack_from(">H", desc, 0x0A)[0]
        width  = struct.unpack_from(">H", desc, 0x18)[0]
        height = struct.unpack_from(">H", desc, 0x1A)[0]
        mips   = max(1, desc[0x1C])
        if width == 0 or height == 0 or fmt_id not in _PS3_FMT:
            prev_cumul = cumul_end; pos += _TEXLIB_REC_SIZE; continue
        fmt      = _PS3_FMT[fmt_id]
        tex_size = _mip_chain_size(width, height, fmt_id, mips)
        rec_block = cumul_end - prev_cumul if cumul_end > prev_cumul else tex_size
        if rw4_mode and rec_block < tex_size // 4:
            file_start = gpu_start + prev_cumul; block_size = tex_size
        else:
            file_start = _TEXLIB_GPU_START + prev_cumul; block_size = rec_block
        actual = min(tex_size, block_size, max(0, len(data) - file_start))
        if actual == 0:
            prev_cumul = cumul_end; pos += _TEXLIB_REC_SIZE; continue
        pixel_data = data[file_start:file_start + actual]
        if   "DXT1" in fmt: fourcc = b"DXT1"
        elif "DXT3" in fmt: fourcc = b"DXT3"
        else:               fourcc = b"DXT5"
        hdr = bytearray(_DDS_HDR)
        struct.pack_into('<I',  hdr, 12, height)
        struct.pack_into('<I',  hdr, 16, width)
        struct.pack_into('<I',  hdr, 28, mips)
        struct.pack_into('<4s', hdr, 84, fourcc)
        return bytes(hdr) + pixel_data
    return None


def _load_first_texture(rpsgl_path):
    data = _load_raw_rpsgl(rpsgl_path)
    dds  = _parse_first_texture_to_dds(data)
    if dds is None:
        return None
    return decode_dds_to_pil_bytes(dds)


def decode_dds_to_pil_bytes(data):
    if not _PIL_OK:
        return None
    if len(data) < 128 or data[:4] != DDS_MAGIC:
        return None
    height   = struct.unpack_from("<I", data, 12)[0]
    width    = struct.unpack_from("<I", data, 16)[0]
    pf_flags = struct.unpack_from("<I", data, 80)[0]
    fourcc   = data[84:88]
    pixel_data = data[128:]
    img = Image.new("RGBA", (width, height))
    px  = img.load()
    if pf_flags & DDPF_FOURCC and fourcc in (b"DXT1", b"DXT3", b"DXT5"):
        block_size = 8 if fourcc == b"DXT1" else 16
        blocks_w = (width  + 3) // 4
        blocks_h = (height + 3) // 4
        offset = 0
        for by in range(blocks_h):
            for bx in range(blocks_w):
                block = pixel_data[offset:offset + block_size]; offset += block_size
                if fourcc == b"DXT1":
                    rgba = _decode_dxt1_block(block, has_alpha=True)
                elif fourcc == b"DXT3":
                    alpha_bytes = block[:8]
                    color = _decode_dxt1_block(block[8:16], has_alpha=False)
                    alphas = []
                    for i in range(8):
                        b = alpha_bytes[i]
                        alphas.append((b & 0xF) * 17)
                        alphas.append((b >> 4) * 17)
                    rgba = [(c[0], c[1], c[2], a) for c, a in zip(color, alphas)]
                else:
                    alphas = _decode_dxt5_alpha(block[:8])
                    color  = _decode_dxt1_block(block[8:16], has_alpha=False)
                    rgba   = [(c[0], c[1], c[2], a) for c, a in zip(color, alphas)]
                for i, pixel in enumerate(rgba):
                    x = bx * 4 + (i % 4)
                    y = by * 4 + (i // 4)
                    if x < width and y < height:
                        px[x, y] = pixel
        return img
    if pf_flags & DDPF_RGB:
        bit_count = struct.unpack_from("<I", data, 88)[0]
        bpp = bit_count // 8
        if bpp in (3, 4):
            for y in range(height):
                for x in range(width):
                    i = (y * width + x) * bpp
                    if bpp == 4:
                        b, g, r, a = pixel_data[i], pixel_data[i+1], pixel_data[i+2], pixel_data[i+3]
                    else:
                        b, g, r = pixel_data[i], pixel_data[i+1], pixel_data[i+2]; a = 255
                    px[x, y] = (r, g, b, a)
            return img
    return None


# ───────────────────────────────────────────────────────────────────────────────
# Main application
# ───────────────────────────────────────────────────────────────────────────────


class RosterEditorApp(tk.Tk):

    # Mapping of equipment dropdown keys → (DB field code, CSV filename, image folder)
    EQUIP_SLOTS = [
        ("stick",      "Stick",            F_STICK,  "stick.csv",       "stick"),
        ("sticktape",  "Stick Tape Color", F_TAPE,   "sticktape.csv",   None),
        ("skates",     "Skates",           F_SKATES, "skate.csv",       "skate"),
        ("tongue",     "Tongue Tuck",      F_TONGUE, "tonguestyle.csv", None),
        ("gloves",     "Gloves",           F_GLOVES, "glove.csv",       "glove"),
        ("helmet",     "Helmet",           F_HELMET, "helmet.csv",      "helmet"),
        ("jerseytuck", "Jersey Tuck",      F_JERSEYTUCK, "jerseytuck.csv", None),
        ("visor",      "Visor Style",      F_VISOR,  "visorstyle.csv",  None),
        ("tint",       "Visor Tint",       F_TINT,   "visortint.csv",   None),
    ]

    # Slots that get an image preview pane: Stick and Skates only
    PREVIEW_SLOTS = ["stick", "skates"]

    def __init__(self):
        super().__init__()
        self.title("STEEL")
        _ico = os.path.join(SCRIPT_DIR, "steel.ico")
        if os.path.exists(_ico):
            try:
                self.iconbitmap(default=_ico)
            except Exception:
                pass
        self.geometry("1280x780")
        self.minsize(1100, 680)

        # State
        self.db = None
        self.db_path = None
        self.dirty = False

        # Bios records visible in the list, filtered to non-goalies and joined to team city.
        # Each entry: dict(pid, first, last, team_id, team_city, bios_rec, ai_rec, equip_rec)
        self.players = []
        # Index into self.players for the currently selected row.
        self.selected_idx = None

        # CSV lookups: name → list[(id, name)]
        self.lookups = {}
        # CSV lookups by id for fast formatting: name → dict[id → display label]
        self.lookups_by_id = {}

        # Tk variables for the dropdowns
        self.equip_vars = {}     # slot key → StringVar
        self.trait_vars = {}     # trait_index (0–31) → StringVar
        self.preview_imgs = {}   # slot key → PhotoImage (keep refs alive)

        # Sort state for the player list
        self.sort_column = "pid"
        self.sort_descending = False

        # Last DB folder we touched, for the file dialog
        self.last_dir = SCRIPT_DIR

        self._load_csvs()
        self._build_ui()
        self._update_status("Open a roster .db file to begin.  (File → Open)")

    # ── CSV bootstrap ─────────────────────────────────────────────────────────

    def _load_csvs(self):
        """Load all lookup CSVs and the traits CSV."""
        # Equipment lookups
        for key, _label, _field, filename, _folder in self.EQUIP_SLOTS:
            try:
                items = load_lookup_csv(filename)
            except Exception as ex:
                messagebox.showerror(
                    "CSV load error",
                    f"Could not load {filename}:\n{ex}\n\n"
                    f"Make sure this file exists next to the script."
                )
                items = []
            self.lookups[key] = items
            self.lookups_by_id[key] = {i: format_option(i, n) for i, n in items}

        # Traits
        try:
            traits = load_lookup_csv("traits.csv")
        except Exception as ex:
            messagebox.showerror("CSV load error", f"Could not load traits.csv:\n{ex}")
            traits = []
        # Trait 0 = "None" must always be selectable, even if it's not in the CSV.
        # The CSV doesn't include an ID=0 row, so prepend it.
        traits_with_none = [(0, "None")] + [t for t in traits if t[0] != 0]
        self.lookups["traits"] = traits_with_none
        self.lookups_by_id["traits"] = {i: format_option(i, n) for i, n in traits_with_none}

    # ── UI construction ───────────────────────────────────────────────────────

    def _build_ui(self):
        # Menu bar
        menubar = tk.Menu(self)
        filemenu = tk.Menu(menubar, tearoff=0)
        filemenu.add_command(label="Open…", accelerator="Ctrl+O", command=self.open_db)
        filemenu.add_command(label="Save", accelerator="Ctrl+S", command=self.save_db)
        filemenu.add_command(label="Save As…", command=self.save_db_as)
        filemenu.add_separator()
        filemenu.add_command(label="Quit", command=self._on_quit)
        menubar.add_cascade(label="File", menu=filemenu)
        self.config(menu=menubar)
        self.bind_all("<Control-o>", lambda e: self.open_db())
        self.bind_all("<Control-s>", lambda e: self.save_db())
        self.protocol("WM_DELETE_WINDOW", self._on_quit)

        # Top toolbar (kept minimal — just status)
        # Main horizontal split: player list on the left, editor on the right.
        main = ttk.PanedWindow(self, orient=tk.HORIZONTAL)
        main.pack(fill=tk.BOTH, expand=True, padx=8, pady=(8, 0))

        self._build_player_list(main)
        self._build_editor(main)

        # Status bar
        self.status_var = tk.StringVar(value="")
        status = ttk.Label(self, textvariable=self.status_var,
                           relief=tk.SUNKEN, anchor=tk.W, padding=(8, 4))
        status.pack(side=tk.BOTTOM, fill=tk.X, padx=8, pady=(4, 8))

    def _build_player_list(self, parent):
        frame = ttk.Frame(parent, padding=4)
        parent.add(frame, weight=1)

        ttk.Label(frame, text="Players", font=("TkDefaultFont", 11, "bold")).pack(anchor=tk.W, pady=(0, 4))

        # Treeview with three columns. Click a header to sort.
        cols = ("pid", "name", "team")
        tree = ttk.Treeview(frame, columns=cols, show="headings", selectmode="browse")
        tree.heading("pid",  text="Player ID", command=lambda: self._on_sort("pid"))
        tree.heading("name", text="Player",    command=lambda: self._on_sort("name"))
        tree.heading("team", text="Team",      command=lambda: self._on_sort("team"))
        tree.column("pid",  width=80,  anchor=tk.E, stretch=False)
        tree.column("name", width=180, anchor=tk.W)
        tree.column("team", width=160, anchor=tk.W)

        vsb = ttk.Scrollbar(frame, orient=tk.VERTICAL, command=tree.yview)
        tree.configure(yscrollcommand=vsb.set)

        tree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        tree.bind("<<TreeviewSelect>>", self._on_player_select)
        self.tree = tree

    def _build_editor(self, parent):
        frame = ttk.Frame(parent, padding=4)
        parent.add(frame, weight=3)

        # Header showing currently selected player
        self.header_var = tk.StringVar(value="No player selected")
        ttk.Label(frame, textvariable=self.header_var,
                  font=("TkDefaultFont", 13, "bold")).pack(anchor=tk.W, pady=(0, 6))

        # Two halves: equipment (top) and traits (bottom)
        editor_split = ttk.PanedWindow(frame, orient=tk.VERTICAL)
        editor_split.pack(fill=tk.BOTH, expand=True)

        self._build_equipment_panel(editor_split)
        self._build_traits_panel(editor_split)

    def _bind_searchable_combobox(self, cb, all_values):
        """Filter dropdown entries as the user types; revert on focus-out if no match."""
        def on_key(event):
            if event.keysym in ("Return", "Tab", "Escape",
                                "Shift_L", "Shift_R",
                                "Control_L", "Control_R", "Alt_L", "Alt_R"):
                return
            typed = cb.get().lower()
            cb["values"] = [v for v in all_values if typed in v.lower()] if typed else all_values

        def on_focus_out(event):
            if cb.get() not in all_values:
                cb.set(cb._last_valid if hasattr(cb, "_last_valid") else "")
            cb["values"] = all_values

        def on_select(event):
            cb._last_valid = cb.get()

        cb.bind("<KeyRelease>", on_key)
        cb.bind("<FocusOut>", on_focus_out)
        cb.bind("<<ComboboxSelected>>", on_select, add="+")

    def _build_equipment_panel(self, parent):
        outer = ttk.LabelFrame(parent, text="Equipment", padding=8)
        parent.add(outer, weight=1)

        # Layout matches the mockup:
        #   Stick row:   [Stick label] [Stick dropdown] | [Stick Tape Color label] [dropdown]
        #   Image row:   [Stick image spanning all 4 columns, fixed height]
        #   Skates row:  [Skates label] [Skates dropdown] | [Tongue Tuck label] [dropdown]
        #   Image row:   [Skates image spanning all 4 columns, fixed height]
        #   Gloves/Helmet/Visor Style/Visor Tint rows (no images)
        outer.columnconfigure(1, weight=1)
        outer.columnconfigure(3, weight=1)

        def _make_cb(key):
            var = tk.StringVar()
            self.equip_vars[key] = var
            all_values = [format_option(i, n) for i, n in self.lookups[key]]
            cb = ttk.Combobox(outer, textvariable=var, state="normal", width=28)
            cb["values"] = all_values
            cb.bind("<<ComboboxSelected>>", lambda e, k=key: self._on_equip_change(k))
            self._bind_searchable_combobox(cb, all_values)
            return cb

        def _make_lbl(text):
            return ttk.Label(outer, text=text + ":")

        def _make_img_lbl(key):
            # Wrap in a fixed-height Frame so the image never pushes rows off screen
            holder = tk.Frame(outer, height=160, bg="#e8e8e8",
                              relief=tk.SUNKEN, borderwidth=1)
            holder.grid_propagate(False)   # prevent children from resizing the frame
            lbl = tk.Label(holder, bg="#e8e8e8", text="(no image)", fg="#888")
            lbl.place(relx=0.5, rely=0.5, anchor="center")
            self.preview_imgs[key] = None
            setattr(self, f"_preview_lbl_{key}", lbl)
            return holder

        grid_row = 0

        # ── Stick + Stick Tape Color ──────────────────────────────────────────
        _make_lbl("Stick").grid(           row=grid_row, column=0, sticky=tk.W, padx=(0,4), pady=2)
        _make_cb("stick").grid(            row=grid_row, column=1, sticky=tk.EW, pady=2)
        _make_lbl("Stick Tape Color").grid(row=grid_row, column=2, sticky=tk.W, padx=(12,4), pady=2)
        _make_cb("sticktape").grid(        row=grid_row, column=3, sticky=tk.EW, pady=2)
        grid_row += 1

        _make_img_lbl("stick").grid(row=grid_row, column=0, columnspan=4,
                                    sticky=tk.EW, padx=0, pady=(0, 6))
        grid_row += 1

        # ── Skates + Tongue Tuck ──────────────────────────────────────────────
        _make_lbl("Skates").grid(     row=grid_row, column=0, sticky=tk.W, padx=(0,4), pady=2)
        _make_cb("skates").grid(      row=grid_row, column=1, sticky=tk.EW, pady=2)
        _make_lbl("Tongue Tuck").grid(row=grid_row, column=2, sticky=tk.W, padx=(12,4), pady=2)
        _make_cb("tongue").grid(      row=grid_row, column=3, sticky=tk.EW, pady=2)
        grid_row += 1

        _make_img_lbl("skates").grid(row=grid_row, column=0, columnspan=4,
                                     sticky=tk.EW, padx=0, pady=(0, 6))
        grid_row += 1

        # ── Gloves, Helmet, Visor Style, Visor Tint (no images) ──────────────
        for key, label in [("gloves", "Gloves"), ("helmet", "Helmet"),
                            ("jerseytuck", "Jersey Tuck"),
                            ("visor",  "Visor Style"), ("tint", "Visor Tint")]:
            _make_lbl(label).grid(row=grid_row, column=0, sticky=tk.W, padx=(0,4), pady=2)
            _make_cb(key).grid(   row=grid_row, column=1, sticky=tk.EW, pady=2)
            grid_row += 1

    def _build_traits_panel(self, parent):
        outer = ttk.LabelFrame(parent, text="Traits", padding=8)
        parent.add(outer, weight=2)

        # Scrollable region: 32 traits in a 2-column grid is fine without scrolling
        # at typical window sizes, but if the window is shrunk we want it to scroll.
        canvas = tk.Canvas(outer, highlightthickness=0)
        vsb = ttk.Scrollbar(outer, orient=tk.VERTICAL, command=canvas.yview)
        canvas.configure(yscrollcommand=vsb.set)
        canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        vsb.pack(side=tk.RIGHT, fill=tk.Y)

        inner = ttk.Frame(canvas)
        inner_id = canvas.create_window((0, 0), window=inner, anchor=tk.NW)
        inner.bind("<Configure>",
                   lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",
                    lambda e: canvas.itemconfig(inner_id, width=e.width))

        # Two columns of 16 traits each
        trait_values = [format_option(i, n) for i, n in self.lookups["traits"]]

        for slot in range(32):
            col_pair = slot % 2          # 0 or 1 (which side of the grid)
            row = slot // 2              # 0–15

            base_col = col_pair * 3      # 0 or 3
            ttk.Label(inner, text=f"Trait {slot}:", width=10, anchor=tk.W).grid(
                row=row, column=base_col, sticky=tk.W, padx=(2, 4), pady=2)

            var = tk.StringVar()
            self.trait_vars[slot] = var

            cb = ttk.Combobox(inner, textvariable=var, state="readonly",
                              values=trait_values, width=26)
            cb.grid(row=row, column=base_col + 1, sticky=tk.EW, padx=(0, 12), pady=2)
            cb.bind("<<ComboboxSelected>>", lambda e, s=slot: self._on_trait_change(s))

        inner.columnconfigure(1, weight=1)
        inner.columnconfigure(4, weight=1)

    # ── Status helper ─────────────────────────────────────────────────────────

    def _update_status(self, text):
        prefix = "● " if self.dirty else ""
        self.status_var.set(prefix + text)

    def _mark_dirty(self):
        self.dirty = True
        # Refresh status to add the dot
        if self.db_path:
            self._update_status(f"Editing {os.path.basename(self.db_path)} — unsaved changes")

    # ── DB open / save ────────────────────────────────────────────────────────

    def open_db(self):
        if self.dirty:
            ans = messagebox.askyesnocancel(
                "Unsaved changes",
                "You have unsaved changes. Save them before opening another file?"
            )
            if ans is None:
                return
            if ans:
                if not self._do_save(self.db_path):
                    return

        path = filedialog.askopenfilename(
            title="Open roster .db",
            initialdir=self.last_dir,
            filetypes=[("EA DB files", "*.db *.DB"), ("All files", "*.*")],
        )
        if not path:
            return
        self.last_dir = os.path.dirname(path)

        try:
            db = EADatabase()
            db.load(path)
        except Exception as ex:
            messagebox.showerror("Load error",
                                 f"Could not load {os.path.basename(path)}:\n{ex}\n\n"
                                 + traceback.format_exc())
            return

        # Verify the tables we need are present
        missing = [t for t in (T_BIOS, T_AI, T_EQUIP, T_TEAMS) if db.get_table(t) is None]
        if missing:
            messagebox.showerror(
                "Wrong DB",
                "This .db file is missing required tables: " + ", ".join(missing) +
                "\n\nIs this an NHL Legacy roster file?"
            )
            return

        self.db = db
        self.db_path = path
        self.dirty = False
        self._build_player_index()
        self._populate_player_list()
        self._update_status(
            f"Loaded {os.path.basename(path)} — "
            f"{len(self.players)} skaters (goalies hidden)"
        )
        # Clear the editor view
        self.selected_idx = None
        self.header_var.set("Select a player to edit")
        self._clear_editor_inputs()

    def save_db(self):
        if not self.db:
            return
        # Always make a backup on first save of this file
        self._backup_once()
        self._do_save(self.db_path)

    def save_db_as(self):
        if not self.db:
            return
        path = filedialog.asksaveasfilename(
            title="Save roster as…",
            initialdir=self.last_dir,
            defaultextension=".db",
            filetypes=[("EA DB files", "*.db"), ("All files", "*.*")],
            initialfile=os.path.basename(self.db_path or "Roster.db"),
        )
        if not path:
            return
        self.last_dir = os.path.dirname(path)
        if self._do_save(path):
            self.db_path = path

    def _backup_once(self):
        if not self.db_path:
            return
        bak = self.db_path + ".bak"
        if not os.path.exists(bak):
            try:
                shutil.copy2(self.db_path, bak)
            except Exception as ex:
                messagebox.showwarning("Backup failed",
                                       f"Couldn't create backup file:\n{ex}\n\n"
                                       f"Saving will proceed anyway.")

    def _do_save(self, path):
        if not self.db:
            return False
        try:
            self.db.save(path)
        except Exception as ex:
            messagebox.showerror("Save error",
                                 f"Could not save:\n{ex}\n\n" + traceback.format_exc())
            return False
        self.dirty = False
        self._update_status(f"Saved → {os.path.basename(path)}")
        return True

    # ── Player index build ────────────────────────────────────────────────────

    def _build_player_index(self):
        """Join Player Bios + Skater AI + Skater Equipment on Player ID, and
        Bios.Team ID → Teams.Team City. Skips bios records with no AI record
        (those are goalies, per design)."""
        bios  = self.db.get_table(T_BIOS)
        ai    = self.db.get_table(T_AI)
        equip = self.db.get_table(T_EQUIP)
        teams = self.db.get_table(T_TEAMS)

        # Build maps. PIDs are stored as ints; team_id → team_city map keyed by int.
        ai_by_pid    = {int(r.get(F_PID)): r for r in ai.records}
        equip_by_pid = {int(r.get(F_PID)): r for r in equip.records}
        city_by_id   = {}
        for r in teams.records:
            try:
                tid = int(r.get(F_TEAM_IDX))
            except (ValueError, TypeError):
                continue
            city_by_id[tid] = r.get(F_TEAM_CITY)

        players = []
        for r in bios.records:
            try:
                pid = int(r.get(F_PID))
            except (ValueError, TypeError):
                continue
            if pid not in ai_by_pid:
                continue  # goalie or orphan bios row — skip
            try:
                tid = int(r.get(F_TEAMID))
            except (ValueError, TypeError):
                tid = -1
            # Player Bios stores Team ID as (Teams.vfEq + 1), with 0 = free agent.
            if tid == 0:
                team_city = ""
            else:
                team_city = city_by_id.get(tid - 1, "")
            players.append({
                "pid": pid,
                "first": r.get(F_FIRST),
                "last":  r.get(F_LAST),
                "team_id":   tid,
                "team_city": team_city,
                "bios":      r,
                "ai":        ai_by_pid[pid],
                "equip":     equip_by_pid.get(pid),
            })
        self.players = players

    def _populate_player_list(self):
        # Apply current sort, then refill the tree.
        self._sort_players()
        self.tree.delete(*self.tree.get_children())
        for idx, p in enumerate(self.players):
            name = f"{p['first']} {p['last']}".strip()
            self.tree.insert("", tk.END, iid=str(idx),
                             values=(p["pid"], name, p["team_city"]))

    def _sort_players(self):
        col = self.sort_column
        rev = self.sort_descending
        if col == "pid":
            key = lambda p: p["pid"]
        elif col == "name":
            key = lambda p: (p["last"].lower(), p["first"].lower())
        else:  # "team"
            key = lambda p: p["team_city"].lower()
        self.players.sort(key=key, reverse=rev)
        # Indicate direction in the column headers
        for c in ("pid", "name", "team"):
            arrow = ""
            if c == col:
                arrow = "  ▼" if rev else "  ▲"
            label = {"pid": "Player ID", "name": "Player", "team": "Team"}[c]
            self.tree.heading(c, text=label + arrow)

    def _on_sort(self, col):
        if col == self.sort_column:
            self.sort_descending = not self.sort_descending
        else:
            self.sort_column = col
            self.sort_descending = False
        # Remember current selection by PID so we can restore it after re-sort.
        sel_pid = None
        if self.selected_idx is not None and 0 <= self.selected_idx < len(self.players):
            sel_pid = self.players[self.selected_idx]["pid"]
        self._populate_player_list()
        if sel_pid is not None:
            for idx, p in enumerate(self.players):
                if p["pid"] == sel_pid:
                    self.tree.selection_set(str(idx))
                    self.tree.see(str(idx))
                    self.selected_idx = idx
                    break

    # ── Editor population ─────────────────────────────────────────────────────

    def _on_player_select(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        try:
            idx = int(sel[0])
        except ValueError:
            return
        if idx == self.selected_idx:
            return
        self.selected_idx = idx
        self._load_editor_for_player(self.players[idx])

    def _clear_editor_inputs(self):
        for key in self.equip_vars:
            self.equip_vars[key].set("")
        for slot in self.trait_vars:
            self.trait_vars[slot].set("")
        for key in self.PREVIEW_SLOTS:
            lbl = getattr(self, f"_preview_lbl_{key}", None)
            if lbl is not None:
                lbl.configure(image="", text="(no image)")
                self.preview_imgs[key] = None

    def _load_editor_for_player(self, player):
        self.header_var.set(
            f"{player['first']} {player['last']}  ·  "
            f"PID {player['pid']}  ·  {player['team_city']}"
        )

        # Equipment dropdowns
        equip_rec = player["equip"]
        for key, _label, field, _csv, _folder in self.EQUIP_SLOTS:
            if equip_rec is None:
                self.equip_vars[key].set("")
                continue
            try:
                val = int(equip_rec.get(field))
            except (ValueError, TypeError):
                val = -1
            label = self.lookups_by_id[key].get(val, f"{val} — (unknown)")
            self.equip_vars[key].set(label)
            if key in self.PREVIEW_SLOTS:
                self._update_preview(key, val)

        # Traits
        ai_rec = player["ai"]
        for slot in range(32):
            field = TRAIT_FIELDS[slot]
            try:
                val = int(ai_rec.get(field))
            except (ValueError, TypeError):
                val = 0
            label = self.lookups_by_id["traits"].get(val, f"{val} — (unknown)")
            self.trait_vars[slot].set(label)

    def _update_preview(self, key, item_id):
        """Load texlib_{item_id}.rpsgl from the slot's folder and show the first texture."""
        lbl = getattr(self, f"_preview_lbl_{key}", None)
        if lbl is None:
            return

        folder = None
        for k, _l, _f, _c, fld in self.EQUIP_SLOTS:
            if k == key:
                folder = fld
                break
        if not folder:
            return

        def _show_text(msg):
            self.preview_imgs[key] = None
            lbl.configure(image="", text=msg)

        if not _PIL_OK:
            _show_text("(install Pillow\nfor previews)")
            return

        rpsgl_path = os.path.join(SCRIPT_DIR, folder, f"texlib_{item_id}.rpsgl")
        if not os.path.exists(rpsgl_path):
            _show_text(f"(no texlib_{item_id}.rpsgl)")
            return

        try:
            img = _load_first_texture(rpsgl_path)
        except Exception as exc:
            _show_text(f"(error: {exc})")
            return

        if img is None:
            _show_text("(no textures in file)")
            return

        # Scale to fill the fixed-height holder (160px tall) while preserving aspect
        holder = lbl.master
        holder.update_idletasks()
        max_w = max(holder.winfo_width(), 200)
        img.thumbnail((max_w, 160), Image.LANCZOS)
        photo = ImageTk.PhotoImage(img)
        self.preview_imgs[key] = photo
        lbl.configure(image=photo, text="")

    # ── Edit handlers ─────────────────────────────────────────────────────────

    def _on_equip_change(self, key):
        if self.selected_idx is None:
            return
        player = self.players[self.selected_idx]
        equip_rec = player["equip"]
        if equip_rec is None:
            return
        label = self.equip_vars[key].get()
        if not label:
            return
        try:
            new_id = parse_option(label)
        except ValueError:
            return
        field = None
        for k, _l, f, _c, _fld in self.EQUIP_SLOTS:
            if k == key:
                field = f
                break
        if field is None:
            return
        equip_rec.set(field, str(new_id))
        self._mark_dirty()
        if key in self.PREVIEW_SLOTS:
            self._update_preview(key, new_id)

    def _on_trait_change(self, slot):
        if self.selected_idx is None:
            return
        player = self.players[self.selected_idx]
        ai_rec = player["ai"]
        label = self.trait_vars[slot].get()
        if not label:
            return
        try:
            new_id = parse_option(label)
        except ValueError:
            return

        # Prevent duplicate traits on the same player (except for "None" / 0).
        if new_id != 0:
            for other_slot, other_var in self.trait_vars.items():
                if other_slot == slot:
                    continue
                other_label = other_var.get()
                if not other_label:
                    continue
                try:
                    other_id = parse_option(other_label)
                except ValueError:
                    continue
                if other_id == new_id:
                    messagebox.showwarning(
                        "Duplicate trait",
                        f"This player already has “{label}” in Trait {other_slot}.\n"
                        f"A trait can only be on a player once. The change was reverted."
                    )
                    # Revert the visible dropdown to whatever's currently in the DB.
                    field = TRAIT_FIELDS[slot]
                    cur = int(ai_rec.get(field))
                    self.trait_vars[slot].set(self.lookups_by_id["traits"].get(cur, ""))
                    return

        field = TRAIT_FIELDS[slot]
        ai_rec.set(field, str(new_id))
        self._mark_dirty()

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def _on_quit(self):
        if self.dirty:
            ans = messagebox.askyesnocancel(
                "Unsaved changes",
                "You have unsaved changes. Save before quitting?"
            )
            if ans is None:
                return
            if ans:
                if not self._do_save(self.db_path):
                    return
        self.destroy()


def main():
    app = RosterEditorApp()
    app.mainloop()


if __name__ == "__main__":
    main()