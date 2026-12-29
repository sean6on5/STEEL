"""Makes the menu picture of a jersey from its textures, with Blender and the scene of the Jersey Preview Creator.

Blender runs without a window. It gets the jersey's color, shine and folds as .dds files and draws the picture, which
then goes into the mod like one that is imported.
"""

import json
import os
import re
import shutil
import struct
import subprocess
import tempfile
from pathlib import Path

from . import images, masks, menuart, teamart
from .gear import HOME
from .images import ImageError

SCRIPT = Path(__file__).with_name("blender_jersey.py")
MENU = "uniformmenu"
TEXTURES = {"color": "uniformjersey", "shine": "uniformjerseyshine", "folds": "uniformjerseyfolds"}
SIZE = (256, 256)  # of every menu picture in the original game
CLASSIC = 0  # the cut that has a body of its own in the scene
FOLDER = Path("Jersey Preview Creator") / "Preview Image Creator"
OLDEST = (5, 2)  # the Blender that the scene was saved with
BATCH = 20  # jerseys that Blender gets at once, as the textures of each take 11 MB on the disk
MINUTES = 10  # for a batch, before Blender must be stuck


class PreviewError(Exception):
    """No picture could be made. The message is written for the person."""


# ── Finding Blender and the scene ──────────────────────────────────────────

def _version(path):
    return tuple(int(n) for n in re.findall(r"\d+", Path(path).parent.name))


def find_blender():
    """The newest Blender on this computer, or None."""
    found = []
    for base in filter(None, map(os.environ.get, ("ProgramFiles", "ProgramFiles(x86)"))):
        found += Path(base, "Blender Foundation").glob("Blender*/blender.exe")
    found.sort(key=_version, reverse=True)
    steam = [Path(base, "Steam/steamapps/common/Blender/blender.exe")
             for base in filter(None, map(os.environ.get, ("ProgramFiles(x86)", "ProgramFiles")))]
    for path in (*found, shutil.which("blender"), *steam):
        if path and os.path.isfile(path):
            return str(path)
    return None


def find_scene(home=HOME):
    """The .blend in a Jersey Preview Creator folder inside the editor's folder or near it, or None."""
    for place in (home, home.parent):
        for pattern in (FOLDER, Path("*") / FOLDER):
            try:
                if found := sorted(place.glob(f"{pattern.as_posix()}/*.blend")):
                    return str(found[0])
            except OSError:
                continue
    return None


# ── Making the pictures ────────────────────────────────────────────────────

def _tga(data):
    """An uncompressed 32-bit .tga, as Blender writes them, as a Texture."""
    skip, _, kind = data[0], data[1], data[2]
    width, height, bits, flags = struct.unpack_from("<HHBB", data, 12)
    if kind != 2 or bits != 32:
        raise ImageError("unknown format")
    line = width * 4
    pixels = data[18 + skip:18 + skip + line * height]
    if not flags & 0x20:  # the lowest line comes first
        pixels = b"".join(pixels[at:at + line] for at in range(len(pixels) - line, -1, -line))
    return images.Texture("BGRA", width, height, pixels)


def _fill_neck(picture):
    """The Classic body in the scene has no neck inside the collar, so there's a see-through gap between the two. The
    game's own pictures are dark there, like the rest of the player."""
    width, height, out = picture.width, picture.height, bytearray(picture.pixels)
    at = (height * 45 // 256 * width + width * 130 // 256) * 4  # on the neck
    neck = out[at:at + 4]
    for y in range(height * 60 // 256, height * 80 // 256):
        line = range(y * width * 4, (y + 1) * width * 4, 4)
        jersey = [i for i in line if out[i + 3] > 250]
        for i in range(jersey[0], jersey[-1], 4) if jersey else ():
            if out[i + 3] < neck[3]:  # the dark goes behind what is there
                front, behind = out[i + 3] * 255, neck[3] * (255 - out[i + 3])
                for channel in range(3):
                    out[i + channel] = (out[i + channel] * front + neck[channel] * behind) // (front + behind)
                out[i + 3] = (front + behind) // 255
    return images.Texture("BGRA", width, height, bytes(out))


def _job(game, numbers, folder):
    """What Blender needs for one jersey. Puts its textures in `folder`."""
    job = {"classic": numbers[0] == CLASSIC, "size": SIZE, "to": os.path.join(folder, "picture.tga")}
    for what, key in TEXTURES.items():
        job[what] = None
        try:
            data, _ = teamart.export(game, key, numbers)
        except ImageError:
            continue
        job[what] = os.path.join(folder, f"{what}.dds")
        Path(job[what]).write_bytes(data)
    if not job["color"]:
        raise PreviewError("Your game files have no jersey texture for these numbers.")
    slot = teamart.find(MENU, numbers)
    source = game.texture_file(slot.path.format(*numbers))
    if not source and (near := teamart._nearest(game, slot, numbers)):  # the file that a new one starts from
        source = game.texture_file(slot.path.format(*near))
    data = source and game.bytes_of(source[1])
    try:
        old = data and menuart.picture(data)
    except ImageError:
        old = None
    if old:
        job["size"] = (old.width, old.height)
    return job


def _run(blender, scene, jobs, folder):
    listed = os.path.join(folder, "jobs.json")
    Path(listed).write_text(json.dumps(jobs), encoding="utf-8")
    # Scripts inside the scene and the person's own add-ons aren't needed, so they don't run.
    command = [blender, "--factory-startup", "--disable-autoexec", "-b", scene, "--python-exit-code", "1",
               "--python", str(SCRIPT), "--", listed]
    try:
        done = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              timeout=MINUTES * 60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired as ex:
        raise PreviewError(f"Blender didn't finish within {MINUTES} minutes, so it was stopped.") from ex
    except OSError as ex:
        raise PreviewError(f"Couldn't start Blender: {ex.strerror or ex}.") from ex
    if done.returncode:
        said = done.stdout.decode("utf-8", "replace")
        version = re.search(r"Blender (\d+)\.(\d+)", said)
        if version and tuple(map(int, version.groups())) < OLDEST:
            raise PreviewError(f"The scene needs Blender {'.'.join(map(str, OLDEST))} or newer, and this is "
                               f"{'.'.join(version.groups())}.")
        lines = [line.strip() for line in said.splitlines() if "Error" in line]
        raise PreviewError(f"Blender couldn't draw this scene. {lines[-1] if lines else ''}".strip())


def draw(game, jerseys, blender, scene):
    """The menu pictures of jerseys, by their numbers: ({numbers: .dds bytes}, {numbers: what went wrong})."""
    made, problems = {}, {}
    for start in range(0, len(jerseys), BATCH):
        some = _draw(game, jerseys[start:start + BATCH], blender, scene)
        made.update(some[0])
        problems.update(some[1])
    return made, problems


def _draw(game, jerseys, blender, scene):
    made, problems = {}, {}
    with tempfile.TemporaryDirectory(prefix="jersey-preview-") as folder:
        jobs = {}
        for numbers in jerseys:
            own = os.path.join(folder, "_".join(map(str, numbers)))
            os.mkdir(own)
            try:
                jobs[numbers] = _job(game, numbers, own)
            except PreviewError as ex:
                problems[numbers] = str(ex)
        if jobs:
            _run(blender, scene, list(jobs.values()), folder)
        for numbers, job in jobs.items():
            try:
                picture = _tga(Path(job["to"]).read_bytes())
                made[numbers] = masks.to_dds(_fill_neck(picture) if job["classic"] else picture)
            except (OSError, ImageError, struct.error, IndexError):
                problems[numbers] = "Blender made no picture."
    return made, problems
