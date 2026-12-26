"""Windows added in 1.16: totals by month, growth over a week, speed against
the tariff, the report for the provider, a pause for a whole category and a
warning about a heavy download."""
import collections
import os
import sys
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import analysis
import core
import insight
import overview
from widgets import TopChart

DOWNLOAD_PERIOD = 600              # seconds in which the download is summed
DOWNLOAD_HEAVY = 1024 ** 3         # bytes of one program in that period
DOWNLOAD_QUIET = 3600              # no second warning about it for so long
CATEGORIES = (core.CLOUD, core.GAMES, core.TORRENT, core.UPDATER)
MAX_TARIFF = 100_000               # Mbit/s


class Insights:
    """Part of App."""

    growth_window = months_window = speeds_window = provider_window = None

    def init_insights(self):
        self.close_insights()
        self.downloads = collections.deque()  # (time, {program: bytes})
        self.download_alerted = {}            # name -> time of the warning

    def close_insights(self):
        self.growth_window = self.months_window = None
        self.speeds_window = self.provider_window = None

    def _fresh_window(self, window, title, width, height):
        if window and window.winfo_exists():
            window.destroy()
        return self.tool_window(title, width, height)

    def text_field(self, box, c):
        px = self.theme.px
        field = tk.Text(box, wrap="word", font=(self.theme.mono, 10),
                        background=c["card"], foreground=c["text"],
                        relief="flat", highlightthickness=0,
                        padx=px(10), pady=px(8))
        field.pack(fill="both", expand=True)
        return field

    # ----- totals by month ----------------------------------------------------
    def show_months(self):
        px = self.theme.px
        self.months_window, box = self._fresh_window(
            self.months_window, "По месяцам", 620, 460)
        found = analysis.months(self.store.data)
        total = sum(s + r for _, s, r in found)
        ttk.Label(box, style="Muted.TLabel", wraplength=px(580), text=(
            "Итоги календарных месяцев. Сохраняются и после того, как "
            "отдельные дни удалены из истории.")).pack(
                anchor="w", pady=(0, px(8)))
        chart = TopChart(box, self.theme, 300)
        chart.title = f"Всего {core.human(total)}"
        chart.pack(fill="both", expand=True)
        chart.show([(analysis.month_title(m), s + r)
                    for m, s, r in reversed(found)])

    # ----- what has grown -----------------------------------------------------
    def show_growth(self):
        px = self.theme.px
        self.growth_window, box = self._fresh_window(
            self.growth_window, "Что выросло", 700, 460)
        rows = analysis.growth(self.store)
        ttk.Label(box, style="Muted.TLabel", wraplength=px(660), text=(
            "Последние 7 полных дней против 7 дней до них. Двойной щелчок — "
            "показать программу в таблице.")).pack(anchor="w", pady=(0, px(8)))
        if not rows:
            ttk.Label(box, text=(
                "Пока не с чем сравнить: нужна запись за прошлую неделю."
                if rows is None else "Изменений нет.")).pack(anchor="w")
            return
        table = self.growth_tree = ttk.Treeview(
            box, show="headings", selectmode="browse",
            columns=("app", "before", "now", "change"))
        for key, title, width in (("app", "Программа", 220),
                                  ("before", "До этого", 120),
                                  ("now", "За 7 дней", 130),
                                  ("change", "Изменение", 170)):
            anchor = "w" if key == "app" else "e"
            table.heading(key, text=title, anchor=anchor)
            table.column(key, width=px(width), anchor=anchor)
        for name, before, now in rows:
            table.insert("", "end", iid=name, values=(
                name, core.human(before), core.human(now),
                analysis.change_text(before, now)))
        table.pack(fill="both", expand=True)

        def reveal(_):
            if table.selection():
                self.reveal(table.selection()[0])
                self.raise_window(self.root)

        table.bind("<Double-1>", reveal)
        table.bind("<Return>", reveal)

    # ----- speed and tariff ---------------------------------------------------
    def tariff_line(self, mbit):
        """A sentence after a speed test, or ""."""
        share = analysis.share_of_tariff(mbit, self.store.data.get("tariff_mbit"))
        return f"Это {share} ({self.store.data['tariff_mbit']:g} Мбит/с)." \
            if share else ""

    def set_tariff(self, text):
        """Mbit/s as typed; empty or 0 removes. False if not understood."""
        value = insight.parse_number(text)
        if value is not None and value <= MAX_TARIFF:
            self.store.data["tariff_mbit"] = value
        elif (text or "").strip() in ("", "0"):
            self.store.data.pop("tariff_mbit", None)
        else:
            return False
        self.save()
        return True

    def ask_tariff(self):
        now = self.store.data.get("tariff_mbit")
        text = simpledialog.askstring(
            "Тариф", "Какая скорость обещана по тарифу, Мбит/с?\n"
            "Пусто или 0 — не сравнивать.", parent=self.root,
            initialvalue=f"{now:g}" if now else "")
        if text is None:
            return
        if not self.set_tariff(text):
            messagebox.showerror("Тариф", "Не понял скорость. Пример: 100")
            return
        now = self.store.data.get("tariff_mbit")
        self.say(f"Скорость по тарифу: {now:g} Мбит/с." if now
                 else "Сравнение с тарифом выключено.")

    def show_speed_graph(self):
        px = self.theme.px
        self.speeds_window, box = self._fresh_window(
            self.speeds_window, "График замеров", 640, 520)
        data = self.store.data
        tariff = data.get("tariff_mbit")
        for key, title in (("speed_tests", "Загрузка"),
                           ("upload_tests", "Отдача")):
            rows = analysis.speed_rows(data, key)
            if tariff and rows and key == "speed_tests":
                title += f" · тариф {tariff:g} Мбит/с"
                rows = [("Тариф", tariff)] + rows
            chart = TopChart(box, self.theme, 200)
            chart.title = title
            chart.value_text = lambda mbit: f"{mbit:.1f} Мбит/с"
            chart.pack(fill="both", expand=True, pady=(0, px(8)))
            chart.show(rows)

    # ----- report for the provider --------------------------------------------
    def show_provider_report(self):
        px, c = self.theme.px, self.theme.c
        self.provider_window, box = self._fresh_window(
            self.provider_window, "Отчёт для провайдера", 680, 500)
        text = analysis.provider_report(self.store.data)
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        ttk.Button(bar, text="Копировать", command=lambda: self.copy_widget(
            self.provider_text)).pack(side="left")
        ttk.Button(bar, text="Сохранить…", command=lambda: self.save_text(
            "Отчёт для провайдера", ".txt",
            f"trafficguard-connection-{core.today()}.txt", text + "\n")).pack(
                side="left", padx=px(8))
        self.provider_text = self.text_field(box, c)
        self.provider_text.insert("end", text)
        self.provider_text.config(state="disabled")

    # ----- a whole category -----------------------------------------------------
    def category_apps(self, category):
        return [n for n in self.background_apps() if overview.kind(n) == category]

    def pause_category(self, category):
        names = self.category_apps(category)
        if not names:
            messagebox.showinfo(
                "Пауза категории", "Программ этой категории с открытой сетью "
                "не замечено.")
            return
        self.pause_many(
            names, f"Пауза категории «{category}»",
            "Закрыть этим программам сеть на 1 час?")

    def add_category_menu(self, menu, name):
        category = overview.kind(name)
        if category in CATEGORIES:
            menu.add_command(
                label=f"Пауза на час всем: {category.lower()}",
                command=lambda: self.pause_category(category))

    # ----- heavy download -------------------------------------------------------
    def big_download_step(self, now=None):
        """Warn when one program has received a lot in a short time."""
        if not self.store.data.get("download_alert"):
            self.downloads.clear()
            return
        now = time.monotonic() if now is None else now
        got = {n: f[1] for n, f in self.flows.items() if f[1]}
        if got:
            self.downloads.append((now, got))
        while self.downloads and now - self.downloads[0][0] > DOWNLOAD_PERIOD:
            self.downloads.popleft()
        own = os.path.basename(sys.executable).lower()  # our speed test
        for name in got:
            if name in (own, core.UNKNOWN) or now - self.download_alerted.get(
                    name, float("-inf")) < DOWNLOAD_QUIET:
                continue
            total = sum(item.get(name, 0) for _, item in self.downloads)
            if total >= DOWNLOAD_HEAVY:
                self.download_alerted[name] = now
                self.alert("Большая загрузка", f"{name} скачал "
                           f"{core.human(total)} за последние "
                           f"{DOWNLOAD_PERIOD // 60} минут.")

    def toggle_download_alert(self):
        data = self.store.data
        data["download_alert"] = not data.get("download_alert")
        self.save()
