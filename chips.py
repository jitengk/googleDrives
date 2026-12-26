"""Color single cells of a Treeview. ttk can only color whole rows, so labels lie over the cells."""
import tkinter as tk

# Pale, so black text stays readable.
PALETTE = ("#ffd6d6", "#d6e8ff", "#d9f2d0", "#ffe8b3", "#ead9ff",
           "#c9f0ee", "#ffd9ef", "#e6e6b8", "#e3d5c8", "#dde1e6")

DOUBLE_MS = 500


def color_of(saved, email):
    """A color that stays with this e-mail; new ones take the next color."""
    number = saved.setdefault(email.lower(), len(saved))
    return PALETTE[number % len(PALETTE)]


class Chips:
    def __init__(self, tree, column, style, double=None):
        """style(iid) returns (text, color) for that row's cell, or None."""
        self.tree, self.column, self.style, self.double = tree, column, style, double
        self.labels, self.waiting = [], False
        for option in ("yscrollcommand", "xscrollcommand"):
            self.follow(option)
        for sequence in ("<Configure>", "<Map>", "<B1-Motion>", "<ButtonRelease-1>"):
            tree.bind(sequence, self.later, add="+")

    def follow(self, option):
        """Repaint on every scroll, keeping the scrollbar working."""
        bar = str(self.tree.cget(option))

        def moved(first, last):
            if bar:
                self.tree.tk.eval("%s %s %s" % (bar, first, last))
            self.later()

        self.tree.configure(**{option: moved})

    def later(self, _event=None):
        if not self.waiting:
            self.waiting = True
            self.tree.after(30, self.paint)

    def paint(self):
        self.waiting = False
        tree, used, seen = self.tree, 0, False
        rows = tree.get_children()
        for iid in rows[max(int(tree.yview()[0] * len(rows)) - 1, 0):]:
            box = tree.bbox(iid, self.column)
            if not box:
                if seen:
                    break  # Below the visible part.
                continue
            seen = True
            if box[1] + box[3] > tree.winfo_height():
                break  # A cut-off last row: Windows draws no text there, so no color either.
            style = self.style(iid)
            if style:
                if used == len(self.labels):
                    self.labels.append(self.label())
                self.labels[used].configure(text=style[0], bg=style[1])
                self.labels[used].place(x=box[0], y=box[1], width=box[2], height=box[3])
                used += 1
        for label in self.labels[used:]:
            label.place_forget()

    def label(self):
        """A cell cover that passes the mouse on to the Treeview below it."""
        tree = self.tree
        label = tk.Label(tree, anchor="w", bd=0, padx=4, fg="black", font="TkDefaultFont")

        def forward(sequence):
            def send(event):
                tree.event_generate(sequence, x=event.x_root - tree.winfo_rootx(),
                                    y=event.y_root - tree.winfo_rooty(),
                                    rootx=event.x_root, rooty=event.y_root,
                                    state=event.state)
            label.bind(sequence, send)
            return send

        for sequence in ("<B1-Motion>", "<ButtonRelease-1>", "<Button-3>"):
            forward(sequence)
        press = forward("<ButtonPress-1>")
        last = [None]  # (time, y) of the previous click.

        def pressed(event):
            # Passing clicks on breaks Tk's own double-click detection, so detect it here.
            before, last[0] = last[0], (event.time, event.y_root)
            if self.double and before and event.time - before[0] <= DOUBLE_MS \
                    and abs(event.y_root - before[1]) <= 4:
                last[0] = None
                event.y = event.y_root - tree.winfo_rooty()
                self.double(event)
            else:
                press(event)

        label.bind("<ButtonPress-1>", pressed)
        label.bind("<MouseWheel>",
                   lambda e: tree.yview_scroll(-1 if e.delta > 0 else 1, "units"))
        return label
