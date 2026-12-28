"""Window tools added in 1.40; the logic is in pulse.py."""
import time
import tkinter as tk
from tkinter import ttk

import core
import dashboard
import layout
import overview
import pulse
import stars
from insights_ui import DOWNLOAD_PERIOD

# Columns of the table and their widths.
COLUMNS = (("app", "Программа", 210), ("down", "Скачано", 95),
           ("up", "Отдано", 95), ("total", "Всего", 95),
           ("rate", "В среднем", 110))


class Pulse:
    """Part of App; comes first among its bases."""

    pulse_window = None
    pulse_minutes = 15

    def init_pulse(self):
        self.recent = pulse.Recent()
        self.pulse_window = None
        self.pulse_minutes = 15

    # ----- every second -------------------------------------------------------
    def pulse_step(self, now=None):
        now = time.monotonic() if now is None else now
        self.recent.add(self.flows, now)
        self.fill_pulse(now)

    # ----- the window ---------------------------------------------------------
    def show_pulse(self):
        if self.pulse_window and self.pulse_window.winfo_exists():
            self.raise_window(self.pulse_window)
            return
        px = self.theme.px
        self.pulse_window, box = self.tool_window("Последний час", 680, 540)
        ttk.Label(box, style="Muted.TLabel", text=(
            "Кто занимал канал только что. Считается с запуска программы.")
        ).pack(anchor="w", pady=(0, px(8)))
        top = ttk.Frame(box)
        top.pack(fill="x", pady=(0, px(8)))
        self.pulse_buttons = {}
        for minutes, title in pulse.PERIODS:
            button = ttk.Button(top, text=title,
                                command=lambda m=minutes: self.set_pulse(m))
            button.pack(side="left", padx=(0, px(8)))
            self.pulse_buttons[minutes] = button
        self.pulse_total = ttk.Label(top, style="Muted.TLabel")
        self.pulse_total.pack(side="right")
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        layout.fit_row(bar, [
            ttk.Button(bar, text="Копировать", command=self.copy_pulse),
            ttk.Button(bar, text="Что это за программа?",
                       command=self.search_pulse)], gap=px(8))
        self.pulse_title = ttk.Label(box, style="Muted.TLabel")
        self.pulse_chart = tk.Canvas(
            box, height=px(90), highlightthickness=0,
            background=self.theme.c["card"])
        self.pulse_chart.pack(side="bottom", fill="x")
        self.pulse_title.pack(side="bottom", anchor="w", pady=(px(8), px(4)))
        self.pulse_chart.bind("<Configure>", lambda _: self.draw_pulse())
        holder = ttk.Frame(box)
        holder.pack(fill="both", expand=True)
        table = self.pulse_table = ttk.Treeview(
            holder, columns=[c[0] for c in COLUMNS], show="headings",
            selectmode="browse", height=4)
        for key, title, width in COLUMNS:
            anchor = "w" if key == "app" else "e"
            table.heading(key, text=title, anchor=anchor)
            table.column(key, width=px(width), minwidth=px(60), anchor=anchor,
                         stretch=key == "app")
        scroll = ttk.Scrollbar(holder, command=table.yview)
        table.config(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        table.bind("<<TreeviewSelect>>", lambda _: self.draw_pulse())
        # A second click on the chosen row shows all programs together again.
        table.bind("<Button-1>", self.unpick_pulse)
        self.set_pulse(self.pulse_minutes)

    def set_pulse(self, minutes):
        self.pulse_minutes = minutes
        for value, button in self.pulse_buttons.items():
            button.config(
                style="Accent.TButton" if value == minutes else "TButton")
        self.fill_pulse()

    def unpick_pulse(self, event):
        row = self.pulse_table.identify_row(event.y)
        if row and row in self.pulse_table.selection():
            self.pulse_table.selection_set([])
            return "break"
        return None

    def pulse_open(self):
        return bool(self.pulse_window and self.pulse_window.winfo_exists())

    def fill_pulse(self, now=None):
        if not self.pulse_open():
            return
        now = time.monotonic() if now is None else now
        rows = self.recent.rows(self.pulse_minutes, now)
        table = self.pulse_table
        wanted = [name for name, _, _ in rows]
        seconds = self.recent.seconds(self.pulse_minutes, now)
        table.delete(*[i for i in table.get_children() if i not in wanted])
        for place, (name, sent, received) in enumerate(rows):
            total = sent + received
            values = (name, core.human(received), core.human(sent),
                      core.human(total),
                      self.rate(total / seconds))
            if table.exists(name):
                table.item(name, values=values)
                table.move(name, "", place)
            else:
                table.insert("", place, iid=name, values=values)
        total = sum(s + r for _, s, r in rows)
        self.pulse_total.config(
            text=f"Всего {core.human(total)}" if rows else "Пока тихо")
        self.draw_pulse(now)

    def pulse_chosen(self):
        chosen = self.pulse_table.selection()
        return chosen[0] if chosen else None

    def draw_pulse(self, now=None):
        if not self.pulse_open():
            return
        now = time.monotonic() if now is None else now
        name = self.pulse_chosen()
        series = self.recent.series(self.pulse_minutes, now, name)
        peak = max(series)
        self.pulse_title.config(
            text=f"По минутам: {name or 'все программы'}"
            + (f"   ·   самая большая {core.human(peak)}" if peak else ""))
        chart, c = self.pulse_chart, self.theme.c
        chart.delete("all")
        width, height = chart.winfo_width(), chart.winfo_height()
        if not peak or width < 10:
            return
        slot = width / len(series)
        for index, size in enumerate(series):
            if size:
                left = index * slot
                chart.create_rectangle(
                    left + 1, height - max(size / peak * (height - 6), 2),
                    left + max(slot - 1, 2), height, width=0,
                    fill=c["accent"])

    def copy_pulse(self):
        title = dict(pulse.PERIODS)[self.pulse_minutes].lower()
        rows = self.recent.rows(self.pulse_minutes, time.monotonic())
        self.copy_text("\n".join(pulse.lines(rows, title)))

    def copy_text(self, text):
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

    def search_pulse(self):
        name = self.pulse_chosen()
        if not name:
            self.pulse_title.config(text="Сначала выберите программу в списке.")
            return
        self.search_program(name)

    # ----- the overview and the pause of a group ------------------------------
    def overview_text(self):
        line = pulse.hour_line(self.recent, time.monotonic())
        return super().overview_text() + (["", line] if line else [])

    # ----- menu and the search among all functions ----------------------------
    def bind_hotkeys(self):
        super().bind_hotkeys()
        for key in dashboard.ctrl_keys("u", "ghe"):
            self.root.bind(key, lambda _: self.show_pulse())

    def pulse_functions(self):
        size = core.limit_size(self.download_threshold_mb())
        found = [
            ("Последний час: кто качал по минутам", self.show_pulse),
            (f"Порог большой загрузки: {size}…", self.ask_download_threshold)]
        found += [(f"Пауза на час группе: {category.lower()}",
                   lambda c=category: self.pause_category(c))
                  for category in stars.CATEGORIES]
        return found

    def functions(self):
        return super().functions() + self.pulse_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Последний час и пауза группе")
        for title, command in self.pulse_functions():
            inner.add_command(label=title, command=command)

    def add_category_menu(self, menu, name):
        super().add_category_menu(menu, name)
        menu.add_command(label="Кто качал за последний час…",
                         command=self.show_pulse)

    # ----- what counts as a large download ------------------------------------
    def download_threshold_mb(self):
        return self.store.data.get("download_mb", pulse.DOWNLOAD_MB)

    def ask_download_threshold(self):
        mb = self.ask_mb(
            "Большая загрузка", "Предупреждать, когда одна программа скачала "
            f"за {DOWNLOAD_PERIOD // 60} минут не меньше, МБ (0 — выключить).",
            self.download_threshold_mb())
        if mb is None:
            return
        data = self.store.data
        data["download_alert"] = bool(mb)
        if mb:
            data["download_mb"] = mb
        self.log_event("Предупреждение о большой загрузке: " + (
            f"от {core.limit_size(mb)}" if mb else "выключено"))
        self.save()
