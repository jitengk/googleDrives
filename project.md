# project.md
Index: 1 App | 2 Environment | 3 State | 4 Project rules | 5 Known risks | 6 Protected paths | 7 Code map

## 1 App
Local Windows desktop app (not a web site) to manage several personal Gmail Drives. One user, one PC.
Wants: all file operations on multiple accounts, long-lived login, local/Drive and Drive/Drive copy and move.

## 2 Environment
Windows 7, Python 3.8.6. Tkinter UI. Libraries pinned in requirements.txt (resolve checked for 64-bit only).

## 3 State
0.12: folder move between accounts (one folder at a time; every item changes owner). Not confirmed on real Drive.
0.11: fixed account-to-account file move (consent error). Owner confirmed it works.
0.10: fixed Size column showing the owner, and a color cell below the last row.
0.9: Owner column last, dark Show summary box, moves confirm and report each item with from and to.
0.8: Shared with me entry, PDF/image type taken from Drive when the name has no extension, Match column only in
search, owner/account colors on single cells, Show summary tick box.
0.7: mouse drag to order or move (both panes), column and divider drag, window layout saved, bottom panel rows
selectable, search block centered, right-click menus. Hand-made order is local only and not used in search results.
0.6: button blocks centered. Names-only search by default, Search inside files option, Match column, sync popup, colored
button blocks, start with gdrive_app.pyw (no command window). Scrollbars, summary table, full-width search row, one row per file ID. Name/Type/Owner/Size list, double-click opens a temp copy, local search while typing, Enter
searches Google. Also: one view of all accounts, encrypted local database, storage,
upload, download, new folder, rename, copy, move, trash, job queue. Never run on Windows or Drive.
Missing: folder upload, folder copy, folder move between accounts, pause/cancel/resume, restore,
permanent delete, sharing, star, details, versions, duplicates.

## 4 Project rules
- Google project: External, In production (not Testing, not Personal mode). OAuth client type Desktop.
- Scope: full drive. Tokens encrypted with DPAPI in %APPDATA%\GDriveApp.
- No permanent delete without separate explicit confirmation. Verify before removing a source.
- Move between accounts = ownership transfer, so only the new owner uses storage.
- Each thread builds its own Drive service.
- No automatic sync. App changes go to Drive first, then to the local database.
- Speed: open and search stay as fast as possible. Only safe file types open (SAFE_TYPES).

## 5 Known risks
- Ownership transfer between Gmail accounts: offer must be create then update (pendingOwner). Unconfirmed on real
  accounts, especially for uploaded files.
- Windows 7 and Python 3.8 are end of life; old libraries; browser sign-in on Windows 7 untested.
- A repeat open uses the temp copy until Sync shows a change. Temp copies are not encrypted.

## 6 Protected paths
Never commit: client_secret.json, tokens.bin, layout.bin, logs, *.db. Ask before deleting or moving any file.

## 7 Code map
- gdrive_app.py (VERSION 0.12): tokens, sync, Drive actions, search, open, App UI, layout save. Change for features.
- mouse.py: Mouse mixin of App: drag, column order, bottom panel clicks, right-click menus. Change for mouse behavior.
- chips.py: color labels over single Treeview cells, palette. Change for colors.
- folders.py: folder move between accounts (walk, owner check, ordered steps). No Tk. Change for folder moves.
- layout.py: load/save layout.bin, item order, window position. No Tk. Change when saved layout changes.
- gdrive_app.pyw: launcher without a command window. Change when startup changes.
- cache.py: Cache = SQLite in memory, saved encrypted. Change when stored data changes.
- tests/test_cache.py, tests/test_layout.py, tests/test_chips.py, tests/test_columns.py, tests/test_transfer.py, tests/test_folders.py: cache, layout, color, column, ownership, folder tests. Run: python -m unittest discover tests
- requirements.txt: pinned libraries. Change when a library changes.
