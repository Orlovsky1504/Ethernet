"""Window tools added in 1.19: wake a computer, the page of the router, the
route to a server, the check of a site, a notice when a server answers,
traffic milestones, the summary of a week and a pause that begins later."""
import socket
import threading
import time
from tkinter import messagebox, simpledialog

import assist
import auto
import core
import insight
import winnet

WAIT_STEP = 10          # seconds between two tries of an awaited server


class Assist:
    """Part of App."""

    waiting = None      # (stop event, "host:port") of the awaited server

    def init_assist(self):
        self.waiting = None
        self.later_warned = set()

    # ----- wake on LAN ------------------------------------------------------
    def wake_device(self, text):
        """False if the text names no device."""
        mac = assist.find_device(text, self.store.data.get("devices", {}))
        if not mac:
            return False
        self.store.data["wol"] = " ".join(text.split())[:core.NOTE_LENGTH]
        self.save()

        def work():
            try:
                sources = [a["ip"] for a in winnet.adapters()]
            except (OSError, ValueError):
                sources = []  # sent by the route Windows chooses
            if not assist.wake(mac, sources):
                raise OSError("Windows не отправила пакет пробуждения")

        def done(_):
            self.log_event(f"Отправлен сигнал пробуждения: {mac}")
            self.say(f"Сигнал пробуждения отправлен на {mac}. Компьютер "
                     "включится, если Wake-on-LAN разрешён в его BIOS и "
                     "настройках сетевой карты.")

        self.background(work, done)
        return True

    def ask_wake(self):
        text = simpledialog.askstring(
            "Разбудить компьютер", "MAC-адрес или название из «Устройств в "
            "сети».\nНапример AA-BB-CC-DD-EE-FF.", parent=self.root,
            initialvalue=self.store.data.get("wol", ""))
        if text and text.strip() and not self.wake_device(text):
            messagebox.showerror(
                "Разбудить компьютер", "Не нашёл такого устройства. Нужен "
                "MAC-адрес или точное название.")

    def chosen_device(self):
        """(address, mac) selected in the window of devices, or None."""
        if not (self.devices_window and self.devices_window.winfo_exists()):
            return None
        chosen = self.devices_tree.selection()
        if not chosen:
            messagebox.showinfo("Устройства", "Сначала выберите устройство.",
                                parent=self.devices_window)
            return None
        return chosen[0], dict(self.device_rows).get(chosen[0])

    def wake_chosen(self):
        found = self.chosen_device()
        if not found or not found[1]:
            return
        if self.busy:
            self.devices_label.config(
                text="Идёт другая операция. Повторите чуть позже.")
        elif self.wake_device(found[1]):
            self.devices_label.config(
                text=f"Отправляю сигнал пробуждения на {found[1]}…")

    def open_chosen_page(self):
        found = self.chosen_device()
        url = found and assist.web_address(found[0])
        if url:
            self.open_url(url)

    def open_url(self, url):
        try:
            winnet.open_page(url)
        except (OSError, AttributeError) as error:
            messagebox.showerror("Не удалось открыть", str(error))

    def open_router(self):
        def work():
            found = winnet.adapters()
            if not found:
                raise OSError("нет подключения к сети")
            return min(found, key=lambda a: a["total"])["gateway"]

        def done(gateway):
            url = assist.web_address(gateway)
            if url:
                self.say(f"Открываю страницу роутера: {url}")
                self.open_url(url)
            else:
                self.say(f"Адрес шлюза {gateway} не из домашней сети: "
                         "страницу не открываю.")

        self.background(work, done)

    # ----- route and site -----------------------------------------------------
    def ask_server(self, title, prompt):
        return simpledialog.askstring(
            title, prompt, parent=self.root,
            initialvalue=self.store.data.get("ping_host", "ya.ru"))

    def trace_route(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        host = insight.split_address(self.ask_server(
            "Маршрут до сервера", "Адрес сервера игры или сайта:"))[0]
        if not host:
            return
        self.say(f"Маршрут до {host} (до минуты)…")

        def work():
            try:
                target = socket.getaddrinfo(host, None, socket.AF_INET)[0][4][0]
            except (OSError, UnicodeError):
                raise OSError(f"адрес {host} не найден (только IPv4)") from None
            found = winnet.adapters()
            if not found:
                raise OSError("нет подключения к сети")
            source = min(found, key=lambda a: a["total"])["ip"]
            return assist.trace(
                lambda ttl: winnet.trace_hop(source, target, ttl))

        def done(outcome):
            for line in assist.trace_lines(*outcome):
                self.say(line)

        self.background(work, done)

    def check_site(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        text = self.ask_server(
            "Проверить сайт", "Адрес сайта, например github.com:")
        if not (text or "").strip():
            return
        found = assist.parse_site(text)
        if not found:
            self.say("Не понял адрес. Пример: github.com")
            return
        self.say(f"Проверяю {found[0]}…")

        def done(result):
            for line in assist.site_lines(result):
                self.say(line)

        self.background(lambda: assist.probe_site(*found), done)

    # ----- wait for a server -------------------------------------------------
    def toggle_waiting(self):
        if self.waiting:
            self.say(f"Больше не жду {self.waiting[1]}.")
            self.stop_waiting()
            return
        text = self.ask_server(
            "Сообщить, когда заработает", "Адрес сервера (и порт, если не "
            "443). Проверю каждые 10 секунд\nи сообщу, когда он ответит:")
        if not (text or "").strip():
            return
        found = assist.parse_site(text)
        if not found:
            self.say("Не понял адрес. Пример: github.com или 10.0.0.5:25565")
            return
        self.start_waiting(found[0], found[1])

    def start_waiting(self, host, port):
        self.stop_waiting()
        stop = threading.Event()
        title = insight.join_address(host, port)
        self.waiting = stop, title
        self.say(f"Жду, когда ответит {title}.")

        def loop():
            while not stop.is_set():
                try:
                    ms = auto.latency(((host, port),), 3)
                except (OSError, ValueError, OverflowError):
                    ms = None
                if ms is not None:
                    self.jobs.put(lambda: self.server_answered(stop, ms))
                    return
                stop.wait(WAIT_STEP)

        threading.Thread(target=loop, daemon=True).start()
        self.update_wait_button()

    def server_answered(self, stop, ms):
        if not self.waiting or self.waiting[0] is not stop:
            return  # cancelled meanwhile
        title = self.waiting[1]
        self.stop_waiting()
        self.say(f"{title} отвечает ({ms:.0f} мс).")
        self.alert("Сервер отвечает", f"{title}: {ms:.0f} мс.")

    def stop_waiting(self):
        if self.waiting:
            self.waiting[0].set()
            self.waiting = None
            self.update_wait_button()

    def update_wait_button(self):
        button = getattr(self, "wait_button", None)
        if button and button.winfo_exists():
            button.config(text="✓ Жду сервер" if self.waiting
                          else "Ждать сервер…")

    # ----- milestones and the week ------------------------------------------
    def milestone_step(self):
        data = self.store.data
        step = data.get("milestone_mb")
        if not step:
            return
        news, done = assist.milestone(
            sum(self.store.totals()), step, data.get("milestone_done"),
            core.today())
        if done != data.get("milestone_done"):
            data["milestone_done"] = done
        if news:
            self.save()
            self.alert("Расход за сегодня", f"Израсходовано больше "
                       f"{core.human(news * 1024 * 1024)}.")

    def set_milestone(self, mb):
        """0 switches off. What is used already is not reported."""
        data = self.store.data
        data.pop("milestone_done", None)
        if mb:
            data["milestone_mb"] = max(mb, assist.MILESTONE_MIN)
            data["milestone_done"] = assist.milestone(
                sum(self.store.totals()), data["milestone_mb"], None,
                core.today())[1]
        else:
            data.pop("milestone_mb", None)
        self.save()

    def ask_milestone(self):
        mb = self.ask_mb(
            "Напоминания о расходе", "Сообщать о каждом таком объёме за день "
            "(0 — не сообщать):", self.store.data.get("milestone_mb", 1024))
        if mb is not None:
            self.set_milestone(mb)

    def weekly_step(self):
        data = self.store.data
        # Not marked while quiet: the summary must not be lost in the journal.
        if (not data.get("weekly") or data.get("weekly_day") == assist.monday()
                or self.quiet_now()):
            return
        data["weekly_day"] = assist.monday()
        self.save()
        text = assist.week_summary(self.store)
        if text:
            self.alert("Итоги недели", text)

    def toggle_weekly(self):
        data = self.store.data
        data["weekly"] = not data.get("weekly")
        data.pop("weekly_day", None)  # shown at once after switching on
        self.save()

    def show_week(self):
        messagebox.showinfo(
            "Прошлая неделя", assist.week_summary(self.store)
            or "За прошлую неделю записей нет.")

    def toggle_online_alert(self):
        data = self.store.data
        data["online_alert"] = not data.get("online_alert")
        self.save()
        if data["online_alert"] and not data.get("watch"):
            messagebox.showinfo(
                "Связь вернулась", "Для этого включите «Следить за связью» "
                "на странице «Подключение».")

    # ----- a pause that begins later -----------------------------------------
    def can_pause_later(self, name):
        return (name not in core.PROTECTED and name != core.UNKNOWN
                and name not in self.store.data["blocked"]
                and not self.allowed(name) and bool(self.known_paths(name)))

    def pause_later(self, name, minutes):
        """minutes None cancels."""
        later = self.store.data.setdefault("later", {})
        self.later_warned.discard(name)
        if minutes and self.can_pause_later(name):
            later[name] = int(time.time()) + minutes * 60
            self.log_event(f"Пауза через {minutes} мин: {name}")
        elif later.pop(name, None):
            self.log_event(f"Отложенная пауза отменена: {name}")
        self.save()
        self.refresh()

    def later_step(self):
        later = self.store.data.get("later", {})
        now = time.time()
        for name, when in list(later.items()):
            if now < when:
                if when - now <= 60 and name not in self.later_warned:
                    self.later_warned.add(name)
                    self.alert("Скоро пауза", f"{name}: сеть закроется "
                               "через минуту.")
                continue
            del later[name]
            self.later_warned.discard(name)
            # Long overdue (the PC was off): the moment has passed.
            if (now - when < assist.LATER_PAUSE * 60
                    and self.can_pause_later(name)):
                error = self.start_pause(name, assist.LATER_PAUSE)
                if name in self.store.data["blocked"]:
                    self.alert("Пауза", f"{name}: сеть закрыта на "
                               f"{assist.LATER_PAUSE} минут.")
                if error:
                    self.alert("Не удалось заблокировать", f"{name}: {error}")
            self.save()

    def later_note(self, name):
        when = self.store.data.get("later", {}).get(name)
        return (f"Пауза через {assist.later_minutes(when, time.time())} мин"
                if when else "")

    # ----- menus ----------------------------------------------------------------
    def add_later_menu(self, menu, name):
        if name in self.store.data.get("later", {}):
            menu.add_command(label="Отменить отложенную паузу",
                             command=lambda: self.pause_later(name, None))
        elif self.can_pause_later(name):
            inner = self.submenu(menu, "Пауза на час, но позже")
            for minutes in assist.LATER_TIMES:
                inner.add_command(
                    label=f"Через {minutes} минут",
                    command=lambda m=minutes: self.pause_later(name, m))

    def add_assist_menu(self, menu):
        data = self.store.data
        inner = self.submenu(menu, "Напоминания и итоги")
        step = data.get("milestone_mb")
        inner.add_command(
            label=(f"✓ Каждые {core.human(step * 1024 * 1024)} за день…"
                   if step else "    Напоминать о расходе каждые…"),
            command=self.ask_milestone)
        for key, label, command in (
                ("weekly", "Итоги недели по понедельникам", self.toggle_weekly),
                ("online_alert", "Сообщать, когда связь вернулась",
                 self.toggle_online_alert)):
            inner.add_command(
                label=("✓ " if data.get(key) else "    ") + label,
                command=command)
        inner.add_separator()
        inner.add_command(label="    Показать прошлую неделю",
                          command=self.show_week)
