"""Two-pane Google Drive manager for Windows (Python 3.8)."""
import ctypes
import hashlib
import json
import os
import queue
import threading
import tkinter as tk
from ctypes import wintypes
from tkinter import filedialog, messagebox, ttk

from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

SCOPES = ["https://www.googleapis.com/auth/drive"]
APP_DIR = os.path.join(os.environ["APPDATA"], "GDriveApp")
TOKENS = os.path.join(APP_DIR, "tokens.bin")
SECRET = os.path.join(os.path.dirname(os.path.abspath(__file__)), "client_secret.json")
FOLDER = "application/vnd.google-apps.folder"
CHUNK = 5 * 1024 * 1024
RETRIES = 5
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


def list_folder(svc, folder_id):
    files, page = [], None
    while True:
        res = run(svc.files().list(
            q="'%s' in parents and trashed=false" % folder_id,
            orderBy="folder,name", pageSize=1000, pageToken=page,
            fields="nextPageToken,files(id,name,mimeType,size,ownedByMe,md5Checksum)"))
        files += res.get("files", [])
        page = res.get("nextPageToken")
        if not page:
            return files


def file_md5(path):
    digest = hashlib.md5()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(CHUNK), b""):
            digest.update(block)
    return digest.hexdigest()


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
            done = False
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


def upload(svc, path, parent, report):
    name = os.path.basename(path)
    media = MediaFileUpload(path, chunksize=CHUNK, resumable=os.path.getsize(path) > 0)
    request = svc.files().create(body={"name": name, "parents": [parent]},
                                 media_body=media, fields="id,md5Checksum")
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
        run(dst.files().copy(fileId=item["id"],
                             body={"name": item["name"], "parents": [parent]}))
    finally:
        if added:
            run(src.permissions().delete(fileId=item["id"], permissionId=added))


def transfer(src, dst, item, src_email, dst_email, parent):
    """Move by changing owner (consumer accounts)."""
    file_id = item["id"]
    if not item.get("ownedByMe"):
        raise ValueError("Source account does not own: " + item["name"])
    perm = find_permission(src, file_id, dst_email)
    created = perm is None
    offer = {"role": "writer", "pendingOwner": True}
    if created:
        offer.update(type="user", emailAddress=dst_email)
        perm = run(src.permissions().create(fileId=file_id, body=offer, fields="id"))["id"]
    else:
        run(src.permissions().update(fileId=file_id, permissionId=perm, body=offer))
    try:
        run(dst.permissions().update(fileId=file_id, permissionId=perm,
                                     body={"role": "owner"}, transferOwnership=True))
    except Exception:
        # Withdraw the pending offer so nothing stays half done.
        if created:
            run(src.permissions().delete(fileId=file_id, permissionId=perm))
        else:
            run(src.permissions().update(fileId=file_id, permissionId=perm,
                                         body={"role": "writer", "pendingOwner": False}))
        raise
    try:
        info = run(dst.files().get(fileId=file_id, fields="parents,ownedByMe"))
        if not info.get("ownedByMe"):
            raise IOError("Google did not report the new owner")
        run(dst.files().update(fileId=file_id, addParents=parent,
                               removeParents=",".join(info.get("parents", []))))
        old = find_permission(dst, file_id, src_email)
        if old:
            run(dst.permissions().delete(fileId=file_id, permissionId=old))
    except Exception as exc:
        raise IOError("Transfer accepted, but cleanup failed for %s: %s" % (item["name"], exc))


class Pane(ttk.Frame):
    def __init__(self, app, master):
        super().__init__(master, padding=4)
        self.app, self.stack, self.items, self.request = app, ["root"], {}, 0
        top = ttk.Frame(self)
        top.pack(fill="x")
        self.account = ttk.Combobox(top, state="readonly", width=30)
        self.account.pack(side="left", fill="x", expand=True)
        self.account.bind("<<ComboboxSelected>>", lambda e: self.open_root())
        ttk.Button(top, text="Up", command=self.up).pack(side="left")
        ttk.Button(top, text="Refresh", command=self.refresh).pack(side="left")
        self.tree = ttk.Treeview(self, columns=("size",), selectmode="extended")
        self.tree.heading("#0", text="Name")
        self.tree.heading("size", text="Size")
        self.tree.column("size", width=90, anchor="e", stretch=False)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", self.enter)

    def open_root(self):
        self.stack = ["root"]
        self.refresh()

    def up(self):
        if len(self.stack) > 1:
            self.stack.pop()
            self.refresh()

    def enter(self, _event):
        item = self.items.get(self.tree.focus())
        if item and item["mimeType"] == FOLDER:
            self.stack.append(item["id"])
            self.refresh()

    def refresh(self):
        self.tree.delete(*self.tree.get_children())
        self.items = {}
        self.request += 1
        email, folder, number = self.account.get(), self.stack[-1], self.request
        if not email:
            return
        token = self.app.tokens[email]
        # Listing runs on its own thread so browsing works during transfers.
        self.app.background(lambda: list_folder(service(token), folder),
                            lambda files: self.show(number, files))

    def show(self, number, files):
        if number != self.request:
            return  # A newer listing was requested meanwhile.
        for f in files:
            folder = f["mimeType"] == FOLDER
            size = "%.1f KB" % (int(f["size"]) / 1024) if "size" in f else ""
            self.tree.insert("", "end", iid=f["id"], values=(size,),
                             text=("[+] " if folder else "") + f["name"])
            self.items[f["id"]] = f

    def selected(self):
        return [self.items[i] for i in self.tree.selection()]


class App:
    def __init__(self, root):
        self.root, self.events, self.busy = root, queue.Queue(), False
        self.tokens = load_tokens()
        root.title("Drive Manager")
        root.geometry("1000x600")
        bar = ttk.Frame(root, padding=4)
        bar.pack(fill="x")
        for text, command in (("Add account", self.add), ("Upload", self.upload),
                              ("Download", self.download), ("Copy  >", self.copy),
                              ("Move (change owner)  >", self.move),
                              ("Trash", self.trash)):
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=2)
        ttk.Label(root, text="Actions use the pane you last clicked. "
                             "Copy and Move send to the other pane.").pack()
        self.status = tk.StringVar(value="Ready")
        ttk.Label(root, textvariable=self.status, anchor="w").pack(side="bottom", fill="x")
        split = ttk.PanedWindow(root, orient="horizontal")
        split.pack(fill="both", expand=True)
        self.panes = [Pane(self, split), Pane(self, split)]
        self.active = self.panes[0]
        for pane in self.panes:
            split.add(pane, weight=1)
            pane.tree.bind("<Button-1>", lambda e, p=pane: setattr(self, "active", p), add="+")
        self.fill_accounts()
        self.poll()

    def fill_accounts(self):
        for pane in self.panes:
            pane.account["values"] = sorted(self.tokens)

    def background(self, work, done=None):
        def target():
            try:
                result = work()
                self.events.put((done, result))
            except Exception as exc:  # Shown to the user on the UI thread.
                self.events.put((self.fail, str(exc)))
        threading.Thread(target=target, daemon=True).start()

    def poll(self):
        while not self.events.empty():
            callback, value = self.events.get()
            if callback:
                callback(value)
        self.root.after(100, self.poll)

    def fail(self, message):
        self.status.set("Error")
        messagebox.showerror("Error", message)

    def report(self, text):
        self.events.put((self.status.set, text))

    def job(self, label, work):
        """Run one change at a time."""
        if self.busy:
            messagebox.showinfo("Busy", "Wait for the current task to finish.")
            return
        self.busy = True
        self.status.set(label + "...")

        def safe():
            try:
                work()
                return label + " finished", None
            except Exception as exc:
                return label + " stopped", str(exc)

        def done(outcome):
            self.busy = False
            self.status.set(outcome[0])
            self.fill_accounts()
            for pane in self.panes:
                pane.refresh()
            if outcome[1]:
                messagebox.showerror(label, outcome[1])

        self.background(safe, done)

    def add(self):
        if not os.path.exists(SECRET):
            return self.fail("Put client_secret.json next to the program.")

        def work():
            flow = InstalledAppFlow.from_client_secrets_file(SECRET, SCOPES)
            creds = flow.run_local_server(port=0, prompt="consent select_account",
                                          timeout_seconds=300)
            svc = build("drive", "v3", credentials=creds, cache_discovery=False)
            email = run(svc.about().get(fields="user(emailAddress)"))["user"]["emailAddress"]
            self.tokens[email] = creds.to_json()
            save_tokens(self.tokens)

        self.job("Adding account (finish in browser)", work)

    def selection(self, files_only=True):
        pane = self.active
        items = pane.selected()
        if not pane.account.get() or not items:
            messagebox.showinfo("Select", "Select an account and at least one item.")
            return None
        if files_only and any(i["mimeType"] == FOLDER for i in items):
            messagebox.showinfo("Folders", "This test version handles files only.")
            return None
        return pane, items

    def upload(self):
        pane = self.active
        if not pane.account.get():
            return messagebox.showinfo("Select", "Select an account first.")
        paths = filedialog.askopenfilenames()
        if not paths:
            return
        token, parent = self.tokens[pane.account.get()], pane.stack[-1]

        def work():
            svc = service(token)
            for path in paths:
                upload(svc, path, parent, self.report)

        self.job("Upload", work)

    def download(self):
        chosen = self.selection()
        if not chosen:
            return
        folder = filedialog.askdirectory()
        if not folder:
            return
        pane, items = chosen
        token = self.tokens[pane.account.get()]

        def work():
            svc = service(token)
            for item in items:
                download(svc, item, folder, self.report)

        self.job("Download", work)

    def across(self, label, move):
        chosen = self.selection()
        if not chosen:
            return
        pane, items = chosen
        other = self.panes[1 - self.panes.index(pane)]
        src_email, dst_email = pane.account.get(), other.account.get()
        if not dst_email or dst_email == src_email:
            return messagebox.showinfo("Select", "Pick a different account in the other pane.")
        question = "%s %d file(s)\nfrom %s\nto %s?" % (label, len(items), src_email, dst_email)
        if not messagebox.askyesno(label, question):
            return
        src_token, dst_token = self.tokens[src_email], self.tokens[dst_email]
        parent = other.stack[-1]

        def work():
            src, dst = service(src_token), service(dst_token)
            for item in items:
                self.report("%s: %s" % (label, item["name"]))
                if move:
                    transfer(src, dst, item, src_email, dst_email, parent)
                else:
                    copy_across(src, dst, item, dst_email, parent)

        self.job(label, work)

    def copy(self):
        self.across("Copy", False)

    def move(self):
        self.across("Move", True)

    def trash(self):
        chosen = self.selection(files_only=False)
        if not chosen:
            return
        pane, items = chosen
        if not messagebox.askyesno("Trash", "Move %d item(s) to Drive Trash?" % len(items)):
            return
        token = self.tokens[pane.account.get()]

        def work():
            svc = service(token)
            for item in items:
                run(svc.files().update(fileId=item["id"], body={"trashed": True}))

        self.job("Trash", work)


def main():
    root = tk.Tk()
    try:
        App(root)
    except Exception as exc:
        messagebox.showerror("Startup failed", str(exc))
        raise
    root.mainloop()


if __name__ == "__main__":
    main()
