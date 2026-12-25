# project.md
Index: 1 App | 2 Environment | 3 State | 4 Project rules | 5 Known risks | 6 Protected paths | 7 Code map

## 1 App
Local Windows desktop app (not a web site) to manage several personal Gmail Drives. One user, one PC.
Wants: all file operations on multiple accounts, long-lived login, local/Drive and Drive/Drive copy and move.

## 2 Environment
Windows 7, Python 3.8.6. Tkinter UI. Libraries pinned in requirements.txt (resolve checked for 64-bit only).

## 3 State
Stage 1 written (0.1): two-pane window; add account, browse, upload, download, copy, move by owner change, trash.
Syntax checked only. Never run on Windows or against Drive.
Missing: remove account, folder copy/move/download, PC move, rename, new folder, sharing, shared with me,
SQLite cache, search, storage view, duplicates, resumable queue.
Next: see analysis.md.

## 4 Project rules
- Google project: External, In production (not Testing, not Personal mode). OAuth client type Desktop.
- Scope: full drive. Tokens encrypted with DPAPI in %APPDATA%\GDriveApp.
- No permanent delete without separate explicit confirmation. Verify before removing a source.
- Move between accounts = ownership transfer, so only the new owner uses storage.
- Each thread builds its own Drive service.

## 5 Known risks
- Ownership transfer between Gmail accounts untested, especially for uploaded files.
- Windows 7 and Python 3.8 are end of life; old libraries; browser sign-in on Windows 7 untested.

## 6 Protected paths
Never commit: client_secret.json, tokens.bin, logs, *.db. Ask before deleting or moving any file.

## 7 Code map
- gdrive_app.py (0.1, no VERSION constant yet): all code. dpapi/load_tokens/save_tokens = tokens;
  list_folder, download, upload, copy_across, transfer = Drive actions; Pane, App = UI.
  Change for any feature until split into modules.
- requirements.txt: pinned libraries. Change when a library changes.
