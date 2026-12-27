"""Rows of controls that wrap instead of being cut off by a narrow window or
a large size of the interface."""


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
