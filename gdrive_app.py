"""Multi-account Google Drive manager for Windows (Python 3.8)."""
import ctypes
import hashlib
import json
import os
import queue
import shutil
import tempfile
import threading
import time
import tkinter as tk
from ctypes import wintypes
from tkinter import filedialog, font, messagebox, simpledialog, ttk

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

import folders
import layout
from cache import FOLDER, Cache
from chips import Chips, color_of
from mouse import SHARED, Mouse

VERSION = "0.12"

SCOPES = ["https://www.googleapis.com/auth/drive"]
APP_DIR = os.path.join(os.environ["APPDATA"], "GDriveApp")
TOKENS = os.path.join(APP_DIR, "tokens.bin")
CACHE = os.path.join(APP_DIR, "cache.db")
LAYOUT = os.path.join(APP_DIR, "layout.bin")
FIELDS = ("id,name,mimeType,size,parents,ownedByMe,md5Checksum,trashed,"
          "modifiedTime,owners(emailAddress)")
SECRET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_secret.json")
CHUNK = 5 * 1024 * 1024
RETRIES = 5
OPEN_DIR = os.path.join(tempfile.gettempdir(), "GDriveApp_open")
# Only these open on double-click. Programs, scripts, HTML and macro files never do.
SAFE_TYPES = {
    "Text": "txt log md csv", "PDF": "pdf", "Word": "doc docx rtf odt",
    "Excel": "xls xlsx ods", "PowerPoint": "ppt pptx odp",
    "Image": "jpg jpeg png gif bmp tif tiff webp heic",
    "Audio": "mp3 wav wma m4a ogg flac", "Video": "mp4 avi mkv mov wmv webm 3gp",
}
EXT_TYPES = {"." + ext: kind for kind, exts in SAFE_TYPES.items() for ext in exts.split()}
# Used when the name has no usable extension, as with many scanned documents.
MIME_EXTS = {"application/pdf": ".pdf", "image/jpeg": ".jpg", "image/png": ".png",
             "image/tiff": ".tif"}
GOOGLE_TYPES = {"folder": "Folder", "document": "Google Doc", "spreadsheet": "Google Sheet",
                "presentation": "Google Slides", "shortcut": "Shortcut", "form": "Google Form"}
OFFICE = "application/vnd.openxmlformats-officedocument."
EXPORTS = {
    "application/vnd.google-apps.document": (OFFICE + "wordprocessingml.document", ".docx"),
    "application/vnd.google-apps.spreadsheet": (OFFICE + "spreadsheetml.sheet", ".xlsx"),
    "application/vnd.google-apps.presentation": (OFFICE + "presentationml.presentation", ".pptx"),
}


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.POINTER(ctypes.c_char))]


def dpapi(data, encrypt):
    """Encrypt or decrypt bytes for the current Windows user."""
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    buf = ctypes.create_string_buffer(data, len(data))
    src = Blob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    out = Blob()
    func = crypt32.CryptProtectData if encrypt else crypt32.CryptUnprotectData
    if not func(ctypes.byref(src), None, None, None, None, 0, ctypes.byref(out)):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return ctypes.string_at(out.data, out.size)
    finally:
        kernel32.LocalFree(out.data)


def load_tokens():
    if not os.path.exists(TOKENS):
        return {}
    with open(TOKENS, "rb") as f:
        return json.loads(dpapi(f.read(), False).decode("utf-8"))


def save_tokens(tokens):
    os.makedirs(APP_DIR, exist_ok=True)
    with open(TOKENS + ".tmp", "wb") as f:
        f.write(dpapi(json.dumps(tokens).encode("utf-8"), True))
    os.replace(TOKENS + ".tmp", TOKENS)


def service(token):
    creds = Credentials.from_authorized_user_info(json.loads(token), SCOPES)
    return build("drive", "v3", credentials=creds, cache_discovery=False)


def run(request):
    return request.execute(num_retries=RETRIES)


def size_text(value):
    value = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024:
            return "%.1f %s" % (value, unit)
        value /= 1024
    return "%.1f TB" % value


def sync(cache, acct, svc, full=False):
    """Full read the first time, afterwards only changes since the last sync."""
    info = cache.info(acct)
    token = None if full or info.get("fields") != FIELDS else info.get("page")
    if token is None:
        token = run(svc.changes().getStartPageToken())["startPageToken"]
        root_id = run(svc.files().get(fileId="root", fields="id"))["id"]
        items, page = [], None
        while True:
            res = run(svc.files().list(q="trashed=false", pageSize=1000, pageToken=page,
                                       fields="nextPageToken,files(%s)" % FIELDS))
            items += res.get("files", [])
            page = res.get("nextPageToken")
            if not page:
                break
        with cache.lock:
            cache.clear(acct)
            for item in items:
                cache.put(acct, item)
            cache.set_info(acct, root=root_id, page=token, fields=FIELDS)
    else:
        while True:
            res = run(svc.changes().list(
                pageToken=token, pageSize=1000, includeRemoved=True, spaces="drive",
                fields="nextPageToken,newStartPageToken,"
                       "changes(fileId,removed,file(%s))" % FIELDS))
            for change in res.get("changes", []):
                item = change.get("file")
                if change.get("removed") or (item and item.get("trashed")):
                    cache.delete(acct, change["fileId"])
                elif item:
                    cache.put(acct, item)
            token = res.get("nextPageToken") or res["newStartPageToken"]
            cache.set_info(acct, page=token)
            if "newStartPageToken" in res:
                break
    about = run(svc.about().get(fields="storageQuota"))
    cache.set_info(acct, quota=about["storageQuota"], synced=time.strftime("%Y-%m-%d %H:%M"))


def file_md5(path):
    digest = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


def type_text(item):
    mime = item["mimeType"]
    if mime.startswith("application/vnd.google-apps."):
        kind = mime.rsplit(".", 1)[1]
        return GOOGLE_TYPES.get(kind, "Google " + kind)
    ext = os.path.splitext(item["name"])[1].lower()
    ext = ext if ext in EXT_TYPES else MIME_EXTS.get(mime, ext)
    return EXT_TYPES.get(ext) or (ext[1:].upper() + " file" if ext else "File")


def added_ext(item):
    """The extension to add to a temp copy so that Windows can open it, or ""."""
    if os.path.splitext(item["name"])[1].lower() in EXT_TYPES:
        return ""
    return MIME_EXTS.get(item["mimeType"], "")


# Right-pane columns after Name. Row values are built from this, so they cannot get out of step.
COLUMNS = ("type", "size", "match", "owner")


def row_values(item, match):
    cells = {"type": type_text(item), "owner": owner_text(item), "match": match,
             "size": size_text(item["size"]) if "size" in item else ""}
    return tuple(cells[column] for column in COLUMNS)


def lines(entries, limit=15):
    """Entries for a message box, shortened when there are many."""
    more = ["... and %d more" % (len(entries) - limit)] if len(entries) > limit else []
    return "\n".join(entries[:limit] + more)


def owner_text(item):
    return (item.get("owners") or [{}])[0].get("emailAddress", "")


def stamp(item):
    """Changes whenever the content changes."""
    return item.get("md5Checksum") or item.get("modifiedTime")


def name_matches(name, text):
    name = name.lower()
    return all(word in name for word in text.lower().split())


def search_query(text, inside=False):
    terms = [w.replace("\\", "\\\\").replace("'", "\\'") for w in text.split()]
    if inside:
        clauses = ["(name contains '%s' or fullText contains '%s')" % (t, t) for t in terms]
    else:
        clauses = ["name contains '%s'" % t for t in terms]
    return " and ".join(clauses + ["trashed=false"])


def unique(rows):
    """One row per file ID, from the owner's account when it is connected."""
    best = {}
    for acct, item in sorted(rows, key=lambda r: (not r[1].get("ownedByMe"), r[0])):
        best.setdefault(item["id"], (acct, item))
    return list(best.values())


def scrolled(parent, width, height, **options):
    """A Treeview with scrollbars. Returns (frame, tree)."""
    frame = ttk.Frame(parent, width=width, height=height)
    frame.grid_propagate(False)  # Wide columns scroll; they must not widen the pane.
    tree = ttk.Treeview(frame, **options)
    down = ttk.Scrollbar(frame, orient="vertical", command=tree.yview)
    across = ttk.Scrollbar(frame, orient="horizontal", command=tree.xview)
    tree.configure(yscrollcommand=down.set, xscrollcommand=across.set)
    tree.grid(row=0, column=0, sticky="nsew")
    down.grid(row=0, column=1, sticky="ns")
    across.grid(row=1, column=0, sticky="ew")
    frame.rowconfigure(0, weight=1)
    frame.columnconfigure(0, weight=1)
    return frame, tree


def local_path(folder, name):
    """Return a Windows-safe path that does not overwrite anything."""
    name = "".join("_" if c in '<>:"/\\|?*' or ord(c) < 32 else c for c in name)
    name = name.rstrip(". ") or "unnamed"
    stem, ext = os.path.splitext(name)
    reserved = {"CON", "PRN", "AUX", "NUL"}
    reserved.update(p + str(i) for p in ("COM", "LPT") for i in range(1, 10))
    if stem.upper() in reserved:
        stem = "_" + stem
    path, n = os.path.join(folder, stem + ext), 1
    while os.path.exists(path):
        path, n = os.path.join(folder, "%s (%d)%s" % (stem, n, ext)), n + 1
    return path


def download(svc, item, folder, report):
    mime, name = item["mimeType"], item["name"]
    if mime.startswith("application/vnd.google-apps."):
        if mime not in EXPORTS:
            raise ValueError("Cannot download this Google file type: " + name)
        export_mime, ext = EXPORTS[mime]
        request = svc.files().export_media(fileId=item["id"], mimeType=export_mime)
        name += ext
    else:
        request = svc.files().get_media(fileId=item["id"])
    path = local_path(folder, name)
    part = path + ".part"
    try:
        with open(part, "wb") as f:
            loader = MediaIoBaseDownload(f, request, chunksize=CHUNK)
            done = item.get("size") == "0"  # A range request on an empty file fails.
            while not done:
                status, done = loader.next_chunk(num_retries=RETRIES)
                if status:
                    report("%s: %d%%" % (name, status.progress() * 100))
        if item.get("md5Checksum") and file_md5(part) != item["md5Checksum"]:
            raise IOError("Checksum mismatch: " + name)
        os.replace(part, path)
    finally:
        if os.path.exists(part):
            os.remove(part)
    return path


def upload(svc, path, parent, report):
    name = os.path.basename(path)
    media = MediaFileUpload(path, chunksize=CHUNK, resumable=os.path.getsize(path) > 0)
    request = svc.files().create(body={"name": name, "parents": [parent]},
                                 media_body=media, fields=FIELDS)
    if media.resumable():
        result = None
        while result is None:
            status, result = request.next_chunk(num_retries=RETRIES)
            if status:
                report("%s: %d%%" % (name, status.progress() * 100))
    else:
        result = run(request)
    if result.get("md5Checksum") != file_md5(path):
        raise IOError("Uploaded, but checksum differs: " + name)
    return result


def find_permission(svc, file_id, email):
    page = None
    while True:
        res = run(svc.permissions().list(
            fileId=file_id, pageToken=page,
            fields="nextPageToken,permissions(id,emailAddress)"))
        for perm in res.get("permissions", []):
            if perm.get("emailAddress", "").lower() == email.lower():
                return perm["id"]
        page = res.get("nextPageToken")
        if not page:
            return None


def copy_across(src, dst, item, email, parent):
    """Server-side copy. Shares temporarily, then removes only what it added."""
    existing = find_permission(src, item["id"], email)
    added = None
    if not existing:
        added = run(src.permissions().create(
            fileId=item["id"], sendNotificationEmail=False, fields="id",
            body={"type": "user", "role": "reader", "emailAddress": email}))["id"]
    try:
        return run(dst.files().copy(fileId=item["id"], fields=FIELDS,
                                    body={"name": item["name"], "parents": [parent]}))
    finally:
        if added:
            run(src.permissions().delete(fileId=item["id"], permissionId=added))


def transfer(src, dst, item, src_email, dst_email, parent, keep_old=False):
    """Move by changing owner (consumer accounts)."""
    file_id = item["id"]
    if not item.get("ownedByMe"):
        raise ValueError("Source account does not own: " + item["name"])
    perm = find_permission(src, file_id, dst_email)
    created = perm is None
    role = None
    if created:
        perm = run(src.permissions().create(
            fileId=file_id, fields="id",
            body={"type": "user", "role": "writer", "emailAddress": dst_email}))["id"]
    else:
        role = run(src.permissions().get(fileId=file_id, permissionId=perm, fields="role"))["role"]
    try:
        # Google ignores pendingOwner in create(); only update() records the offer.
        run(src.permissions().update(fileId=file_id, permissionId=perm,
                                     body={"role": "writer", "pendingOwner": True}))
        run(dst.permissions().update(fileId=file_id, permissionId=perm,
                                     body={"role": "owner"}, transferOwnership=True))
    except Exception:
        # Withdraw the offer and put access back as it was.
        if created:
            run(src.permissions().delete(fileId=file_id, permissionId=perm))
        else:
            run(src.permissions().update(fileId=file_id, permissionId=perm,
                                         body={"role": role, "pendingOwner": False}))
        raise
    try:
        info = run(dst.files().get(fileId=file_id, fields="parents,ownedByMe"))
        if not info.get("ownedByMe"):
            raise IOError("Google did not report the new owner")
        if info.get("parents") != [parent]:  # Items inside a moved folder stay put.
            run(dst.files().update(
                fileId=file_id, addParents=parent,
                removeParents=",".join(p for p in info.get("parents", []) if p != parent)))
        old = None if keep_old else find_permission(dst, file_id, src_email)
        if old:
            run(dst.permissions().delete(fileId=file_id, permissionId=old))
    except Exception as exc:
        raise IOError("Transfer accepted, but cleanup failed for %s: %s" % (item["name"], exc))


class App(Mouse):
    def __init__(self, root):
        self.root, self.events, self.jobs, self.pending = root, queue.Queue(), queue.Queue(), 0
        self.tokens = load_tokens()
        self.cache = Cache(CACHE, lambda b: dpapi(b, True), lambda b: dpapi(b, False))
        self.nodes, self.rows, self.node = {}, {}, None
        self.local, self.lanes = threading.local(), {}
        self.opened, self.opening = {}, set()
        self.remote, self.remote_text, self.search_id, self.searching = {}, "", 0, 0
        self.search_errors, self.typing = [], None
        shutil.rmtree(OPEN_DIR, ignore_errors=True)
        self.layout = layout.load(LAYOUT, lambda b: dpapi(b, False))
        root.title("Drive Manager " + VERSION)
        root.geometry(layout.fit(self.layout.get("geometry"), root.winfo_screenwidth(),
                                 root.winfo_screenheight()) or "1200x650")
        if self.layout.get("zoomed"):
            root.state("zoomed")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.find, self.inside = tk.StringVar(), tk.BooleanVar(value=False)

        def block(parent, title, color, names):
            frame = tk.LabelFrame(parent, text=title, bg=color, padx=4, pady=4)
            for name in names:
                command = getattr(self, name.lower().replace(" ", "_"))
                tk.Button(frame, text=name, command=command).pack(side="left", padx=1)
            return frame

        top = ttk.Frame(root, padding=(4, 2))
        top.pack()  # No fill: the two blocks stay centered.
        block(top, "Accounts", "#cfe2ff",
              ("Add account", "Remove account", "Sync selected", "Sync all")
              ).pack(side="left", padx=(0, 8))
        block(top, "Files", "#d1f0d1",
              ("Upload", "Download", "New folder", "Rename", "Copy to", "Move to", "Trash")
              ).pack(side="left")
        row = block(root, "Search", "#fff0b3", ())
        row.pack(padx=4, pady=(2, 6))  # No fill: stays centered.
        entry = ttk.Entry(row, textvariable=self.find, width=50)
        entry.pack(side="left", padx=2)
        entry.bind("<Return>", lambda e: self.google_search())
        self.find.trace_add("write", self.typed)
        tk.Button(row, text="Search", command=self.google_search).pack(side="left", padx=2)
        tk.Button(row, text="Clear", command=lambda: self.find.set("")).pack(side="left", padx=2)
        tk.Checkbutton(row, text="Search inside files", variable=self.inside, bg="#fff0b3",
                       activebackground="#fff0b3",
                       command=self.inside_changed).pack(side="left", padx=8)
        self.status = tk.StringVar(value="Ready")
        foot = ttk.Frame(root)
        foot.pack(side="bottom", fill="x")
        self.show_summary = tk.BooleanVar(value=self.layout.get("summary", True))
        dark = "#1f3a68"  # Stands out, so the switch is noticed.
        tk.Checkbutton(foot, text="Show summary", variable=self.show_summary, bg=dark,
                       fg="white", selectcolor=dark, activebackground=dark,
                       activeforeground="white", padx=8,
                       command=self.toggle_summary).pack(side="right", padx=4, pady=2)
        ttk.Label(foot, textvariable=self.status).pack(side="left", fill="x", expand=True)
        self.squares = {}
        box = self.summary_box = ttk.Frame(root)
        box.pack(side="bottom", fill="x")
        names = ("Account", "Used", "Total", "Free", "In Trash", "Last sync")
        self.summary = ttk.Treeview(box, columns=names, show="headings",
                                    selectmode="browse", height=1)
        for name in names:
            anchor = "w" if name in ("Account", "Last sync") else "e"
            self.summary.heading(name, text=name, anchor=anchor)
            self.summary.column(name, anchor=anchor, width=240 if name == "Account" else 110)
        bar = ttk.Scrollbar(box, orient="vertical", command=self.summary.yview)
        self.summary.configure(yscrollcommand=bar.set)
        bar.pack(side="right", fill="y")
        self.summary.pack(side="left", fill="x", expand=True)
        split = ttk.PanedWindow(root, orient="horizontal")
        split.pack(fill="both", expand=True)
        left, self.tree = scrolled(split, 280, 300, show="tree", selectmode="browse")
        right, self.list = scrolled(split, 810, 300, columns=COLUMNS,
                                    selectmode="extended")
        for column, title, width in (("#0", "Name", 300), ("type", "Type", 110),
                                     ("owner", "Owner", 220), ("size", "Size", 90),
                                     ("match", "Match", 90)):
            self.list.heading(column, text=title)
            # No stretch: widths stay exactly as the user left them.
            self.list.column(column, width=width, stretch=False)
        split.add(left, weight=1)
        split.add(right, weight=3)
        self.tree.bind("<<TreeviewSelect>>", self.browse)
        self.list.bind("<Double-1>", self.enter)
        self.split = split
        self.restore_columns()
        self.bind_mouse(entry)
        self.owner_chips = Chips(self.list, "owner", self.owner_style, self.enter)
        self.account_chips = Chips(self.summary, "Account", self.account_style)
        if not self.show_summary.get():
            box.pack_forget()
        self.reload()
        self.restore_split()
        if self.cache.damaged:
            self.status.set("Local database unreadable. Press Sync all.")
        threading.Thread(target=self.work, daemon=True).start()
        self.poll()

    # ---- saved layout ----
    def restore_columns(self):
        widths = self.layout.get("widths", {})
        for column in ("#0",) + tuple(self.list["columns"]):
            if isinstance(widths.get(column), int):
                self.list.column(column, width=widths[column])
        order = self.layout.get("columns", [])
        self.columns = list(self.list["columns"])
        if sorted(order) == sorted(self.columns):
            self.columns = list(order)
        if not self.layout.get("owner_last"):  # Once; later drags are kept.
            self.columns.remove("owner")
            self.columns.append("owner")
            self.layout["owner_last"] = True

    def show_columns(self):
        """The Match column has content only for search results."""
        searching = bool(self.find.get().strip())
        shown = [c for c in self.columns if searching or c != "match"]
        if list(self.list["displaycolumns"]) != shown:
            self.list.configure(displaycolumns=shown)

    def restore_split(self):
        """The divider can only be placed once the window has its real size."""
        position = self.layout.get("split")
        if isinstance(position, int):
            self.root.update()
            self.split.sashpos(0, position)

    def save_layout(self):
        data = self.layout
        data["zoomed"] = self.root.state() == "zoomed"
        if self.root.state() == "normal":
            data["geometry"] = self.root.geometry()
        data["split"] = self.split.sashpos(0)
        data["widths"] = {c: self.list.column(c, "width")
                          for c in ("#0",) + tuple(self.list["columns"])}
        data["columns"] = self.columns
        data["summary"] = self.show_summary.get()
        try:
            layout.save(LAYOUT, data, lambda b: dpapi(b, True))
        except OSError as exc:
            self.status.set("Layout not saved: %s" % exc)

    def toggle_summary(self):
        if self.show_summary.get():
            self.summary_box.pack(side="bottom", fill="x", before=self.split)
        else:
            self.summary_box.pack_forget()
        self.save_layout()

    def ordered(self, pane, node, rows, key):
        """rows in the order the user dragged them into."""
        name = pane + ":" + ("|".join(node) if node else "*")
        return layout.arrange(rows, self.layout.get("order", {}).get(name), key)

    # ---- views (local database only, no network) ----
    def children(self, acct, folder):
        if folder == SHARED:
            return self.cache.orphans(acct, self.cache.info(acct).get("root", ""))
        return self.cache.children(acct, folder)

    def fill_tree(self, tree, nodes, shared=True):
        nodes.clear()
        nodes[tree.insert("", "end", text="All accounts", open=True)] = None

        def add(parent, acct, folder):
            folders = [i for i in self.children(acct, folder) if i["mimeType"] == FOLDER]
            for item in self.ordered("tree", (acct, folder), folders,
                                     lambda i: acct + "|" + i["id"]):
                iid = tree.insert(parent, "end", text=item["name"])
                nodes[iid] = (acct, item["id"])
                add(iid, acct, item["id"])

        for acct in self.accounts():
            root_id = self.cache.info(acct).get("root", "")
            iid = tree.insert(next(iter(nodes)), "end", text=acct, open=True,
                              image=self.square(acct))
            nodes[iid] = (acct, root_id)
            add(iid, acct, root_id)
            if shared and self.cache.orphans(acct, root_id):  # Never a destination.
                branch = tree.insert(iid, "end", text="Shared with me")
                nodes[branch] = (acct, SHARED)
                add(branch, acct, SHARED)

        # Widen the name column to the longest entry so it can be scrolled sideways.
        measure, widest, stack = font.nametofont("TkDefaultFont").measure, 0, [("", 0)]
        while stack:
            parent, depth = stack.pop()
            for iid in tree.get_children(parent):
                widest = max(widest, depth * 20 + measure(tree.item(iid, "text")) + 56)
                stack.append((iid, depth + 1))
        tree.column("#0", width=widest, minwidth=widest)

    def color(self, email):
        return color_of(self.layout.setdefault("colors", {}), email)

    def square(self, email):
        """The account's color as a small picture for the left pane."""
        color = self.color(email)
        if color not in self.squares:
            image = tk.PhotoImage(master=self.root, width=12, height=12)
            image.put("#606060", to=(0, 0, 12, 12))
            image.put(color, to=(1, 1, 11, 11))
            self.squares[color] = image
        return self.squares[color]

    def owner_style(self, iid):
        owner = owner_text(self.rows[iid][1]) if iid in self.rows else ""
        return (owner, self.color(owner)) if owner else None

    def account_style(self, iid):
        return None if iid == "*" else (iid, self.color(iid))

    def accounts(self):
        return self.ordered("tree", None, sorted(self.tokens), str)

    def reload(self):
        current, top = self.current(), self.tree.yview()[0]
        opened = {self.nodes.get(i) for i in self.walk("") if self.tree.item(i, "open")}
        self.tree.delete(*self.tree.get_children())
        self.fill_tree(self.tree, self.nodes)
        for iid, node in self.nodes.items():
            if node in opened:
                self.tree.item(iid, open=True)
            if node == current:
                self.tree.selection_set(iid)
                self.tree.see(iid)
        self.tree.update_idletasks()
        self.tree.yview_moveto(top)  # Keep the scroll position across refreshes.
        self.summary.delete(*self.summary.get_children())
        sums = [0, 0, 0, 0]
        for acct in self.accounts():
            info = self.cache.info(acct)
            quota = info.get("quota", {})
            used, limit = int(quota.get("usage", 0)), int(quota.get("limit", 0))
            values = [used, limit, max(limit - used, 0),
                      int(quota.get("usageInDriveTrash", 0))]
            sums = [a + b for a, b in zip(sums, values)]
            self.summary.insert("", "end", iid=acct, values=[acct] +
                                [size_text(v) for v in values] + [info.get("synced", "never")])
        self.summary.insert("", "end", iid="*",
                            values=["All accounts"] + [size_text(v) for v in sums])
        self.summary.configure(height=min(len(self.tokens) + 1, 6))
        self.account_chips.later()
        self.mark_summary()
        self.show()

    def walk(self, parent):
        for iid in self.tree.get_children(parent):
            yield iid
            yield from self.walk(iid)

    def current(self):
        chosen = self.tree.selection()
        return self.nodes.get(chosen[0]) if chosen else None

    def browse(self, _event):
        node = self.current()
        self.mark_summary()
        if node != self.node:  # reload() re-selects the same node; keep the search then.
            self.node = node
            self.find.set("")
            self.show()

    def typed(self, *_):
        """Local name matches while typing. Enter also asks Google."""
        if self.typing:
            self.root.after_cancel(self.typing)
        self.typing = self.root.after(150, self.show)

    def show(self):
        node, text = self.current(), self.find.get().strip()
        if text != self.remote_text:  # Drop Google results of an older search.
            self.remote, self.remote_text, self.searching = {}, "", 0
            self.search_id += 1
        if text:
            merged = dict(self.remote)
            merged.update({(a, i["id"]): i for a, i in self.cache.search(text)})
            found = unique((key[0], item) for key, item in merged.items())
        else:
            places = [node] if node else [(a, self.cache.info(a).get("root", ""))
                                          for a in sorted(self.tokens)]
            found = unique((a, i) for a, folder in places
                           for i in self.children(a, folder))
        def match(item):
            if not text:
                return ""
            return "Name" if name_matches(item["name"], text) else "Inside file"

        found.sort(key=lambda row: (match(row[1]) == "Inside file",
                                    row[1]["mimeType"] != FOLDER, row[1]["name"].lower()))
        if not text:  # A hand-made order applies to folder views, not search results.
            found = self.ordered("list", node, found, lambda r: r[0] + "|" + r[1]["id"])
        keep = {(self.rows[i][0], self.rows[i][1]["id"]) for i in self.list.selection()
                if i in self.rows}
        self.list.delete(*self.list.get_children())
        self.rows, selected = {}, []
        for acct, item in found:
            name = ("[+] " if item["mimeType"] == FOLDER else "") + item["name"]
            iid = self.list.insert("", "end", text=name,
                                   values=row_values(item, match(item)))
            self.rows[iid] = (acct, item)
            if (acct, item["id"]) in keep:
                selected.append(iid)
        if selected:
            self.list.selection_set(selected)
        self.show_columns()
        self.owner_chips.later()

    def lane(self, key, task):
        """Run task on a background thread kept for this key, so connections are reused."""
        if key not in self.lanes:
            tasks = self.lanes[key] = queue.Queue()

            def loop():
                while True:
                    tasks.get()()

            threading.Thread(target=loop, daemon=True).start()
        self.lanes[key].put(task)

    def inside_changed(self):
        if self.remote_text:  # Repeat the Google search with the new setting.
            self.google_search()

    def google_search(self):
        text = self.find.get().strip()
        self.search_id += 1
        self.remote, self.remote_text = {}, text
        self.search_errors, self.searching = [], len(self.tokens) if text else 0
        self.show()
        if not text:
            return
        self.status.set("Searching Google...")
        query = search_query(text, self.inside.get())  # Tk values: main thread only.
        for acct in self.tokens:
            self.lane(("search", acct), lambda a=acct, n=self.search_id:
                      self.search_account(a, query, n))

    def search_account(self, acct, query, number):
        error = None
        try:
            svc, page = self.svc(acct), None
            while number == self.search_id:
                res = run(svc.files().list(q=query, pageSize=1000, pageToken=page,
                                           fields="nextPageToken,files(%s)" % FIELDS))
                self.events.put((self.found, (number, acct, res.get("files", []))))
                page = res.get("nextPageToken")
                if not page:
                    break
        except Exception as exc:  # Local matches stay on screen.
            error = "%s: %s" % (acct, exc)
        self.events.put((self.search_done, (number, error)))

    def found(self, result):
        number, acct, items = result
        if number == self.search_id and items:
            self.remote.update({(acct, i["id"]): i for i in items})
            self.show()

    def search_done(self, result):
        number, error = result
        if number != self.search_id:
            return
        if error:
            self.search_errors.append(error)
        self.searching -= 1
        if self.searching:
            return
        if self.search_errors:
            self.status.set("Google search failed, local names shown for " +
                            "; ".join(self.search_errors))
        else:
            self.status.set("Search done: %d item(s)" % len(self.rows))

    def enter(self, event):
        row = self.rows.get(self.list.identify_row(event.y))
        if row:
            self.open_row(*row)

    def open_row(self, acct, item):
        if item["mimeType"] != FOLDER:
            return self.open_file(acct, item)
        for iid, node in self.nodes.items():
            if node == (acct, item["id"]):
                self.find.set("")
                self.tree.see(iid)
                self.tree.selection_set(iid)
                return
        self.status.set("Folder is not in the local database. Press Sync.")

    def open_file(self, acct, item):
        key = (acct, item["id"])
        copy = self.opened.get(key)
        if copy and copy[0] == stamp(item) and os.path.exists(copy[1]) \
                and os.path.getmtime(copy[1]) == copy[2]:
            return self.launch(copy[1])
        ext = EXPORTS.get(item["mimeType"], (None, added_ext(item) or
                                             os.path.splitext(item["name"])[1]))[1]
        if ext.rstrip(". ").lower() not in EXT_TYPES:
            return messagebox.showinfo("Open", "This type does not open here. Use Download.")
        if key not in self.opening:
            self.opening.add(key)
            self.status.set("Opening " + item["name"])
            self.lane(("open", acct), lambda: self.fetch(key, item))

    def fetch(self, key, item):
        acct = key[0]
        try:
            svc = self.svc(acct)
            now = run(svc.files().get(fileId=item["id"], fields=FIELDS))
            self.cache.put(acct, now)
            folder = os.path.join(OPEN_DIR, hashlib.sha1(
                "|".join(key).encode("utf-8")).hexdigest()[:16])
            os.makedirs(folder, exist_ok=True)
            stem, ext = os.path.splitext(now["name"])
            extra = added_ext(now)
            # Stay under the Windows path limit.
            short = now["name"][:100] + extra if extra else stem[:100] + ext[:10]
            path = download(svc, dict(now, name=short), folder, self.report)
            result = (key, item, now, path, None)
        except Exception as exc:
            result = (key, item, None, None, exc)
        self.events.put((self.fetched, result))

    def fetched(self, result):
        key, item, now, path, error = result
        self.opening.discard(key)
        if error:
            self.status.set("Open failed")
            return messagebox.showerror("Open", "%s: %s" % (item["name"], error))
        item.update(now)
        self.opened[key] = (stamp(now), path, os.path.getmtime(path))
        self.launch(path)

    def launch(self, path):
        if os.path.splitext(path)[1].lower() not in EXT_TYPES:
            return messagebox.showinfo("Open", "This type does not open here. Use Download.")
        try:
            os.startfile(path)
            self.status.set("Opened " + os.path.basename(path))
        except OSError as exc:
            messagebox.showerror("Open", "Windows could not open the file: %s" % exc)

    def selected(self):
        rows = [self.rows[i] for i in self.list.selection()]
        if not rows:
            messagebox.showinfo("Select", "Select one or more items in the list.")
        return rows

    def pick(self, title, many=False):
        """Ask for destination folder(s). Returns [(account, folder_id)]."""
        window, nodes, result = tk.Toplevel(self.root), {}, []
        window.title(title)
        window.geometry("420x450")
        frame, tree = scrolled(window, 400, 400, show="tree",
                               selectmode="extended" if many else "browse")
        self.fill_tree(tree, nodes, shared=False)

        def accept():
            result.extend(nodes[i] for i in tree.selection() if nodes[i])
            window.destroy()

        ttk.Button(window, text="OK", command=accept).pack(side="bottom", pady=4)
        frame.pack(fill="both", expand=True)
        window.grab_set()
        self.root.wait_window(window)
        return result

    # ---- job queue ----
    def submit(self, label, steps, done=None):
        """Run (name, function) steps in order, one job at a time."""
        def job():
            errors = []
            for number, (name, step) in enumerate(steps, 1):
                self.report("%s %d/%d: %s" % (label, number, len(steps), name))
                try:
                    step()
                except Exception as exc:  # Reported per item; the rest continue.
                    errors.append("%s: %s" % (name, exc))
            try:
                self.cache.save()
            except Exception as exc:
                errors.append("Saving local database: %s" % exc)
            self.events.put((self.finished, (label, len(steps), errors, done)))

        self.pending += 1
        self.jobs.put(job)

    def work(self):
        while True:
            self.jobs.get()()

    def finished(self, outcome):
        label, count, errors, done = outcome
        self.pending -= 1
        self.status.set("%s: %d done, %d failed" % (label, count - len(errors), len(errors)))
        self.reload()
        if self.remote_text:
            self.google_search()
        if done:
            done(errors)
        elif label in ("Sync", "Add account"):
            text = "%s finished.\n%d account(s) synced, %d failed." % (
                label, count - len(errors), len(errors))
            show = messagebox.showwarning if errors else messagebox.showinfo
            show(label, "\n".join([text] + errors[:15]))
        elif errors:
            messagebox.showerror(label, "\n".join(errors[:15]))

    def poll(self):
        while not self.events.empty():
            callback, value = self.events.get()
            callback(value)
        self.root.after(100, self.poll)

    def report(self, text):
        self.events.put((self.status.set, text))

    def close(self):
        if self.pending:
            messagebox.showinfo("Busy", "Wait for the current tasks to finish.")
        else:
            self.save_layout()
            shutil.rmtree(OPEN_DIR, ignore_errors=True)
            self.root.destroy()

    def svc(self, acct):
        """One service per thread and account, reused to skip repeated setup."""
        services = self.local.__dict__.setdefault("services", {})
        token = self.tokens[acct]
        if token not in services:
            services[token] = service(token)
        return services[token]

    def quota(self, acct, svc):
        about = run(svc.about().get(fields="storageQuota"))
        self.cache.set_info(acct, quota=about["storageQuota"])

    def fresh(self, svc, item):
        now = run(svc.files().get(fileId=item["id"], fields=FIELDS))
        if now.get("trashed") or now["name"] != item["name"]:
            raise ValueError("Changed on Drive. Press Sync.")
        return now

    # ---- actions ----
    def add_account(self):
        if not os.path.exists(SECRET):
            return messagebox.showerror("Error", "Put client_secret.json next to the program.")

        def step():
            flow = InstalledAppFlow.from_client_secrets_file(SECRET, SCOPES)
            creds = flow.run_local_server(port=0, prompt="consent select_account",
                                          timeout_seconds=300)
            svc = service(creds.to_json())
            acct = run(svc.about().get(fields="user(emailAddress)"))["user"]["emailAddress"]
            self.tokens[acct] = creds.to_json()
            save_tokens(self.tokens)
            sync(self.cache, acct, svc, full=True)

        self.submit("Add account", [("finish sign-in in the browser", step)])

    def remove_account(self):
        node = self.current()
        if self.pending or not node:
            return messagebox.showinfo("Remove", "Select an account in the tree when idle.")
        acct = node[0]
        if messagebox.askyesno("Remove", "Remove %s from this app? Drive is not touched." % acct):
            del self.tokens[acct]
            save_tokens(self.tokens)
            self.cache.clear(acct, account_too=True)
            self.cache.save()
            self.find.set("")
            self.remote, self.remote_text = {}, ""
            self.search_id += 1
            self.reload()

    def sync_accounts(self, accounts):
        self.submit("Sync", [(a, lambda a=a: sync(self.cache, a, self.svc(a))) for a in accounts])

    def sync_selected(self):
        node = self.current()
        if not node:
            return messagebox.showinfo("Sync", "Select an account in the tree.")
        self.sync_accounts([node[0]])

    def sync_all(self):
        self.sync_accounts(sorted(self.tokens))

    def upload(self, targets=None):
        paths = filedialog.askopenfilenames()
        if not paths:
            return
        targets = targets or self.pick("Upload to (Ctrl+click for several)", many=True)
        steps = []
        for acct, parent in targets:
            for path in paths:
                def step(acct=acct, parent=parent, path=path):
                    svc = self.svc(acct)
                    self.cache.put(acct, upload(svc, path, parent, self.report))
                    self.quota(acct, svc)
                steps.append(("%s > %s" % (os.path.basename(path), acct), step))
        if steps:
            self.submit("Upload", steps)

    def download(self, rows=None):
        rows = rows or self.selected()
        folder = filedialog.askdirectory() if rows else ""
        if not folder:
            return
        steps = []

        def add(acct, item, target):
            if item["mimeType"] == FOLDER:
                target = local_path(target, item["name"])
                os.makedirs(target)
                for child in self.cache.children(acct, item["id"]):
                    add(acct, child, target)
            else:
                steps.append((item["name"], lambda: download(
                    self.svc(acct), item, target, self.report)))

        try:
            for acct, item in rows:
                add(acct, item, folder)
        except OSError as exc:
            return messagebox.showerror("Download", str(exc))
        self.submit("Download", steps)

    def new_folder(self, node=None):
        node = node or self.current()
        if not node or node[1] == SHARED:
            return messagebox.showinfo("New folder", "Select an account or folder in the tree.")
        name = simpledialog.askstring("New folder", "Name:", parent=self.root)
        if name:
            def step():
                body = {"name": name, "mimeType": FOLDER, "parents": [node[1]]}
                self.cache.put(node[0], run(self.svc(node[0]).files().create(
                    body=body, fields=FIELDS)))
            self.submit("New folder", [(name, step)])

    def rename(self, rows=None):
        rows = rows or self.selected()
        if len(rows) != 1:
            return
        acct, item = rows[0]
        name = simpledialog.askstring("Rename", "New name:", initialvalue=item["name"],
                                      parent=self.root)
        if name and name != item["name"]:
            def step():
                svc = self.svc(acct)
                self.fresh(svc, item)
                self.cache.put(acct, run(svc.files().update(
                    fileId=item["id"], body={"name": name}, fields=FIELDS)))
            self.submit("Rename", [(item["name"], step)])

    def transfer_to(self, label, move, rows=None):
        rows = rows or self.selected()
        targets = self.pick(label) if rows else []
        if not targets:
            return
        dst_acct, parent = targets[0]
        if move:
            return self.move_into(rows, targets[0])
        if not messagebox.askyesno(label, "%s %d item(s) to %s?" % (label, len(rows), dst_acct)):
            return
        steps = [(item["name"], lambda a=acct, i=item: self.place(a, i, dst_acct, parent, move))
                 for acct, item in rows]
        self.submit(label, steps)

    def move_rows(self, rows, dst_acct, parent):
        """Confirm, move, then report what went where."""
        target = "%s: %s" % (dst_acct, self.cache.location(dst_acct, parent))
        if any(a != dst_acct and i["mimeType"] == FOLDER for a, i in rows):
            if len(rows) > 1:
                return messagebox.showinfo(
                    "Move", "Move one folder at a time to another account, with nothing else.")
            return self.check_folder(rows[0], dst_acct, parent, target)
        entries, steps, moved = [], [], []
        for acct, item in rows:
            source = self.cache.location(acct, (item.get("parents") or [None])[0])
            entry = "%s\n      from %s: %s" % (item["name"], acct, source)
            entries.append(entry)

            def step(acct=acct, item=item, entry=entry):
                self.place(acct, item, dst_acct, parent, True)
                moved.append(entry)
            steps.append((item["name"], step))
        text = "Move %d item(s) to\n%s\n\n%s" % (len(rows), target, lines(entries))
        if any(acct != dst_acct for acct, _ in rows):
            text += "\n\nOwnership of items from other accounts passes to %s." % dst_acct
        if not messagebox.askyesno("Move", text):
            return

        def done(errors):
            report = "Moved %d of %d item(s) to\n%s" % (len(moved), len(rows), target)
            if moved:
                report += "\n\n" + lines(moved)
            if errors:
                report += "\n\nFailed:\n" + lines(errors)
            (messagebox.showwarning if errors else messagebox.showinfo)("Move", report)

        self.submit("Move", steps, done)

    def check_folder(self, row, dst_acct, parent, target):
        """Read the folder live before anything changes, then ask."""
        acct, item = row
        plan = {}

        def check():
            src = self.svc(acct)
            root = run(src.files().get(fileId=item["id"], fields=folders.FIELDS))
            plan["items"] = folders.walk(src, item["id"], run, FOLDER)
            plan["quota"] = run(self.svc(dst_acct).about().get(
                fields="storageQuota"))["storageQuota"]
            plan["root"] = root

        def done(errors):
            if errors:
                return messagebox.showerror("Move", lines(errors))
            self.confirm_folder(acct, plan, dst_acct, parent, target)

        self.submit("Check folder", [(item["name"], check)], done)

    def confirm_folder(self, acct, plan, dst_acct, parent, target):
        root, items = plan["root"], plan["items"]
        everything = [root] + items
        others = folders.strangers(everything, self.tokens)
        if others:
            return messagebox.showwarning(
                "Move", "Nothing was changed. These are owned by accounts that are not "
                "connected, so ownership cannot be transferred:\n\n" + lines(others))
        size = sum(int(i.get("quotaBytesUsed", 0)) for i in everything
                   if folders.owner_of(i).lower() != dst_acct.lower())
        quota = plan["quota"]
        if "limit" in quota and size > int(quota["limit"]) - int(quota["usage"]):
            return messagebox.showwarning(
                "Move", "Nothing was changed. %s has too little free space for %s."
                % (dst_acct, size_text(size)))
        source = self.cache.location(acct, (root.get("parents") or [None])[0])
        summary = "%s\n      from %s: %s\nto %s\n\n%d item(s) inside, %s in total." % (
            root["name"], acct, source, target, len(items), size_text(size))
        if not messagebox.askyesno(
                "Move folder", summary + "\n\n%s becomes owner of the folder and everything "
                "in it. Old owners lose access. There is no automatic undo." % dst_acct):
            return
        steps = folders.steps(self.svc, root, items, dst_acct, parent, self.tokens,
                              transfer, find_permission, run)
        involved = {dst_acct.lower(), acct.lower()} | {folders.owner_of(i).lower()
                                                       for i in everything}
        for name in [a for a in self.tokens if a.lower() in involved]:
            steps.append(("Sync " + name, lambda a=name: sync(
                self.cache, a, self.svc(a), full=True)))

        def done(errors):
            if errors:
                messagebox.showwarning("Move folder", "Not completed.\n\n" + summary +
                                       "\n\nFailed:\n" + lines(errors))
            else:
                messagebox.showinfo("Move folder", "Moved.\n\n" + summary)

        self.submit("Move folder", steps, done)

    def place(self, acct, item, dst_acct, parent, move):
        folder = item["mimeType"] == FOLDER
        if folder and not (move and acct == dst_acct):
            raise ValueError("A folder cannot be copied yet.")
        src, dst = self.svc(acct), self.svc(dst_acct)
        now = self.fresh(src, item)
        if acct != dst_acct and not move:
            new = copy_across(src, dst, now, dst_acct, parent)
        elif acct != dst_acct:
            transfer(src, dst, now, acct, dst_acct, parent)
            self.cache.delete(acct, item["id"])
            new = run(dst.files().get(fileId=item["id"], fields=FIELDS))
        elif move:
            new = run(src.files().update(
                fileId=item["id"], addParents=parent,
                removeParents=",".join(now.get("parents", [])), fields=FIELDS))
        else:
            new = run(src.files().copy(fileId=item["id"], fields=FIELDS,
                                       body={"name": item["name"], "parents": [parent]}))
        self.cache.put(dst_acct, new)
        self.quota(dst_acct, dst)
        if acct != dst_acct:
            self.quota(acct, src)

    def copy_to(self):
        self.transfer_to("Copy", False)

    def move_to(self):
        self.transfer_to("Move", True)

    def trash(self, rows=None):
        rows = rows or self.selected()
        if not rows or not messagebox.askyesno("Trash", "Trash %d item(s)?" % len(rows)):
            return
        steps = []
        for acct, item in rows:
            def step(acct=acct, item=item):
                svc = self.svc(acct)
                self.fresh(svc, item)
                run(svc.files().update(fileId=item["id"], body={"trashed": True}))
                # A trashed file must also leave the lists of accounts it was shared with.
                for other in list(self.tokens) if item.get("ownedByMe") else [acct]:
                    self.cache.delete(other, item["id"])
                self.quota(acct, svc)
            steps.append((item["name"], step))
        self.submit("Trash", steps)


def main():
    root = tk.Tk()
    # Without a console an unexpected error would otherwise be invisible.
    root.report_callback_exception = lambda kind, exc, trace: messagebox.showerror(
        "Error", "%s: %s" % (kind.__name__, exc))
    try:
        App(root)
    except Exception as exc:
        messagebox.showerror("Startup failed", str(exc))
        raise
    root.mainloop()


if __name__ == "__main__":
    main()
