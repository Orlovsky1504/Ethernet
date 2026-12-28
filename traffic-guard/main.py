"""TrafficGuard: desktop traffic monitor and connection optimizer."""
import collections
import ctypes
import datetime
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import core
import insight
import layout
import speed
import update
import watch
import winnet
import wlan
from assist_ui import Assist
from atlas_ui import Atlas
from advice_ui import Advice
from auto import AutoLimit
from beacon_ui import Beacon
from bonus_ui import Bonus
from craft_ui import Craft
from care_ui import Care
from comfort import Comfort
from compass_ui import Compass
from daily_ui import Daily
from dashboard import Dashboard, ctrl_keys
from etw import TrafficMonitor
from extras import Extras
from features import Features
import finishing
from finishing_ui import Finishing
from game_ui import Game
from guard_ui import Guard
from mobile_ui import Mobile
import order
from order_ui import Order
from places_ui import Places
from handy import Handy
from helpers_ui import Helpers
from home_ui import Home
from insights_ui import Insights
from kit_ui import Kit
from more import More
from outlook_ui import Outlook
from plus import Plus
from polish import Polish
from priority import Priority
from pulse_ui import Pulse
from radar_ui import Radar
from shine_ui import Shine
from spark_ui import Spark
from smart_ui import Smart
from stars_ui import Stars
from theme import Theme
from toolbox_ui import Toolbox
from vista_ui import Vista
from wave_ui import Wave
from voyage_ui import Voyage
from toolkit import Toolkit
from transfer_ui import Transfers
from tray_ui import Tray
from widgets import (Card, DaysChart, HoursChart, MiniWindow, Notice,
                     SpeedChart, TopChart)

TARGETS = ("1.1.1.1", "8.8.8.8", "77.88.8.8")
PAUSES = ((15, "15 минут"), (60, "1 час"), (180, "3 часа"))
FREE_MINUTES = 60
DATA = os.path.join(os.environ.get("APPDATA", "."), "TrafficGuard", "state.json")


def duration(seconds):
    seconds = int(seconds)
    hours, minutes = seconds // 3600, seconds % 3600 // 60
    if hours:
        return f"{hours} ч {minutes} мин"
    return f"{minutes} мин {seconds % 60} с" if minutes else f"{seconds} с"


class App(Wave, Spark, Vista, Order, Transfers, Shine, Craft, Pulse, Stars, Tray, Compass, Beacon, Atlas, Finishing, Mobile, Places,
          Guard, Game, Voyage, Toolbox, AutoLimit, Priority, Extras, Features,
          Polish, More, Dashboard, Plus, Comfort, Handy, Toolkit, Insights, Daily, Assist, Smart,
          Bonus, Kit, Outlook, Radar, Advice, Home, Care, Helpers):
    route_group = "Скорость"  # the open tab of the connection page

    def __init__(self, root, data_path=DATA):
        self.root = root
        self.store = core.Store(data_path)
        self.store.data = core.showable(self.store.data)
        self.retry_unblock = 0.0
        self.retry_pause = {}    # name -> when to try to lift a pause again
        self.retry_block = {}    # name -> when to try a failed limit block again
        self.retry_paths = {}    # name -> when to try to cover a new path again
        # A block that failed before the last exit is still owed today.
        self.retry_block.update(
            (name, 0.0) for name, day in self.store.data.get("retry", {}).items()
            if day == core.today())
        self.store.data.pop("retry", None)
        if self.retry_block:
            self.store.data["retry"] = dict.fromkeys(self.retry_block, core.today())
        self.store.prune_paths()
        self.firewall_off = []
        self.firewall_checked = self.monitor_tried = float("-inf")
        self.watching = None     # stop event of the connection watcher
        self.outages = watch.Outages()
        self.mini = self.menu = self.notice = None
        self.pids = {}           # pid -> (name, time of lookup)
        self.paths = self.store.data.setdefault("paths", {})  # name -> exe paths
        self.speed = {}
        self.jobs = queue.Queue()
        self.busy = False
        self.last = self.saved = time.monotonic()
        self.monitor = TrafficMonitor()
        self.init_priority()
        self.init_auto()
        self.init_extras()
        self.init_features()
        self.init_polish()
        self.init_more()
        self.init_dashboard()
        self.init_plus()
        self.init_comfort()
        self.init_handy()
        self.init_toolkit()
        self.init_insights()
        self.init_toolbox()
        self.init_daily()
        self.init_assist()
        self.init_smart()
        self.init_helpers()
        self.init_home()
        self.init_radar()
        self.init_outlook()
        self.init_game()
        self.init_guard()
        self.init_places()
        self.init_mobile()
        self.init_finishing()
        self.init_atlas()
        self.init_beacon()
        self.init_compass()
        self.init_stars()
        self.init_pulse()
        self.init_craft()
        self.init_shine()
        self.init_transfers()
        self.init_order()
        self.init_vista()
        self.init_spark()
        self.init_wave()
        self.init_tray()
        root.report_callback_exception = self.report_error
        self.save_failed = False

        self.samples = collections.deque(maxlen=SpeedChart.LONGEST)
        self.log_lines = []
        self.page = "traffic"
        self.sort = ("today", True)  # column, descending
        self.history_days = 7
        self.after_id = None
        self.search = tk.StringVar(master=root)
        self.restore_view()
        self.search.trace_add("write", lambda *_: self.refresh())

        root.title(f"TrafficGuard {core.VERSION}")
        self.build()
        px = self.theme.px
        width = min(px(1120), root.winfo_screenwidth() - px(40))
        height = min(px(740), root.winfo_screenheight() - px(80))
        self.restore_window(width, height)
        self.apply_on_top()
        self.bind_layout()
        root.minsize(min(px(980), width), min(px(640), height))

        try:
            self.monitor.start()
        except OSError as error:
            messagebox.showerror("Мониторинг не запущен", str(error))
        if self.store.damaged_copy:
            messagebox.showwarning(
                "Файл данных повреждён", "Часть данных прочитать не удалось, "
                + ("взята дневная копия. " if self.store.restored
                   else "верные значения сохранены. ") + "Копия старого "
                f"файла: {self.store.damaged_copy}\nПроверьте правила TrafficGuard_* "
                "в брандмауэре Windows.")
        root.protocol("WM_DELETE_WINDOW", self.window_closed)
        # Cyrillic_a is the same key with the Russian layout.
        for key in ctrl_keys("f", "a"):
            root.bind(key, lambda _: self.focus_search())
        for number, page in enumerate(
                ("traffic", "history", "route", "games"), 1):
            root.bind(f"<Control-Key-{number}>",
                      lambda _, p=page: self.show_page(p))
        self.bind_hotkeys()
        if self.store.data.get("watch"):
            self.start_watch()
        if os.name == "nt" and self.store.data.get("autostart"):
            self.verify_autostart()
        self.start_tray()
        self.tick()

    # ----- window layout -----------------------------------------------
    def build(self):
        """(Re)create all widgets; also used to switch the theme."""
        self.close_more()
        self.close_dashboard()
        self.close_insights()
        tree = getattr(self, "tree", None)
        chosen = tree.selection() if tree and tree.winfo_exists() else ()
        for child in self.root.winfo_children():
            if child is not self.notice:  # an unread warning stays
                child.destroy()
        self.mini = self.menu = self.details = None
        self.hide_hint()
        self.theme = Theme(self.root, self.store.data.get("theme", "dark"),
                           self.store.data.get("zoom", 100))
        px = self.theme.px
        side = ttk.Frame(self.root, style="Side.TFrame", padding=px(12))
        side.pack(side="left", fill="y")
        dense = self.theme.dense
        if not dense:
            ttk.Label(side, text="TrafficGuard", style="Logo.TLabel").pack(
                anchor="w", pady=(px(4), px(18)), padx=px(4))
        # Packed first: a warning must not be the thing that does not fit.
        self.status = ttk.Label(side, style="Side.TLabel")
        self.status.pack(side="bottom", anchor="w", padx=px(4),
                         pady=px(2 if dense else 8))
        self.pages, self.nav = {}, {}
        body = ttk.Frame(self.root, padding=px(18))
        body.pack(side="left", fill="both", expand=True)
        for key, title, make in (("traffic", "Трафик", self.build_traffic),
                                 ("history", "История", self.build_history),
                                 ("route", "Подключение", self.build_route),
                                 ("games", "Игры", self.build_games)):
            self.nav[key] = ttk.Button(side, text=title, width=15,
                                       command=lambda k=key: self.show_page(k))
            self.nav[key].pack(fill="x", pady=px(1 if dense else 2))
            self.pages[key] = ttk.Frame(body)
            make(self.pages[key])
        find = None
        if not dense:  # on a small screen: Ctrl+P and the settings menu
            find = ttk.Button(side, style="Nav.TButton", text="⌕ Найти функцию",
                              command=self.show_palette)
            find.pack(fill="x", pady=px(2))
        for text, command in (("☰ Журнал", self.show_journal),
                              ("⚑ Правила", self.show_rules),
                              ("▤ Лимиты", self.show_limits),
                              ("◔ Период", self.show_budget),
                              ("◷ Замер", self.show_meter)):
            ttk.Button(side, style="Nav.TButton", text=text,
                       command=command).pack(fill="x", pady=px(1 if dense else 2))
        ttk.Button(side, style="Nav.TButton", command=self.toggle_theme,
                   text="☀ Светлая тема" if self.theme.name == "dark"
                   else "☾ Тёмная тема").pack(side="bottom", fill="x")
        self.autostart_button = ttk.Button(
            side, style="Nav.TButton", command=self.toggle_autostart)
        if not dense:
            self.autostart_button.pack(side="bottom", fill="x")
        self.update_autostart_button()
        ttk.Button(side, style="Nav.TButton", text="↻ Обновления",
                   command=self.check_update).pack(side="bottom", fill="x")
        ttk.Button(side, style="Nav.TButton", text="▣ Мини-окно",
                   command=self.show_mini).pack(side="bottom", fill="x")
        self.settings_button = ttk.Button(
            side, style="Nav.TButton", text="⇅ Настройки",
            command=self.settings_menu)
        self.settings_button.pack(side="bottom", fill="x")
        self.notify_button = ttk.Button(
            side, style="Nav.TButton", command=self.toggle_notify)
        if not dense:
            self.notify_button.pack(side="bottom", fill="x")
        self.update_notify_button()
        if find:
            side.bind("<Configure>",
                      lambda event: self.fit_side(side, find, event.height))
        if chosen:  # a change of the theme keeps the chosen program
            self.refresh()
            if self.tree.exists(chosen[0]):
                self.tree.selection_set(chosen[0])
        self.show_page(self.page)
        if os.name == "nt":
            try:
                self.root.update_idletasks()
                winnet.dark_title_bar(self.root.winfo_id(), self.theme.name == "dark")
            except (OSError, AttributeError):
                pass  # cosmetic only

    def fit_side(self, side, find, height):
        """In a low window the search button gives its place to the others
        (Ctrl+P stays): or the last button of the column would vanish."""
        own = find.winfo_reqheight() + 2 * self.theme.px(2)
        shown = bool(find.winfo_manager())
        fits = side.winfo_reqheight() + (0 if shown else own) <= height
        if shown and not fits:
            find.pack_forget()
        elif fits and not shown:
            find.pack(fill="x", pady=self.theme.px(2),
                      after=self.nav["games"])

    def show_page(self, key):
        self.page = key
        for name, frame in self.pages.items():
            frame.pack_forget()
            self.nav[name].config(
                style="Active.Nav.TButton" if name == key else "Nav.TButton")
        self.pages[key].pack(fill="both", expand=True)
        if key == "history":
            self.refresh_history()
        elif key == "games":
            self.update_game_page()

    def focus_search(self):
        self.show_page("traffic")
        self.search_entry.focus_set()

    def toggle_theme(self):
        # A theme chosen by hand wins over that of Windows.
        self.store.data.pop("theme_auto", None)
        self.store.data["theme"] = "light" if self.theme.name == "dark" else "dark"
        self.remember_ui()  # or the new table gets the widths of long ago
        self.save()
        self.build()
        self.refresh()

    def heading(self, frame, title, subtitle):
        ttk.Label(frame, text=title, style="Title.TLabel").pack(anchor="w")
        hint = ttk.Label(frame, text=subtitle, style="Muted.TLabel",
                         justify="left")
        hint.pack(anchor="w", fill="x", pady=(0, self.theme.px(12)))
        # A narrow window or large fonts wrap it instead of cutting it off.
        hint.bind("<Configure>", lambda event:
                  event.widget.config(wraplength=event.width))

    def build_traffic(self, frame):
        px = self.theme.px
        self.build_traffic_header(frame)
        cards = self.cards_row = ttk.Frame(frame)
        self.cards = {}
        for column, (key, title) in enumerate((
                ("down", "СКАЧАНО"), ("up", "ОТДАНО"), ("speed", "СЕЙЧАС"),
                ("limit", "ЛИМИТ НА ДЕНЬ"), ("month", "ЗА МЕСЯЦ"))):
            card = self.cards[key] = Card(cards, self.theme, title)
            card.grid(row=0, column=column, sticky="nsew",
                      padx=(0 if column == 0 else px(10), 0))
            cards.columnconfigure(column, weight=1, uniform="card")
        for key, command in (("limit", self.total_limit),
                             ("month", self.month_limit)):
            card = self.cards[key]
            for widget in (card, *card.winfo_children()):
                widget.bind("<Button-1>", lambda _, run=command: run())
                widget.configure(cursor="hand2")

        card = self.cards["speed"]
        for widget in (card, *card.winfo_children()):
            widget.bind("<Button-1>", lambda _: self.reset_session())
            widget.configure(cursor="hand2")

        self.speed_chart = SpeedChart(frame, self.theme, 76)
        self.speed_chart.rate = self.rate
        self.bind_speed_chart()
        self.summary_line = ttk.Label(frame, style="Muted.TLabel")

        bar = self.search_bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=(0, px(4)))
        self.layout_shown = None  # new widgets: nothing is placed yet
        self.fit_layout()
        ttk.Label(bar, text="Поиск", style="Muted.TLabel")
        self.search_entry = ttk.Entry(bar, textvariable=self.search, width=14)
        self.search_entry.bind("<Escape>", lambda _: self.search.set(""))
        buttons = [
            ttk.Button(bar, text=text, command=command)
            for text, command in (("Освободить канал", self.free_channel),
                                  ("Снять все паузы", self.lift_pauses),
                                  ("Разблокировать всё", self.unblock_all))]
        layout.fit_row(bar, bar.winfo_children()[:2], buttons, px(8))

        # Packed before the table so a small window never hides the buttons.
        actions = ttk.Frame(frame)
        actions.pack(side="bottom", fill="x", pady=(px(8), 0))
        self.actions = []
        for text, style, command in (
                ("Заблокировать", "Danger.TButton", self.block_selected),
                ("Разблокировать", "TButton", self.unblock_selected),
                ("Лимит…", "TButton", self.limit_selected),
                ("Открыть папку", "TButton", self.open_folder),
                ("Пауза ▾", "TButton", self.pause_menu)):
            button = ttk.Button(actions, text=text, style=style, command=command,
                                state="disabled", width=0)
            self.actions.append(button)
        self.details_button = ttk.Button(
            actions, text="Подробнее", command=self.show_details,
            state="disabled", width=0)
        # Wraps: at a large size the last button left the window.
        layout.fit_row(actions, [*self.actions, self.details_button],
                       gap=px(6))

        holder = self.table_holder = ttk.Frame(frame, style="Card.TFrame")
        holder.pack(fill="both", expand=True)
        self.build_priority_bar(frame)
        self.build_auto_bar(frame)
        self.actions.append(self.priority_button)
        self.columns = (("app", "Программа", 200), ("speed", "Сейчас", 90),
                        ("down", "Скачано", 80), ("up", "Отдано", 80),
                        ("today", "Всего", 80), ("limit", "Лимит", 75),
                        ("note", "Примечание", 180))
        self.tree = ttk.Treeview(holder, show="headings", height=4,
                                 selectmode="browse",
                                 columns=[c[0] for c in self.columns])
        widths = self.store.data.get("ui", {}).get("widths", {})
        for key, _, width in self.columns:
            stretch = key in ("app", "note")
            size = px(width) if stretch else widths.get(key, px(width))
            self.tree.heading(key, command=lambda k=key: self.sort_by(k),
                              anchor="w" if key in ("app", "note") else "e")
            self.tree.column(key, width=size, minwidth=px({"app": 195, "note": 120}.get(key, 60)),
                             stretch=stretch,
                             anchor="w" if key in ("app", "note") else "e")
        self.tree.tag_configure("blocked", foreground=self.theme.c["danger"])
        self.tree.tag_configure("warn", foreground=self.theme.c["warn"])
        scroll = ttk.Scrollbar(holder, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.empty = ttk.Label(holder, style="CardHint.TLabel")
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.update_actions())
        self.tree.bind("<Button-3>", self.context_menu)
        self.tree.bind("<Double-1>", self.double_click)
        self.tree.bind("<Return>", lambda _: self.show_details())
        self.bind_table_keys()
        self.bind_copy_keys()
        self.bind_cell_hints()

    def build_history(self, frame):
        px = self.theme.px
        top = ttk.Frame(frame)
        top.pack(fill="x")
        title = ttk.Label(top, text="История", style="Title.TLabel")
        dates = [
            ttk.Button(top, text=text, width=0, command=command)
            for text, command in (("Расход за даты…", self.ask_period),
                                  ("Сравнить дни…", self.ask_compare),
                                  ("Серия…", self.show_streak),
                                  ("Где сэкономить…", self.show_savings),
                                  ("Доли программ…", self.show_shares),
                                  ("Дни по расходу…", self.show_heavy_days),
                                  ("По годам…", self.show_years))]
        layout.fit_row(top, [title], dates, px(8))
        ttk.Label(frame, style="Muted.TLabel", text=(
            f"Хранятся последние {core.KEEP_DAYS} дня на этом компьютере.")
        ).pack(anchor="w", pady=(0, px(12)))
        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=(0, px(10)))
        self.period = {}
        for days, title in ((7, "7 дней"), (30, "30 дней"),
                            (core.KEEP_DAYS, f"{core.KEEP_DAYS} дня")):
            self.period[days] = ttk.Button(
                bar, text=title, width=0,
                command=lambda d=days: self.set_period(d))
        exports = [
            ttk.Button(bar, text=text, command=command)
            for text, command in (("Сводка в буфер", self.copy_summary),
                                  ("Отчёт…", self.export_report),
                                  ("Экспорт в CSV…", self.export))]
        layout.fit_row(bar, list(self.period.values()), exports, px(8))
        self.period_total = ttk.Label(frame, style="Muted.TLabel")
        self.period_total.pack(fill="x", pady=(0, px(4)))
        self.period_total.bind("<Configure>", lambda event:
                               event.widget.config(wraplength=event.width))
        summary = ttk.Frame(frame)
        summary.pack(fill="x", pady=(0, px(6)))
        more = [
            ttk.Button(summary, text=text, command=command, width=0)
            for text, command in (("Что выросло…", self.show_growth),
                                  ("По месяцам…", self.show_months),
                                  ("Календарь…", self.show_calendar),
                                  ("Категории…", self.show_kinds),
                                  ("Дни недели…", self.show_weekdays),
                                  ("Рекорды…", self.show_records))]
        layout.fit_row(summary, right=more, gap=px(4))
        self.days_chart = DaysChart(frame, self.theme, 160)
        self.days_chart.pack(fill="x", pady=(0, px(8)))
        self.days_chart.on_pick = self.pick_day
        self.hours_chart = HoursChart(frame, self.theme, 90)
        self.hours_chart.pack(fill="x", pady=(0, px(8)))
        self.top_chart = TopChart(frame, self.theme, 160)
        self.top_chart.on_pick = self.reveal
        self.top_chart.configure(cursor="hand2")
        self.top_chart.pack(fill="both", expand=True)

        def fit(event):
            # A low window: smaller charts, so that all three stay in sight.
            low = event.height < px(640)
            for chart, height in ((self.days_chart, 100 if low else 160),
                                  (self.hours_chart, 64 if low else 90)):
                if int(chart.cget("height")) != px(height):
                    chart.configure(height=px(height))

        frame.bind("<Configure>", fit)

    def set_period(self, days):
        self.history_days = days
        self.refresh_history()

    def refresh_history(self):
        for days, button in self.period.items():
            button.config(style="Accent.TButton" if days == self.history_days
                          else "TButton")
        self.show_history_data()

    def name_of(self, pid):
        cached = self.pids.get(pid)
        now = time.monotonic()
        if cached and now - cached[1] < 10:  # PIDs are reused by Windows
            self.used(cached[0], cached[2])
            return cached[0]
        path = winnet.process_path(pid)
        if path:
            name = core.printable(os.path.basename(path).lower())
            self.used(name, path)
        elif pid == 4:
            name = "system"
        elif cached and now - cached[1] < 60:
            # Late events of a process that has just ended. The old time is
            # kept, so the name expires before Windows gives the PID away.
            name, now = cached[0], cached[1]
        else:
            name = core.UNKNOWN
        self.pids[pid] = (name, now, path)
        if len(self.pids) > 4096:  # forget processes that are long gone
            self.pids = {k: v for k, v in self.pids.items() if now - v[1] < 60}
        return name

    def used(self, name, path):
        """Keep the paths of a program ordered: the last used one is last."""
        if not path:
            return
        known = self.paths.setdefault(name, [])
        if not known or known[-1] != path:
            if path in known:
                known.remove(path)
            known.append(path)
            del known[:-5]

    def collect(self):
        """Record what the monitor counted since the last call.

        Returns ({name: bytes}, received, sent).
        """
        current, down, up = {}, 0, 0
        self.flows = {}
        self.own_traffic = None  # (name, sent, received) of this process
        moment = datetime.datetime.now()  # one clock for the day and the hour
        day, hour = moment.date().isoformat(), moment.hour
        for pid, (sent, received) in self.monitor.drain().items():
            name = self.name_of(pid)
            self.store.add(name, sent, received, day=day, hour=hour)
            current[name] = current.get(name, 0) + sent + received
            flow = self.flows.get(name, (0, 0))
            self.flows[name] = (flow[0] + sent, flow[1] + received)
            if pid == os.getpid():
                self.own_traffic = (name, sent, received)
            down += received
            up += sent
        return current, down, up

    def run_steps(self, elapsed, current, down, up):
        """Everything done once a second. A step that fails is written to the
        error log; the steps after it and the saving still happen."""
        def rates():
            self.speed = {k: v / elapsed for k, v in current.items()}
            self.samples.append((down / elapsed, up / elapsed))

        steps = [
            lambda: self.session_step(elapsed),
            self.upload_step,
            self.big_download_step,
            lambda: self.download_step(elapsed),
            lambda: self.comfort_step(elapsed),
            rates,
            self.check_monitor,
            self.check_firewall,
            self.check_limits,
            self.places_step,
            self.check_pauses,
            self.schedule_step,
            self.focus_step,
            lambda: self.home_step(elapsed),
            self.network_step,
            self.payment_step,
            self.milestone_step,
            self.budget_step,
            self.weekly_step,
            self.later_step,
            self.unusual_step,
            self.device_step,
            self.notify_step,
            self.cover_new_paths,
            lambda: self.game_step(elapsed),
            lambda: self.auto_step(elapsed),
            self.priority_step,
            self.check_total,
            self.saver_step,
            self.update_step,
            self.speed_daily_step,
            self.online_step,
            self.norm_step,
            self.digest_step,
            self.guard_step,
            self.show_request_step,
            self.beacon_step,
            self.compass_step,
            self.stars_step,
            self.pulse_step,
            self.craft_step,
            lambda: self.shine_step(elapsed),
            lambda: self.transfer_step(elapsed),
            self.upload_day_step,
            lambda: self.spark_step(elapsed),
            lambda: self.wave_step(elapsed),
            self.tray_step,
            self.sort_step,  # after everything that refills a table
        ]
        for step in steps:
            try:
                step()
            except Exception:  # one broken feature must not stop the others
                self.report_error(*sys.exc_info())

    def tick(self):
        try:
            # First: a failing step below must not hold back finished work.
            while not self.jobs.empty():
                self.root.after(0, self.jobs.get())
            now = time.monotonic()
            elapsed = max(now - self.last, 0.1)
            self.last = now
            current, down, up = self.collect()
            self.run_steps(elapsed, current, down, up)
            # Before the drawing: a failure there must not stop the saving.
            if now - self.saved > 30:
                self.remember_ui()
                self.save()
            self.refresh()
            if self.page == "history":
                self.refresh_history()
        finally:  # one failure must not stop the accounting for good
            self.after_id = self.root.after(1000, self.tick)

    def check_monitor(self):
        """Restart a monitoring session that was stopped from outside."""
        now = time.monotonic()
        if self.monitor.alive() or now - self.monitor_tried < 60:
            return
        self.monitor_tried = now
        try:
            self.monitor.stop()
            self.monitor.start()
        except OSError:
            pass  # the status line keeps saying that nothing is counted

    def check_firewall(self):
        now = time.monotonic()
        if os.name != "nt" or now - self.firewall_checked < 15:
            return
        self.firewall_checked = now
        self.firewall_off = winnet.firewall_off()

    def firewall_warning(self):
        if not self.firewall_off:
            return ""
        return ("Брандмауэр Windows выключен (" + ", ".join(self.firewall_off)
                + "): блокировки там не действуют.")

    def cover_new_paths(self):
        """A pause or limit block also holds for a copy that appeared later.

        Programs that update themselves move to a new folder, and the rule of
        the old path would no longer stop them.
        """
        held = {*self.store.data.get("priority_blocked", {}),
                *self.store.data.get("auto_held", {}),
                *self.store.data.get("pause", {}),
                *self.store.data.get("auto_blocked", {})}
        if self.store.data.get("cover_all"):
            held.update(self.store.data["blocked"])
        for name in held:
            if (self.new_paths(name)
                    and time.monotonic() >= self.retry_paths.get(name, 0)):
                if self.block(name):
                    self.retry_paths[name] = time.monotonic() + 60

    def queue_retry(self, name):
        self.retry_block[name] = time.monotonic() + 60
        self.store.data.setdefault("retry", {})[name] = core.today()

    def drop_retry(self, name):
        self.retry_block.pop(name, None)
        self.store.data.get("retry", {}).pop(name, None)

    def new_paths(self, name):
        """Copies of a blocked program that no firewall rule covers yet."""
        blocked = self.store.data["blocked"].get(name)
        if blocked is None:
            return []
        return [p for p in self.known_paths(name) if p not in blocked]

    def row(self, name, usage=None):
        """(values by column, sort keys by column, tag).

        usage: traffic of the chosen period, today's if not given.
        """
        today_sent, today_received = self.store.usage().get(name, (0, 0))
        sent, received = (self.store.usage() if usage is None
                          else usage).get(name, (0, 0))
        rule = self.store.data["limits"].get(name)
        speed = self.speed.get(name, 0)
        note, tag = core.HINTS.get(name, ""), ""
        if name in self.store.data["blocked"]:
            note, tag = "ЗАБЛОКИРОВАНО", "blocked"
            if name in self.store.data.get("auto_blocked", {}):
                note = "Лимит: закрыта до завтра"
            until = self.store.data.get("pause", {}).get(name)
            if until:
                left = max(int(until - time.time() + 59) // 60, 0)
                note = f"Пауза: ещё {left} мин"
                if self.scheduled_until(name):
                    note = "По расписанию до " + time.strftime(
                        "%H:%M", time.localtime(until))
            if name in self.store.data.get("priority_blocked", {}):
                note, tag = "Приглушена ради приоритета", "warn"
            if name in self.store.data.get("auto_held", {}):
                left = max(int(self.auto_until.get(name, 0) - time.monotonic()), 0)
                note, tag = f"Авто: пауза {left} с", "warn"
            if self.new_paths(name):
                note, tag = "Блокировка неполная: появился новый путь", "warn"
        elif self.allowed(name):
            until = self.store.data["allow"][name]
            left = max(int(until - time.time() + 59) // 60, 0)
            note, tag = (f"Разрешено ещё {left} мин" if left
                         else "Ждёт повторной блокировки"), "warn"
        elif self.store.limit_reached(name):
            note, tag = "Лимит превышен", "warn"
        elif (not note and name != core.UNKNOWN  # nothing there to check
              and today_sent > 50 * 1024 * 1024
              and today_sent > 2 * today_received):
            note, tag = "Много отдаёт — проверьте, нужно ли", "warn"
        window = self.store.data.get("schedules", {}).get(name)
        if window and not tag and name not in self.store.data["blocked"]:
            note = f"Расписание {self.schedule_text(name)}"
        rule_first = self.store.data.get("priority")
        if rule_first and rule_first["name"] == name and tag != "blocked":
            note = "★ Приоритет" + (" · " + note if note else "")
        if self.marked("pinned", name):
            note = "⇧ Закреплена" + (" · " + note if note else "")
        if name in self.awaited:
            note = "↓ Жду конца загрузки" + (" · " + note if note else "")
        later = self.later_note(name)
        if later:
            note = later + (" · " + note if note else "")
        own = self.store.data.get("notes", {}).get(name)
        if own:  # the user's words replace the built-in hint
            state = "" if note == core.HINTS.get(name) else note
            note = f"✎ {own}" if not state else f"{state} · ✎ {own}"
        values = {"app": name, "speed": self.rate(speed),
                  "down": core.human(received), "up": core.human(sent),
                  "today": core.human(sent + received),
                  "limit": core.limit_size(rule["mb"]) if rule else "—",
                  "note": note}
        keys = {"app": name, "speed": speed, "down": received, "up": sent,
                "today": sent + received, "limit": rule["mb"] if rule else 0,
                "note": note}
        return values, keys, tag

    def sort_by(self, column):
        descending = (not self.sort[1] if self.sort[0] == column
                      else column not in ("app", "note"))
        self.sort = (column, descending)
        self.refresh()

    def refresh(self):
        column, descending = self.sort
        for key, title, _ in self.columns:
            mark = (" ▼" if descending else " ▲") if key == column else ""
            self.tree.heading(key, text=title + mark)
        query = self.search.get().strip().lower()
        usage, names = self.shown_programs()
        names = self.filtered(names)
        notes = self.store.data.get("notes", {})
        query = order.search_variant(
            query, [*names, *(notes.get(n, "") for n in names)])
        rows = {n: self.row(n, usage) for n in self.visible(names, query)
                if query in n.lower() or query in notes.get(n, "").lower()}
        ordered = sorted(sorted(rows), key=lambda n: rows[n][1][column],
                         reverse=descending)
        ordered = self.pinned_first(ordered)
        for item in self.tree.get_children():
            if item not in rows:
                self.tree.delete(item)
        for position, name in enumerate(ordered):
            values, _, tag = rows[name]
            values = [values[c[0]] for c in self.columns]
            if self.tree.exists(name):
                self.tree.item(name, values=values, tags=(tag,))
            else:
                self.tree.insert("", "end", iid=name, values=values, tags=(tag,))
            self.tree.move(name, "", position)
        if rows:
            self.empty.place_forget()
        else:
            filtered = (query or self.period_key != "today"
                        or self.filter_key != "all"
                        or self.active_only.get() or names)
            self.empty.config(text="Ничего не найдено." if filtered else
                              "Пока тихо: программы появятся, как только выйдут в сеть.")
            self.empty.place(relx=0.5, rely=0.55, anchor="center")
        self.update_actions()
        self.update_priority_bar()
        self.update_auto_bar()
        self.refresh_cards()
        self.fill_budget()
        self.fill_rules()

    def refresh_cards(self):
        sent, received = self.store.totals()
        down, up = self.samples[-1] if self.samples else (0, 0)
        self.fill_summary_line(down, up)
        blocked = len(self.store.data["blocked"])
        before_sent, before_received = self.store.totals(
            insight.period_dates("yesterday")[0])
        self.cards["down"].show(core.human(received),
                                f"вчера {core.human(before_received)}",
                                self.theme.c["down"])
        self.cards["up"].show(core.human(sent),
                              f"вчера {core.human(before_sent)}",
                              self.theme.c["up"])
        self.cards["speed"].show(self.rate(down + up),
                                 f"блокировок: {blocked}"
                                 + self.session_line())
        mb = self.store.data.get("total_limit")
        if mb:
            share = share_of_day = 100 * (sent + received) / (mb * 1024 * 1024)
            color = ("danger" if share >= 100 else "warn"
                     if share >= core.warn_percent(self.store.data) else "text")
            self.cards["limit"].show(
                f"{share:.0f}%", f"из {core.limit_size(mb)}"
                + self.limit_pace_line(mb * 1024 * 1024, sent + received),
                self.theme.c[color])
        else:
            self.cards["limit"].show("—", "задать лимит")
        month = self.store.month()
        used = self.store.month_used()
        if month["mb"]:
            quota = self.store.month_quota() * 1024 * 1024
            share = 100 * used / quota
            color = ("danger" if share >= 100 else "warn"
                     if share >= core.warn_percent(self.store.data) else "text")
            self.cards["month"].show(
                core.human(used),
                f"{share:.0f}% из {core.human(quota)}"
                + self.forecast_line() + self.allowance_line(),
                self.theme.c[color])
        else:
            self.cards["month"].show(
                core.human(used), "задать лимит" + self.forecast_line(),
                self.theme.c["text"])
        if self.mini:
            self.mini.show(
                down, up, sent + received, self.top_now(), self.rate,
                f"Лимит на день: {share_of_day:.0f}%" if mb else "",
                list(self.samples)[-60:],
                (f"Осталось на месяц: {core.human(max(quota - used, 0))}"
                 if month["mb"] else ""))
        self.update_title(down, up)
        self.speed_chart.show(self.samples)
        alive = self.monitor.alive()
        text = "● Мониторинг идёт" if alive else "⚠ Мониторинг не работает"
        color = "accent" if alive else "danger"
        focus = self.focus_minutes()
        if focus:
            text += f"\nФокус: ещё {focus} мин"
        elif self.quiet_now():
            text += "\nТихий режим"
        text += self.home_status()
        if self.budget_status():
            text += "\n" + self.budget_status()
        if self.firewall_off and self.store.data["blocked"]:
            text += "\n⚠ Брандмауэр выключен"
            color = "danger"
        if self.save_failed:
            text += "\n⚠ Данные не сохраняются"
            color = "danger"
        self.status.config(text=text, foreground=self.theme.c[color])

    def forecast_line(self):
        clock = time.localtime()
        found = self.store.forecast(
            share=(clock.tm_hour * 3600 + clock.tm_min * 60) / 86400)
        if not found:
            return ""
        if found["runs_out"]:
            day = found["runs_out"]
            return f"\nхватит до {day[8:]}.{day[5:7]}"
        return f"\nпрогноз {core.human(found['total'])}"

    def update_actions(self):
        choice = self.tree.selection()
        name = choice[0] if choice else None
        blocked = name in self.store.data["blocked"]
        paused = name in self.store.data.get("pause", {})
        held = self.held(name)
        free = (bool(name) and name not in core.PROTECTED
                and name != core.UNKNOWN)
        known = bool(name and self.known_paths(name))
        first = self.is_priority(name)
        enabled = (
            free and (not blocked or paused or held
                      or name in self.store.data.get("auto_blocked", {})
                      or bool(self.new_paths(name))),
            blocked, bool(name), known,
            free and known and (not blocked or held or paused)
            and not self.allowed(name),
            not first and free and known and (not blocked or held))
        for button, on in zip(self.actions, enabled):
            button.state(["!disabled" if on else "disabled"])
        self.details_button.state(["!disabled" if name else "disabled"])

    def context_menu(self, event):
        item = self.tree.identify_row(event.y)
        if not item:
            return
        self.tree.selection_set(item)
        self.update_actions()
        menu = self.new_menu()
        for button, command in zip(self.actions, (
                self.block_selected, self.unblock_selected,
                self.limit_selected, self.open_folder)):
            menu.add_command(label=button.cget("text"), command=command,
                             state="disabled" if button.instate(["disabled"])
                             else "normal")
        if not self.actions[4].instate(["disabled"]):
            inner = self.submenu(menu, "Пауза")
            for minutes, title in PAUSES:
                inner.add_command(
                    label=f"На {title}",
                    command=lambda m=minutes: self.pause_selected(m))
            inner.add_command(label="До конца дня", command=self.pause_today)
            inner.add_command(label="Своё время…", command=self.pause_custom)
        self.add_extend_menu(menu, item)
        menu.add_command(label="Подробнее…", command=self.show_details)
        menu.add_command(
            label="Расписание…", command=self.ask_schedule,
            state="disabled" if item in core.PROTECTED or item == core.UNKNOWN
            else "normal")
        first = self.is_priority(item)
        menu.add_command(
            label="Снять приоритет" if first else "Отдать приоритет сети",
            command=self.toggle_priority,
            state="disabled" if not first and self.actions[5].instate(["disabled"])
            else "normal")
        if item not in core.PROTECTED:
            mark = self.store.data.get("auto_rules", {}).get(item)
            inner = self.submenu(menu, "Авто-распределение")
            for value, label in (("bg", "Считать фоновой"),
                                 ("keep", "Не трогать"),
                                 (None, "По умолчанию")):
                inner.add_command(
                    label=("✓ " if mark == value else "    ") + label,
                    command=lambda v=value: self.mark_auto(item, v))
        self.add_solo_menu(menu, item)
        self.add_game_menu(menu, item)
        self.add_toolkit_menu(menu, item)
        self.add_category_menu(menu, item)
        self.add_cap_menu(menu, item)
        menu.add_separator()
        self.add_allow_menu(menu, item)
        self.add_after_menu(menu, item)
        self.add_handy_menu(menu, item)
        self.add_later_menu(menu, item)
        menu.add_command(label="Пометка…",
                         command=lambda: self.edit_note(item))
        menu.add_command(
            label="Вернуть в список" if item in self.store.data.get("hidden", {})
            else "Скрыть из списка",
            command=lambda: self.toggle_hidden(item))
        menu.add_command(label="Проверить файл…", command=self.check_file,
                         state="normal" if self.known_paths(item) else "disabled")
        inner = self.submenu(menu, "Копировать")
        inner.add_command(label="Сведения", command=self.copy_details)
        inner.add_command(label="Пути", command=self.copy_paths,
                          state="normal" if self.known_paths(item) else "disabled")
        menu.add_command(label="Удалить статистику…",
                         command=lambda: self.forget_statistics(item))
        self.popup(menu, event.x_root, event.y_root)

    def new_menu(self):
        """The previous popup is destroyed, or every click would leave one."""
        self.hide_hint()
        if self.menu:
            self.menu.destroy()
        c = self.theme.c
        self.menu = tk.Menu(self.tree, tearoff=False, background=c["card"],
                            foreground=c["text"], activebackground=c["select"],
                            activeforeground=c["text"], font=self.theme.font())
        return self.menu

    def popup(self, menu, x, y):
        try:
            menu.tk_popup(x, y)
        finally:
            menu.grab_release()

    def pause_menu(self):
        menu = self.new_menu()
        choice = self.tree.selection()
        if choice:
            self.add_extend_menu(menu, choice[0])
        for minutes, title in PAUSES:
            menu.add_command(label=f"На {title}",
                             command=lambda m=minutes: self.pause_selected(m))
        menu.add_command(label="До конца дня", command=self.pause_today)
        menu.add_command(label="Своё время…", command=self.pause_custom)
        button = self.actions[4]
        self.popup(menu, button.winfo_rootx(),
                   button.winfo_rooty() + button.winfo_height())

    def pause_selected(self, minutes, name=None):
        """Block now and unblock by itself. A running pause gets the new end;
        a permanent block is never shortened."""
        name = name or self.selected()
        if not name or self.allowed(name) or (name in self.store.data["blocked"]
                        and not self.held(name)
                        and name not in self.store.data.get("pause", {})):
            return
        error = self.start_pause(name, minutes)
        if not error:
            self.log_event(f"Пауза на {minutes} мин: {name}")
        self.refresh()
        if error:
            messagebox.showerror("Не удалось заблокировать", error)

    def start_pause(self, name, minutes):
        """Returns an error text or None."""
        return self.start_pause_until(name, int(time.time()) + minutes * 60)

    def start_pause_until(self, name, until):
        """until: unix time. Returns an error text or None."""
        if self.allowed(name):  # it is owed a block without an end
            return self.end_allow(name)
        pause = self.store.data.setdefault("pause", {})
        # A pause takes over from the automatic modes: it has its own end.
        self.drop_held(name)
        pause[name] = until  # saved with the path
        error = self.block(name)
        if name not in self.store.data["blocked"]:
            pause.pop(name, None)
            self.save()
        return error

    def background_apps(self):
        """Known background programs that still have access to the network."""
        return sorted(n for n in core.BACKGROUND
                      if (n not in self.store.data["blocked"] or self.held(n))
                      and not self.is_priority(n)
                      and not self.is_solo(n)
                      and not self.allowed(n)  # opened by the user for a while
                      and self.known_paths(n))

    def free_channel(self):
        names = self.background_apps()
        if not names:
            messagebox.showinfo(
                "Освободить канал", "Известных фоновых программ, которым ещё "
                "открыта сеть, не замечено.")
            return
        self.pause_many(names, "Освободить канал",
                        "Закрыть этим программам сеть на 1 час?")

    def pause_many(self, names, title, question):
        """Ask, then pause these known background programs for an hour."""
        listed = "\n".join(f"{n} — {core.HINTS[n]}" for n in names)
        if not messagebox.askyesno(title, f"{question}\n\n{listed}"):
            return
        errors, paused = [], []
        for name in names:
            if name not in self.store.data["blocked"] or self.held(name):
                error = self.start_pause(name, FREE_MINUTES)
                if error:
                    errors.append(f"{name}: {error}")
                else:
                    paused.append(name)
        if paused:
            self.log_event(f"{title}, пауза на {FREE_MINUTES} мин: "
                           + ", ".join(paused))
        self.refresh()
        if errors:
            messagebox.showerror("Не всё приостановлено", "\n".join(errors))

    def lift_pauses(self):
        """End every pause; permanent and limit blocks stay."""
        # Or the programs that appear later would be paused again.
        ended = self.store.data.pop("solo", None)
        focus = self.store.data.pop("focus", None)
        names = sorted(self.store.data.get("pause", {}))
        if not names and (ended or focus):
            self.log_event("Сеть возвращена остальным программам" if ended
                           else "Фокус остановлен")
            self.refresh()
            return
        if not names:
            messagebox.showinfo("TrafficGuard", "Программ на паузе нет.")
            return
        self.skip_schedule(names)
        errors = self.unblock_logged(names, "Сняты паузы")
        self.refresh()
        if errors:
            messagebox.showerror("Не все паузы сняты", "\n".join(errors))

    def check_pauses(self):
        now = time.time()
        for name, until in list(self.store.data.get("pause", {}).items()):
            if now >= until and time.monotonic() >= self.retry_pause.get(name, 0):
                if self.unblock(name):
                    self.retry_pause[name] = time.monotonic() + 60
                else:
                    self.log_event(f"Пауза закончилась: {name}")

    def month_limit(self):
        month = self.store.month()
        mb = self.ask_mb(
            "Лимит на месяц", "Объём тарифа, МБ в месяц (0 — без лимита):",
            month["mb"])
        if mb is None:
            return
        day = month["day"] if not mb else simpledialog.askinteger(
            "Расчётный период", "С какого числа начинается месяц (1–31):",
            minvalue=1, maxvalue=31, parent=self.root,
            initialvalue=month["day"])
        if day is not None:
            self.store.set_month_limit(mb, day)
            self.save()
            self.refresh()

    def show_mini(self):
        if not self.mini:
            self.mini = MiniWindow(self.root, self.theme, self.hide_mini)
            self.mini.bind("<Escape>", lambda _: self.hide_mini())
            self.place_mini()
            self.root.withdraw()
            self.refresh_cards()
            # For the parts of App: they cannot override show_mini() itself,
            # App's own comes before theirs.
            self.mini_opened()

    def hide_mini(self):
        if self.mini:
            self.remember_mini()
            self.mini.destroy()
            self.mini = None
            self.root.deiconify()

    def update_autostart_button(self):
        self.autostart_button.config(
            text="✓ Автозапуск" if self.store.data.get("autostart")
            else "○ Автозапуск")

    def toggle_autostart(self):
        if self.store.data.get("autostart"):
            if not messagebox.askyesno("Автозапуск", "Отключить запуск вместе с Windows?"):
                return
            work, state = winnet.disable_autostart, False
        else:
            if not getattr(sys, "frozen", False):
                messagebox.showinfo(
                    "Автозапуск", "Доступен только в готовом TrafficGuard.exe.")
                return
            if not messagebox.askyesno(
                    "Автозапуск", "Запускать TrafficGuard при входе в Windows?\n\n"
                    "Копия программы будет помещена в Program Files. После "
                    "обновления выключите и снова включите автозапуск."):
                return
            source = sys.executable
            work, state = lambda: winnet.enable_autostart(source), True

        def done(_):
            self.store.data["autostart"] = state
            self.save()
            self.update_autostart_button()
            messagebox.showinfo("Автозапуск", "Включён." if state else "Отключён.")

        self.background(work, done, failed=lambda text: messagebox.showerror(
            "Автозапуск", text))

    def verify_autostart(self):
        """The task may have been removed outside of the program."""
        def work():
            try:
                if not winnet.autostart_enabled():
                    self.jobs.put(forget)
            except OSError:
                pass  # keep what was last known

        def forget():
            self.store.data["autostart"] = False
            self.save()
            self.update_autostart_button()

        threading.Thread(target=work, daemon=True).start()

    def check_update(self):
        def done(found):
            if not found:
                messagebox.showinfo(
                    "Обновления", f"Версия {core.VERSION} — последняя.")
            elif messagebox.askyesno(
                    "Обновления", f"Вышла версия {found[0]}. Открыть страницу "
                    "загрузки?"):
                try:
                    winnet.open_page(found[1])
                except OSError as error:
                    messagebox.showerror("Не удалось открыть", str(error))

        self.background(update.newer, done, failed=lambda text:
                        messagebox.showerror("Обновления", text))

    def double_click(self, event):
        if self.tree.identify_row(event.y):  # not on a column heading
            self.limit_selected()

    def open_folder(self):
        name = self.selected()
        paths = self.known_paths(name) if name else []
        if paths:
            try:
                os.startfile(os.path.dirname(paths[-1]))
            except OSError as error:
                messagebox.showerror("Не удалось открыть папку", str(error))

    def copy_paths(self):
        name = self.selected()
        if name:
            self.root.clipboard_clear()
            self.root.clipboard_append("\n".join(self.known_paths(name)))

    def total_limit(self):
        mb = self.ask_mb(
            "Общий лимит", "Предупредить, когда за день будет израсходовано, МБ\n"
            "(0 — убрать):", self.store.data.get("total_limit", 0))
        if mb is not None:
            self.store.data.pop("auto_day_limit", None)
            self.store.set_total_limit(mb)
            self.save()
            self.refresh()

    def unblock_all(self):
        names = sorted(set(self.store.data["blocked"])
                       | set(self.store.data.get("allow", {}))
                       | set(self.store.data.get("later", {})))
        if not names:
            messagebox.showinfo("TrafficGuard", "Заблокированных программ нет.")
            return
        if not messagebox.askyesno(
                "Разблокировать всё", "Вернуть доступ в сеть?\n\n" + "\n".join(names)):
            return
        self.priority_skipped.update(self.store.data.get("priority_blocked", {}))
        self.store.data.pop("later", None)  # nothing is to close them again
        self.store.data.pop("solo", None)
        self.store.data.pop("focus", None)
        self.auto_skip(names)
        self.skip_schedule(names)
        for name in list(self.retry_block):  # or it would be blocked again
            self.drop_retry(name)
        self.store.data.pop("allow", None)
        errors = self.unblock_logged(
            [n for n in names if n in self.store.data["blocked"]],
            "Разблокировано всё")
        self.refresh()
        if errors:
            messagebox.showerror("Не всё разблокировано", "\n".join(errors))

    def unblock_logged(self, names, title):
        """Unblock all of them; returns the error texts."""
        errors, done = [], []
        for name in names:
            error = self.unblock(name)
            if error:
                errors.append(f"{name}: {error}")
            else:
                done.append(name)
        if done:
            self.log_event(f"{title}: " + ", ".join(done))
        return errors

    def selected(self):
        choice = self.tree.selection()
        if not choice:
            messagebox.showinfo("TrafficGuard", "Сначала выберите программу в списке.")
            return None
        return choice[0]

    def known_paths(self, name):
        return [p for p in self.paths.get(name, []) if os.path.exists(p)]

    def block(self, name):
        """Block every known copy of the program. Returns an error text or None."""
        if name in core.PROTECTED:
            return f"{name} нельзя блокировать: пропадёт сеть или перестанет работать Windows."
        paths = self.known_paths(name)
        if not paths:
            return f"Путь к {name} неизвестен. Дождитесь, пока программа выйдет в сеть."
        saved = self.store.data["blocked"].setdefault(name, [])
        error_text = None
        try:
            for path in paths:
                if path in saved and winnet.is_blocked(path):
                    continue  # do not stack rules or risk removing a good one
                if path not in saved:
                    saved.append(path)
                try:
                    # On disk before the rule exists: no rule may be unknown.
                    self.store.save()
                    winnet.block(path)
                except (OSError, subprocess.SubprocessError):
                    if not self.rule_remains(path):
                        saved.remove(path)
                    raise
        except (OSError, subprocess.SubprocessError) as error:
            error_text = str(error)
        if not saved:
            del self.store.data["blocked"][name]
        self.save()
        return error_text

    def rule_remains(self, path):
        """True also when the firewall cannot be asked."""
        try:
            return winnet.is_blocked(path)
        except (OSError, subprocess.SubprocessError):
            return True

    def unblock(self, name):
        """Remove the rules. Paths whose rule remains stay listed as blocked."""
        remaining, error_text = [], None
        for path in self.store.data["blocked"].get(name, []):
            try:
                winnet.unblock(path)
            except (OSError, subprocess.SubprocessError) as error:
                remaining.append(path)
                error_text = str(error)
        if remaining:
            self.store.data["blocked"][name] = remaining
        else:
            self.store.data["blocked"].pop(name, None)
            self.store.data.get("auto_blocked", {}).pop(name, None)
            self.store.data.get("pause", {}).pop(name, None)
            self.store.data.get("priority_blocked", {}).pop(name, None)
            self.store.data.get("auto_held", {}).pop(name, None)
        self.save()
        return error_text

    def block_selected(self):
        name = self.selected()
        if not name:
            return
        paths = "\n".join(self.known_paths(name))
        if messagebox.askyesno("Блокировка", f"Закрыть доступ в сеть для {name}?\n\n{paths}"):
            self.store.data.get("auto_blocked", {}).pop(name, None)
            self.store.data.get("pause", {}).pop(name, None)  # now permanent
            self.drop_held(name)
            error = self.block(name)
            if name in self.store.data["blocked"]:
                self.drop_retry(name)
                self.store.data.get("allow", {}).pop(name, None)
            if not error:
                self.log_event(f"Заблокировано вручную: {name}")
            self.refresh()
            if error:
                messagebox.showerror("Не удалось заблокировать", error)

    def unblock_selected(self):
        name = self.selected()
        if name:
            if name in self.store.data.get("priority_blocked", {}):
                self.priority_skipped.add(name)  # the user's choice wins
            self.auto_skip([name])
            self.skip_schedule([name])
            error = self.unblock(name)
            if not error:
                self.log_event(f"Разблокировано вручную: {name}")
            self.refresh()
            if error:
                messagebox.showerror("Не удалось разблокировать", error)

    def limit_selected(self):
        name = self.selected()
        if not name:
            return
        mb = self.ask_mb(
            "Дневной лимит", f"Лимит для {name}, МБ в день (0 — убрать):",
            self.store.data["limits"].get(name, {}).get("mb", 0))
        if mb is None:
            return
        auto = (mb > 0 and name not in core.PROTECTED and name != core.UNKNOWN
                and messagebox.askyesno(
                    "Лимит", "Блокировать автоматически при превышении?\n"
                    "(«Нет» — только предупредить)"))
        error = self.apply_limit(name, mb, auto)
        self.refresh()
        if error:
            messagebox.showerror("Не удалось разблокировать", error)

    def apply_limit(self, name, mb, auto):
        """Set or (mb 0) remove a daily limit. Returns an error text or None."""
        self.store.set_limit(name, mb, auto)
        self.drop_retry(name)
        error = None
        # A block made by the old limit is lifted if the new one allows traffic.
        if name in self.store.data.get("auto_blocked", {}) and not (
                auto and self.store.limit_reached(name)):
            error = self.unblock(name)
        self.save()
        return error

    def export(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile=f"trafficguard-{core.today()}.csv")
        if path:
            try:
                self.store.export_csv(path)
            except OSError as error:
                messagebox.showerror("Не удалось сохранить", str(error))

    def check_limits(self):
        auto = self.store.data.setdefault("auto_blocked", {})
        if time.monotonic() >= self.retry_unblock:
            for name, day in list(auto.items()):
                if day != core.today() and self.unblock(name):  # new day
                    self.retry_unblock = time.monotonic() + 300
        for name, rule in self.store.exceeded():
            if name == core.UNKNOWN:  # no program file: nothing to block
                rule = {**rule, "block": False}
            error = None
            if rule["block"] and name in self.store.data.get("allow", {}):
                self.end_allow(name)  # stays blocked without an end
            blocked = self.store.data["blocked"]
            # A block left over from yesterday's limit now belongs to today,
            # otherwise the next unblock retry would lift it. The same for a
            # pause: its end must not open a program that is over the limit.
            paused = rule["block"] and self.limit_takes_pause(name)
            held = rule["block"] and self.drop_held(name)
            if rule["block"] and (name not in blocked or name in auto
                                  or paused or held):
                auto[name] = core.today()  # saved together with the path
                if name not in blocked or self.known_paths(name):
                    error = self.block(name)
                if name not in blocked:
                    del auto[name]
                    self.queue_retry(name)
            suffix = (" Доступ закрыт." if not error
                      and name in self.store.data["blocked"] else "")
            if error:
                suffix += f"\n{error}"
            if rule["block"] and self.firewall_off:
                suffix += f"\n{self.firewall_warning()}"
            self.save()
            self.alert("Лимит превышен", f"{name}: больше {core.limit_size(rule['mb'])} за сегодня."
                       f"{suffix}")
        self.retry_failed_blocks()

    def limit_takes_pause(self, name):
        """A limit block replaces a pause. A window of the schedule that made
        it is not over: it applies again if the limit block ends inside it,
        e.g. at midnight."""
        if self.scheduled_until(name):
            self.store.data.get("schedule_done", {}).pop(name, None)
        return self.store.data.get("pause", {}).pop(name, None)

    def retry_failed_blocks(self):
        """A limit block that failed is tried again while the limit holds."""
        for name, when in list(self.retry_block.items()):
            if time.monotonic() < when:
                continue
            rule = self.store.data["limits"].get(name)
            holds = (rule and rule["block"] and name != core.UNKNOWN
                     and self.store.limit_reached(name))
            paused = holds and self.limit_takes_pause(name)
            held = holds and self.drop_held(name)
            if paused or held:
                # Paused in the meantime: the end of it must not open access.
                self.store.data.setdefault("auto_blocked", {})[name] = core.today()
                self.save()
            if not holds or name in self.store.data["blocked"]:
                self.drop_retry(name)
                continue
            auto = self.store.data.setdefault("auto_blocked", {})
            auto[name] = core.today()
            self.block(name)
            if name in self.store.data["blocked"]:
                self.drop_retry(name)
                self.save()
            else:
                del auto[name]
                self.queue_retry(name)

    def alert(self, title, text):
        self.log_event(f"{title}: {text}")
        if self.quiet_now():
            return
        if not self.store.data.get("silent_alerts"):
            self.root.bell()
        if not (self.notice and self.notice.winfo_exists()):
            self.notice = Notice(self.root, self.theme)
        self.notice.add(title, text)
        self.tray_alert(title, text)

    def check_total(self):
        mb = self.store.total_exceeded()
        if mb:
            self.save()
            self.alert("Общий лимит", f"За сегодня израсходовано больше "
                       f"{core.limit_size(mb)}.")
        mb = self.store.month_exceeded()
        if mb:
            self.save()
            self.alert("Лимит на месяц", f"Израсходовано больше "
                       f"{core.limit_size(mb)} за месяц.")
        near = self.store.near_limits()
        if near:
            self.save()
            names = {core.TOTAL: "Общий лимит на день", core.MONTH: "Лимит на месяц"}
            self.alert("Лимит почти израсходован", "\n".join(
                f"{names.get(key, key)}: больше "
                f"{core.warn_percent(self.store.data)}% от {core.limit_size(mb)}."
                for key, mb in near))

    def p2p(self):
        try:
            data = self.store.data
            if "p2p_before" in data:
                if messagebox.askyesno("Раздача обновлений", "Уже отключена. Вернуть как было?"):
                    winnet.set_p2p_policy(data["p2p_before"])
                    del data["p2p_before"]
            elif messagebox.askyesno(
                    "Раздача обновлений", "Запретить Windows раздавать обновления "
                    "другим компьютерам? Сами обновления продолжат скачиваться."):
                data["p2p_before"] = winnet.get_p2p_policy()
                try:
                    self.store.save()  # the original is on disk before the change
                    winnet.set_p2p_policy(0)
                except OSError:
                    del data["p2p_before"]
                    raise
            self.save()
            self.update_p2p_button()
        except OSError as error:
            messagebox.showerror("Ошибка", str(error))

    # ----- connection page ---------------------------------------------
    def build_route(self, frame):
        px = self.theme.px
        self.heading(frame, "Подключение", "DNS программа не меняет.")
        about = ttk.Label(frame, justify="left", text=(
            "Проверяет каждое подключение с интернетом (кабель, Wi-Fi, телефон) "
            "и может сделать лучшее основным. MTU подбирает размер пакета без "
            "фрагментации. Маршруты у провайдера программа изменить не может. "
            "При включённом VPN сначала отключите его."))
        about.pack(fill="x")
        about.bind("<Configure>", lambda event:
                   event.widget.config(wraplength=min(event.width, px(720))))
        # One group of tools at a time: the results keep most of the height.
        tabs = ttk.Frame(frame)
        tabs.pack(fill="x", pady=(px(10), 0))
        holder = ttk.Frame(frame)
        holder.pack(fill="x", pady=(px(8), 0))
        self.route_groups = {}  # title -> (tab, row)

        def group(title):
            tab = ttk.Button(tabs, text=title, width=0, style="Nav.TButton",
                             command=lambda: self.show_route_group(title))
            row = ttk.Frame(holder)
            self.route_groups[title] = tab, row
            row.bind("<Configure>", lambda event:
                     self.wrap_buttons(event.widget, event.width))
            self.wrap_buttons(tabs, tabs.winfo_width(), tab)
            return row

        def button(row, text, command, style="TButton"):
            made = ttk.Button(row, text=text, style=style, command=command)
            self.wrap_buttons(row, row.winfo_width(), made)
            return made

        tabs.bind("<Configure>", lambda event:
                  self.wrap_buttons(tabs, event.width))

        row = group("Скорость")
        button(row, "Тест скорости", self.speed_test, "Accent.TButton")
        button(row, "Тест отдачи", self.upload_test)
        button(row, "История замеров", self.show_speed_tests)
        button(row, "Сколько качать?", self.calculator)
        button(row, "Мой IP", self.my_address)
        button(row, "Замеры в CSV…", self.save_speed_csv)
        button(row, "Конвертер скорости…", self.ask_converter)
        button(row, "Для чего хватит?", self.show_enough)
        button(row, "Пинг по регионам", self.check_regions)
        row = group("Провайдер")
        button(row, "Скорость по тарифу…", self.ask_tariff)
        button(row, "График замеров", self.show_speed_graph)
        button(row, "Отчёт для провайдера", self.show_provider_report)
        button(row, "Какой тариф нужен?", self.show_plan)
        button(row, "Когда интернет хуже?", self.show_times)
        button(row, "Трафик в поездку…", self.ask_trip)
        row = group("Диагностика")
        button(row, "Проверить всё", self.check_all)
        button(row, "Тест стабильности", self.stability_test)
        button(row, "Почему медленно?", self.why_slow)
        button(row, "Связь с роутером", self.check_link)
        button(row, "Почему нет интернета?", self.diagnose)
        button(row, "Сведения о сети", self.network_info)
        button(row, "Переподключить адаптер…", self.restart_adapter)
        button(row, "Кто занял порт…", self.ask_port)
        button(row, "Открытые порты", self.show_open_ports)
        button(row, "Проверка защиты", self.check_safety)
        button(row, "Прокси", self.check_proxy)
        button(row, "Файл hosts", self.show_hosts)
        button(row, "Для техподдержки", self.support_info)
        button(row, "Сеть просит войти?", self.check_portal)
        button(row, "Часы компьютера", self.check_clock)
        button(row, "NAT и IPv6", self.check_nat)
        row = group("Серверы")
        button(row, "Пинг сервера…", self.ping_server)
        button(row, "Проверить порт…", self.check_port)
        button(row, "Проверить сайт…", self.check_site)
        button(row, "Маршрут…", self.trace_route)
        button(row, "Калькулятор подсети…", self.ask_subnet)
        button(row, "Проверить файл…", self.check_download)
        self.wait_button = button(row, "", self.toggle_waiting)
        self.update_wait_button()
        row = group("Настройка")
        button(row, "Проверить и выбрать лучший", self.check_routes)
        button(row, "Подобрать MTU", self.check_mtu)
        button(row, "Вернуть настройки", self.restore)
        row = group("Наблюдение")
        self.watch_button = button(row, "", self.toggle_watch)
        self.update_watch_button()
        button(row, "Журнал обрывов", self.show_outages)
        button(row, "Монитор пинга", self.show_ping)
        button(row, "Кто сейчас в сети", self.show_online)
        button(row, "Надёжность связи", self.show_reliability)
        button(row, "Новые программы", self.show_newcomers)
        row = group("Дом и сеть")
        button(row, "Пароли Wi-Fi и QR", self.show_wifi)
        button(row, "Устройства в сети", self.show_devices)
        button(row, "Сервисы доступны?", self.check_services)
        button(row, "Пинг под нагрузкой", self.load_test)
        button(row, "Свои сайты…", self.ask_sites)
        button(row, "Страница роутера", self.open_router)
        button(row, "Разбудить ПК…", self.ask_wake)
        button(row, "Соседние сети и каналы", self.scan_wifi)
        button(row, "Сигнал Wi-Fi", self.show_signal)
        button(row, "Уборка правил…", self.clean_rules)
        button(row, "Гостевая сеть: пароль и QR…", self.ask_guest)
        button(row, "QR из ссылки или текста…", self.ask_qr)
        button(row, "Файл на телефон…", self.send_file)
        button(row, "Что открыто на роутере", self.check_router)

        self.show_route_group(self.route_group)

        bottom = ttk.Frame(frame)
        bottom.pack(side="bottom", fill="x", pady=(px(12), 0))
        self.p2p_button = ttk.Button(bottom, command=self.p2p)
        self.update_p2p_button()
        results = [
            ttk.Button(bottom, text=text, command=command, width=0)
            for text, command in (
                ("Копировать", lambda: self.copy_widget(self.log)),
                ("Сохранить…", self.save_log),
                ("Очистить", self.clear_log))]
        layout.fit_row(bottom, [self.p2p_button], results, px(8))
        c = self.theme.c
        self.log = tk.Text(frame, state="disabled", wrap="word", height=4,
                           font=(self.theme.mono, 10), background=c["card"],
                           foreground=c["text"], relief="flat",
                           highlightthickness=0, padx=px(12), pady=px(10))
        self.log.pack(fill="both", expand=True, pady=(px(10), 0))
        self.log_hint = ttk.Label(
            self.log, style="CardHint.TLabel",
            text="Здесь появятся результаты проверок.")
        if not self.log_lines:
            self.log_hint.place(relx=0.5, rely=0.5, anchor="center")
        for line in self.log_lines:
            self.write_log(line)

    def show_route_group(self, title):
        self.route_group = title
        for name, (tab, row) in self.route_groups.items():
            tab.config(style="Active.Nav.TButton" if name == title
                       else "Nav.TButton")
            if name == title:
                row.pack(fill="x")
            else:
                row.pack_forget()

    def wrap_buttons(self, row, width, added=None):
        """Buttons in lines that fit the width; a narrow window adds lines.

        Placed by hand: the columns of a grid would be shared by the lines.
        """
        if added:
            row.buttons = [*getattr(row, "buttons", []), added]
        gap, x, y, tall = self.theme.px(8), 0, 0, 0
        for button in getattr(row, "buttons", []):
            wide = button.winfo_reqwidth()
            if x and width > 1 and x + wide > width:
                x, y = 0, y + tall + gap // 2
            button.place(x=x, y=y)
            x, tall = x + wide + gap, max(tall, button.winfo_reqheight())
        row.configure(height=y + tall)

    def update_p2p_button(self):
        self.p2p_button.config(
            text="Вернуть раздачу обновлений Windows" if "p2p_before" in self.store.data
            else "Отключить раздачу обновлений Windows")

    def say(self, text):
        # Kept and written again with every new window: a character that Tk
        # cannot show would leave that window half built.
        text = core.printable(text)
        self.log_lines.append(text)
        del self.log_lines[:-500]
        self.write_log(text)

    def write_log(self, text):
        self.log_hint.place_forget()
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def background(self, work, done, failed=None):
        """Run slow work in a thread; deliver the result to the UI thread."""
        if self.busy:
            (failed or self.say)("Подождите, идёт предыдущая операция…")
            return
        self.busy = True

        def finish(callback, value):
            self.busy = False
            callback(value)

        def runner():
            try:
                result = work()
                self.jobs.put(lambda: finish(done, result))
            except Exception as error:
                message = f"Ошибка: {error}"
                self.jobs.put(lambda: finish(failed or self.say, message))

        threading.Thread(target=runner, daemon=True).start()

    def speed_test(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        if not messagebox.askyesno(
                "Тест скорости", f"Скачивание в {speed.THREADS} потоков около "
                f"{speed.SECONDS} секунд.\nТрафик расходуется по-настоящему: "
                "при 100 Мбит/с это около 125 МБ, на быстром канале — до "
                f"{core.human(speed.MAX_BYTES)}.\nЗапустить?"):
            return
        self.say("Измеряю скорость загрузки…")
        self.background(speed.measure, self.speed_done)

    def speed_done(self, result):
        earlier = [t[1] for t in self.store.data.get("speed_tests", [])]
        self.store.add_speed_test(time.time(), result["mbit"], result["server"])
        self.budget.measured(result["mbit"] * 125_000)
        self.save()
        self.say(f"Скорость загрузки: {result['mbit']:.1f} Мбит/с "
                 f"({result['mbit'] / 8:.1f} МБ/с), сервер {result['server']}, "
                 f"израсходовано {core.human(result['bytes'])}.")
        if self.tariff_line(result["mbit"]):
            self.say(self.tariff_line(result["mbit"]))
        if result["mbit"] > 0:
            seconds = 1024 ** 3 / (result["mbit"] * 125_000)
            self.say(f"1 ГБ скачается примерно за {duration(seconds)}.")
        if earlier:
            self.say(f"Среднее прошлых замеров ({len(earlier)}): "
                     f"{sum(earlier) / len(earlier):.1f} Мбит/с.")

    def show_speed_tests(self):
        found = [(title, self.store.data[key]) for key, title in (
            ("speed_tests", "Замеры загрузки:"),
            ("upload_tests", "Замеры отдачи:")) if self.store.data.get(key)]
        if not found:
            self.say("Замеров ещё не было.")
        for title, tests in found:
            self.say(title)
            for when, mbit, server in tests:
                stamp = time.strftime("%d.%m %H:%M", time.localtime(when))
                self.say(f"  {stamp}  {mbit:.1f} Мбит/с, {server}")

    # ----- connection watcher -------------------------------------------
    def update_watch_button(self):
        self.watch_button.config(
            text="✓ Слежу за связью" if self.store.data.get("watch")
            else "○ Следить за связью")

    def toggle_watch(self):
        on = not self.store.data.get("watch")
        self.store.data["watch"] = on
        if on:
            self.start_watch()
            self.say(f"Проверяю связь каждые {watch.INTERVAL} секунд, пока "
                     "программа открыта.")
        else:
            self.stop_watch()
            self.say("Слежение за связью выключено.")
        self.save()
        self.update_watch_button()

    def start_watch(self):
        stop = self.watching = threading.Event()
        self.outages = watch.Outages()

        def loop():
            while not stop.is_set():
                ok = watch.online()
                self.jobs.put(lambda ok=ok, now=time.time():
                              self.watch_result(stop, ok, now))
                stop.wait(watch.INTERVAL)

        threading.Thread(target=loop, daemon=True).start()

    def stop_watch(self):
        """Also records an outage that is still going on."""
        if self.watching:
            self.watching.set()
            self.watching = None
            # No notice: the watch is stopped, the connection did not return.
            self.record(self.outages.close(time.time()), False)

    def watch_result(self, stop, ok, now):
        if stop is self.watching:  # not a late answer of a stopped watcher
            self.record(self.outages.feed(ok, now))

    def record(self, event, notify=True):
        if not event:
            return
        clock = time.strftime("%H:%M:%S", time.localtime(event[1]))
        if event[0] == "down":
            self.say(f"{clock}  связь с интернетом пропала.")
        else:
            self.store.add_outage(event[1], event[2])
            self.save()
            self.say(f"{clock}  связи не было {duration(event[2] - event[1])}.")
            text = f"Связи не было {duration(event[2] - event[1])}"
            if notify and self.store.data.get("online_alert"):
                self.alert("Связь вернулась", text + ".")  # also journalled
            else:
                self.log_event(text)

    def show_outages(self):
        outages = self.store.data.get("outages", [])
        if not outages:
            self.say("Обрывов не записано." if self.store.data.get("watch")
                     else "Обрывов не записано. Включите «Следить за связью».")
            return
        total = sum(end - start for start, end in outages)
        self.say(f"Обрывов: {len(outages)}, всего без связи {duration(total)}. "
                 "Последние:")
        for start, end in outages[-20:]:
            stamp = time.strftime("%d.%m %H:%M:%S", time.localtime(start))
            self.say(f"  {stamp}  {duration(end - start)}")

    def check_link(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Проверяю связь с роутером…")

        def work():
            found = winnet.adapters()
            cards = winnet.links()
            denied = False
            try:
                wireless = wlan.wifi()
            except PermissionError:
                wireless, denied = {}, True
            report = []
            for a in found:
                card = cards.get(a["index"], {})
                times = [winnet.ping(a["ip"], a["gateway"]) for _ in range(10)]
                report += core.link_report(
                    a, card, wireless.get(card.get("guid")), times)
            if denied:
                report.append(
                    "Сведения о Wi-Fi закрыты Windows. Включите: Параметры → "
                    "Конфиденциальность и защита → Расположение, в том числе "
                    "доступ для классических приложений.")
            return report

        self.background(work, self.link_done)

    def link_done(self, report):
        for line in report or ["Подключений с роутером не найдено."]:
            self.say(line)

    def check_routes(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Измеряю (около минуты в худшем случае)…")

        def work():
            found = winnet.adapters()
            results = {}
            for a in found:
                times, sent = {t: [] for t in TARGETS}, 0
                for _ in range(8):
                    for target in TARGETS:
                        sent += 1
                        rtt = winnet.ping(a["ip"], target)
                        if rtt is not None:
                            times[target].append(rtt)
                    time.sleep(0.1)
                results[a["index"]] = core.score(list(times.values()), sent)
            return found, results

        self.background(work, self.routes_done)

    def routes_done(self, outcome):
        found, results = outcome
        if not found:
            self.say("Подключений с интернетом не найдено.")
            return
        for a in found:
            r = results[a["index"]]
            self.say(f"{a['name']}: " + (
                f"пинг {r['avg']:.0f} мс, джиттер {r['jitter']:.0f} мс, "
                f"потери {r['loss']:.0f}%" if r else "нет ответа на ping"))
        current = min(found, key=lambda a: a["total"])["index"]
        best = core.best_route(results, current)
        if len(found) < 2:
            self.say("Подключение одно — выбирать не из чего.")
        elif best is None:
            self.say("Заметно лучшего варианта нет, ничего не меняю.")
        else:
            chosen = next(a for a in found if a["index"] == best)
            if messagebox.askyesno("Маршрут", f"Сделать «{chosen['name']}» основным?\n"
                                   "Если это мобильный интернет, учтите тариф."):
                self.apply_route(found, chosen)

    def apply_route(self, found, chosen):
        saved = self.store.data.setdefault("metrics", {})
        for a in found:  # remember originals only once
            saved.setdefault(a["name"], None if a["auto"] else a["metric"])
        self.save()

        def work():
            for a in found:
                winnet.set_metric(a["index"], 5 if a is chosen else 100)

        self.background(work, lambda _: self.say(f"Основное: {chosen['name']}."))

    def check_mtu(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Подбираю MTU…")

        def work():
            found = winnet.adapters()
            if not found:
                return None
            a = min(found, key=lambda x: x["total"])

            for target in TARGETS:  # one server may ignore large pings
                def fits(size):
                    return any(winnet.ping(a["ip"], target, size, True) is not None
                               for _ in range(3))

                mtu = core.find_mtu(fits)
                if mtu:
                    return a, mtu
            return a, None

        self.background(work, self.mtu_done)

    def mtu_done(self, outcome):
        if outcome is None or outcome[1] is None:
            self.say("Не удалось измерить (нет подключения или ping заблокирован).")
            return
        a, mtu = outcome
        self.say(f"{a['name']}: сейчас MTU {a['mtu']}, проходит без фрагментации {mtu}.")
        # MAX_MTU is the measuring limit: never shrink jumbo frames because of it.
        if mtu >= min(a["mtu"], core.MAX_MTU):
            self.say("Менять нечего.")
        elif messagebox.askyesno("MTU", f"Установить MTU {mtu} для «{a['name']}»?"):
            self.store.data.setdefault("mtu", {}).setdefault(a["name"], a["mtu"])
            self.save()
            self.background(lambda: winnet.set_mtu(a["index"], mtu),
                            lambda _: self.say(f"MTU изменён на {mtu}."))

    def restore(self):
        metrics = dict(self.store.data.get("metrics", {}))
        mtus = dict(self.store.data.get("mtu", {}))
        marked = self.restore_nla()
        if not metrics and not mtus:
            if not marked:
                self.say("Программа ничего не меняла.")
            return

        def work():
            failed = []
            # Indexes can change after a reboot, so settings are kept by name.
            current = winnet.interfaces()
            for key, group, apply in (("metrics", metrics, winnet.set_metric),
                                      ("mtu", mtus, winnet.set_mtu)):
                for name, value in group.items():
                    index = current.get(name, name if name.isdigit() else None)
                    try:
                        if index is None:
                            raise OSError("adapter not found")
                        apply(index, value)
                    except (OSError, subprocess.SubprocessError):
                        failed.append((key, name))
            return failed

        def done(failed):
            for key, group in (("metrics", metrics), ("mtu", mtus)):
                self.store.data[key] = {i: v for i, v in group.items()
                                        if (key, i) in failed}
            self.save()
            self.say("Часть адаптеров отключена — подключите их и повторите."
                     if failed else "Исходные настройки возвращены.")

        self.background(work, done)

    # -------------------------------------------------------------------
    def save(self):
        self.saved = time.monotonic()
        try:
            self.store.save()
            self.save_failed = False
        except OSError:
            self.save_failed = True  # shown in the status line

    def stop_tick(self):
        if self.after_id:
            self.root.after_cancel(self.after_id)

    def close(self):
        # Those of the game mode and of a metered network end by themselves
        # below: nothing to ask.
        pauses = [n for n in self.store.data.get("pause", {})
                  if not self.paused_by_game(n)
                  and not self.paused_by_metered(n)]
        lift = False
        if pauses:
            lift = messagebox.askyesnocancel(
                "Паузы", "Снять паузы перед выходом?\nИначе программы останутся "
                "заблокированы до следующего запуска TrafficGuard.\n\n"
                "«Отмена» — не выходить.")
            if lift is None:
                return
        if lift:
            # No tick while unblocking: an error box would let the schedule
            # pause a program again.
            self.stop_tick()
            for name in pauses:
                # The schedule pauses it again after the next start.
                self.store.data.get("schedule_done", {}).pop(name, None)
                self.store.data.get("saver_done", {}).pop(name, None)
                self.store.data.get("category_paused", {}).pop(name, None)
                self.store.data.get("focus", {}).get("paused", {}).pop(name, None)
                self.store.data.get("solo", {}).get("paused", {}).pop(name, None)
                error = self.unblock(name)
                if error:
                    messagebox.showerror("Не удалось разблокировать", error)
        self.stop_tick()
        self.stop_tray()
        self.shutdown_game()
        errors = self.lift_metered()
        if errors:
            messagebox.showerror("Не все паузы фона сняты",
                                 "\n".join(errors[:10]))
        self.end_all_allowed()
        try:
            self.remember_ui()
        except (tk.TclError, AttributeError):
            pass  # cosmetic: must never stop the exit below
        try:
            self.close_more()
            self.stop_share()
            self.cancel_power()
            self.stop_waiting()
            self.end_auto()
            self.end_priority()
            self.monitor.stop()  # also delivers what is still buffered
        finally:
            try:
                self.stop_watch()
                self.collect()  # the traffic since the last tick
                self.end_transfers()
                self.save()
            finally:
                self.root.destroy()


def main():
    if os.name != "nt":
        sys.exit("TrafficGuard работает только в Windows 10/11.")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        args = sys.argv[1:]
        if not getattr(sys, "frozen", False):
            args = [os.path.abspath(__file__), *args]
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, subprocess.list2cmdline(args), None, 1)
        return
    # use_last_error: ctypes may overwrite GetLastError between two calls.
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True, winmode=0x800)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    mutex = kernel32.CreateMutexW(None, False, "Global\\TrafficGuard")
    # 183: already exists; 5: it belongs to another administrator.
    if ctypes.get_last_error() in (183, 5):
        if "--minimized" not in sys.argv:
            # The new process may take the foreground: it passes that on.
            ctypes.windll.user32.AllowSetForegroundWindow(-1)
            if finishing.ask_to_show(os.path.dirname(DATA)):
                return
        ctypes.windll.user32.MessageBoxW(None, "TrafficGuard уже запущен.", "TrafficGuard", 0)
        return
    try:  # crisp text on scaled screens; must precede the first window
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (OSError, AttributeError):
        pass
    root = tk.Tk()
    app = App(root)
    if "--minimized" in sys.argv:
        app.start_hidden()
    else:
        app.announce_version()
    root.mainloop()
    del mutex


if __name__ == "__main__":
    main()
