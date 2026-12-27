"""The game mode: the page "Игры", the overlay and everything that starts and
ends with a game. The logic without a window is in game.py."""
import collections
import datetime
import os
import socket
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import auto
import core
import game
import layout
import watch
import winnet
import wlan
from widgets import Card, Chart

PING_EVERY = 1.0
SERVER_TRIES = 5          # unanswered pings before a silent server is left
SERVER_MIN = 10 * 1024    # bytes over UDP that make an address the server
RETRY = 60


def source_address(target):
    """The address of this PC on the way to the target. Nothing is sent."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.connect((target, 9))
        return sock.getsockname()[0]


class PingChart(Chart):
    """data: ms or None of the last samples; None is a lost one."""

    def redraw(self):
        self.delete("all")
        width, height = self.winfo_width(), self.winfo_height()
        px, c = self.theme.px, self.theme.c
        top, bottom, left = px(24), height - px(8), px(12)
        right = width - px(12)
        good = [ms for ms in self.data if ms is not None]
        peak = max(good + [60])
        for part in (0, 0.5, 1):
            y = bottom - (bottom - top) * part
            self.create_line(left, y, right, y, fill=c["line"])
        step = (right - left) / (game.WINDOW - 1)
        first = right - step * (len(self.data) - 1)
        line = []
        for i, ms in enumerate(self.data):
            x = first + i * step
            if ms is None:
                self.create_line(x, top, x, bottom, fill=c["danger"],
                                 width=px(2))
                if len(line) >= 4:
                    self.create_line(*line, fill=c["accent"], width=px(2))
                line = []
            else:
                line += [x, bottom - (bottom - top) * ms / peak]
        if len(line) >= 4:
            self.create_line(*line, fill=c["accent"], width=px(2))
        text = (f"Пинг, мс · максимум {max(good):.0f}" if good
                else "Пинг появится после включения режима или проверки")
        self.create_text(left, px(12), anchor="w", text=text,
                         fill=c["muted"], font=self.theme.font(9))


class Game:
    """Part of App; comes first in its bases."""

    game_live = game_monitoring = False
    game_ping_stop = None
    overlay = games_window = None
    game_widgets = None
    sleep_timer = None

    def init_game(self):
        self.game_stats = game.PingStats()
        self.game_ping_stop = None
        self.game_monitoring = False   # ping without a game, asked for
        self.game_target = self.game_server = None
        self.server_bytes = collections.Counter()
        self.game_server_reply = None    # the address that has answered pings
        self.server_misses = 0
        self.game_dismissed = None     # switched off by hand while it runs
        self.game_dismissed_seen = 0.0
        self.game_seen = 0.0
        self.game_retry = {}
        self.game_traffic = [0, 0]     # the game, everything else
        self.game_culprits = collections.Counter()
        self.game_updates_at = float("-inf")
        self.game_lag_at = self.game_lag_logged = float("-inf")
        self.game_note = ""            # a reminder shown in the overlay
        self.game_note_until = 0.0
        self.next_break = 0
        self.day_warned = None
        self.overlay_hidden = False

    # ----- state ------------------------------------------------------------
    def game_options(self):
        return game.settings(self.store.data)

    def game_active(self):
        return bool(self.store.data.get("game"))

    def game_name(self):
        return (self.store.data.get("game") or {}).get("name") or ""

    def game_quiet(self):
        return self.game_active() and self.game_options()["quiet"]

    def game_holds_updates(self):
        return self.game_active() and self.game_options()["updates"]

    def set_game_option(self, key, value):
        self.store.data.setdefault("game_opts", {})[key] = value
        self.save()
        if key == "overlay":
            self.overlay_hidden = False
        if self.game_active():
            self.game_hold()
            self.game_updates_at = float("-inf")
            self.game_limit_updates()
            self.qos_retry = 0.0
            self.priority_step()
            self.update_overlay()
        self.update_game_page()

    # ----- what the other parts do differently during a game ----------------
    def quiet_now(self):
        return self.game_quiet() or super().quiet_now()

    def speed_daily_step(self, now=None):
        if not self.game_quiet():  # a speed test is the worst lag there is
            super().speed_daily_step(now)

    def update_step(self):
        if not self.game_quiet():
            super().update_step()

    def device_step(self, now=None):
        if not self.game_quiet():
            super().device_step(now)

    def wanted_qos(self, rule, active):
        wanted = super().wanted_qos(rule, active)
        if not self.game_active():
            return wanted
        return game.qos(wanted, self.game_name(), self.game_options())

    def limit_updates(self, bytes_per_second):
        if self.game_holds_updates():
            bytes_per_second = min(bytes_per_second, game.UPDATES_BYTES)
        super().limit_updates(bytes_per_second)

    def paused_by_game(self, name):
        data = self.store.data
        until = data.get("pause", {}).get(name)
        return (until is not None
                and (data.get("game") or {}).get("paused", {}).get(name) == until)

    def paused_by_mode(self, name):
        return self.paused_by_game(name) or super().paused_by_mode(name)

    # ----- detection, start and end -----------------------------------------
    def front_program(self):
        try:
            name = winnet.foreground_name()
        except (OSError, AttributeError):
            return None
        return core.printable(name) if name else None

    def game_step(self, elapsed):
        if self.closing:
            return
        self.sleep_step()
        data, now = self.store.data, time.monotonic()
        current = data.get("game")
        if current and not self.game_live:
            self.end_game(record=False)  # left over from a crash
            current = None
        if current and elapsed > watch.GAP:
            current["since"] += int(elapsed)  # the PC slept: nobody played
        opts = self.game_options()
        front = self.front_program() if current or opts["auto"] else None
        found = front if game.is_game(front, data) else None
        busy = lambda name: (front == name
                             or self.speed.get(name, 0) >= 1024)
        if self.game_dismissed:
            if busy(self.game_dismissed):
                self.game_dismissed_seen = now
            elif now - self.game_dismissed_seen > game.IDLE:
                self.game_dismissed = None
        if not current:
            if opts["auto"] and found and found != self.game_dismissed:
                self.start_game(found, manual=False)
        else:
            name = current["name"]
            if found and found != name:
                current["name"] = name = found  # another game took over
                self.reset_server()
                self.log_event(f"Игра: {game.title(found, data)}")
            if not name or busy(name):
                self.game_seen = now
            if not current["manual"] and now - self.game_seen > game.IDLE:
                self.end_game()
            else:
                self.game_session_step(elapsed, now)
        self.update_overlay()
        self.update_game_page()

    def game_session_step(self, elapsed, now):
        name = self.game_name()
        for program, (sent, received) in self.flows.items():
            self.game_traffic[program != name] += sent + received
        self.game_start_ping()  # also if the start was cut short by an error
        self.game_hold()
        self.find_server(name)
        self.game_limit_updates()
        self.game_reminders()

    def start_game(self, name, manual):
        data = self.store.data
        data["game"] = {"name": name or "", "since": int(time.time()),
                        "paused": {}, "manual": manual}
        self.game_live = True
        self.game_seen = time.monotonic()
        self.game_stats = game.PingStats()
        self.game_traffic = [0, 0]
        self.game_culprits.clear()
        self.game_retry.clear()
        self.game_note, self.overlay_hidden = "", False
        self.next_break = self.game_options()["break_min"] * 60
        self.game_dismissed = None
        self.reset_server()
        self.game_start_ping()
        self.game_hold()
        self.game_updates_at = float("-inf")
        self.game_limit_updates()
        self.qos_retry, self.qos_failed = 0.0, False
        self.priority_step()
        self.log_event("Игровой режим включён: "
                       + game.title(name, data))
        self.update_overlay()
        self.refresh()

    def game_hold(self):
        """Keep the pauses of the mode in line with the game and the switches.

        Once each: a program opened by hand stays open.
        """
        data = self.store.data
        current = data.get("game")
        if not current:
            return
        paused, pause = current["paused"], data.setdefault("pause", {})
        wanted = game.pause_targets(data, current["name"], self.game_options())
        changed, now = False, time.time()
        for name, until in list(paused.items()):
            if pause.get(name) != until:
                continue  # changed by the user or over: no longer ours
            if name not in wanted:
                if not self.unblock(name):
                    del paused[name]
                    changed = True
            elif until - now < game.RENEW:
                pause[name] = paused[name] = int(now) + game.HOLD
                changed = True
        for name in wanted:
            if (name in paused or self.allowed(name) or self.is_solo(name)
                    or (name in data["blocked"] and not self.held(name))
                    or time.monotonic() < self.game_retry.get(name, 0)
                    or not self.known_paths(name)):
                continue
            until = int(now) + game.HOLD
            self.start_pause_until(name, until)
            if name in data["blocked"]:
                paused[name] = until
                changed = True
            else:
                self.game_retry[name] = time.monotonic() + RETRY
        if changed:
            self.save()

    def game_limit_updates(self):
        now = time.monotonic()
        data = self.store.data
        if self.game_holds_updates():
            if now >= self.game_updates_at:
                self.game_updates_at = now + 60
                self.limit_updates(game.UPDATES_BYTES)
        elif "do_before" in data and not data.get("auto_limit"):
            self.restore_updates()

    def end_game(self, record=True):
        """Returns texts of the programs that could not be reopened."""
        data = self.store.data
        current = data.pop("game", None)
        if not current:
            return []
        errors = []
        live, self.game_live = self.game_live, False
        for name, until in current["paused"].items():
            if data.get("pause", {}).get(name) != until:
                continue
            error = self.unblock(name)
            if error:
                errors.append(f"{name}: {error}")
                # Over now: check_pauses tries again at once, not in hours.
                data["pause"][name] = int(time.time())
        if not data.get("auto_limit"):
            self.restore_updates()
        self.updates_at = float("-inf")
        self.monitor.watch_pids = frozenset()
        self.qos_retry = 0.0
        self.priority_step()
        if not self.game_monitoring:
            self.game_stop_ping()
        self.close_overlay()
        if record and live:
            seconds = time.time() - current["since"]
            entry = game.session_record(
                current["since"], seconds, current["name"], self.game_stats,
                *self.game_traffic, self.game_culprits)
            before = list(data.get("game_sessions", []))
            game.add_session(data, entry)
            self.log_event("Игровой режим выключен")
            if seconds >= game.MIN_SESSION and not self.closing:
                self.alert("Игра окончена", "\n".join(
                    game.session_lines(entry, data, before)))
        self.save()
        return errors

    def toggle_game(self):
        if self.game_active():
            name = self.game_name()
            self.end_game()
            if name:  # or the automatic start would switch it on at once
                self.game_dismissed = name
                self.game_dismissed_seen = time.monotonic()
        else:
            if self.game_options()["qos"] and "nla_asked" not in self.__dict__:
                self.nla_asked = True
                self.offer_nla()
            front = self.front_program()
            running = [n for n, speed in self.speed.items()
                       if speed >= 1024 and game.is_game(n, self.store.data)]
            found = front if game.is_game(front, self.store.data) else (
                max(running, key=self.speed.get) if running else None)
            self.start_game(found, manual=True)
        self.update_game_page()
        self.refresh()

    # ----- the server of the game and the ping -------------------------------
    def reset_server(self):
        self.server_bytes.clear()
        self.game_server = self.game_server_reply = None
        self.server_misses = 0

    def find_server(self, name):
        """The public address the game talks to most over UDP."""
        now = time.monotonic()
        self.monitor.watch_pids = frozenset(
            pid for pid, seen in list(self.pids.items())
            if name and seen[0] == name and now - seen[1] < 60)
        for address in list(self.server_bytes):
            self.server_bytes[address] *= 0.95
        self.server_bytes.update(self.monitor.drain_remote())
        if len(self.server_bytes) > 64:
            self.server_bytes = collections.Counter(
                dict(self.server_bytes.most_common(16)))
        for address, size in self.server_bytes.most_common(1):
            if (address != self.game_server and size >= SERVER_MIN
                    and ":" not in address  # the ping here is IPv4 only
                    and size > 2 * self.server_bytes[self.game_server]):
                self.game_server, self.server_misses = address, 0

    def measure_ping(self):
        """(ms or None, what was measured). Runs beside the window."""
        server = self.game_server
        if server and (self.game_server_reply == server
                       or self.server_misses < SERVER_TRIES):
            try:
                ms = winnet.ping(source_address(server), server)
            except (OSError, AttributeError):
                ms = None
            if ms is not None:
                self.game_server_reply = server
                return ms, server
            if self.game_server_reply == server:
                return None, server
            self.server_misses += 1  # many servers never answer a ping
        return auto.latency(), ""

    def game_start_ping(self):
        if self.game_ping_stop:
            return
        stop = self.game_ping_stop = threading.Event()
        self.game_target = None

        def loop():
            while not stop.is_set():
                began = time.monotonic()
                ms, target = self.measure_ping()
                self.jobs.put(lambda ms=ms, target=target:
                              self.game_ping(stop, ms, target))
                stop.wait(max(PING_EVERY - (time.monotonic() - began), 0.2))

        threading.Thread(target=loop, daemon=True).start()

    def game_stop_ping(self):
        if self.game_ping_stop:
            self.game_ping_stop.set()
            self.game_ping_stop = None

    def game_ping(self, stop, ms, target):
        if stop is not self.game_ping_stop:
            return
        stats = self.game_stats
        if target != self.game_target:  # not comparable with the old target
            self.game_target = target
            stats.recent.clear()
            stats.previous = None
        if stats.add(ms) and self.game_active():
            self.game_lag(ms)
        self.update_overlay()
        self.update_game_page()

    def game_lag(self, ms):
        now = time.monotonic()
        self.game_lag_at = now
        if not self.game_options()["lag_log"]:
            return
        skip = {self.game_name(), os.path.basename(sys.executable).lower()}
        name = game.culprit(self.speed, skip | game.VOICE)
        self.game_culprits[name] += 1
        if now - self.game_lag_logged >= 60:  # the journal is not a ping log
            self.game_lag_logged = now
            what = "пакет потерян" if ms is None else f"пинг {ms:.0f} мс"
            self.log_event(f"Лаг в игре: {what}"
                           + (f", сеть занимала {name}" if name else ""))

    def toggle_monitor(self):
        self.game_monitoring = not self.game_monitoring
        if self.game_monitoring:
            if not self.game_active():
                self.game_stats = game.PingStats()
                self.reset_server()
            self.game_start_ping()
        elif not self.game_active():
            self.game_stop_ping()
        self.update_game_page()

    # ----- reminders and timer -----------------------------------------------
    def game_reminders(self):
        current, opts = self.store.data["game"], self.game_options()
        now = time.time()
        played = now - current["since"]
        note = None
        if opts["break_min"] and played >= (self.next_break
                                            or opts["break_min"] * 60):
            self.next_break = played + opts["break_min"] * 60
            note = f"Играете {game.length(played)} — сделайте перерыв"
        if opts["day_min"] and self.day_warned != core.today():
            midnight = datetime.datetime.combine(
                datetime.date.today(), datetime.time()).timestamp()
            total = (game.played_since(
                self.store.data.get("game_sessions", []), midnight)
                + now - max(current["since"], midnight))
            if total >= opts["day_min"] * 60:
                self.day_warned = core.today()
                note = f"Сегодня сыграно уже {game.length(total)}"
        if note:
            self.game_note = note
            self.game_note_until = time.monotonic() + 60
            self.root.bell()
            self.alert("Игровой режим", note)

    def set_minutes(self, key, title, question, high):
        value = simpledialog.askinteger(
            title, question, parent=self.root, minvalue=0, maxvalue=high,
            initialvalue=self.game_options()[key])
        if value is not None:
            self.set_game_option(key, value)
            if key == "break_min" and self.game_active():
                played = time.time() - self.store.data["game"]["since"]
                self.next_break = played + value * 60
            else:
                self.day_warned = None

    def ask_break(self):
        self.set_minutes("break_min", "Перерыв", "Напоминать о перерыве каждые "
                         "… минут (0 — не напоминать):", game.BREAK_MAX)

    def ask_day_limit(self):
        self.set_minutes("day_min", "Время в играх", "Предупредить, когда за "
                         "день сыграно … минут (0 — не нужно):", game.DAY_MAX)

    def ask_sleep_timer(self):
        minutes = simpledialog.askinteger(
            "Выключить по таймеру", "Через сколько минут выключить или "
            "усыпить компьютер? (0 — отменить таймер)", parent=self.root,
            minvalue=0, maxvalue=24 * 60)
        if minutes is None:
            return
        if not minutes:
            self.set_sleep_timer(0, None)
            return
        shutdown = messagebox.askyesnocancel(
            "Выключить по таймеру", "«Да» — выключить компьютер, «Нет» — "
            "перевести в сон.\nПеред этим будет минута на отмену.")
        if shutdown is not None:
            self.set_sleep_timer(minutes, "off" if shutdown else "sleep")

    def set_sleep_timer(self, minutes, action):
        if minutes:
            self.sleep_timer = (time.monotonic() + minutes * 60, action)
            self.log_event(f"Таймер: {'выключение' if action == 'off' else 'сон'}"
                           f" через {minutes} мин")
        elif self.sleep_timer:
            self.sleep_timer = None
            self.log_event("Таймер выключения отменён")
        self.update_game_page()

    def sleep_step(self):
        if self.sleep_timer and time.monotonic() >= self.sleep_timer[0]:
            action = self.sleep_timer[1]
            self.sleep_timer = None
            self.power_reason = ("Сработал таймер", "по таймеру")
            self.power = [action, None]  # with a minute to cancel

    def night_launchers(self):
        """Game launchers download at night only; asked again, they return."""
        data = self.store.data
        names = sorted(n for n, kind in core.HINTS.items()
                       if kind == core.GAMES and self.known_paths(n))
        if not names:
            messagebox.showinfo("Обновления ночью", "Игровые лаунчеры ещё не "
                                "выходили в сеть: запустите их один раз.")
            return
        rules = data.get("schedules", {})
        ours = [n for n in names if rules.get(n) == game.NIGHT]
        free = [n for n in names if n not in rules]
        if ours and not free:
            if messagebox.askyesno("Обновления ночью", "Снять расписание и "
                                   "открыть сеть круглые сутки?\n\n"
                                   + "\n".join(ours)):
                for name in ours:
                    self.set_schedule(name, None)
                self.log_event("Лаунчерам снова открыта сеть круглые сутки")
        elif not free:
            messagebox.showinfo("Обновления ночью", "У всех лаунчеров уже есть "
                                "своё расписание.")
        elif messagebox.askyesno(
                "Обновления ночью", "Открывать сеть лаунчерам только с 01:00 "
                "до 09:00? Днём и вечером они не будут ничего качать (и "
                "играть через них по сети не получится — снимите паузу у "
                "нужного).\n\n" + "\n".join(free)):
            for name in free:
                self.set_schedule(name, list(game.NIGHT))
            self.log_event("Лаунчеры качают только ночью: " + ", ".join(free))
        self.refresh()

    # ----- the overlay --------------------------------------------------------
    def overlay_text(self):
        ping, jitter, loss = self.game_stats.live()
        first = ("пинг —" if ping is None else
                 f"{ping:.0f} мс  ±{jitter:.0f}  потери {loss:.0f}%")
        speed = self.speed.get(self.game_name(), 0)
        since = (self.store.data.get("game") or {}).get("since", time.time())
        lines = [first, f"{self.rate(speed)} · "
                        f"{game.length(time.time() - since)}"]
        if self.game_note and time.monotonic() < self.game_note_until:
            lines.append(self.game_note)
        return "\n".join(lines)

    def update_overlay(self):
        if (not self.game_active() or not self.game_options()["overlay"]
                or self.overlay_hidden):
            self.close_overlay()
            return
        if not (self.overlay and self.overlay.winfo_exists()):
            self.build_overlay()
        lag = time.monotonic() - self.game_lag_at < 3
        self.overlay_label.config(
            text=self.overlay_text(),
            foreground=self.theme.c["danger" if lag else "text"])

    def build_overlay(self):
        px, c = self.theme.px, self.theme.c
        window = self.overlay = tk.Toplevel(self.root, background=c["accent"])
        window.title("Оверлей — TrafficGuard")
        window.overrideredirect(True)
        window.attributes("-topmost", True)
        try:
            window.attributes("-alpha", 0.85)
        except tk.TclError:
            pass
        label = self.overlay_label = tk.Label(
            window, justify="left", background=c["card"],
            font=self.theme.font(10, True), padx=px(10), pady=px(6))
        label.pack(padx=1, pady=1)
        place = self.store.data.get("game_opts", {}).get("overlay_at")
        if not (place and 0 <= place[0] < self.root.winfo_screenwidth() - px(40)
                and 0 <= place[1] < self.root.winfo_screenheight() - px(40)):
            place = [self.root.winfo_screenwidth() - px(260), px(10)]
        window.geometry(f"+{place[0]}+{place[1]}")
        grab = [0, 0]

        def press(event):
            grab[:] = (event.x_root - window.winfo_x(),
                       event.y_root - window.winfo_y())

        def drag(event):
            window.geometry(f"+{event.x_root - grab[0]}+{event.y_root - grab[1]}")

        def drop(_):
            self.store.data.setdefault("game_opts", {})["overlay_at"] = [
                window.winfo_x(), window.winfo_y()]
            self.save()

        def hide(_):
            self.overlay_hidden = True
            self.close_overlay()

        label.bind("<ButtonPress-1>", press)
        label.bind("<B1-Motion>", drag)
        label.bind("<ButtonRelease-1>", drop)
        label.bind("<Double-Button-1>", hide)
        label.bind("<Button-3>", hide)

    def close_overlay(self):
        if self.overlay and self.overlay.winfo_exists():
            self.overlay.destroy()
        self.overlay = None

    # ----- the page -------------------------------------------------------------
    def build_games(self, frame):
        px, dense = self.theme.px, self.theme.dense
        # A large size of the interface on a laptop screen: scrolls, or the
        # switches at the bottom would be cut off.
        frame = layout.scrollable(frame, self.theme.c["bg"])
        self.heading(frame, "Игровой режим",
                     "Убирает фоновые загрузки, следит за пингом и показывает, "
                     "кто мешает. Ctrl+G — включить или выключить.")
        widgets = self.game_widgets = {}
        top = ttk.Frame(frame)
        top.pack(fill="x")
        widgets["toggle"] = ttk.Button(top, command=self.toggle_game)
        widgets["toggle"].pack(side="right")
        widgets["status"] = ttk.Label(top, justify="left")
        widgets["status"].pack(side="left", fill="x", expand=True)
        widgets["status"].bind("<Configure>", lambda event:
                               event.widget.config(wraplength=event.width))
        cards = ttk.Frame(frame)
        cards.pack(fill="x", pady=px(4 if dense else 10))
        for column, (key, title) in enumerate((
                ("ping", "ПИНГ"), ("jitter", "ДЖИТТЕР"), ("loss", "ПОТЕРИ"),
                ("grade", "ОЦЕНКА СВЯЗИ"))):
            card = widgets[key] = Card(cards, self.theme, title)
            card.grid(row=0, column=column, sticky="nsew",
                      padx=(0 if column == 0 else px(10), 0))
            cards.columnconfigure(column, weight=1, uniform="game")
        widgets["chart"] = PingChart(frame, self.theme, 70 if dense else 120)
        widgets["chart"].pack(fill="x")

        # Packed from the bottom first: they must not be what does not fit.
        def row(buttons):
            bar = ttk.Frame(frame)
            bar.pack(side="bottom", fill="x", pady=(px(2 if dense else 6), 0))
            made = []
            for text, command in buttons:
                button = ttk.Button(bar, text=text, command=command)
                made.append(button)
            layout.fit_row(bar, made, gap=px(8))
            return made

        row((("Мои игры…", self.show_my_games),
             ("Лаунчеры — только ночью…", self.night_launchers),
             ("Выключить ПК по таймеру…", self.ask_sleep_timer)))
        widgets["monitor"] = row((
            ("Следить за пингом", self.toggle_monitor),
            ("Проверка перед игрой", self.game_check),
            ("Мои сессии", self.show_sessions),
            ("Кто виноват в лагах", self.show_lag_culprits)))[0]

        switches = ttk.Frame(frame)
        switches.pack(fill="x", pady=(px(4 if dense else 10), 0))
        opts = self.game_options()
        widgets["vars"] = {}
        for number, (key, text, _) in enumerate(game.OPTIONS):
            chosen = widgets["vars"][key] = tk.BooleanVar(
                master=switches, value=opts[key])
            ttk.Checkbutton(
                switches, text=text, variable=chosen,
                command=lambda k=key, v=chosen: self.set_game_option(k, v.get()),
                style="Game.TCheckbutton"
            ).grid(row=number // 2, column=number % 2, sticky="w",
                   padx=(0, px(16)), pady=px(0 if dense else 2))
        # Long texts wrap to two columns instead of leaving the window.
        switches.columnconfigure((0, 1), weight=1, uniform="switch")
        switches.bind("<Configure>", lambda event: ttk.Style(self.root).configure(
            "Game.TCheckbutton", wraplength=max(event.width // 2 - px(44), 1)))
        widgets["break"] = ttk.Button(switches, command=self.ask_break)
        widgets["day"] = ttk.Button(switches, command=self.ask_day_limit)
        for column, key in enumerate(("break", "day")):
            widgets[key].grid(row=len(game.OPTIONS) // 2, column=column,
                              sticky="w", pady=(px(2 if dense else 6), 0))
        self.update_game_page()

    def game_status_text(self):
        data = self.store.data
        current = data.get("game")
        if current:
            paused = [n for n in current["paused"] if self.paused_by_game(n)]
            text = (f"● Включён: {game.title(current['name'], data)} · "
                    f"{game.length(time.time() - current['since'])}")
            if paused:
                text += f" · на паузе: {', '.join(sorted(paused)[:6])}"
                if len(paused) > 6:
                    text += f" и ещё {len(paused) - 6}"
        elif self.game_options()["auto"]:
            text = "○ Жду запуска игры"
        else:
            text = "○ Выключен"
        if self.sleep_timer:
            action = "Выключение" if self.sleep_timer[1] == "off" else "Сон"
            left = max(int(self.sleep_timer[0] - time.monotonic() + 59) // 60, 0)
            text += f" · {action.lower()} через {left} мин"
        return text

    def update_game_page(self):
        widgets = self.game_widgets
        if (not widgets or self.page != "games"
                or not widgets["toggle"].winfo_exists()):
            return
        active = self.game_active()
        widgets["toggle"].config(
            text="■ Выключить игровой режим" if active
            else "▶ Включить игровой режим",
            style="TButton" if active else "Accent.TButton")
        widgets["status"].config(
            text=self.game_status_text(),
            foreground=self.theme.c["accent" if active else "muted"])
        widgets["monitor"].config(
            text="✓ Слежу за пингом" if self.game_monitoring
            else "Следить за пингом")
        ping, jitter, loss = self.game_stats.live()
        measured = bool(self.game_stats.recent)
        target = (f"сервер игры {self.game_target}" if self.game_target
                  else "до интернета")
        widgets["ping"].show("—" if ping is None else f"{ping:.0f} мс",
                             target if measured else "не измерялся")
        widgets["jitter"].show(f"±{jitter:.0f} мс" if ping is not None else "—",
                               "разброс пинга")
        widgets["loss"].show(f"{loss:.0f}%" if measured else "—",
                             f"скачков: {self.game_stats.spikes}")
        mark = game.grade(ping, jitter, loss) if measured else None
        widgets["grade"].show(mark or "—",
                              game.VERDICTS[mark] if mark else "за 30 секунд")
        widgets["chart"].show(self.game_stats.recent)
        opts = self.game_options()
        for key, chosen in widgets["vars"].items():
            chosen.set(opts[key])
        widgets["break"].config(
            text=f"Перерыв каждые {opts['break_min']} мин" if opts["break_min"]
            else "Напоминать о перерыве…")
        widgets["day"].config(
            text=f"Игры: до {opts['day_min']} мин в день" if opts["day_min"]
            else "Лимит времени в играх…")

    # ----- reports ------------------------------------------------------------
    def game_check(self):
        def work():
            samples = []
            for _ in range(12):
                samples.append(auto.latency())
                time.sleep(0.25)
            try:
                wifi = wlan.wifi()
            except (OSError, AttributeError):
                wifi = {}  # also a refused access to the location
            return samples, wifi

        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            messagebox.showinfo("Проверка перед игрой",
                                "Подождите, идёт предыдущая операция…")
            return
        self.say("Проверяю связь перед игрой (около 5 секунд)…")

        def done(result):
            busy = sorted(((n, s) for n, s in self.speed.items()
                           if s >= game.CULPRIT and n != core.UNKNOWN),
                          key=lambda item: -item[1])
            self.say("Проверка перед игрой готова.")
            self.text_window("Проверка перед игрой", game.readiness_lines(
                *result, busy, self.firewall_off))

        self.background(work, done)

    def show_sessions(self):
        self.text_window(
            "Мои игровые сессии", game.history_lines(self.store.data),
            extra=(("Сохранить в CSV…", self.export_sessions),))

    def export_sessions(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile=f"trafficguard-games-{core.today()}.csv")
        if path:
            try:
                game.export_csv(self.store.data, path)
            except OSError as error:
                messagebox.showerror("Не удалось сохранить", str(error))

    def show_lag_culprits(self):
        total = collections.Counter(self.game_culprits
                                    if self.game_active() else {})
        for item in self.store.data.get("game_sessions", [])[-10:]:
            total.update(item["culprits"])
        lines = [game.lag_reason(total), ""]
        for name, count in total.most_common():
            lines.append(f"  {count:5d}  {name or 'лишних загрузок не было'}")
        lines += ["", "Считаются скачки пинга за последние 10 игровых сессий "
                  "(и текущую). Видна только сеть этого компьютера: телефоны и "
                  "телевизор дома смотрите в роутере."]
        self.text_window("Кто виноват в лагах", lines)

    # ----- the list of games ------------------------------------------------------
    def mark_game(self, name, is_game, label=""):
        data = self.store.data
        custom = data.setdefault("game_custom", {})
        excluded = data.setdefault("game_excluded", {})
        custom.pop(name, None)
        excluded.pop(name, None)
        if is_game:
            if name not in game.GAMES:
                custom[name] = label[:core.NOTE_LENGTH] or name
        elif name in game.GAMES:
            excluded[name] = True
        self.save()
        self.fill_my_games()

    def add_game_menu(self, menu, name):
        if name in core.PROTECTED or name == core.UNKNOWN:
            return
        if game.is_game(name, self.store.data):
            menu.add_command(label="Это не игра",
                             command=lambda: self.mark_game(name, False))
        else:
            menu.add_command(label="Это игра (для игрового режима)",
                             command=lambda: self.mark_game(name, True))

    def add_game_file(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Выберите exe игры",
            filetypes=[("Программы", "*.exe"), ("Все файлы", "*.*")])
        if not path:
            return
        path = os.path.normpath(path)
        name = core.printable(os.path.basename(path).lower())
        if name in core.PROTECTED or not name.endswith(".exe"):
            messagebox.showinfo("Мои игры", "Это не игра: выберите её exe.")
            return
        self.used(name, path)
        self.mark_game(name, True)

    def show_my_games(self):
        if self.games_window and self.games_window.winfo_exists():
            self.raise_window(self.games_window)
            return
        px, c = self.theme.px, self.theme.c
        self.games_window, box = self.tool_window("Мои игры", 560, 440)
        ttk.Label(box, style="Muted.TLabel", justify="left",
                  wraplength=px(520), text=(
                      f"Известных игр: {len(game.GAMES)} — они определяются "
                      "сами. Свою добавьте кнопкой или правым щелчком по ней в "
                      "таблице трафика.")).pack(anchor="w", pady=(0, px(8)))
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(8), 0))
        ttk.Button(bar, text="Добавить exe…", style="Accent.TButton",
                   command=self.add_game_file).pack(side="left")
        ttk.Button(bar, text="Убрать из списка",
                   command=self.remove_game).pack(side="left", padx=px(8))
        self.games_list = tk.Listbox(
            box, background=c["card"], foreground=c["text"],
            selectbackground=c["select"], selectforeground=c["text"],
            highlightthickness=0, relief="flat", font=self.theme.font())
        self.games_list.pack(fill="both", expand=True)
        self.fill_my_games()

    def fill_my_games(self):
        if not (self.games_window and self.games_window.winfo_exists()):
            return
        data = self.store.data
        seen = set(self.paths)
        self.listed_games = sorted(
            set(data.get("game_custom", {}))
            | {n for n in seen if game.is_game(n, data)})
        self.games_list.delete(0, "end")
        for name in self.listed_games:
            self.games_list.insert("end", f"{game.title(name, data)}  ({name})")

    def remove_game(self):
        for index in self.games_list.curselection():
            self.mark_game(self.listed_games[index], False)

    # ----- menu, search, exit -------------------------------------------------
    def shutdown_game(self):
        """Before the exit: nothing of the mode may stay."""
        self.game_monitoring = False
        self.closing = True  # recorded, but no report in a closing window
        errors = self.end_game()
        self.game_stop_ping()
        self.sleep_timer = None
        if errors:
            messagebox.showerror("Не все паузы игрового режима сняты",
                                 "\n".join(errors[:10]))

    def more_functions(self):
        def on_page(command):
            def run():
                self.show_page("games")
                command()
            return run

        return super().more_functions() + [
            ("Страница: Игры", lambda: self.show_page("games")),
            ("Игровой режим: включить или выключить", on_page(self.toggle_game)),
            ("Проверка перед игрой", self.game_check),
            ("Мои игровые сессии: пинг и трафик", self.show_sessions),
            ("Кто виноват в лагах", self.show_lag_culprits),
            ("Мои игры: добавить или убрать", self.show_my_games),
            ("Следить за пингом в игре", on_page(self.toggle_monitor)),
            ("Обновления игр только ночью", self.night_launchers),
            ("Напоминать о перерыве в игре", self.ask_break),
            ("Лимит времени в играх за день", self.ask_day_limit),
            ("Выключить компьютер по таймеру", self.ask_sleep_timer)]
