"""Window tools added in 1.21: who holds a port, facts about the connection,
a restart of the adapter, a longer pause, the daily speed test and speed tests
saved as a table."""
import os
import subprocess
import time
from tkinter import messagebox, simpledialog

import auto
import core
import helpers
import speed
import winnet

FIRST_TEST = 120   # seconds after the start: the network may not be up yet
TEST_RETRY = 3600


class Helpers:
    """Part of App."""

    speed_next = 0.0

    def init_helpers(self):
        self.speed_next = time.monotonic() + FIRST_TEST

    # ----- who holds a port --------------------------------------------------
    def ask_port(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        text = simpledialog.askstring(
            "Кто занял порт", "Номер порта на этом компьютере, например 8080:",
            parent=self.root)
        if text is None:
            return
        port = helpers.parse_port(text)
        if port is None:
            self.say("Нужен номер порта от 1 до 65535.")
            return
        self.find_port(port)

    def find_port(self, port):
        def program(pid):
            path = winnet.process_path(pid)
            if path:
                return core.printable(os.path.basename(path).lower())
            return "system" if pid == 4 else core.UNKNOWN

        def done(owners):
            for line in helpers.port_lines(port, owners):
                self.say(line)

        self.background(lambda: helpers.port_owners(
            winnet.connections(), port, program), done)

    # ----- the connection ------------------------------------------------------
    def network_info(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return

        def done(lines):
            for line in lines:
                self.say(line)

        self.background(lambda: helpers.network_lines(
            winnet.adapters(), winnet.links()), done)

    def restart_adapter(self):
        """Off and on again: what helps most often when the network hangs."""
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Ищу основное подключение…")

        def work():
            found = winnet.adapters()
            if found:
                return min(found, key=lambda a: a["total"])["name"]
            # A hung connection has no gateway: offer the one restarted last.
            return self.store.data.get("last_adapter")

        self.background(work, self.confirm_restart)

    def confirm_restart(self, name):
        if not name:
            self.say("Не нашёл подключения, которое можно перезапустить.")
            return
        if not messagebox.askyesno(
                "Переподключить адаптер", f"Выключить и снова включить "
                f"«{name}»?\n\nСеть пропадёт на несколько секунд: звонки и "
                "игры прервутся. При удалённом подключении к этому "
                "компьютеру не нажимайте «Да»."):
            return
        self.store.data["last_adapter"] = name
        self.save()
        self.say(f"Переподключаю «{name}»…")

        def done(_):
            self.log_event(f"Адаптер перезапущен: {name}")
            self.say(f"«{name}» снова включён. Подключение займёт несколько "
                     "секунд.")

        self.background(lambda: winnet.restart_adapter(name), done)

    # ----- a longer pause --------------------------------------------------
    def can_extend(self, name):
        data = self.store.data
        return name in data.get("pause", {}) and name in data["blocked"]

    def extend_pause(self, name, minutes):
        if not self.can_extend(name):
            return  # it ended while the menu was open
        pause = self.store.data["pause"]
        pause[name] = helpers.extended(pause[name], minutes)
        until = time.strftime("%H:%M", time.localtime(pause[name]))
        self.log_event(f"Пауза продлена до {until}: {name}")
        self.save()
        self.refresh()

    def add_extend_menu(self, menu, name):
        if not self.can_extend(name):
            return
        inner = self.submenu(menu, "Продлить паузу")
        for minutes in helpers.EXTEND_TIMES:
            inner.add_command(
                label=f"Ещё на {minutes} минут",
                command=lambda m=minutes: self.extend_pause(name, m))

    # ----- the daily speed test ----------------------------------------------
    def toggle_daily_speed(self):
        data = self.store.data
        if data.get("speed_daily"):
            data["speed_daily"] = False
        else:
            if not messagebox.askyesno(
                    "Замер раз в день", "Раз в день коротко измерять скорость "
                    "загрузки, чтобы копить данные для отчёта провайдеру?\n\n"
                    f"Один замер — до {core.human(auto.CHECK_BYTES)}, за "
                    "месяц до 450 МБ. Когда лимит израсходован, замеров нет."):
                return
            data["speed_daily"] = True
            data.pop("speed_day", None)
            self.speed_next = time.monotonic()
        self.save()

    def speed_daily_step(self, now=None):
        data = self.store.data
        now = time.monotonic() if now is None else now
        if (not data.get("speed_daily") or data.get("speed_day") == core.today()
                or now < self.speed_next or self.busy
                # A test in the middle of a game or a call would spoil it.
                or data.get("focus") or self.priority_active()
                or self.used_up()
                # Mobile traffic is not spent without being asked. Until the
                # network is known it may be a metered one.
                or (data.get("metered") and (self.net_name is None
                    or self.is_metered(self.net_name)))):
            return
        self.speed_next = now + TEST_RETRY

        def done(result):
            data["speed_day"] = core.today()
            self.speed_done(result)
            text = helpers.slow_notice(result["mbit"], data.get("tariff_mbit"))
            if text:
                self.alert("Скорость ниже тарифа", text)

        # Silent on failure: tried again in an hour.
        self.background(lambda: speed.measure(
            seconds=auto.CHECK_SECONDS, warmup=1,
            max_bytes=auto.CHECK_BYTES), done, failed=lambda text: None)

    def save_speed_csv(self):
        text = helpers.speed_csv(self.store.data)
        if not text:
            self.say("Замеров ещё не было.")
            return
        # The BOM lets Excel read the names of the servers.
        self.save_text("Замеры скорости", ".csv",
                       f"trafficguard-speed-{core.today()}.csv",
                       "\ufeff" + text)

    # ----- the search among all functions --------------------------------------
    def more_functions(self):
        """What the search of 1.20 did not list."""
        data = self.store.data

        def mark(key, title):
            return ("✓ " if data.get(key) else "") + title

        def route(command):
            def run():
                self.show_page("route")
                command()
            return run

        found = [
            (mark("autostart", "Автозапуск вместе с Windows"),
             self.toggle_autostart),
            (mark("speed_bits", "Скорость в Мбит/с"), self.toggle_bits),
            (mark("speed_daily", "Замер скорости раз в день"),
             self.toggle_daily_speed),
            (mark("daily_digest", "Итоги вчерашнего дня при запуске"),
             self.toggle_digest),
            (mark("day_norm", "Предупреждать о превышении дневной нормы"),
             self.toggle_day_norm),
            (mark("cover_all", "Закрывать новые копии заблокированных"),
             self.toggle_cover_all),
            (mark("skip_lan", "Не считать локальную сеть"), self.toggle_lan),
            (mark("auto_update", "Проверять обновления раз в день"),
             self.toggle_auto_update),
            (mark("weekly", "Итоги недели по понедельникам"),
             self.toggle_weekly),
            (mark("online_alert", "Сообщать, когда связь вернулась"),
             self.toggle_online_alert),
            ("Докупил пакет трафика", self.buy_package),
            ("На что хватит остатка лимита", self.show_left),
            ("Сохранить настройки как профиль", self.ask_save_profile),
            ("Вернуть все скрытые программы", self.unhide_all),
            ("Копировать таблицу", self.copy_table),
            ("Сохранить таблицу в CSV", self.save_table),
            ("Очистить историю трафика", self.clear_statistics),
        ]
        found += [(title, route(command)) for title, command in (
            ("Кто занял порт", self.ask_port),
            ("Сведения о сети: адрес, роутер, MTU", self.network_info),
            ("Переподключить сетевой адаптер", self.restart_adapter),
            ("Замеры скорости в CSV", self.save_speed_csv),
            ("Раздача обновлений Windows другим компьютерам", self.p2p))]
        found += [(f"Профиль: {title}",
                   lambda t=title: self.choose_profile(t))
                  for title in sorted(data.get("profiles", {}))]
        return found
