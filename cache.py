"""In-memory SQLite cache of Drive metadata, saved to disk encrypted."""
import json
import os
import sqlite3
import threading
import zlib

FOLDER = "application/vnd.google-apps.folder"


class Cache:
    def __init__(self, path, encrypt, decrypt):
        self.path, self.encrypt, self.lock = path, encrypt, threading.RLock()
        self.db = sqlite3.connect(":memory:", check_same_thread=False)
        self.damaged = False
        if os.path.exists(path):
            try:
                with open(path, "rb") as f:
                    self.db.executescript(zlib.decompress(decrypt(f.read())).decode("utf-8"))
            except (OSError, ValueError, zlib.error, sqlite3.Error):
                self.db, self.damaged = sqlite3.connect(":memory:", check_same_thread=False), True
        self.db.execute("CREATE TABLE IF NOT EXISTS files(acct TEXT, id TEXT, parent TEXT,"
                        " name TEXT, data TEXT, PRIMARY KEY(acct, id))")
        self.db.execute("CREATE TABLE IF NOT EXISTS accounts(acct TEXT PRIMARY KEY, data TEXT)")

    def save(self):
        with self.lock:
            self.db.commit()
            blob = self.encrypt(zlib.compress("\n".join(self.db.iterdump()).encode("utf-8")))
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path + ".tmp", "wb") as f:
                f.write(blob)
            os.replace(self.path + ".tmp", self.path)

    def _query(self, sql, args=()):
        with self.lock:
            return self.db.execute(sql, args).fetchall()

    def info(self, acct):
        rows = self._query("SELECT data FROM accounts WHERE acct=?", (acct,))
        return json.loads(rows[0][0]) if rows else {}

    def set_info(self, acct, **values):
        with self.lock:
            data = dict(self.info(acct), **values)
            self._query("REPLACE INTO accounts VALUES(?,?)", (acct, json.dumps(data)))

    def get(self, acct, file_id):
        rows = self._query("SELECT data FROM files WHERE acct=? AND id=?", (acct, file_id))
        return json.loads(rows[0][0]) if rows else None

    def location(self, acct, folder):
        """Readable location of a folder ID, such as "My Drive/Bills/2026"."""
        root, names, seen = self.info(acct).get("root"), [], set()
        while folder and folder != root and folder not in seen:
            seen.add(folder)
            item = self.get(acct, folder)
            if not item:
                break
            names.append(item["name"])
            folder = (item.get("parents") or [None])[0]
        names.append("My Drive" if folder == root else "Shared with me")
        return "/".join(reversed(names))

    def put(self, acct, item):
        parent = (item.get("parents") or [""])[0]
        self._query("REPLACE INTO files VALUES(?,?,?,?,?)",
                    (acct, item["id"], parent, item["name"], json.dumps(item)))

    def delete(self, acct, file_id):
        """Remove an item and everything cached below it."""
        with self.lock:
            for child in self.children(acct, file_id):
                self.delete(acct, child["id"])
            self._query("DELETE FROM files WHERE acct=? AND id=?", (acct, file_id))

    def clear(self, acct, account_too=False):
        self._query("DELETE FROM files WHERE acct=?", (acct,))
        if account_too:
            self._query("DELETE FROM accounts WHERE acct=?", (acct,))

    def children(self, acct, parent):
        rows = self._query("SELECT data FROM files WHERE acct=? AND parent=? "
                           "ORDER BY name COLLATE NOCASE", (acct, parent))
        return [json.loads(r[0]) for r in rows]

    def orphans(self, acct, root):
        """Items that cannot be reached from My Drive, mostly ones shared with this account."""
        rows = self._query("SELECT data FROM files WHERE acct=? AND parent<>? AND parent NOT IN "
                           "(SELECT id FROM files WHERE acct=?) ORDER BY name COLLATE NOCASE",
                           (acct, root, acct))
        return [json.loads(r[0]) for r in rows]

    def search(self, text):
        """Items whose name contains every word of text."""
        words = [w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
                 for w in text.split()]
        where = " AND ".join(["name LIKE ? ESCAPE '\\'"] * len(words)) or "1"
        rows = self._query("SELECT acct, data FROM files WHERE %s "
                           "ORDER BY name COLLATE NOCASE LIMIT 2000" % where,
                           ["%%%s%%" % w for w in words])
        return [(a, json.loads(d)) for a, d in rows]
