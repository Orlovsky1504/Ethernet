"""Window tools added in 1.11: table filter, calendar and kinds of traffic, who
is connected now, digest of yesterday, removal of history, and keys that work
with Caps Lock and the Russian layout."""
import datetime
import os
import socket
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, ttk

import core
import overview
import winnet
from widgets import CalendarChart, TopChart

KIND_PERIODS = (7, 30, core.KEEP_DAYS)
# (virtual event, the Russian letter on the key of C, V, X and A)
CLIPBOARD_KEYS = (("<<Copy>>", "es"), ("<<Paste>>", "em"),
                  ("<<Cut>>", "che"), ("<<SelectAll>>", "ef"))


def ctrl_keys(latin, cyrillic=None):
    """Every name of a Ctrl shortcut: Caps Lock changes the case of the key,
    the Russian layout changes the letter."""
    keys = [latin, latin.upper()]
    if cyrillic:
        keys += [f"Cyrillic_{cyrillic}", f"Cyrillic_{cyrillic.upper()}"]
    return [f"<Control-{key}>" for key in keys]


class Dashboard:
    """Part of App."""

    calendar_window = kinds_window = online_window = None
    filter_key = "all"
    kind_days = 30

    def init_dashboard(self):
        self.calendar_window = self.kinds_window = self.online_window = None
        self.kind_days = 30
        for event, letter in CLIPBOARD_KEYS:
            self.root.event_add(
                event, f"<Control-Cyrillic_{letter}>",
                f"<Control-Cyrillic_{letter.upper()}>")

    def close_dashboard(self):
        self.calendar_window = self.kinds_window = self.online_window = None

    # ----- filter of the table ---------------------------------------------
    def build_filter(self, parent):
        self.filter_box = ttk.Combobox(
            parent, values=[title for _, title in overview.FILTERS],
            state="readonly", width=17)
        self.filter_box.current(
            [key for key, _ in overview.FILTERS].index(self.filter_key))
        self.filter_box.pack(side="right")
        self.table_button = ttk.Button(parent, text="⤓ Таблица", width=0,
                                       command=self.table_menu)
        self.table_button.pack(side="right", padx=(0, self.theme.px(8)))
        self.filter_box.bind("<<ComboboxSelected>>", lambda _: self.set_filter(
            overview.FILTERS[self.filter_box.current()][0]))

    def set_filter(self, key):
        self.filter_key = key
        self.filter_box.current([k for k, _ in overview.FILTERS].index(key))
        self.filter_box.selection_clear()
        self.refresh()

    def filtered(self, names):
        if self.filter_key == "all":
            return names
        data = self.store.data
        # Chosen kinds also show what was not online in this period.
        extra = set()
        if self.filter_key == "blocked":
            extra = set(data["blocked"])
        elif self.filter_key == "limited":
            extra = set(data["limits"])
        elif self.filter_key == "noted":
            extra = set(data.get("notes", {}))
        return {n for n in set(names) | extra
                if overview.matches(data, self.filter_key, n)}

    # ----- calendar ----------------------------------------------------------
    def show_calendar(self):
        if self.calendar_window and self.calendar_window.winfo_exists():
            self.calendar_window.destroy()
        px = self.theme.px
        self.calendar_window, box = self.tool_window("Календарь", 540, 420)
        ttk.Label(box, style="Muted.TLabel", wraplength=px(500), text=(
            "Чем ярче день, тем больше трафика. Щелчок открывает день в "
            "«Истории».")).pack(anchor="w", pady=(0, px(8)))
        chart = CalendarChart(box, self.theme, 290)
        chart.pack(fill="both", expand=True)
        chart.on_pick = self.open_day
        chart.show(overview.calendar(self.store))

    def open_day(self, date):
        age = (datetime.date.today()
               - datetime.date.fromisoformat(date)).days
        self.history_days = next(
            (n for n in KIND_PERIODS if age < n), core.KEEP_DAYS)
        self.picked_day = date
        self.show_page("history")
        self.refresh_history()

    # ----- traffic by kind of program ----------------------------------------
    def show_kinds(self, days=None):
        self.kind_days = days or self.kind_days
        if self.kinds_window and self.kinds_window.winfo_exists():
            self.kinds_window.destroy()
        px = self.theme.px
        self.kinds_window, box = self.tool_window("По категориям", 620, 380)
        bar = ttk.Frame(box)
        bar.pack(fill="x", pady=(px(4), px(8)))
        for count in KIND_PERIODS:
            ttk.Button(
                bar, text=f"{count} дн.", width=0,
                style="Accent.TButton" if count == self.kind_days
                else "TButton",
                command=lambda n=count: self.show_kinds(n)).pack(
                    side="left", padx=(0, px(8)))
        found = overview.kind_totals(self.store, self.kind_days)
        total = sum(size for _, size in found)
        chart = TopChart(box, self.theme, 250)
        chart.title = f"Всего {core.human(total)}"
        chart.pack(fill="both", expand=True)
        chart.show([(f"{100 * size / total:.0f}% · {name}", size)
                    for name, size in found])

    # ----- who is connected now ------------------------------------------------
    def show_online(self):
        if self.online_window and self.online_window.winfo_exists():
            self.raise_window(self.online_window)
            return
        px, c = self.theme.px, self.theme.c
        window, box = self.tool_window("Кто сейчас в сети", 700, 480)
        self.online_window = window
        ttk.Label(box, style="Muted.TLabel", text=(
            "Открытые соединения по программам. Содержимое не читается.")).pack(
                anchor="w", pady=(0, px(8)))
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        ttk.Button(bar, text="Обновить", command=self.load_online).pack(
            side="left")
        ttk.Button(bar, text="Копировать", command=lambda: self.copy_widget(
            self.online_text)).pack(side="left", padx=px(8))
        ttk.Button(bar, text="Имена серверов",
                   command=lambda: self.load_online(True)).pack(side="left")
        self.online_text = tk.Text(
            box, wrap="word", font=(self.theme.mono, 10), background=c["card"],
            foreground=c["text"], relief="flat", highlightthickness=0,
            padx=px(10), pady=px(8))
        self.online_text.pack(fill="both", expand=True)
        self.load_online()

    def show_online_lines(self, window, lines):
        if window is not self.online_window or not window.winfo_exists():
            return  # closed or replaced while netstat was running
        self.online_text.config(state="normal")
        self.online_text.delete("1.0", "end")
        self.online_text.insert("end", "\n".join(lines))
        self.online_text.config(state="disabled")

    def load_online(self, with_names=False):
        window = self.online_window
        self.show_online_lines(window, ["Читаю…"])

        def program(pid):
            path = winnet.process_path(pid)
            if path:
                return core.printable(os.path.basename(path).lower())
            return "system" if pid == 4 else core.UNKNOWN

        def work():
            try:
                rows = overview.online_programs(winnet.connections(), program)
                names = overview.server_names(
                    [h for row in rows for h in row[2][:4]],
                    lambda h: socket.gethostbyaddr(h)[0]) if with_names else {}
                lines = overview.online_lines(rows, names) or [
                    "Открытых соединений нет."]
            except (OSError, AttributeError, subprocess.SubprocessError) as e:
                lines = [f"Не удалось прочитать: {e}"]
            self.jobs.put(lambda: self.show_online_lines(window, lines))

        threading.Thread(target=work, daemon=True).start()

    # ----- digest of yesterday -------------------------------------------------
    def digest_step(self):
        """Once a day, at the first start or right after midnight."""
        data = self.store.data
        # Not marked while quiet: with quiet hours over midnight the digest
        # would be lost in the journal every single day.
        if (not data.get("daily_digest") or data.get("digest_day") == core.today()
                or self.quiet_now()):
            return
        data["digest_day"] = core.today()
        self.save()
        text = overview.digest(self.store)
        if text:
            self.alert("Итоги вчерашнего дня", text)

    def toggle_digest(self):
        data = self.store.data
        data["daily_digest"] = not data.get("daily_digest")
        data.pop("digest_day", None)  # shown at once after switching on
        self.save()

    # ----- removal of history ----------------------------------------------------
    def forget_statistics(self, name=None):
        name = name or self.selected()
        if not name or not messagebox.askyesno(
                "Удалить статистику", f"Удалить весь записанный трафик "
                f"{name}?\n\nОн перестанет учитываться в итогах и лимитах. "
                "Блокировки, лимиты и пометки останутся."):
            return
        recorded = self.store.month_recorded()
        overview.forget_program(self.store.data, name)
        self.store.keep_operator_figure(recorded)
        self.session_apps.pop(name, None)
        self.recent.forget(name)
        self.forget_running(name)
        self.log_event(f"Удалена статистика: {name}")
        self.refresh()

    def clear_statistics(self):
        if not messagebox.askyesno(
                "Очистить историю", "Удалить всю историю трафика за все дни?"
                "\n\nРасход за день и месяц начнётся с нуля. Отменить нельзя; "
                "сохранить копию можно через «Экспорт в CSV».\nЛимиты, "
                "блокировки и настройки останутся.", icon="warning"):
            return
        overview.clear_history(self.store.data)
        self.picked_day = None
        self.recent.forget()
        self.forget_running()
        self.reset_session()
        self.log_event("История трафика очищена")
        self.refresh()
        self.refresh_history()

    # ----- copy of a text field ----------------------------------------------------
    def copy_widget(self, widget):
        text = widget.get("1.0", "end").strip()
        if text:
            self.root.clipboard_clear()
            self.root.clipboard_append(text)
