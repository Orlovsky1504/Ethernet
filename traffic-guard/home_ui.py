"""Window tools added in 1.23; the logic is in home.py."""
import os
import sys
import time
import tkinter as tk
from tkinter import messagebox, ttk

import core
import home
import journal
import qr
import winnet
import wlan

RETRY = 60
SLOW_PINGS = 10
AFTER_ALL = ((None, "только сообщить"), ("sleep", "усыпить компьютер"),
             ("off", "выключить компьютер"))


class Home:
    """Part of App; comes before Care in its bases."""

    wifi_window = None
    all_done = None  # (action, DownloadWatch) while waiting for every download
    all_done_loaders = frozenset()

    def init_home(self):
        self.wifi_window = None
        self.all_done = None
        self.solo_retry = {}  # name -> when to try to pause it again
        self.wifi_networks = []

    def home_step(self, elapsed):
        self.solo_step()
        self.all_done_step(elapsed)

    def home_status(self):
        """Lines under the monitoring state."""
        lines = []
        solo = self.store.data.get("solo")
        if solo:
            left = max(int(solo["until"] - time.time() + 59) // 60, 0)
            lines.append(f"Только {solo['name'][:18]}: {left} мин")
        if self.all_done:
            lines.append("Жду конца загрузок")
        return "".join("\n" + line for line in lines)

    # ----- one program alone ------------------------------------------------
    def is_solo(self, name):
        return (self.store.data.get("solo") or {}).get("name") == name

    def paused_by_mode(self, name):
        """Paused by the focus or the economy mode, and not changed since."""
        data = self.store.data
        until = data.get("pause", {}).get(name)
        made = ((data.get("focus") or {}).get("paused", {}),
                data.get("saver_paused", {}))
        return until is not None and any(m.get(name) == until for m in made)

    def can_solo(self, name):
        return (name not in core.PROTECTED and name != core.UNKNOWN
                and (name not in self.store.data["blocked"] or self.held(name)
                     or self.paused_by_mode(name))
                and bool(self.known_paths(name)))

    def solo_targets(self, chosen):
        found = home.solo_targets(
            self.store, self.known_paths, chosen, self.speed,
            os.path.basename(sys.executable).lower())
        # What the user has closed or opened by hand stays as it is.
        return [n for n in found
                if (n not in self.store.data["blocked"] or self.held(n))
                and not self.allowed(n)]

    def ask_solo(self, name, minutes):
        if not self.can_solo(name):
            return
        others = self.solo_targets(name)
        listed = "\n".join(others[:15]) or "пока никто другой в сеть не выходил"
        if len(others) > 15:
            listed += f"\n… и ещё {len(others) - 15}"
        if messagebox.askyesno(
                "Только эта программа", f"На {minutes} мин оставить в сети "
                f"только {name}?\n\nБудут поставлены на паузу:\n{listed}\n\n"
                "Те, что появятся позже, тоже. Службы Windows не трогаются."):
            errors = self.start_solo(name, minutes)
            if errors:
                messagebox.showerror("Не все приостановлены",
                                     "\n".join(errors[:10]))

    def start_solo(self, name, minutes):
        """Returns a list of error texts."""
        self.end_solo()
        if not self.can_solo(name):
            return []
        if self.held(name):
            self.unblock(name)
        data = self.store.data
        focus = data.get("focus") or {}
        playing = data.get("game") or {}
        for made in (focus.get("paused", {}), data.get("saver_paused", {}),
                     data.get("metered_paused", {}), playing.get("paused", {})):
            if name in made and data.get("pause", {}).get(name) == made[name]:
                self.unblock(name)
        # The modes pause it again when the time is over: it was opened for
        # "only this program", not for good.
        for made in (focus.get("paused", {}), data.get("saver_paused", {}),
                     data.get("saver_done", {}),
                     data.get("metered_paused", {}), playing.get("paused", {})):
            made.pop(name, None)
        self.solo_retry.clear()
        self.store.data["solo"] = {
            "name": name, "until": int(time.time()) + minutes * 60,
            "paused": {}}
        errors = self.solo_step()
        self.log_event(f"Только {name} в сети на {minutes} мин")
        self.refresh()
        return errors

    def solo_step(self):
        data = self.store.data
        solo = data.get("solo")
        if not solo:
            return []
        if time.time() >= solo["until"]:
            self.end_solo()
            self.alert("Пауза остальных закончена",
                       "Все программы снова могут выходить в сеть.")
            return []
        errors, changed = [], False
        for name in self.solo_targets(solo["name"]):
            # Once each: a program opened by hand stays open.
            if (name in solo["paused"]
                    or time.monotonic() < self.solo_retry.get(name, 0)):
                continue
            error = self.start_pause_until(name, solo["until"])
            if name in data["blocked"]:
                solo["paused"][name] = solo["until"]
                changed = True
            else:
                self.solo_retry[name] = time.monotonic() + RETRY
                if error:
                    errors.append(f"{name}: {error}")
        if changed:
            self.save()
        return errors

    def end_solo(self):
        """Lift the pauses this mode has made and nobody has changed since.
        Returns a list of error texts."""
        data = self.store.data
        solo = data.pop("solo", None)
        if not solo:
            return []
        errors = []
        for name, until in solo["paused"].items():
            if data.get("pause", {}).get(name) != until:
                continue
            error = self.unblock(name)
            if error:
                errors.append(f"{name}: {error}")
                # Over now: check_pauses tries again at once, not in an hour.
                data["pause"][name] = int(time.time())
        self.save()
        return errors

    def stop_solo(self):
        errors = self.end_solo()
        self.log_event("Сеть возвращена остальным программам")
        self.refresh()
        if errors:
            messagebox.showerror("Не все паузы сняты", "\n".join(errors[:10]))

    def add_solo_menu(self, menu, name):
        if self.store.data.get("solo"):
            menu.add_command(label="Вернуть сеть остальным",
                             command=self.stop_solo)
        elif self.can_solo(name):
            inner = self.submenu(menu, "Только эта программа в сети")
            for minutes in home.SOLO_TIMES:
                inner.add_command(
                    label=f"На {minutes} минут",
                    command=lambda m=minutes: self.ask_solo(name, m))

    def solo_chosen(self):
        """From the search of functions: the program chosen in the table."""
        choice = self.tree.selection()
        if not choice or not self.can_solo(choice[0]):
            messagebox.showinfo(
                "Только эта программа", "Выберите в таблице обычную "
                "программу, которая уже выходила в сеть и не заблокирована.")
            return
        self.ask_solo(choice[0], home.SOLO_TIMES[1])

    # ----- when everything is downloaded ------------------------------------
    def wait_all_done(self, action):
        """action: see AFTER_ALL. Replaces an earlier choice."""
        self.cancel_power()
        self.all_done = (action, journal.DownloadWatch())
        self.all_done_loaders = set()  # seen downloading while waiting
        self.log_event("Жду конца всех загрузок: "
                       + dict(AFTER_ALL)[action])
        self.refresh()

    def cancel_all_done(self):
        if self.all_done:
            self.all_done = None
            self.log_event("Больше не жду конца загрузок")
            self.refresh()

    def all_done_step(self, elapsed):
        if not self.all_done:
            return
        action, watched = self.all_done
        if not self.monitor.alive():  # nothing is counted: nothing is known
            watched.quiet = 0.0
            return
        own = os.path.basename(sys.executable).lower()  # our speed test
        received = sum(flow[1] for name, flow in self.flows.items()
                       if name != own)
        self.all_done_loaders.update(
            name for name, flow in self.flows.items()
            if name != own and flow[1] >= journal.BUSY * elapsed)
        if self.downloads_held():
            watched.quiet = 0.0  # silent only because it has no network
            return
        if not watched.feed(received, elapsed):
            return
        self.all_done = None
        self.alert("Всё скачано", f"Загрузки затихли. Получено за время "
                   f"ожидания: {core.human(watched.total)}.")
        if action and (self.power is None or action == "off"):
            self.power = [action, None]  # with a minute to cancel

    def downloads_held(self):
        """A download is paused for a while and will go on afterwards.

        The automatic mode only holds a program that takes more than its
        share; a block by the user or by a limit is not waited for."""
        data = self.store.data
        return bool(data.get("auto_held")) or any(
            name in data.get("pause", {})
            or name in data.get("priority_blocked", {})
            for name in self.all_done_loaders)

    def add_all_done_menu(self, menu):
        inner = self.submenu(
            menu, ("✓ " if self.all_done else "") + "Когда всё скачается")
        for action, title in AFTER_ALL:
            chosen = self.all_done and self.all_done[0] == action
            inner.add_command(
                label=("✓ " if chosen else "    ") + title[0].upper()
                + title[1:],
                command=lambda a=action: self.wait_all_done(a))
        if self.all_done:
            inner.add_command(label="    Не ждать",
                              command=self.cancel_all_done)

    # ----- the Wi-Fi network ------------------------------------------------
    def show_wifi(self):
        if self.busy:
            messagebox.showinfo("Wi-Fi", "Подождите, идёт другая операция.")
            return

        def work():
            try:
                found = wlan.wifi()
            except OSError:
                found = {}  # without location access the list still works
            current = next((i["ssid"] for i in found.values()
                            if i.get("ssid")), None)
            return home.saved_networks(wlan.profiles(), current), current

        self.background(
            work, self.wifi_loaded,
            failed=lambda text: messagebox.showerror("Wi-Fi", text))

    def wifi_loaded(self, outcome):
        networks, current = outcome
        if not networks:
            messagebox.showinfo(
                "Wi-Fi", "Сохранённых сетей Wi-Fi на этом компьютере нет.")
            return
        if self.wifi_window and self.wifi_window.winfo_exists():
            self.wifi_window.destroy()
        px, c = self.theme.px, self.theme.c
        self.wifi_networks = networks
        self.wifi_window, box = self.tool_window("Пароли Wi-Fi", 700, 480)
        ttk.Label(box, style="Muted.TLabel", text=(
            "Наведите камеру телефона на код, чтобы подключиться.")).pack(
                anchor="w", pady=(0, px(8)))
        self.wifi_list = tk.Listbox(
            box, width=24, font=self.theme.font(), background=c["card"],
            foreground=c["text"], selectbackground=c["select"],
            selectforeground=c["text"], relief="flat", highlightthickness=0,
            activestyle="none", exportselection=False)
        self.wifi_list.pack(side="left", fill="y")
        for network in networks:
            mark = "● " if network["ssid"] == current else ""
            self.wifi_list.insert("end", mark + core.printable(network["ssid"]))
        side = ttk.Frame(box, padding=(px(16), 0, 0, 0))
        side.pack(side="left", fill="both", expand=True)
        self.wifi_label = ttk.Label(side, justify="left", wraplength=px(320))
        self.wifi_label.pack(anchor="w")
        bar = ttk.Frame(side)
        bar.pack(anchor="w", pady=px(8))
        self.wifi_show = ttk.Button(bar, command=self.toggle_wifi_password)
        self.wifi_show.pack(side="left")
        self.wifi_copy = ttk.Button(bar, text="Копировать пароль",
                                    command=self.copy_wifi_password)
        self.wifi_copy.pack(side="left", padx=px(8))
        self.wifi_save = ttk.Button(bar, text="QR в файл…",
                                    command=self.save_wifi_qr)
        self.wifi_save.pack(side="left")
        self.wifi_canvas = tk.Canvas(side, width=px(260), height=px(260),
                                     highlightthickness=0, background=c["bg"])
        self.wifi_canvas.pack(anchor="w")
        self.wifi_list.bind("<<ListboxSelect>>",
                            lambda _: self.fill_wifi(False))
        self.wifi_list.selection_set(0)
        self.fill_wifi(False)

    def chosen_network(self):
        chosen = self.wifi_list.curselection()
        return self.wifi_networks[chosen[0]] if chosen else None

    def fill_wifi(self, reveal):
        network = self.chosen_network()
        if not network:
            return
        self.wifi_revealed = reveal
        password = network["password"]
        if network["security"] == "nopass":
            shown = "без пароля"
        elif network["security"] == "EAP":
            shown = "вход по логину, общего пароля нет"
        elif password is None:
            shown = "Windows не показала пароль"
        else:
            shown = password if reveal else "•" * 10
        self.wifi_label.config(
            text=f"Сеть: {core.printable(network['ssid'])}\nПароль: "
                 f"{core.printable(shown)}")
        state = ["!disabled" if password else "disabled"]
        self.wifi_show.config(text="Скрыть" if reveal else "Показать")
        self.wifi_show.state(state)
        self.wifi_copy.state(state)
        text = home.wifi_qr_text(network)
        self.wifi_save.state(["!disabled" if text else "disabled"])
        self.draw_qr(text)

    def draw_qr(self, text, canvas=None):
        canvas = canvas or self.wifi_canvas
        canvas.delete("all")
        try:
            grid = qr.encode(text) if text else None
        except (ValueError, UnicodeError):
            grid = None
        if not grid:
            return
        side = int(canvas.cget("width"))
        quiet = 4  # the white frame that scanners need
        dot = max(side // (len(grid) + 2 * quiet), 1)
        # The dots are whole pixels: what is left over is shared by both sides.
        edge = max(side - dot * (len(grid) + 2 * quiet), 0) // 2
        canvas.create_rectangle(0, 0, side, side, fill="white", width=0)
        for y, row in enumerate(grid):
            for x, dark in enumerate(row):
                if dark:
                    left = edge + (x + quiet) * dot
                    top = edge + (y + quiet) * dot
                    canvas.create_rectangle(left, top, left + dot, top + dot,
                                            fill="black", width=0)

    def toggle_wifi_password(self):
        self.fill_wifi(not self.wifi_revealed)

    def copy_wifi_password(self):
        network = self.chosen_network()
        if network and network["password"]:
            self.root.clipboard_clear()
            self.root.clipboard_append(network["password"])

    # ----- text windows -----------------------------------------------------
    def text_window(self, title, lines, extra=()):
        px, c = self.theme.px, self.theme.c
        _, box = self.tool_window(title, 700, 460)
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        field = tk.Text(box, wrap="word", font=(self.theme.mono, 10),
                        background=c["card"], foreground=c["text"],
                        relief="flat", highlightthickness=0,
                        padx=px(10), pady=px(8))
        field.pack(fill="both", expand=True, pady=(px(8), 0))
        field.insert("end", "\n".join(lines))
        field.config(state="disabled")
        ttk.Button(bar, text="Копировать",
                   command=lambda: self.copy_widget(field)).pack(side="left")
        for label, command in extra:
            ttk.Button(bar, text=label, command=command).pack(
                side="left", padx=(px(8), 0))
        return field

    def show_newcomers(self):
        def publisher(path):
            try:
                return winnet.file_info(path).get("CompanyName", "")
            except (OSError, AttributeError):
                return ""

        self.text_window("Новые программы", home.newcomer_lines(
            home.newcomers(self.store), self.known_paths, publisher))

    def show_reliability(self):
        self.text_window("Надёжность связи", home.reliability_lines(
            self.store.data.get("outages", []),
            bool(self.store.data.get("watch"))))

    # ----- why is it slow ---------------------------------------------------
    def why_slow(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Смотрю, кто занимает канал, и проверяю задержку…")
        speeds = dict(self.speed)  # as it is now, not after the pings

        def work():
            found = winnet.adapters()
            if not found:
                return ["Нет подключения к сети: проверьте кабель или Wi-Fi."]
            a = min(found, key=lambda x: x["total"])
            router, internet = (
                [winnet.ping(a["ip"], target) for _ in range(SLOW_PINGS)]
                for target in (a["gateway"], "1.1.1.1"))
            return home.slow_lines(speeds, router, internet)

        def done(lines):
            for line in lines:
                self.say(line)

        self.background(work, done)

    # ----- menus and the search of functions --------------------------------
    def add_home_menu(self, menu):
        self.add_all_done_menu(menu)
        inner = self.submenu(menu, "Инструменты")
        if self.store.data.get("solo"):
            inner.add_command(label="Вернуть сеть остальным",
                              command=self.stop_solo)
        for label, command in (
                ("Пароли Wi-Fi и QR-код…", self.show_wifi),
                ("Новые программы за неделю…", self.show_newcomers),
                ("Надёжность связи за месяц…", self.show_reliability)):
            inner.add_command(label=label, command=command)

    def more_functions(self):
        def why():
            self.show_page("route")
            self.why_slow()

        found = [
            ("Пароли Wi-Fi и QR-код для телефона", self.show_wifi),
            ("Почему медленно сейчас?", why),
            ("Новые программы за неделю: проверка", self.show_newcomers),
            ("Надёжность связи: обрывы за месяц", self.show_reliability),
            ("Когда всё скачается: сообщить",
             lambda: self.wait_all_done(None)),
            ("Когда всё скачается: усыпить компьютер",
             lambda: self.wait_all_done("sleep")),
            ("Когда всё скачается: выключить компьютер",
             lambda: self.wait_all_done("off"))]
        if self.all_done:
            found.append(("Не ждать конца загрузок", self.cancel_all_done))
        found.append(("Вернуть сеть остальным", self.stop_solo)
                     if self.store.data.get("solo") else
                     ("Только выбранная программа в сети (1 час)",
                      self.solo_chosen))
        return super().more_functions() + found
