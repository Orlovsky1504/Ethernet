"""Rows of controls that wrap instead of being cut off by a narrow window or
a large size of the interface, and a page that scrolls when it is too low."""
import tkinter as tk
from tkinter import ttk


def arrange(left, right, width, gap):
    """Positions for one row.

    left, right: [(width, height)] of the controls at either side; width: of
    the row, 1 or less while it is not known yet. Returns ([(x, y)] in the
    order left + right, height of the row).

    While everything fits, the right group keeps to the right edge; otherwise
    all of them follow each other and wrap.
    """
    sizes = [*left, *right]
    if not sizes:
        return [], 0
    needed = sum(w for w, _ in sizes) + gap * (len(sizes) - 1)
    lines, x = [[]], 0
    if width <= 1 or needed <= width:
        for w, _ in left:
            lines[0].append(x)
            x += w + gap
        if width > 1:
            x = width - sum(w for w, _ in right) - gap * max(len(right) - 1, 0)
        for w, _ in right:
            lines[0].append(x)
            x += w + gap
    else:
        for w, _ in sizes:
            if x and x + w > width:
                lines.append([])
                x = 0
            lines[-1].append(x)
            x += w + gap
    places, y, index = [], 0, 0
    for line in lines:
        heights = [h for _, h in sizes[index:index + len(line)]]
        tall = max(heights)
        # Labels are lower than buttons: centred on their line.
        places += [(at, y + (tall - h) // 2) for at, h in zip(line, heights)]
        index += len(line)
        y += tall + gap // 2
    return places, y - gap // 2


def fit_row(row, left=(), right=(), gap=8):
    """Keep these children of the row arranged, whatever its width."""
    controls = [*left, *right]

    def place(width):
        sizes = [(c.winfo_reqwidth(), c.winfo_reqheight()) for c in controls]
        found, height = arrange(sizes[:len(left)], sizes[len(left):],
                                width, gap)
        for control, (x, y) in zip(controls, found):
            control.place(x=x, y=y)
        row.configure(height=height)

    row.bind("<Configure>", lambda event: place(event.width))
    # A changed text (a mark, another label) changes what fits.
    for control in controls:
        control.bind("<Configure>", lambda _: place(row.winfo_width()),
                     add="+")
    place(row.winfo_width())


def scrollable(parent, background):
    """A frame that fills the parent. While its content is higher than that,
    a scroll bar appears, instead of the content being cut off."""
    canvas = tk.Canvas(parent, highlightthickness=0, borderwidth=0,
                       background=background, width=1, height=1)
    bar = ttk.Scrollbar(parent, orient="vertical", command=canvas.yview)
    canvas.configure(yscrollcommand=bar.set, yscrollincrement=24)
    canvas.pack(side="left", fill="both", expand=True)
    inner = ttk.Frame(canvas)
    item = canvas.create_window(0, 0, window=inner, anchor="nw")

    def fit(_=None):
        for child in inner.winfo_children():
            if not getattr(child, "watched", False):
                child.watched = True  # its height changes with the width
                child.bind("<Configure>", fit, add="+")
        width, low = canvas.winfo_width(), canvas.winfo_height()
        needed = inner.winfo_reqheight()
        height = max(needed, low)
        canvas.itemconfigure(item, width=width, height=height)
        canvas.configure(scrollregion=(0, 0, width, height))
        if needed > low > 1:
            if not bar.winfo_manager():
                bar.pack(side="right", fill="y", before=canvas)
        elif bar.winfo_manager():
            bar.pack_forget()
            canvas.yview_moveto(0)

    def turn(delta):
        if bar.winfo_manager():
            canvas.yview_scroll(-1 if delta > 0 else 1, "units")

    canvas.turn = turn
    canvas.bind("<Configure>", fit)
    inner.bind("<Configure>", fit)
    # Events of every widget inside reach the window too. One binding for
    # each window: the pages are built again with another theme or size.
    window = canvas.winfo_toplevel()
    if not getattr(window, "wheel_bound", False):
        window.wheel_bound = True
        window.bind("<MouseWheel>", _wheel, add="+")
    inner.fit = fit
    return inner


def _wheel(event):
    widget = event.widget
    while isinstance(widget, tk.Misc):
        turn = getattr(widget, "turn", None)
        if turn:
            turn(event.delta)
            return
        widget = widget.master
