"""Window tools added in 1.46; the logic is in spark.py."""
import collections
import datetime
import json
import os
import subprocess
import sys
import time
import tkinter as tk
import types
from tkinter import messagebox, simpledialog, ttk

import core
import spark
import tools
import winnet

LIVE = "Живой график программы"
PEAKS = "Пики скорости за сеанс"
PASSWORD = "Надёжный пароль"


class Spark:
    """Part of App; comes first among its bases."""

    live_window = peaks_window = password_window = None
    live_name = None

    def init_spark(self):
        self.live_window = self.peaks_window = self.password_window = None
        self.live_name, self.live_samples = None, collections.deque()
        self.session_peaks = {}
        self.limit_known = set(self.paths)
        self.report_retry = 0.0

    def spark_step(self, elapsed):
        moment = time.time()
        for name, (sent, received) in self.own_flows().items():
            spark.peak(self.session_peaks, name,
                       (sent + received) / elapsed, moment)
        self.draw_live(elapsed)
        self.new_limit_step()
        self.weekly_report_step()

    # ----- a limit for programs that appear --------------------------------
    def new_limit_step(self):
        data = self.store.data
        new = spark.new_programs(self.paths, self.limit_known,
                                 data["days"], core.today())
        self.limit_known.update(self.paths)
        rule = data.get("new_limit")
        if not rule:
            return
        for name in new:
            if name in data["limits"] or name in data["blocked"]:
                continue
            if sys.executable in self.paths.get(name, []):
                continue  # never TrafficGuard itself
            self.apply_limit(name, rule["mb"], rule["block"])
            self.log_event(f"Новая программа {name}: лимит "
                           f"{core.limit_size(rule['mb'])} в день")

    def ask_new_limit(self):
        title = "Лимит для новых программ"
        rule = self.store.data.get("new_limit", {})
        mb = self.ask_mb(
            title, "Дневной лимит, который получит каждая программа, впервые "
            "вышедшая в сеть (0 — выключить).", rule.get("mb", 0))
        if mb is None:
            return
        block = bool(mb) and messagebox.askyesno(
            title, "Закрывать программе сеть при превышении?\n"
            "(«Нет» — только предупредить)")
        self.set_new_limit(mb, block)

    def set_new_limit(self, mb, block):
        if mb > 0:
            self.store.data["new_limit"] = {"mb": mb, "block": block}
            self.log_event("Лимит для новых программ: "
                           + core.limit_size(mb))
        elif self.store.data.pop("new_limit", None):
            self.log_event("Лимит для новых программ выключен")
        self.save()

    # ----- the weekly report that writes itself ------------------------------
    def reports_folder(self):
        return os.path.join(os.path.dirname(self.store.path), "reports")

    def toggle_weekly_report(self):
        data = self.store.data
        data["weekly_report"] = not data.get("weekly_report")
        data.pop("weekly_report_done", None)
        self.report_retry = 0.0
        self.save()
        messagebox.showinfo(
            "Отчёт каждую неделю",
            ("Включено. Отчёт за прошлую неделю (HTML) будет появляться в "
             f"папке:\n{self.reports_folder()}") if data["weekly_report"]
            else "Выключено. Готовые отчёты остались на месте.")

    def weekly_report_step(self):
        data = self.store.data
        if not data.get("weekly_report") or time.monotonic() < self.report_retry:
            return
        first, last = spark.last_week(core.today())
        if data.get("weekly_report_done") == first:
            return
        if not any(first <= day <= last for day in data["days"]):
            return  # nothing was counted that week
        folder = self.reports_folder()
        try:
            os.makedirs(folder, exist_ok=True)
            with open(os.path.join(folder, f"week-{first}.html"), "w",
                      encoding="utf-8", errors="replace") as f:
                f.write(tools.report_html(self.store, 7, last))
        except OSError:
            self.report_retry = time.monotonic() + 600
            return
        data["weekly_report_done"] = first
        self.log_event(f"Готов отчёт за неделю с {first}")
        self.save()

    def open_reports(self):
        folder = self.reports_folder()
        try:
            os.makedirs(folder, exist_ok=True)
            winnet.open_page(folder)
        except (OSError, AttributeError, subprocess.SubprocessError) as error:
            messagebox.showerror("Отчёты", str(error))

    # ----- one program ---------------------------------------------------
    def chosen_program(self):
        """The row of the table, or None after saying that one is needed."""
        name = self.selected()
        return None if name == core.UNKNOWN else name

    # ----- the live graph of one program ---------------------------------------
    def show_live(self, name=None):
        name = name or self.chosen_program()
        if not name:
            return
        if self.live_window and self.live_window.winfo_exists():
            self.live_window.destroy()
        self.live_window, box = self.tool_window(f"{LIVE}: {name}", 620, 360)
        self.live_name = name
        self.live_samples = collections.deque(maxlen=spark.SAMPLES)
        self.live_title = ttk.Label(box, style="Muted.TLabel",
                                    text=f"{name}: жду первую секунду…")
        self.live_title.pack(anchor="w", pady=(0, self.theme.px(8)))
        self.live_canvas = tk.Canvas(
            box, background=self.theme.c["card"], highlightthickness=0,
            width=1, height=1)
        self.live_canvas.pack(fill="both", expand=True)
        self.live_canvas.bind("<Configure>", lambda _: self.paint_live())

    def draw_live(self, elapsed):
        if not (self.live_window and self.live_window.winfo_exists()):
            return
        sent, received = self.flows.get(self.live_name, (0, 0))
        self.live_samples.append((received / elapsed, sent / elapsed))
        self.paint_live()

    def paint_live(self):
        if not self.live_samples:
            return
        canvas, c = self.live_canvas, self.theme.c
        top = max(max(pair) for pair in self.live_samples) or 1
        down, up = self.live_samples[-1]
        self.live_title.config(text=(
            f"Приём {self.rate(down)} (зелёный), отдача {self.rate(up)}, "
            f"пик {self.rate(top)}"))
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        step = width / (spark.SAMPLES - 1)
        for side, color in ((0, c["accent"]), (1, c["up"])):
            points = []
            for age, pair in enumerate(reversed(self.live_samples)):
                points += [width - age * step,
                           height - 4 - (height - 12) * pair[side] / top]
            if len(points) >= 4:
                canvas.create_line(*points, fill=color, width=2)

    def rate(self, bytes_per_second):
        if self.store.data.get("speed_bits"):
            return f"{bytes_per_second * 8 / 1_000_000:.1f} Мбит/с"
        return f"{core.human(bytes_per_second)}/с"

    # ----- the fastest moments -----------------------------------------------
    def peak_lines(self):
        rows = spark.peak_rows(self.session_peaks)[:30]
        if not rows:
            return ["Пока никто ничего не передавал с запуска TrafficGuard."]
        return ["Самая быстрая секунда каждой программы с запуска:", ""] + [
            f"{time.strftime('%H:%M:%S', time.localtime(moment))}  "
            f"{self.rate(value):>14}  {name}"
            for name, value, moment in rows]

    def show_peaks(self):
        self.text_window(PEAKS, self.peak_lines())

    # ----- passwords -----------------------------------------------------------
    def show_passwords(self):
        if self.password_window and self.password_window.winfo_exists():
            self.password_window.destroy()
        self.password_window, box = self.tool_window(PASSWORD, 560, 380)
        px, c = self.theme.px, self.theme.c
        ttk.Label(box, style="Muted.TLabel", justify="left",
                  wraplength=px(500), text=(
                      "Для Wi-Fi и роутера. Пароли создаются на этом "
                      "компьютере и нигде не сохраняются.")).pack(anchor="w")
        self.craft_bar(
            box, ("Копировать выбранный", self.copy_password),
            ("Другие", self.fill_passwords),
            ("Проверить свой…", self.check_password))
        self.password_list = tk.Listbox(
            box, font=(self.theme.mono, 12), background=c["card"],
            foreground=c["text"], selectbackground=c["select"],
            selectforeground=c["text"], relief="flat", highlightthickness=0,
            activestyle="none", exportselection=False, height=6)
        self.password_list.pack(fill="both", expand=True, pady=(px(8), 0))
        self.password_list.bind("<Double-1>", lambda _: self.copy_password())
        self.fill_passwords()

    def fill_passwords(self):
        self.password_list.delete(0, "end")
        for length in (12, 14, 16, 16, 20, 24):
            self.password_list.insert("end", spark.password(length))
        self.password_list.selection_set(2)

    def copy_password(self):
        chosen = self.password_list.curselection()
        if chosen:
            self.copy_text(self.password_list.get(chosen[0]))
            self.say("Пароль скопирован в буфер обмена.")

    def check_password(self):
        title = "Проверка пароля"
        text = simpledialog.askstring(
            title, "Пароль (никуда не отправляется и не сохраняется):",
            show="•", parent=self.password_window or self.root)
        if text is None:
            return
        bits, verdict, advice = spark.strength(text)
        messagebox.showinfo(title, "\n".join(
            [f"Оценка: {verdict} (около {bits} бит)."] + advice))

    # ----- history from the daily copy -------------------------------------
    def restore_history(self):
        title = "Вернуть историю из копии"
        path = self.store.path + ".bak"
        try:
            made = datetime.datetime.fromtimestamp(os.path.getmtime(path))
            with open(path, encoding="utf-8-sig") as f:
                loaded = json.load(f)
            if not isinstance(loaded, dict):
                raise ValueError("не тот вид файла")
            backup = core.clean_state(loaded)
        except (OSError, OverflowError, ValueError, RecursionError) as error:
            messagebox.showinfo(title, f"Копии пока нет или она не читается.\n"
                                       f"{error}")
            return
        if not messagebox.askyesno(title, (
                f"Копия сделана {made:%d.%m.%Y в %H:%M}.\n\nВернуть из неё "
                "трафик, которого сейчас не хватает (например, после очистки "
                "истории)? Лимиты и блокировки не изменятся.")):
            return
        data = self.store.data
        recorded = self.store.month_recorded()
        added, days = spark.merge_history(data, core.showable(backup))
        self.store.keep_operator_figure(recorded)
        self.save()
        self.refresh()
        messagebox.showinfo(title, f"Возвращено {core.human(added)} за дней: "
                                   f"{days}." if added else
                                   "В копии нет ничего сверх того, что есть.")

    # ----- the menu of a program from the keyboard -------------------------
    def build_traffic(self, frame):
        super().build_traffic(frame)
        for key in ("<Shift-F10>", "<App>" if os.name == "nt" else "<Menu>"):
            self.tree.bind(key, lambda _: self.keyboard_menu())

    def keyboard_menu(self):
        """The right click menu at the chosen row."""
        chosen = self.tree.selection()
        if not chosen:
            return "break"
        self.tree.see(chosen[0])
        box = self.tree.bbox(chosen[0])
        if box:
            x, y = box[0] + box[2] // 3, box[1] + box[3] // 2
            self.context_menu(types.SimpleNamespace(
                x=x, y=y, x_root=self.tree.winfo_rootx() + x,
                y_root=self.tree.winfo_rooty() + y))
        return "break"

    # ----- menus and the search among all functions ------------------------
    def spark_functions(self):
        data = self.store.data

        def mark(key):
            return "✓ " if data.get(key) else ""

        return [
            (f"{LIVE}: выбранной", self.show_live),
            (PEAKS + ": кто разгонялся сильнее всех", self.show_peaks),
            (mark("new_limit") + "Лимит для новых программ…",
             self.ask_new_limit),
            (mark("weekly_report") + "Отчёт за неделю сам в папку",
             self.toggle_weekly_report),
            ("Открыть папку недельных отчётов", self.open_reports),
            (PASSWORD + " для Wi-Fi и роутера", self.show_passwords),
            ("Вернуть историю из дневной копии…", self.restore_history)]

    def functions(self):
        return super().functions() + self.spark_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Программы, отчёты и пароли")
        for title, command in self.spark_functions():
            inner.add_command(label=title, command=command)

    def add_allow_menu(self, menu, name):
        """The menu of a program in the table."""
        super().add_allow_menu(menu, name)
        if name == core.UNKNOWN:
            return
        menu.add_command(label="Живой график скорости",
                         command=lambda: self.show_live(name))
