"""Shows the system's Open dialog and prints the chosen path.

Runs as its own process because Tk has to own a program's main thread.
"""

import sys
import tkinter as tk
from tkinter import filedialog


def main():
    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    path = filedialog.askopenfilename(
        parent=root,
        title="Open roster",
        initialdir=sys.argv[1] if len(sys.argv) > 1 else None,
        filetypes=[("Roster DB files", "*.db *.DB"), ("All files", "*.*")],
    )
    root.destroy()
    sys.stdout.buffer.write((path or "").encode("utf-8"))


if __name__ == "__main__":
    main()
