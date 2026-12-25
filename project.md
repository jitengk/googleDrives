# project.md
Index: 1 App | 2 Environment | 3 State | 4 Project rules | 5 Known risks | 6 Protected paths | 7 Code map

## 1 App
Local Windows desktop app (not a web site) to manage several personal Gmail Drives. One user, one PC.
Wants: all file operations on multiple accounts, long-lived login, local/Drive and Drive/Drive copy and move.

## 2 Environment
Windows 7, Python 3.8.6. Tkinter UI. Libraries pinned in requirements.txt (resolve checked for 64-bit only).

## 3 State
0.2 (stage 1): one view of all accounts, encrypted local database, manual Sync, storage, search,
upload, download, new folder, rename, copy, move, trash, job queue. Never run on Windows or Drive.
Missing: folder upload, folder copy, folder move between accounts, pause/cancel/resume, restore,
permanent delete, sharing, shared with me, star, details, versions, duplicates.

## 4 Project rules
- Google project: External, In production (not Testing, not Personal mode). OAuth client type Desktop.
- Scope: full drive. Tokens encrypted with DPAPI in %APPDATA%\GDriveApp.
- No permanent delete without separate explicit confirmation. Verify before removing a source.
- Move between accounts = ownership transfer, so only the new owner uses storage.
- Each thread builds its own Drive service.
- No automatic sync. App changes go to Drive first, then to the local database.

## 5 Known risks
- Ownership transfer between Gmail accounts untested, especially for uploaded files.
- Windows 7 and Python 3.8 are end of life; old libraries; browser sign-in on Windows 7 untested.

## 6 Protected paths
Never commit: client_secret.json, tokens.bin, logs, *.db. Ask before deleting or moving any file.

## 7 Code map
- gdrive_app.py (VERSION 0.2): tokens, sync, Drive actions, App UI. Change for features.
- cache.py: Cache = SQLite in memory, saved encrypted. Change when stored data changes.
- tests/test_cache.py: cache test. Run: python -m unittest discover tests
- requirements.txt: pinned libraries. Change when a library changes.
