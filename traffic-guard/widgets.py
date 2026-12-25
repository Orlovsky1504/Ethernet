"""Small canvas charts and the statistics card."""
import tkinter as tk
from tkinter import ttk

import core


class Card(ttk.Frame):
    def __init__(self, parent, theme, title):
        super().__init__(parent, style="Card.TFrame", padding=theme.px(10))
        self.theme = theme
        ttk.Label(self, text=title, style="CardTitle.TLabel").pack(anchor="w")
        self.value = ttk.Label(self, style="Value.TLabel")
        self.value.pack(anchor="w")
        self.hint = ttk.Label(self, style="CardHint.TLabel")
        self.hint.pack(anchor="w")

    def show(self, value, hint="", color=""):
        # A long value in the big font would be cut off in a small window.
        self.value.config(text=value, foreground=color,
                          font=self.theme.font(13, True) if len(value) > 9
                          else "")
        self.hint.config(text=hint)


class Chart(tk.Canvas):
    """Base canvas that redraws itself when resized."""

    def __init__(self, parent, theme, height):
        super().__init__(parent, height=theme.px(height), highlightthickness=0,
                         background=theme.c["card"])
        self.theme = theme
        self.data = []
        self.bind("<Configure>", lambda _: self.redraw())

    def show(self, data):
        self.data = list(data)
        self.redraw()

    def size(self):
        return max(self.winfo_width(), 2), max(self.winfo_height(), 2)

    def label(self, x, y, text, anchor="w", color="muted", size=9):
        return self.create_text(x, y, text=text, anchor=anchor,
                                fill=self.theme.c[color],
                                font=self.theme.font(size))


class SpeedChart(Chart):
    """data: [(down, up)] bytes per second, one point per second."""
    POINTS = 60      # seconds shown
    LONGEST = 900    # seconds remembered
    RANGES = ((60, "Последняя минута"), (300, "Последние 5 минут"),
              (900, "Последние 15 минут"))

    rate = staticmethod(lambda speed: core.human(speed) + "/с")

    def redraw(self):
        self.delete("all")
        self.data, everything = self.data[-self.POINTS:], self.data
        width, height = self.size()
        px, c = self.theme.px, self.theme.c
        top, bottom, left = px(26), height - px(8), px(12)
        right = width - px(12)
        peak = max([max(p) for p in self.data] + [10 * 1024])
        for part in (0, 0.5, 1):
            y = bottom - (bottom - top) * part
            self.create_line(left, y, right, y, fill=c["line"])
        step = (right - left) / (self.POINTS - 1)
        first = right - step * (len(self.data) - 1)
        for index, color in ((0, c["down"]), (1, c["up"])):
            line = []
            for i, point in enumerate(self.data):
                line += [first + i * step,
                         bottom - (bottom - top) * point[index] / peak]
            if len(line) >= 4:
                self.create_line(*line, fill=color, width=px(2))
        item = self.label(left, px(12), dict(self.RANGES)[self.POINTS] + " ▾")
        item = self.label(self.bbox(item)[2] + px(16), px(12), "● приём",
                          color="down")
        self.label(self.bbox(item)[2] + px(12), px(12), "● отдача", color="up")
        # The scale has a floor; the figure is what was really seen.
        seen = max((max(p) for p in self.data), default=0)
        self.label(right, px(12), f"макс. {self.rate(seen)}", anchor="e")
        self.data = everything


class DaysChart(Chart):
    """data: [(date, sent, received)], stacked bars. A click picks a day."""

    on_pick = None   # called with the date of the clicked bar
    picked = None

    def __init__(self, parent, theme, height):
        super().__init__(parent, theme, height)
        self.bind("<Button-1>", self.click)

    def date_at(self, x):
        width, _ = self.size()
        left = self.theme.px(12)
        if not self.data or not left <= x < width - left:
            return None
        slot = (width - 2 * left) / len(self.data)
        return self.data[min(int((x - left) / slot), len(self.data) - 1)][0]

    def click(self, event):
        date = self.date_at(event.x)
        if date and self.on_pick:
            self.on_pick(date)

    def redraw(self):
        self.delete("all")
        width, height = self.size()
        px, c = self.theme.px, self.theme.c
        if not self.data:
            return
        top, bottom, left = px(30), height - px(24), px(12)
        peak = max([s + r for _, s, r in self.data] + [1])
        slot = (width - 2 * left) / len(self.data)
        gap = min(slot * 0.25, px(8))
        every = max(1, int(px(44) // max(slot, 1)) + 1)
        for i, (date, sent, received) in enumerate(self.data):
            x0, x1 = left + i * slot + gap / 2, left + (i + 1) * slot - gap / 2
            split = bottom - (bottom - top) * received / peak
            full = split - (bottom - top) * sent / peak
            if date == self.picked:
                self.create_rectangle(x0 - gap / 2, top - px(4), x1 + gap / 2,
                                      bottom, fill=c["select"], width=0)
            self.create_rectangle(x0, split, x1, bottom, fill=c["down"], width=0)
            self.create_rectangle(x0, full, x1, split, fill=c["up"], width=0)
            if (len(self.data) - 1 - i) % every == 0:
                self.label((x0 + x1) / 2, height - px(12),
                           f"{date[8:]}.{date[5:7]}", anchor="center")
        self.create_line(left, bottom, width - left, bottom, fill=c["line"])
        self.label(left, px(14), f"По дням, самый большой: {core.human(peak)}"
                   if peak > 1 else "Данных пока нет")
        item = self.label(width - left, px(14), "● отдача", "e", "up")
        # Measured, not guessed: text width depends on the font and scaling.
        self.label(self.bbox(item)[0] - px(12), px(14), "● приём", "e", "down")


class TopChart(Chart):
    """data: [(name, bytes)], horizontal bars."""

    title = "Самые прожорливые программы"

    def redraw(self):
        self.delete("all")
        width, height = self.size()
        px, c = self.theme.px, self.theme.c
        self.label(px(12), px(14), self.title)
        if not self.data:
            self.label(px(12), px(44), "Данных пока нет")
            return
        peak = max(self.data[0][1], 1)
        start, end = px(230), width - px(100)
        # Only as many rows as fit without printing over each other.
        shown = self.data[:max(int((height - px(34)) // px(18)), 1)]
        row = min((height - px(34)) / len(shown), px(30))
        for i, (name, total) in enumerate(shown):
            y = px(34) + i * row + row / 2
            short = name if len(name) <= 28 else name[:27] + "…"
            self.label(px(12), y, short, color="text")
            self.create_rectangle(
                start, y - px(4), start + max((end - start) * total / peak, 2),
                y + px(4), fill=c["accent"], width=0)
            self.label(width - px(12), y, core.human(total), anchor="e")


class HoursChart(Chart):
    """data: 24 totals, one for each hour of the day."""

    title = "По часам"

    def redraw(self):
        self.delete("all")
        width, height = self.size()
        px, c = self.theme.px, self.theme.c
        self.label(px(12), px(12), self.title)
        if not any(self.data):
            self.label(width / 2, height / 2, "Данных пока нет", "center")
            return
        peak = max(self.data)
        busiest = self.data.index(peak)
        self.label(width - px(12), px(12),
                   f"пик в {busiest}:00 — {core.human(peak)}", anchor="e")
        top, bottom, left = px(24), height - px(18), px(12)
        slot = (width - 2 * left) / 24
        for hour, total in enumerate(self.data):
            x0 = left + hour * slot + px(1)
            if total:
                y = bottom - max((bottom - top) * total / peak, 1)
                self.create_rectangle(x0, y, x0 + slot - px(2), bottom,
                                      fill=c["accent"], width=0)
            if hour % 3 == 0:
                self.label(x0 + slot / 2, height - px(9), str(hour), "center",
                           size=8)
        self.create_line(left, bottom, width - left, bottom, fill=c["line"])


class PingChart(Chart):
    """data: ms or None for each check; a missed one is a red mark."""

    def redraw(self):
        self.delete("all")
        width, height = self.size()
        px, c = self.theme.px, self.theme.c
        top, bottom, left = px(24), height - px(10), px(12)
        right = width - px(12)
        good = [t for t in self.data if t is not None]
        peak = max(good + [50])
        for part in (0, 0.5, 1):
            y = bottom - (bottom - top) * part
            self.create_line(left, y, right, y, fill=c["line"])
        self.label(left, px(12), f"шкала до {peak:.0f} мс")
        step = (right - left) / 119
        first = right - step * (len(self.data) - 1)
        line = []
        for i, ms in enumerate(list(self.data) + [None]):
            x = first + i * step
            if ms is not None:
                line += [x, bottom - (bottom - top) * ms / peak]
                continue
            if len(line) >= 4:
                self.create_line(*line, fill=c["accent"], width=px(2))
            elif line:
                self.create_oval(line[0] - px(2), line[1] - px(2),
                                 line[0] + px(2), line[1] + px(2),
                                 fill=c["accent"], width=0)
            line = []
            if i < len(self.data):
                self.create_line(x, bottom, x, bottom - px(12),
                                 fill=c["danger"], width=px(2))


class MiniWindow(tk.Toplevel):
    """Small always-on-top speed meter shown instead of the main window."""

    def __init__(self, root, theme, restore):
        super().__init__(root, background=theme.c["card"])
        self.theme = theme
        self.title("TrafficGuard")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        self.attributes("-alpha", 0.93)
        px = theme.px
        box = ttk.Frame(self, style="Card.TFrame", padding=px(12))
        box.pack(fill="both", expand=True)
        self.lines = []
        for color in ("down", "up", "muted", "muted", "muted"):
            label = ttk.Label(box, style="Card.TLabel", width=24,
                              foreground=theme.c[color])
            label.pack(anchor="w")
            self.lines.append(label)
        button = ttk.Button(box, text="Развернуть", command=restore)
        button.pack(fill="x", pady=(px(8), 0))
        self.protocol("WM_DELETE_WINDOW", restore)

    def show(self, down, up, total, top=None,
             rate=lambda speed: core.human(speed) + "/с", limit=""):
        busiest = "Сейчас тихо"
        if top:
            name = top[0] if len(top[0]) <= 22 else top[0][:21] + "…"
            busiest = f"Больше всех: {name}"
        for label, text in zip(self.lines, (
                f"↓ {rate(down)}", f"↑ {rate(up)}",
                f"За сегодня: {core.human(total)}", busiest,
                limit or "Лимит на день не задан")):
            label.config(text=text)


class Notice(tk.Toplevel):
    """Warnings in a window of their own.

    A message box belongs to the main window and stays unseen while that one is
    minimized; this window does not depend on it and never blocks the program.
    """

    def __init__(self, root, theme):
        super().__init__(root, background=theme.c["card"])
        self.theme = theme
        self.title("TrafficGuard")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        px = theme.px
        box = ttk.Frame(self, style="Card.TFrame", padding=px(16))
        box.pack(fill="both", expand=True)
        self.messages = ttk.Frame(box, style="Card.TFrame")
        self.messages.pack(fill="x")
        ttk.Button(box, text="Понятно", command=self.destroy).pack(
            anchor="e", pady=(px(12), 0))
        self.bind("<Escape>", lambda _: self.destroy())

    def add(self, title, text):
        px = self.theme.px
        old = self.messages.winfo_children()
        for widget in old[:max(len(old) - 9, 0)]:  # keep the window on screen
            widget.destroy()
        item = ttk.Frame(self.messages, style="Card.TFrame")
        item.pack(fill="x", pady=(0, px(8)))
        ttk.Label(item, text=title, style="Card.TLabel",
                  foreground=self.theme.c["warn"],
                  font=self.theme.font(11, True)).pack(anchor="w")
        ttk.Label(item, text=text, style="Card.TLabel",
                  wraplength=px(420), justify="left").pack(anchor="w")
        self.lift()
