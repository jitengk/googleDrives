# Run from repo root: python -m unittest discover tests
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("APPDATA", tempfile.gettempdir())
import gdrive_app as app


class Call:
    def __init__(self, action):
        self.action = action

    def execute(self, num_retries=0):
        return self.action()


class FakeDrive:
    """Like Google for gmail.com accounts: create() ignores pendingOwner."""

    def __init__(self, perms, fail=False):
        self.perms, self.fail = perms, fail

    def permissions(self):
        return self

    def files(self):
        return Files()

    def list(self, **_):
        return Call(lambda: {"permissions": [dict(p, id=i) for i, p in self.perms.items()]})

    def get(self, permissionId, **_):
        return Call(lambda: dict(self.perms[permissionId]))

    def create(self, body, **_):
        def action():
            self.perms["new"] = {"emailAddress": body["emailAddress"], "role": body["role"],
                                 "pendingOwner": False}
            return {"id": "new"}
        return Call(action)

    def update(self, permissionId, body, transferOwnership=False, **_):
        def action():
            perm = self.perms[permissionId]
            if transferOwnership and (self.fail or not perm["pendingOwner"]):
                raise IOError("consentRequiredForOwnershipTransfer")
            perm.update(body)
        return Call(action)

    def delete(self, permissionId, **_):
        return Call(lambda: self.perms.pop(permissionId))


class Files:
    def get(self, **_):
        return Call(lambda: {"ownedByMe": True, "parents": []})

    def update(self, **_):
        return Call(dict)


ITEM = {"id": "f", "name": "a", "ownedByMe": True}


class TransferTest(unittest.TestCase):
    def move(self, drive):
        app.transfer(drive, drive, ITEM, "a@x", "b@x", "folder")

    def test_new_and_existing_access(self):
        for perms in ({}, {"p": {"emailAddress": "b@x", "role": "reader", "pendingOwner": False}}):
            drive = FakeDrive(perms)
            self.move(drive)
            self.assertEqual([p["role"] for p in drive.perms.values()], ["owner"])

    def test_failure_leaves_access_as_before(self):
        drive = FakeDrive({}, fail=True)
        self.assertRaises(IOError, self.move, drive)
        self.assertEqual(drive.perms, {})
        drive = FakeDrive({"p": {"emailAddress": "b@x", "role": "reader", "pendingOwner": False}},
                          fail=True)
        self.assertRaises(IOError, self.move, drive)
        self.assertEqual(drive.perms["p"]["role"], "reader")


if __name__ == "__main__":
    unittest.main()
