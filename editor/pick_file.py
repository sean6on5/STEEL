"""Shows the system's Open, Save or folder dialog and prints the chosen path.

Runs as its own process because Tk has to own a program's main thread.
"""

import sys
import tkinter as tk
from tkinter import filedialog

BLEND = [("Blender scenes", "*.blend"), ("All files", "*.*")]
PROGRAM = [("Blender", "blender.exe blender"), ("All files", "*.*")]
LOGO = [("PNG and DDS pictures", "*.png *.PNG *.dds *.DDS"), ("All files", "*.*")]
DDS = [("DDS pictures", "*.dds *.DDS"), ("All files", "*.*")]


def main():
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    mode, start, name = (sys.argv[1:] + ["", "", ""])[:3]
    options = {"parent": root, "initialdir": start or None,
               "filetypes": [("DB files", "*.db *.DB"), ("All files", "*.*")]}
    if mode == "save":
        path = filedialog.asksaveasfilename(title="Save roster as", initialfile=name,
                                            defaultextension=".db", **options)
    elif mode == "career":
        path = filedialog.askopenfilename(title="Choose nhlng.db", **options)
    elif mode == "open-dds":
        path = filedialog.askopenfilename(title=name, **{**options, "filetypes": DDS})
    elif mode == "open-logo":
        path = filedialog.askopenfilename(title=name, **{**options, "filetypes": LOGO})
    elif mode in ("open-blender", "open-scene"):
        path = filedialog.askopenfilename(title=name, **{**options, "filetypes": PROGRAM if mode == "open-blender" else BLEND})
    elif mode == "save-dds":
        path = filedialog.asksaveasfilename(title="Export DDS as", initialfile=name, defaultextension=".dds",
                                            **{**options, "filetypes": DDS})
    elif mode == "folder":
        path = filedialog.askdirectory(title=name, parent=root, initialdir=start or None, mustexist=True)
    else:
        path = filedialog.askopenfilename(title=name or "Open roster", **options)
    root.destroy()
    sys.stdout.buffer.write((path or "").encode("utf-8"))


if __name__ == "__main__":
    main()
