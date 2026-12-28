"""Added in 1.9: speed units, session counter, warning about heavy upload,
remembered window layout, port check, external address and hotkeys."""
import collections
import os
import re
import socket
import sys
import time
import tkinter as tk
import urllib.request
from tkinter import simpledialog, ttk

import core
import dashboard
import insight
import winnet

UPLOAD_PERIOD = 600                # seconds in which the upload is summed
UPLOAD_HEAVY = 200 * 1024 * 1024   # bytes of one program in that period
UPLOAD_QUIET = 3600                # no second warning about it for so long
PORT_TRIES = 4
TRACE = "https://speed.cloudflare.com/cdn-cgi/trace"

HOTKEYS = (
    ("Ctrl+1, 2, 3, 4", "Трафик, История, Подключение, Игры"),
    ("Ctrl+G", "игровой режим: включить или выключить"),
    ("Ctrl+F", "поиск программы"),
    ("Esc", "очистить поиск, закрыть окно"),
    ("Enter", "подробности о выбранной программе"),
    ("Delete", "заблокировать выбранную программу"),
    ("F2", "дневной лимит выбранной программы"),
    ("Ctrl+M", "мини-окно"),
    ("Ctrl+E", "экспорт истории в CSV"),
    ("Ctrl+C", "в таблице — строку программы, иначе — сведения о ней"),
    ("Shift+F10, Menu", "меню выбранной программы"),
    ("Ctrl+J", "журнал событий"),
    ("Ctrl+B", "расчётный период и пакеты"),
    ("Ctrl+R", "замер расхода"),
    ("Ctrl+K", "компактный вид"),
    ("Ctrl+L", "все мои правила"),
    ("Ctrl+N", "добавить программу из файла"),
    ("Ctrl+P", "все функции: поиск по названию"),
    ("Ctrl+D (в поиске)", "добавить функцию в избранное или убрать"),
    ("Ctrl+H", "обзор: всё важное на одном экране"),
    ("Ctrl+U", "последний час: кто качал по минутам"),
    ("Ctrl+I", "что сейчас включено"),
    ("Ctrl+Y", "журнал загрузок: кто, когда и сколько"),
    ("Ctrl+C", "в таблице: копировать строку выбранной программы"),
    ("Ctrl и «+», «−», 0", "масштаб интерфейса: крупнее, мельче, обычный"),
    ("F1", "эта справка"),
)

GEOMETRY = re.compile(r"(\d+)x(\d+)\+(-?\d+)\+(-?\d+)")


class Polish:
    """Part of App."""

    def init_polish(self):
        self.session = [0, 0]      # sent, received since the start or a reset
        self.session_peak = 0
        self.session_apps = {}     # name -> [sent, received], same span
        self.uploads = collections.deque()  # (time, {program: bytes sent})
        self.upload_alerted = {}   # name -> time of the last warning
        self.help_window = None

    # ----- speed units ------------------------------------------------------
    def rate(self, speed):
        """A speed in the units the user has chosen."""
        if self.store.data.get("speed_bits"):
            return insight.bit_rate(speed)
        return core.human(speed) + "/с"

    def toggle_bits(self):
        self.store.data["speed_bits"] = not self.store.data.get("speed_bits")
        self.save()
        self.refresh()

    # ----- session counter --------------------------------------------------
    def session_step(self, elapsed):
        sent = sum(f[0] for f in self.flows.values())
        received = sum(f[1] for f in self.flows.values())
        self.session[0] += sent
        self.session[1] += received
        self.session_peak = max(self.session_peak, (sent + received) / elapsed)
        for name, (up, down) in self.flows.items():
            item = self.session_apps.setdefault(name, [0, 0])
            item[0] += up
            item[1] += down

    def reset_session(self):
        self.session, self.session_peak = [0, 0], 0
        self.session_apps = {}
        self.refresh()

    def session_line(self):
        return (f"\nс запуска: {core.human(sum(self.session))}"
                f"\nпик {self.rate(self.session_peak)}")

    # ----- heavy upload -----------------------------------------------------
    def upload_step(self, now=None):
        """Warn when one program has sent a lot in a short time."""
        if not self.store.data.get("upload_alert"):
            self.uploads.clear()
            return
        now = time.monotonic() if now is None else now
        sent = {n: f[0] for n, f in self.flows.items() if f[0]}
        if sent:
            self.uploads.append((now, sent))
        while self.uploads and now - self.uploads[0][0] > UPLOAD_PERIOD:
            self.uploads.popleft()
        if not sent:
            return
        own = os.path.basename(sys.executable).lower()  # our upload test
        for name in sent:
            if name in (own, core.UNKNOWN) or now - self.upload_alerted.get(
                    name, float("-inf")) < UPLOAD_QUIET:
                continue
            total = sum(item.get(name, 0) for _, item in self.uploads)
            if total >= UPLOAD_HEAVY:
                self.upload_alerted[name] = now
                self.alert("Большая отдача", f"{name} отправил "
                           f"{core.human(total)} за последние "
                           f"{UPLOAD_PERIOD // 60} минут.")

    def toggle_upload_alert(self):
        self.store.data["upload_alert"] = not self.store.data.get("upload_alert")
        self.save()

    # ----- remembered layout ------------------------------------------------
    def restore_view(self):
        """Page, table and periods as they were left; before build()."""
        ui = self.store.data.get("ui", {})
        self.page = ui.get("page", self.page)
        self.sort = tuple(ui.get("sort", self.sort))
        self.period_key = ui.get("period", self.period_key)
        self.history_days = ui.get("history_days", self.history_days)
        self.active_only.set(ui.get("active_only", False))
        self.filter_key = ui.get("filter", self.filter_key)

    def restore_window(self, width, height):
        """Saved size and place, else the default size. A place outside the
        main screen is ignored: that monitor may be gone."""
        ui = self.store.data.get("ui", {})
        screen = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        place = ""
        found = GEOMETRY.fullmatch(ui.get("geometry", ""))
        if found:
            w, h, x, y = map(int, found.groups())
            width = max(min(w, screen[0]), min(width, self.theme.px(980)))
            height = max(min(h, screen[1]), min(height, self.theme.px(640)))
            if -20 <= x < screen[0] - 100 and 0 <= y < screen[1] - 100:
                place = f"+{x}+{y}"
        self.root.geometry(f"{width}x{height}{place}")
        if ui.get("zoomed"):
            try:
                self.root.state("zoomed")
            except tk.TclError:
                pass  # only Windows knows this state

    def remember_ui(self):
        ui = self.store.data.setdefault("ui", {})
        ui.update(page=self.page, sort=list(self.sort), # "Since the start" is empty at the next start.
                  period="today" if self.period_key == "session"
                  else self.period_key,
                  history_days=self.history_days,
                  active_only=bool(self.active_only.get()),
                  filter=self.filter_key)
        if getattr(self, "tree", None):
            ui["widths"] = {key: min(max(int(self.tree.column(key, "width")), 1),
                                     2000) for key in
                            ("speed", "down", "up", "today", "limit")}
        # A hidden or minimized window has no size worth keeping.
        state = self.root.state()
        if state == "normal" and self.root.winfo_width() > 100:
            ui["geometry"] = self.root.geometry()
            ui["zoomed"] = False
        elif state == "zoomed":
            ui["zoomed"] = True
        self.remember_mini()

    def remember_mini(self):
        if self.mini and self.mini.winfo_ismapped():
            self.store.data.setdefault("ui", {})["mini"] = [
                self.mini.winfo_x(), self.mini.winfo_y()]

    def place_mini(self):
        place = self.store.data.get("ui", {}).get("mini")
        if (place and 0 <= place[0] < self.root.winfo_screenwidth() - 50
                and 0 <= place[1] < self.root.winfo_screenheight() - 50):
            self.mini.geometry(f"+{place[0]}+{place[1]}")

    # ----- hotkeys ------------------------------------------------------------
    def bind_hotkeys(self):
        root = self.root
        root.bind("<F1>", lambda _: self.show_help())
        for latin, cyrillic, run in (("m", "softsign", self.show_mini),
                                     ("e", "u", self.export),
                                     ("j", "o", self.show_journal),
                                     ("b", "i", self.show_budget),
                                     ("r", "ka", self.show_meter),
                                     ("k", "el", self.toggle_compact),
                                     ("l", "de", self.show_rules),
                                     ("n", "te", self.ask_program),
                                     ("p", "ze", self.show_palette),
                                     ("g", "pe", self.toggle_game)):
            for key in dashboard.ctrl_keys(latin, cyrillic):
                root.bind(key, lambda _, run=run: run())

    def bind_table_keys(self):
        # On the table only: Delete in the search field must stay Delete.
        for key, index, command in (("<Delete>", 0, self.block_selected),
                                    ("<F2>", 2, self.limit_selected)):
            self.tree.bind(key, lambda _, i=index, run=command: (
                None if self.actions[i].instate(["disabled"]) else run()))

    def bind_copy_keys(self):
        for key in dashboard.ctrl_keys("c", "es"):
            self.tree.bind(key, lambda _: (
                self.copy_details() if self.tree.selection() else None))

    def show_help(self):
        if self.help_window and self.help_window.winfo_exists():
            self.raise_window(self.help_window)
            return
        px, c = self.theme.px, self.theme.c
        window = self.help_window = tk.Toplevel(self.root, background=c["bg"])
        window.title("Горячие клавиши — TrafficGuard")
        window.resizable(False, False)
        window.bind("<Escape>", lambda _: window.destroy())
        box = ttk.Frame(window, padding=px(18))
        box.pack(fill="both", expand=True)
        for row, (key, text) in enumerate(HOTKEYS):
            ttk.Label(box, text=key, style="Muted.TLabel").grid(
                row=row, column=0, sticky="w", padx=(0, px(18)), pady=px(2))
            ttk.Label(box, text=text).grid(row=row, column=1, sticky="w")
        window.focus_set()

    # ----- one program ------------------------------------------------------
    def copy_details(self):
        name = self.selected()
        if name:
            self.root.clipboard_clear()
            self.root.clipboard_append(insight.program_summary(
                self.store, name, self.known_paths(name)))

    # ----- connection page --------------------------------------------------
    def check_port(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        text = simpledialog.askstring(
            "Проверить порт", "Адрес и порт, например example.com:443",
            parent=self.root,
            initialvalue=insight.join_address(
                self.store.data.get("ping_host", "example.com"), 443))
        if not (text or "").strip():
            return
        host, port = insight.split_address(text)
        if not host or not port:
            self.say("Нужны адрес и порт от 1 до 65535, например example.com:443.")
            return
        self.say(f"Порт {port} на {host}: проверяю по TCP…")

        def work():
            times, problem = [], ""
            try:  # looked up once, outside of the measured time
                address = socket.getaddrinfo(
                    host, port, type=socket.SOCK_STREAM)[0][4][:2]
            except (socket.gaierror, UnicodeError):
                raise OSError(f"адрес {host} не найден") from None
            for _ in range(PORT_TRIES):
                started = time.monotonic()
                try:
                    with socket.create_connection(address, 3):
                        times.append((time.monotonic() - started) * 1000)
                except ConnectionRefusedError:
                    problem = "сервер отказал в соединении (порт закрыт)"
                except OSError:
                    problem = "нет ответа (порт фильтруется или сервер выключен)"
                time.sleep(0.2)
            return host, port, times, problem

        self.background(work, self.port_done)

    def port_done(self, outcome):
        host, port, times, problem = outcome
        if not times:
            self.say(f"{host}:{port} — {problem}.")
            return
        self.say(f"{host}:{port} открыт, соединение за "
                 f"{sum(times) / len(times):.0f} мс "
                 f"(удачно {len(times)} из {PORT_TRIES}).")

    def my_address(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Спрашиваю внешний адрес у Cloudflare…")

        def work():
            request = urllib.request.Request(TRACE, headers={
                "User-Agent": f"TrafficGuard/{core.VERSION}"})
            with urllib.request.urlopen(request, timeout=10) as reply:
                text = reply.read(4096).decode("utf-8", "replace")
            found = insight.parse_trace(text)
            if not found:
                raise OSError("сервер не сообщил адрес")
            local = []
            if os.name == "nt":
                try:
                    local = [(a["name"], a["ip"]) for a in winnet.adapters()]
                except OSError:
                    pass  # the external address is still worth showing
            return found, local

        self.background(work, self.address_done)

    def address_done(self, outcome):
        (address, country), local = outcome
        self.say(f"Внешний адрес: {address}"
                 + (f" (страна: {country})" if country else ""))
        for name, ip in local:
            self.say(f"  в локальной сети, {name}: {ip}")
