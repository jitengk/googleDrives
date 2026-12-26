"""Move a folder to another account: every item inside changes owner. No Tk, so it can be tested.

Order: share the folder with the new owner, transfer the contents from the top down, transfer
and move the folder itself last, then remove the old owners. A run that stops early leaves the
folder where it was, so moving it again carries on.
"""
FIELDS = "id,name,mimeType,quotaBytesUsed,parents,owners(emailAddress)"


def owner_of(item):
    return (item.get("owners") or [{}])[0].get("emailAddress", "")


def walk(svc, folder_id, run, folder_type):
    """Everything below the folder, parents before children. Each item notes its "container"."""
    found, folders, seen = [], [folder_id], {folder_id}
    for folder in folders:  # The list grows while it is read.
        page = None
        while True:
            res = run(svc.files().list(
                q="'%s' in parents and trashed=false" % folder, pageSize=1000, pageToken=page,
                fields="nextPageToken,files(%s)" % FIELDS))
            for item in res.get("files", []):
                if item["id"] not in seen:
                    seen.add(item["id"])
                    found.append(dict(item, container=folder))
                    if item["mimeType"] == folder_type:
                        folders.append(item["id"])
            page = res.get("nextPageToken")
            if not page:
                break
    return found


def strangers(entries, accounts):
    """Items whose owner is not a connected account, so their ownership cannot be given away."""
    known = {a.lower() for a in accounts}
    return ["%s (%s)" % (i["name"], owner_of(i) or "unknown owner")
            for i in entries if owner_of(i).lower() not in known]


def steps(svc, root, items, dst_acct, parent, accounts, transfer, find_permission, run):
    """(name, function) pairs that move root and items. svc(account) gives a Drive service."""
    names = {a.lower(): a for a in accounts}
    failed = []

    def mine(item):
        return owner_of(item).lower() == dst_acct.lower()

    def give(item, container):
        src = names[owner_of(item).lower()]
        transfer(svc(src), svc(dst_acct), dict(item, ownedByMe=True), src, dst_acct,
                 container, keep_old=True)

    def guarded(function):
        def step():
            try:
                function()
            except Exception:
                failed.append(True)
                raise
        return step

    def share():
        src = svc(names[owner_of(root).lower()])
        if not mine(root) and not find_permission(src, root["id"], dst_acct):
            run(src.permissions().create(
                fileId=root["id"], fields="id",
                body={"type": "user", "role": "writer", "emailAddress": dst_acct}))

    def top():
        if failed:
            raise IOError("Folder left in place because of the failures. Move it again.")
        if not mine(root):
            give(root, parent)
        else:
            run(svc(dst_acct).files().update(
                fileId=root["id"], addParents=parent,
                removeParents=",".join(root.get("parents", []))))

    def release():
        if failed:
            return
        dst = svc(dst_acct)
        old = {owner_of(i).lower() for i in [root] + items} - {dst_acct.lower()}
        left = []
        for item in [root] + items:  # Top down: inherited access goes with the folder's.
            for email in sorted(old):
                try:
                    perm = find_permission(dst, item["id"], email)
                    if perm:
                        run(dst.permissions().delete(fileId=item["id"], permissionId=perm))
                except Exception as exc:
                    left.append("%s: %s" % (item["name"], exc))
        if left:
            raise IOError("Moved, but old access remains on %d item(s). %s" % (len(left), left[0]))

    result = [("Share " + root["name"], guarded(share))]
    for item in items:
        if not mine(item):
            result.append((item["name"], guarded(
                lambda i=item: give(i, i["container"]))))
    result.append((root["name"], guarded(top)))
    result.append(("Remove old access", release))
    return result
