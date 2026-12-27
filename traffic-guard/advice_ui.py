"""Window tools added in 1.28; the logic is in advice.py."""
from tkinter import messagebox

import advice
import winnet

PING_HOST = "1.1.1.1"
HOPS = 4


class Advice:
    """Part of App; comes before Home in its bases."""

    def show_savings(self):
        self.text_window("Где сэкономить трафик",
                         advice.savings_lines(self.store))

    def show_times(self):
        self.text_window("Когда интернет хуже", advice.times_lines(
            self.store.data.get("speed_tests", []),
            self.store.data.get("outages", [])))

    def _best_adapter(self):
        found = winnet.adapters()
        return min(found, key=lambda a: a["total"]) if found else None

    def show_enough(self):
        if not self.store.data.get("speed_tests"):
            messagebox.showinfo(
                "Для чего хватит скорости", "Сначала нужен хотя бы один замер: "
                "«Подключение» → «Скорость» → «Тест скорости».")
            return
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Проверяю задержку…")
        down = self.store.data["speed_tests"][-1][1]
        uploads = self.store.data.get("upload_tests")
        up = uploads[-1][1] if uploads else None

        def work():
            try:
                adapter = self._best_adapter()
                times = [winnet.ping(adapter["ip"], PING_HOST)
                         for _ in range(5)] if adapter else []
            except (OSError, ValueError):
                times = []  # the verdict on speed does not need a ping
            times = sorted(t for t in times if t is not None)
            return times[len(times) // 2] if times else None

        def done(ping):
            for line in advice.enough_lines(down, up, ping):
                self.say(line)

        self.background(work, done)

    def check_portal(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Проверяю, не просит ли сеть войти…")

        def done(state):
            self.say("  " + advice.PORTAL_TEXT[state])
            if state == "portal" and messagebox.askyesno(
                    "Вход в сеть", "Открыть страницу входа в браузере?"):
                try:
                    # Our own fixed address: the network redirects the browser.
                    winnet.open_page(advice.PORTAL_PAGE)
                except OSError as error:
                    self.say(f"  Не удалось открыть: {error}")

        self.background(advice.portal_state, done)

    def check_clock(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Сверяю часы компьютера…")

        def done(found):
            for line in advice.clock_lines(*found):
                self.say(line)

        self.background(advice.clock_offset, done)

    def check_nat(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Смотрю первые узлы маршрута и IPv6…")

        def work():
            adapter = self._best_adapter()
            if not adapter:
                return ["  Подключений с интернетом не найдено."]
            hops = [winnet.trace_hop(adapter["ip"], PING_HOST, ttl)[0]
                    for ttl in range(1, HOPS + 1)]
            # The target itself is not a step on the way.
            hops = [None if h == PING_HOST else h for h in hops]
            return advice.nat_lines(adapter["ip"], hops) + [
                "  IPv6 в интернете: "
                + ("работает." if advice.ipv6_works() else "не работает.")]

        def done(lines):
            for line in lines:
                self.say(line)

        self.background(work, done)

    def advice_functions(self):
        def route(command):
            def run():
                self.show_page("route")
                command()
            return run

        return [("Где сэкономить трафик", self.show_savings),
                ("Когда интернет хуже: время суток", self.show_times),
                ("Для чего хватит скорости: видео, звонки, игры",
                 route(self.show_enough)),
                ("Сеть просит войти? (гостиница, кафе)",
                 route(self.check_portal)),
                ("Точность часов компьютера", route(self.check_clock)),
                ("Двойной NAT, CGNAT и IPv6", route(self.check_nat))]

    def more_functions(self):
        return super().more_functions() + self.advice_functions()
