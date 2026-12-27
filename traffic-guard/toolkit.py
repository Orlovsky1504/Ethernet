"""Added in 1.15: a layout that fits small screens, a window with all rules,
records of the history, adding a program from its file, a search of its name,
traffic of the local network left out and a daily check for a new version."""
import datetime
import os
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import core
import tools
import update
import winnet
from widgets import HoursChart

CHART_FROM = 620   # window height in unscaled pixels that has room for the graph
CARDS_FROM = 520   # and for the cards


# ----- logic without a window ----------------------------------------------

def rules_of(data, name):
    """Everything the user has set up for one program, as short texts."""
    found = []
    if name in data.get("allow", {}):
        found.append("временный доступ")
    if name in data.get("pause", {}):
        found.append("пауза")
    elif name in data["blocked"]:
        found.append("заблокирована")
    rule = data["limits"].get(name)
    if rule:
        found.append(f"лимит {core.limit_size(rule['mb'])}"
                     + (" с блокировкой" if rule["block"] else ""))
    mb = data.get("app_period_limits", {}).get(name)
    if mb:
        found.append(f"лимит за период {core.limit_size(mb)}")
    window = data.get("schedules", {}).get(name)
    if window:
        days = tools.days_text(data.get("schedule_days", {}).get(name))
        found.append(f"расписание {tools.range_text(window)} {days}".rstrip())
    priority = data.get("priority")
    if priority and priority["name"] == name:
        found.append("приоритет сети")
    mark = data.get("auto_rules", {}).get(name)
    if mark:
        found.append("авто: фоновая" if mark == "bg" else "авто: не трогать")
    if name in data.get("later", {}):
        found.append("отложенная пауза")
    cap = data.get("upload_caps", {}).get(name)
    if cap:
        found.append(f"отдача не выше {cap} КБ/с")
    for key, text in (("pinned", "закреплена"),
                      ("watched_apps", "сообщать о выходе в сеть"),
                      ("hidden", "скрыта")):
        if name in data.get(key, {}):
            found.append(text)
    note = data.get("notes", {}).get(name)
    if note:
        found.append(f"пометка: {note}")
    return found


def ruled_programs(data):
    """[(program, [rules])] of all programs that have any, by name."""
    names = set(data["blocked"]) | set(data["limits"])
    for key in ("allow", "pause", "schedules", "auto_rules", "pinned",
                "watched_apps", "hidden", "notes", "upload_caps",
                "later", "app_period_limits"):
        names.update(data.get(key, {}))
    if data.get("priority"):
        names.add(data["priority"]["name"])
    return [(n, rules) for n in sorted(names) if (rules := rules_of(data, n))]


def records(store, day=None):
    """Lines about the whole stored history; [] while there is nothing."""
    day = day or core.today()
    sizes, peak_app, totals = {}, None, {}
    for date, apps in store.data["days"].items():
        if date > day:
            continue
        for name, pair in apps.items():
            size = sum(pair)
            sizes[date] = sizes.get(date, 0) + size
            sent, received = totals.get(name, (0, 0))
            totals[name] = (sent + pair[0], received + pair[1])
            if size and (not peak_app or size > peak_app[0]):
                peak_app = size, date, name
    sizes = {d: s for d, s in sizes.items() if s}
    if not sizes:
        return []

    def short(date):
        return f"{date[8:]}.{date[5:7]}"

    total = sum(sizes.values())
    biggest = max(sizes, key=lambda d: (sizes[d], d))
    hungry = max(totals, key=lambda n: (sum(totals[n]), n))
    sender = max(totals, key=lambda n: (totals[n][0], n))
    lines = [
        f"Дней с трафиком: {len(sizes)}, всего {core.human(total)}",
        f"Самый большой день: {short(biggest)} — {core.human(sizes[biggest])}",
        f"Рекорд программы за день: {peak_app[2]} — "
        f"{core.human(peak_app[0])} ({short(peak_app[1])})",
        f"Больше всех за всё время: {hungry} — "
        f"{core.human(sum(totals[hungry]))}",
        f"Больше всех отдала: {sender} — {core.human(totals[sender][0])}"]
    quiet = [d for d in sizes if d != day]
    if quiet:
        small = min(quiet, key=lambda d: (sizes[d], d))
        lines.append(f"Самый тихий день: {short(small)} — "
                     f"{core.human(sizes[small])}")
    return lines


def hour_averages(store, day=None):
    """24 average totals by hour of the day, over finished days."""
    day = day or core.today()
    rows = [hours for date, hours in store.data.get("hours", {}).items()
            if date < day and any(hours)]
    return [sum(column) // len(rows) for column in zip(*rows)] if rows else [0] * 24


# ----- the window ------------------------------------------------------------

class Toolkit:
    """Part of App."""

    rules_window = records_window = None
    layout_shown = None

    def init_toolkit(self):
        self.rules_window = self.records_window = None
        self.layout_shown = None
        self.monitor.skip_lan = bool(self.store.data.get("skip_lan"))

    def raise_window(self, window):
        """Also when the window was minimized: lift() alone leaves it there."""
        window.deiconify()
        window.lift()
        window.focus_set()

    # ----- a layout that fits -------------------------------------------------
    def bind_layout(self):
        def resized(event):
            if event.widget is self.root:
                self.fit_layout()

        self.root.bind("<Configure>", resized, add="+")
        self.root.bind("<Map>", resized, add="+")

    def fit_layout(self, height=None):
        """Small screens and large scaling: the graph and then the cards give
        their place to the table. height: unscaled pixels, the window's own
        if not given."""
        if height is None:
            if self.root.winfo_ismapped() and self.root.winfo_height() > 1:
                height = self.root.winfo_height() / self.theme.scale
            elif self.layout_shown is None:
                # Not on the screen (yet): its height says nothing. Everything
                # is placed and fitted when the window appears.
                height = CHART_FROM
            else:
                return
        compact = bool(self.store.data.get("compact"))
        wanted = (not compact and height >= CARDS_FROM,
                  not compact and height >= CHART_FROM)
        if wanted == self.layout_shown:
            return
        self.layout_shown = cards, chart = wanted
        px = self.theme.px
        for widget in (self.cards_row, self.speed_chart, self.summary_line):
            widget.pack_forget()
        if cards:
            self.cards_row.pack(fill="x", before=self.search_bar)
        else:
            self.summary_line.pack(anchor="w", pady=(0, px(4)),
                                   before=self.search_bar)
        if chart:
            self.speed_chart.pack(fill="x", pady=px(6), before=self.search_bar)

    def fill_summary_line(self, down, up):
        """What the cards say, in one line, while they are not shown."""
        sent, received = self.store.totals()
        text = (f"Сегодня ↓ {core.human(received)} ↑ {core.human(sent)}   ·   "
                f"сейчас {self.rate(down + up)}   ·   "
                f"за месяц {core.human(self.store.month_used())}")
        quota = self.store.month_quota() * 1024 * 1024
        if quota:
            text += f" из {core.human(quota)}"
        self.summary_line.config(text=text)

    # ----- local network --------------------------------------------------------
    def toggle_lan(self):
        data = self.store.data
        data["skip_lan"] = not data.get("skip_lan")
        self.monitor.skip_lan = data["skip_lan"]
        self.save()
        self.log_event("Локальная сеть " + ("больше не учитывается"
                       if data["skip_lan"] else "снова учитывается"))

    # ----- a program that was not online yet ----------------------------------
    def add_program(self, path):
        """Make a program known by its file, so that it can be blocked or
        limited before it goes online. Returns (name, None) or (None, error)."""
        path = os.path.normpath(path)  # netsh rejects the slashes of Tk
        name = core.printable(os.path.basename(path).lower())
        if not name.endswith(".exe") or not os.path.isfile(path):
            return None, "Нужен файл программы (.exe)."
        if name in core.PROTECTED:
            return None, f"{name} — часть Windows, ей правила не нужны."
        self.used(name, path)
        self.known_programs.add(name)  # not "new": the user chose it
        self.store.data.setdefault("pinned", {})[name] = True
        self.save()
        return name, None

    def ask_program(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Выберите программу",
            filetypes=[("Программы", "*.exe")])
        if not path:
            return
        name, error = self.add_program(path)
        if error:
            messagebox.showerror("Добавить программу", error)
        else:
            self.reveal(name)

    def reveal(self, name):
        """Select the program in the table, whatever view is chosen."""
        self.show_page("traffic")
        self.set_filter("all")
        self.active_only.set(False)
        self.set_view("today")
        self.search.set(name)  # refreshes the table
        if self.tree.exists(name):
            self.tree.selection_set(name)
            self.tree.see(name)
        self.update_actions()

    # ----- all rules in one window ---------------------------------------------
    def show_rules(self):
        if self.rules_window and self.rules_window.winfo_exists():
            self.fill_rules()
            self.raise_window(self.rules_window)
            return
        px = self.theme.px
        self.rules_window, box = self.tool_window("Мои правила", 760, 440)
        ttk.Label(box, style="Muted.TLabel", text=(
            "Всё, что настроено для программ. Двойной щелчок — показать в "
            "таблице.")).pack(anchor="w", pady=(0, px(8)))
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        ttk.Button(bar, text="Добавить программу…",
                   command=self.ask_program).pack(side="left")
        ttk.Button(bar, text="Снять все правила программы",
                   command=self.drop_chosen_rules).pack(side="left", padx=px(8))
        ttk.Button(bar, text="Копировать", command=self.copy_rules).pack(
            side="left")
        table = self.rules_tree = ttk.Treeview(
            box, show="headings", columns=("app", "rules"), selectmode="browse")
        table.heading("app", text="Программа", anchor="w")
        table.heading("rules", text="Правила", anchor="w")
        table.column("app", width=px(200), stretch=False)
        table.column("rules", width=px(500))
        table.pack(fill="both", expand=True)
        table.bind("<Double-1>", lambda _: self.reveal_chosen_rule())
        table.bind("<Return>", lambda _: self.reveal_chosen_rule())
        self.fill_rules()

    def fill_rules(self):
        if not (self.rules_window and self.rules_window.winfo_exists()):
            return
        table = self.rules_tree
        rows = {name: ", ".join(rules)
                for name, rules in ruled_programs(self.store.data)}
        for item in table.get_children():
            if item not in rows:
                table.delete(item)
        for position, (name, text) in enumerate(rows.items()):
            if not table.exists(name):
                table.insert("", position, iid=name)
            table.item(name, values=(name, text))

    def reveal_chosen_rule(self):
        chosen = self.rules_tree.selection()
        if chosen:
            self.reveal(chosen[0])
            self.raise_window(self.root)

    def copy_rules(self):
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(
            f"{name}: {', '.join(rules)}"
            for name, rules in ruled_programs(self.store.data)))

    def drop_chosen_rules(self):
        chosen = self.rules_tree.selection()
        if not chosen:
            messagebox.showinfo("Мои правила", "Сначала выберите программу.",
                                parent=self.rules_window)
            return
        name = chosen[0]
        if not messagebox.askyesno(
                "Мои правила", f"Снять все правила {name}?\n\nОна получит "
                "доступ в сеть, лимит, расписание и пометка будут удалены.",
                parent=self.rules_window):
            return
        error = self.drop_rules(name)
        self.refresh()
        self.fill_rules()
        if error:
            messagebox.showerror("Не удалось разблокировать", error,
                                 parent=self.rules_window)

    def drop_rules(self, name):
        """Remove everything set up for a program. Returns an error text of
        the firewall or None; a rule that stays keeps the program listed."""
        data = self.store.data
        if self.is_priority(name):
            self.clear_priority()
        data.get("allow", {}).pop(name, None)
        self.drop_retry(name)
        self.after_actions.pop(name, None)
        self.awaited.pop(name, None)
        self.set_schedule(name, None)
        self.apply_limit(name, 0, False)
        if name in data.get("upload_caps", {}):
            self.set_cap(name, 0)
        error = self.unblock(name) if name in data["blocked"] else None
        for key in ("auto_rules", "pinned", "watched_apps", "hidden", "notes",
                    "later"):
            data.get(key, {}).pop(name, None)
        self.auto_skipped.discard(name)
        self.log_event(f"Сняты все правила: {name}")
        return error

    # ----- records ---------------------------------------------------------------
    def show_records(self):
        if self.records_window and self.records_window.winfo_exists():
            self.records_window.destroy()
        px = self.theme.px
        self.records_window, box = self.tool_window("Рекорды", 620, 440)
        lines = records(self.store) or ["Пока нечего показать."]
        ttk.Label(box, justify="left", text="\n".join(lines)).pack(
            anchor="w", pady=(px(4), px(10)))
        chart = HoursChart(box, self.theme, 170)
        chart.title = "В среднем по часам суток (без сегодня)"
        chart.pack(fill="both", expand=True)
        chart.show(hour_averages(self.store))

    # ----- outside of the program ------------------------------------------------
    def search_program(self, name):
        try:
            winnet.search_web(f"{name} что это за программа")
        except (OSError, AttributeError) as error:
            messagebox.showerror("Не удалось открыть", str(error))

    def open_data_folder(self):
        try:
            os.startfile(os.path.dirname(os.path.abspath(self.store.path)))
        except (OSError, AttributeError) as error:
            messagebox.showerror("Не удалось открыть папку", str(error))

    def toggle_auto_update(self):
        data = self.store.data
        data["auto_update"] = not data.get("auto_update")
        data.pop("update_day", None)  # asked at once after switching on
        self.save()

    def update_step(self):
        """Once a day, only if switched on. Silent unless there is news."""
        data = self.store.data
        if not data.get("auto_update") or data.get("update_day") == core.today():
            return
        data["update_day"] = core.today()
        self.save()

        def work():
            try:
                found = update.newer()
            except Exception:  # no network is no news; asked again tomorrow
                return
            if found:
                self.jobs.put(lambda: self.alert(
                    "Вышло обновление", f"TrafficGuard {found[0]}. Нажмите "
                    "«↻ Обновления», чтобы открыть страницу загрузки."))

        threading.Thread(target=work, daemon=True).start()

    # ----- menus -------------------------------------------------------------------
    def add_toolkit_menu(self, menu, name):
        menu.add_command(
            label="Что это за программа? (поиск)",
            command=lambda: self.search_program(name),
            state="disabled" if name == core.UNKNOWN else "normal")

    def add_toolkit_settings(self, menu):
        data = self.store.data
        menu.add_command(label="Лимит на день…", command=self.total_limit)
        menu.add_command(label="Лимит на месяц…", command=self.month_limit)
        for key, label, command in (
                ("skip_lan", "Не считать локальную сеть", self.toggle_lan),
                ("auto_update", "Проверять обновления раз в день",
                 self.toggle_auto_update)):
            mark = "✓ " if data.get(key) else "    "
            menu.add_command(label=mark + label, command=command)
        if self.theme.dense:  # no room for these on the side panel
            for key, label, command in (
                    ("notify_new", "Сообщать о новых программах",
                     self.toggle_notify),
                    ("autostart", "Автозапуск", self.toggle_autostart)):
                mark = "✓ " if data.get(key) else "    "
                menu.add_command(label=mark + label, command=command)
        menu.add_command(label="Открыть папку данных",
                         command=self.open_data_folder)
