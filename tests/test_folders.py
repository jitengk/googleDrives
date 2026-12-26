# Run from repo root: python -m unittest discover tests
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APPDATA", tempfile.gettempdir())
import folders
import gdrive_app as app

ACCOUNTS = ("a@x", "b@x", "c@x")


class Call:
    def __init__(self, action):
        self.execute = lambda num_retries=0: action()


class Drive:
    """files: id -> {owner, parent, access: {email: role}, pending}; access is inherited."""

    def __init__(self):
        self.data, self.broken = {}, set()

    def add(self, file_id, owner, parent, folder=False):
        self.data[file_id] = {"owner": owner, "parent": parent, "folder": folder,
                              "access": {}, "pending": None}

    def can(self, email, file_id):
        while file_id in self.data:
            f = self.data[file_id]
            if email == f["owner"] or email in f["access"]:
                return True
            file_id = f["parent"]
        return False

    def view(self, me, file_id):
        f = self.data[file_id]
        if not self.can(me, file_id):
            raise IOError("not found")
        return {"id": file_id, "name": file_id, "parents": [f["parent"]],
                "mimeType": app.FOLDER if f["folder"] else "t", "quotaBytesUsed": "1",
                "owners": [{"emailAddress": f["owner"]}], "ownedByMe": f["owner"] == me}


class Service:
    def __init__(self, drive, me):
        self.drive, self.me = drive, me

    def files(self):
        return Files(self.drive, self.me)

    def permissions(self):
        return Perms(self.drive, self.me)


class Files(Service):
    def get(self, fileId, **_):
        return Call(lambda: self.drive.view(self.me, fileId))

    def list(self, q, **_):
        parent = q.split("'")[1]
        return Call(lambda: {"files": [self.drive.view(self.me, i) for i, f in
                                       self.drive.data.items() if f["parent"] == parent]})

    def update(self, fileId, addParents, **_):
        return Call(lambda: self.drive.data[fileId].update(parent=addParents))


class Perms(Service):
    def list(self, fileId, **_):
        def action():
            f, found = self.drive.data[fileId], set()
            emails = [e for e in ACCOUNTS if self.drive.can(e, fileId)]
            found.update(emails)
            return {"permissions": [{"id": e, "emailAddress": e} for e in found if e != f["owner"]]}
        return Call(action)

    def get(self, **_):
        return Call(lambda: {"role": "writer"})

    def create(self, fileId, body, **_):
        def action():
            self.drive.data[fileId]["access"][body["emailAddress"]] = body["role"]
            return {"id": body["emailAddress"]}
        return Call(action)

    def update(self, fileId, permissionId, body, transferOwnership=False, **_):
        def action():
            f = self.drive.data[fileId]
            if transferOwnership:
                if fileId in self.drive.broken or f["pending"] != permissionId:
                    raise IOError("refused")
                f["access"][f["owner"]] = "writer"
                f["access"].pop(permissionId, None)
                f["owner"], f["pending"] = permissionId, None
            else:
                f["access"][permissionId] = body["role"]
                f["pending"] = permissionId if body.get("pendingOwner") else None
        return Call(action)

    def delete(self, fileId, permissionId, **_):
        return Call(lambda: self.drive.data[fileId]["access"].pop(permissionId, None))


class FolderTest(unittest.TestCase):
    def setUp(self):
        drive = self.drive = Drive()
        drive.add("dump", "b@x", "rootb", True)
        drive.add("top", "a@x", "roota", True)
        drive.add("sub", "a@x", "top", True)
        drive.add("one", "a@x", "sub")
        drive.add("two", "c@x", "top")
        drive.data["two"]["access"]["a@x"] = "writer"

    def move(self):
        svc = lambda account: Service(self.drive, account)
        root = self.drive.view("a@x", "top")
        items = folders.walk(svc("a@x"), "top", app.run, app.FOLDER)
        errors = []
        for name, step in folders.steps(svc, root, items, "b@x", "dump", ACCOUNTS,
                                        app.transfer, app.find_permission, app.run):
            try:
                step()
            except Exception:
                errors.append(name)
        return errors

    def check_moved(self):
        data = self.drive.data
        self.assertEqual([data[i]["owner"] for i in ("top", "sub", "one", "two")], ["b@x"] * 4)
        self.assertEqual([data[i]["parent"] for i in ("top", "sub", "one", "two")],
                         ["dump", "top", "sub", "top"])
        for item in ("top", "sub", "one", "two"):
            self.assertFalse(self.drive.can("a@x", item))

    def test_moves_everything(self):
        self.assertEqual(self.move(), [])
        self.check_moved()

    def test_failure_keeps_folder_and_rerun_finishes(self):
        self.drive.broken.add("one")
        self.assertEqual(self.move(), ["one", "top"])
        self.assertEqual(self.drive.data["top"]["owner"], "a@x")
        self.assertEqual(self.drive.data["top"]["parent"], "roota")
        self.drive.broken.clear()
        self.assertEqual(self.move(), [])
        self.check_moved()

    def test_unconnected_owner_is_found(self):
        items = [{"name": "n", "owners": [{"emailAddress": "z@x"}]},
                 {"name": "m", "owners": [{"emailAddress": "A@x"}]}]
        self.assertEqual(folders.strangers(items, ACCOUNTS), ["n (z@x)"])


if __name__ == "__main__":
    unittest.main()
