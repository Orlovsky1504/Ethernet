"""Window tools added in 1.31; the logic is in guard.py and core.py."""
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog

import auto
import core
import guard
import insight
import watch
import winnet

LAG_EVERY = 15       # seconds between the checks of the delay
LAG_QUIET = 600      # seconds between two warnings about a bad connection
THEME_EVERY = 5


class Guard:
    """Part of App; comes first among its bases."""

    lag_next = theme_next = 0.0
    lag_busy = False
    lag_alerted = float("-inf")
    lag_told = False

    def init_guard(self):
        self.lag = guard.LagWatch()
        self.lag_last = None          # time of the last answer
        self.idle_watch = guard.Away()
        self.follow_theme(build=False)  # before the window is first built

    def guard_step(self):
        self.lag_step()
        self.idle_step()
        if time.monotonic() >= self.theme_next:
            self.theme_next = time.monotonic() + THEME_EVERY
            self.follow_theme()

    # ----- a slow connection ------------------------------------------------
    def lag_step(self, now=None):
        limit = self.store.data.get("lag_ms")
        # The game mode watches the delay itself.
        if not limit or self.game_active():
            self.lag.reset()
            self.lag_told = False
            return
        now = time.monotonic() if now is None else now
        if self.lag_busy or now < self.lag_next:
            return
        self.lag_next, self.lag_busy = now + LAG_EVERY, True

        def work():
            try:
                ms = auto.latency()
            except Exception:  # a failed check is a lost one, never the last
                ms = None
            self.jobs.put(lambda: self.lag_result(ms))

        threading.Thread(target=work, daemon=True).start()

    def lag_result(self, ms, now=None):
        self.lag_busy = False
        limit = self.store.data.get("lag_ms")
        if not limit:
            return
        now = time.monotonic() if now is None else now
        if self.lag_last is not None and now - self.lag_last > watch.GAP:
            self.lag.reset()  # the PC slept: old answers say nothing
            self.lag_told = False
        self.lag_last = now
        news = self.lag.feed(ms, limit)
        if news == "bad" and now - self.lag_alerted >= LAG_QUIET:
            self.lag_alerted, self.lag_told = now, True
            what = ("серверы не отвечают" if ms is None
                    else f"задержка {ms:.0f} мс при пороге {limit} мс")
            top = self.top_now()
            self.alert("Плохая связь", what.capitalize() + (
                f". Сеть сейчас занимает {top[0]} ({self.rate(top[1])})."
                if top else "."))
        elif news == "good" and self.lag_told:
            self.lag_told = False
            self.alert("Связь восстановилась", "Задержка снова в норме.")

    def set_lag(self, ms):
        """0 switches off."""
        if ms:
            self.store.data["lag_ms"] = min(max(ms, guard.LAG_MIN),
                                            guard.LAG_MAX)
        else:
            self.store.data.pop("lag_ms", None)
        self.lag.reset()
        self.lag_next, self.lag_told = 0.0, False
        self.lag_alerted = float("-inf")
        self.save()

    def ask_lag(self):
        value = simpledialog.askinteger(
            "Предупреждать о плохой связи", "Задержка, мс, выше которой "
            "связь считать плохой (0 — не следить).\nПроверка — соединение с "
            f"публичным сервером раз в {LAG_EVERY} с.", parent=self.root,
            minvalue=0, maxvalue=guard.LAG_MAX,
            initialvalue=self.store.data.get("lag_ms", guard.LAG_DEFAULT))
        if value is not None:
            self.set_lag(value)

    # ----- traffic while nobody is there ------------------------------------
    def idle_step(self):
        mb = self.store.data.get("away_mb")
        if not mb or self.game_active():  # a gamepad is not "input"
            self.idle_watch.reset()
            return
        try:
            idle = winnet.idle_seconds()
        except (OSError, AttributeError):
            return
        found = self.idle_watch.feed(idle, self.flows, mb * 1024 * 1024)
        if found:
            self.alert(
                "Трафик, пока вы отошли", f"Мышь и клавиатуру не трогали "
                f"дольше {guard.AWAY_AFTER // 60} мин, а по сети прошло "
                f"{core.human(found[0])}. Больше всех: {found[1]}.")

    def set_idle_alert(self, mb):
        if mb:
            self.store.data["away_mb"] = mb
        else:
            self.store.data.pop("away_mb", None)
        self.idle_watch.reset()
        self.save()

    def ask_idle_alert(self):
        mb = self.ask_mb(
            "Трафик, пока вы отошли", "Сообщить, если без вас прошло больше, "
            "МБ (0 — не следить).\nСчитается после 10 минут без мыши и "
            "клавиатуры.",
            self.store.data.get("away_mb", guard.AWAY_DEFAULT))
        if mb is not None:
            self.set_idle_alert(mb)

    # ----- the figure of the operator ---------------------------------------
    def set_remaining(self, mb):
        """mb: what the operator says is left; None removes the correction.
        Returns an error text or None."""
        if mb is None:
            self.store.set_remaining(None)
            self.log_event("Поправка по данным оператора убрана")
        elif mb * 1024 * 1024 > self.store.month_quota() * 1024 * 1024:
            return ("Это больше лимита с пакетами. Проверьте лимит на месяц "
                    "или добавьте купленный пакет.")
        else:
            self.store.set_remaining(mb * 1024 * 1024)
            self.log_event(f"Сверка с оператором: осталось {mb} МБ")
        self.save()
        self.refresh()
        self.fill_budget()
        return None

    def ask_remaining(self):
        title = "Сверить с оператором"
        if not self.store.month()["mb"]:
            messagebox.showinfo(
                title, "Сначала задайте лимит на месяц: остаток считается "
                "от него.")
            return
        text = simpledialog.askstring(
            title, "Сколько трафика осталось по данным оператора?\n"
            "Например 12,5 ГБ или 800 (МБ). Пусто — убрать поправку.\n"
            "Учтётся расход телефона и других устройств по этому тарифу.",
            parent=self.root)
        if text is None:
            return
        mb = None
        if text.strip():
            mb = insight.parse_size(text, core.MAX_LIMIT_MB)
            if mb is None:
                messagebox.showerror(title, "Не понял объём. Пример: 12,5 ГБ.")
                return
        error = self.set_remaining(mb)
        if error:
            messagebox.showerror(title, error)

    # ----- the router --------------------------------------------------------
    def check_router(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Проверяю служебные порты роутера (несколько секунд)…")

        def work():
            found = winnet.adapters()
            if not found:
                return ["Нет подключения к сети."]
            gateway = min(found, key=lambda a: a["total"])["gateway"]
            # A VPN or a mobile modem may have no router to look at.
            if not gateway or gateway == "0.0.0.0":
                return ["У этого подключения нет роутера (VPN или модем)."]
            return guard.router_lines(gateway, guard.scan_ports(gateway))

        self.background(work, self.say_lines)

    # ----- the theme of Windows ----------------------------------------------
    def follow_theme(self, build=True):
        data = self.store.data
        if not data.get("theme_auto"):
            return
        try:
            wanted = "light" if winnet.apps_use_light() else "dark"
        except (OSError, ImportError):
            return
        if wanted == data.get("theme", "dark"):
            return
        # A new window would close the open ones: wait until there are none.
        if build and (self.root.grab_current() is not None or any(
                isinstance(w, tk.Toplevel) and w is not self.notice
                for w in self.root.winfo_children())):
            return
        data["theme"] = wanted
        if build:
            self.remember_ui()
            self.save()
            self.build()
            self.refresh()

    def toggle_theme_auto(self):
        data = self.store.data
        if data.pop("theme_auto", None):
            self.save()
            return
        data["theme_auto"] = True
        self.save()
        self.follow_theme()

    # ----- menus -------------------------------------------------------------
    def guard_functions(self):
        data = self.store.data

        def mark(key, title):
            return ("✓ " if data.get(key) else "") + title

        def router():
            self.show_page("route")
            self.check_router()

        return [
            (mark("lag_ms", "Предупреждать о плохой связи…"), self.ask_lag),
            (mark("away_mb", "Трафик, пока вы отошли: сообщать…"),
             self.ask_idle_alert),
            ("Сверить остаток трафика с оператором…", self.ask_remaining),
            ("Что открыто на роутере (безопасность)", router),
            (mark("theme_auto", "Тема как в Windows"), self.toggle_theme_auto)]

    def functions(self):
        return super().functions() + self.guard_functions()

    def add_guard_menu(self, menu):
        inner = self.submenu(menu, "Связь, остаток и роутер")
        for title, command in self.guard_functions():
            inner.add_command(
                label=title if title.startswith("✓") else "    " + title,
                command=command)
