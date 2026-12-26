"""Mouse work for App: drag to order or move, column drag, bottom panel, right-click menus."""
import tkinter as tk
from tkinter import messagebox

import layout
from cache import FOLDER

DRAG_START = 6  # Pixels the pointer must travel before a click becomes a drag.
SHARED = "::shared"  # Folder ID of the "Shared with me" entry; not a Drive ID.
EDGE = 18  # Dragging this close to the top or bottom of a pane scrolls it.


class Mouse:
    def bind_mouse(self, entry):
        self.drag, self.marks = None, []
        for widget in (self.tree, self.list):
            widget.bind("<ButtonPress-1>", self.press)
            widget.bind("<B1-Motion>", self.motion)
            widget.bind("<ButtonRelease-1>", self.release)
        self.summary.bind("<ButtonRelease-1>", self.summary_click)
        self.tree.bind("<Button-3>", self.tree_menu)
        self.list.bind("<Button-3>", self.list_menu)
        self.summary.bind("<Button-3>", self.summary_menu)
        entry.bind("<Button-3>", self.entry_menu)

    # ---- drag ----
    def press(self, event):
        widget, self.drag = event.widget, None
        region = widget.identify_region(event.x, event.y)
        if region == "heading" and widget is self.list:
            self.drag = {"column": widget.identify_column(event.x), "x": event.x}
            return None
        iid = widget.identify_row(event.y)
        if region not in ("tree", "cell") or not iid \
                or "indicator" in widget.identify_element(event.x, event.y):
            return None
        chosen = widget.selection()
        # Keep a multi-selection alive so all of it can be dragged (no Ctrl or Shift).
        keep = iid in chosen and len(chosen) > 1 and not event.state & 0x0005
        self.drag = {"source": widget, "iid": iid, "items": chosen if keep else (iid,),
                     "start": (event.x_root, event.y_root), "moving": False,
                     "kept": keep, "drop": None}
        if keep:
            widget.focus_set()
            return "break"
        return None

    def motion(self, event):
        drag = self.drag
        if not drag or "column" in drag:
            return None
        if not drag["moving"]:
            if abs(event.x_root - drag["start"][0]) < DRAG_START \
                    and abs(event.y_root - drag["start"][1]) < DRAG_START:
                return "break"
            drag["moving"] = True
            drag["source"].configure(cursor="fleur")
        self.unmark()
        drag["drop"] = self.drop_at(event.x_root, event.y_root)
        if drag["drop"]:
            self.mark(*drag["drop"][:3])
            self.status.set(drag["drop"][3])
        else:
            self.status.set("Cannot drop here")
        return "break"

    def release(self, event):
        drag, self.drag = self.drag, None
        self.unmark()
        if not drag:
            return
        if "column" in drag:
            return self.drop_column(drag, event)
        source = drag["source"]
        if drag["moving"]:
            source.configure(cursor="")
            self.status.set("Ready")
            if drag["drop"]:
                self.drop(drag, *drag["drop"][:3])
        elif source is self.tree:
            self.find.set("")  # A plain click in the tree leaves search results.
        elif drag["kept"]:
            source.selection_set(drag["iid"])

    def drop_at(self, x_root, y_root):
        """(widget, row, where, message) for the pointer position, or None."""
        widget = self.root.winfo_containing(x_root, y_root)
        if widget is not None and widget.master in (self.tree, self.list):
            widget = widget.master  # A color label or drop line lies over the pane.
        if widget is not self.tree and widget is not self.list:
            return None
        y = y_root - widget.winfo_rooty()
        if y < EDGE * 2:  # The heading of the right pane takes the top pixels.
            widget.yview_scroll(-1, "units")
        elif y > widget.winfo_height() - EDGE:
            widget.yview_scroll(1, "units")
        iid = widget.identify_row(y)
        if not iid:
            return None
        drag = self.drag
        source, items = drag["source"], drag["items"]
        if not all(source.exists(i) for i in items):  # The view was refreshed.
            return None
        box = widget.bbox(iid)
        share = (y - box[1]) / float(box[3]) if box else 0.5
        if widget is self.tree:
            node = self.nodes.get(iid)
            folder = node is not None and node[1] != SHARED
            name = self.tree.item(iid, "text")
            order = source is widget and iid not in items \
                and widget.parent(iid) == widget.parent(items[0]) != ""
        else:
            item = self.rows[iid][1]
            folder, name = item["mimeType"] == FOLDER, item["name"]
            order = source is widget and iid not in items and not self.find.get().strip()
        if source is self.tree and self.nodes[items[0]][1] == SHARED:
            folder = False  # It can be reordered, never moved.
        if folder and iid not in items and (not order or 0.25 < share < 0.75):
            if source is self.tree and self.tree.parent(items[0]) == self.all_node():
                return None  # An account itself cannot be moved into a folder.
            return widget, iid, "into", "Move %d item(s) into %s" % (len(items), name)
        if order:
            where = "after" if share >= 0.5 else "before"
            return widget, iid, where, "Place %s %s" % (where, name)
        return None

    def mark(self, widget, iid, where):
        """A line above or below the row, or both when the drop goes into it."""
        box = widget.bbox(iid)
        if not box:
            return
        top, bottom = box[1], box[1] + box[3] - 2
        for y in {"before": (top,), "after": (bottom,), "into": (top, bottom)}[where]:
            line = tk.Frame(widget, bg="#0050d0")
            line.place(x=0, y=y, relwidth=1, height=2)
            self.marks.append(line)

    def unmark(self):
        for line in self.marks:
            line.destroy()
        self.marks = []

    def drop(self, drag, widget, iid, where):
        source, items = drag["source"], drag["items"]
        if not widget.exists(iid) or not all(source.exists(i) for i in items):
            return
        if where != "into":
            return self.reorder(widget, items, iid, where == "after")
        if widget is self.tree:
            target = self.nodes[iid]
        else:
            acct, item = self.rows[iid]
            target = (acct, item["id"])
        if source is self.tree:
            rows = [self.node_row(self.nodes[i]) for i in items]
        else:
            rows = [self.rows[i] for i in items]
        self.move_into([r for r in rows if r], target)

    def all_node(self):
        return self.tree.get_children("")[0]

    def node_row(self, node):
        """(account, item) of a tree folder, or None for an account or "All accounts"."""
        item = self.cache.get(*node) if node else None
        return (node[0], item) if item else None

    def is_within(self, acct, folder, file_id):
        """True when folder is file_id or sits somewhere below it."""
        seen = set()
        while folder and folder not in seen:
            if folder == file_id:
                return True
            seen.add(folder)
            item = self.cache.get(acct, folder)
            folder = (item.get("parents") or [None])[0] if item else None
        return False

    def move_into(self, rows, target):
        acct, folder = target
        rows = [(a, i) for a, i in rows
                if not (a == acct and (i.get("parents") or [""])[0] == folder)]
        if not rows:
            return self.status.set("Already in that folder")
        if any(self.is_within(acct, folder, item["id"]) for _, item in rows):
            return messagebox.showinfo("Move", "A folder cannot be moved into itself.")
        self.move_rows(rows, acct, folder)

    # ---- hand-made order (this PC only; Drive is not changed) ----
    def order_key(self, node):
        return "|".join(node) if node else "*"

    def reorder(self, widget, items, target, after):
        if widget is self.tree:
            parent = widget.parent(target)
            key = "tree:" + self.order_key(self.nodes[parent])
            accounts = parent == self.all_node()

            def name(iid):
                return self.nodes[iid][0] if accounts else "|".join(self.nodes[iid])

            names = [name(i) for i in widget.get_children(parent)]
        else:
            key = "list:" + self.order_key(self.current())

            def name(iid):
                return "%s|%s" % (self.rows[iid][0], self.rows[iid][1]["id"])

            names = [name(i) for i in widget.get_children()]
        self.layout.setdefault("order", {})[key] = layout.moved(
            names, {name(i) for i in items}, name(target), after)
        self.save_layout()
        if widget is self.tree:
            self.reload()
        else:
            self.show()

    def reset_order(self, pane, node):
        if self.layout.get("order", {}).pop(pane + ":" + self.order_key(node), None):
            self.save_layout()
            self.reload()

    def drop_column(self, drag, event):
        """Move a right-pane column by its heading. The Name column always stays first."""
        if abs(event.x - drag["x"]) < DRAG_START:
            return
        if self.list.identify_region(event.x, event.y) != "heading":
            return
        shown = list(self.list["displaycolumns"])
        start = int(drag["column"][1:]) - 1
        end = int(self.list.identify_column(event.x)[1:]) - 1
        if start < 0 or end < 0 or start == end:
            return
        moving, target = shown[start], shown[end]
        place = self.columns.index(target)
        self.columns.remove(moving)
        self.columns.insert(place, moving)
        self.show_columns()
        self.owner_chips.later()
        self.save_layout()

    # ---- bottom panel ----
    def summary_click(self, event):
        iid = self.summary.identify_row(event.y)
        if iid:
            self.select_account(iid)

    def select_account(self, name):
        """Select an account, or "*" for All accounts, in the tree and bottom panel."""
        top = self.all_node()
        target = top
        for iid in self.tree.get_children(top):
            if self.nodes[iid][0] == name:
                target = iid
        self.find.set("")
        self.tree.selection_set(target)
        self.tree.see(target)
        self.mark_summary()

    def mark_summary(self):
        """Highlight the bottom row of the account chosen in the tree."""
        if not self.tree.selection():
            return self.summary.selection_set(())
        node = self.current()
        name = node[0] if node else "*"
        if self.summary.exists(name):
            self.summary.selection_set(name)
            self.summary.see(name)

    # ---- right-click menus ----
    def popup(self, event, entries):
        """entries: (label, command) pairs; None command = greyed out, None entry = line."""
        menu = tk.Menu(self.root, tearoff=0)
        for entry in entries:
            if entry is None:
                menu.add_separator()
            elif entry[1] is None:
                menu.add_command(label=entry[0], state="disabled")
            else:
                menu.add_command(label=entry[0], command=entry[1])
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def list_menu(self, event):
        if self.list.identify_region(event.x, event.y) == "heading":
            return
        iid = self.list.identify_row(event.y)
        node, searching = self.current(), bool(self.find.get().strip())
        if not iid:
            here = node and node[1] != SHARED and not searching
            return self.popup(event, [
                ("Upload", lambda: self.upload([node] if here else None)),
                ("New folder", (lambda: self.new_folder(node)) if here else None),
                ("Sync", (lambda: self.sync_accounts([node[0]])) if node else self.sync_all),
                None,
                ("Reset order", None if searching else lambda: self.reset_order("list", node))])
        if iid not in self.list.selection():
            self.list.selection_set(iid)
        rows = [self.rows[i] for i in self.list.selection()]
        acct, item = rows[0]
        one = len(rows) == 1
        folders = any(i["mimeType"] == FOLDER for _, i in rows)
        entries = []
        if one:
            entries.append(("Open", lambda: self.open_row(acct, item)))
        entries.append(("Download", self.download))
        if one:
            entries.append(("Rename", self.rename))
        entries += [("Copy to", None if folders else self.copy_to),
                    ("Move to", self.move_to), None, ("Trash", self.trash)]
        if one:
            entries += [None, ("Show in folder", lambda: self.show_in_folder(acct, item))]
        self.popup(event, entries)

    def tree_menu(self, event):
        iid = self.tree.identify_row(event.y)
        if not iid:
            return
        self.tree.selection_set(iid)
        node = self.nodes[iid]
        if node is None:
            return self.popup(event, [
                ("Sync all", self.sync_all), ("Add account", self.add_account), None,
                ("Reset order", lambda: self.reset_order("tree", None))])
        if self.tree.parent(iid) == self.all_node():
            return self.account_menu(event, node)
        row = self.node_row(node)
        if not row:
            return
        self.popup(event, [
            ("Upload", lambda: self.upload([node])),
            ("New folder", lambda: self.new_folder(node)),
            ("Download", lambda: self.download([row])),
            ("Rename", lambda: self.rename([row])),
            ("Copy to", None),  # Folder copy is not built yet.
            ("Move to", lambda: self.transfer_to("Move", True, [row])),
            None, ("Trash", lambda: self.trash([row])),
            None, ("Reset order", lambda: self.reset_order("tree", node))])

    def account_menu(self, event, node):
        self.popup(event, [
            ("Sync", lambda: self.sync_accounts([node[0]])),
            ("Upload", lambda: self.upload([node])),
            ("New folder", lambda: self.new_folder(node)),
            None, ("Remove account", self.remove_account),
            None, ("Reset order", lambda: self.reset_order("tree", node))])

    def summary_menu(self, event):
        iid = self.summary.identify_row(event.y)
        if not iid:
            return
        self.select_account(iid)
        if iid == "*":
            return self.popup(event, [("Sync all", self.sync_all),
                                      ("Add account", self.add_account)])
        self.account_menu(event, self.current())

    def entry_menu(self, event):
        entry = event.widget
        entry.focus_set()
        self.popup(event, [
            ("Cut", lambda: entry.event_generate("<<Cut>>")),
            ("Copy", lambda: entry.event_generate("<<Copy>>")),
            ("Paste", lambda: entry.event_generate("<<Paste>>")),
            ("Clear", lambda: self.find.set(""))])

    def show_in_folder(self, acct, item):
        parent = (item.get("parents") or [""])[0]
        if (acct, parent) not in self.nodes.values():
            parent = SHARED
        for iid, node in self.nodes.items():
            if node == (acct, parent):
                self.find.set("")
                self.tree.selection_set(iid)
                self.tree.see(iid)
                self.node = node
                self.show()
                for row, (a, i) in self.rows.items():
                    if (a, i["id"]) == (acct, item["id"]):
                        self.list.selection_set(row)
                        self.list.see(row)
                        return
        self.status.set("Not in the local database. Press Sync.")
