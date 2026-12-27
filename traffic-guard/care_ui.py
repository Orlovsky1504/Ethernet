"""Window tools added in 1.22; the logic is in care.py."""
import os
import socket
import time
from tkinter import messagebox

import auto
import care
import core
import extras
import toolbox
import watch
import winnet

HEALTH_PINGS = 10


class Care:
    """Part of App; comes before Helpers in its bases."""

    # ----- a one-off budget ---------------------------------------------------
    def budget_step(self):
        budget = self.store.data.get("budget")
        if not budget:
            return
        news = care.feed_budget(
            budget, sum(sum(flow) for flow in self.flows.values()),
            core.warn_share(self.store.data))
        if news == "warn":
            self.save()
            self.alert("Бюджет почти израсходован", care.budget_line(budget))
        elif news == "done":
            del self.store.data["budget"]
            self.save()
            self.alert("Бюджет израсходован", f"Отмеренные {budget['mb']} МБ "
                       "закончились.")

    def set_budget(self, mb):
        """0 cancels."""
        if mb:
            self.store.data["budget"] = care.new_budget(mb)
            self.log_event(f"Задан разовый бюджет {mb} МБ")
        elif self.store.data.pop("budget", None):
            self.log_event("Разовый бюджет отменён")
        self.save()

    def ask_budget(self):
        budget = self.store.data.get("budget")
        mb = self.ask_mb(
            "Разовый бюджет", (care.budget_line(budget) + "\n" if budget else "")
            + "Предупредить, когда с этой минуты будет израсходовано, МБ\n"
            "(0 — отменить). Удобно при раздаче с телефона.")
        if mb is not None:
            self.set_budget(mb)
            self.refresh()

    def budget_status(self):
        budget = self.store.data.get("budget")
        return (f"Бюджет: ещё {core.human(care.budget_left(budget))}"
                if budget else "")

    # ----- ports and health ---------------------------------------------------
    def show_open_ports(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Смотрю, какие порты открыты для сети…")

        def program(pid):
            path = winnet.process_path(pid)
            if path:
                return core.printable(os.path.basename(path).lower())
            return "system" if pid == 4 else core.UNKNOWN

        self.background(
            lambda: care.port_report(
                care.open_ports(winnet.connections(), program)),
            self.say_lines)

    def say_lines(self, lines):
        for line in lines:
            self.say(line)

    def check_all(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Проверяю всё: подключение, роутер, интернет, имена, сервисы "
                 "(до минуты)…")
        services = self.services()

        def work():
            found = winnet.adapters()
            if not found:
                return care.health_lines(None, [], [], False, None, [])
            a = min(found, key=lambda x: x["total"])
            router, internet = ([winnet.ping(a["ip"], target)
                                 for _ in range(HEALTH_PINGS)]
                                for target in (a["gateway"], watch.TARGETS[0][0]))
            names_ms = None
            for host in extras.NAMES_TO_TRY:
                started = time.monotonic()
                try:
                    socket.getaddrinfo(host, 443)
                except OSError:
                    continue
                names_ms = (time.monotonic() - started) * 1000
                break
            return care.health_lines(
                a["name"], router, internet, watch.online(), names_ms,
                toolbox.check_services(auto.latency, services))

        self.background(work, self.say_lines)

    def show_plan(self):
        messagebox.showinfo("Какой тариф нужен",
                            "\n".join(care.plan_lines(self.store)))

    # ----- from the charts and the details ------------------------------------
    def save_app_history(self, name):
        text = care.app_csv(self.store, name)
        if not text:
            messagebox.showinfo("История программы",
                                "Трафика этой программы в истории нет.")
            return
        safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in name)
        self.save_text(f"История {name}", ".csv",
                       f"trafficguard-{safe}-{core.today()}.csv",
                       "\ufeff" + text)

    # ----- the search among all functions --------------------------------------
    def more_functions(self):
        def route(command):
            def run():
                self.show_page("route")
                command()
            return run

        return super().more_functions() + [
            ("Разовый бюджет трафика (раздача с телефона)", self.ask_budget),
            ("Какой тариф трафика мне нужен", self.show_plan),
            ("Проверить всё: сеть и сервисы", route(self.check_all)),
            ("Открытые для сети порты (безопасность)",
             route(self.show_open_ports))]
