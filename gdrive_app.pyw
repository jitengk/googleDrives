"""Double-click to start Drive Manager without a command window."""
import os
import sys
import traceback

# pythonw.exe has no console streams; libraries that write to them would fail.
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

try:
    from gdrive_app import main  # Imports gdrive_app.py, which Python prefers over .pyw.
except Exception:
    import tkinter
    from tkinter import messagebox
    tkinter.Tk().withdraw()
    messagebox.showerror("Startup failed", traceback.format_exc())
else:
    main()
