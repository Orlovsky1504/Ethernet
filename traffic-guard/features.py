"""Tools added in 1.8: periods of the table, history by day and hour, ping of
a chosen server, upload test, download calculator and copy of a summary."""
import datetime
import socket
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import core
import insight
import speed
import tariff
import toolkit
import winnet

PINGS = 20
ACTIVE = 1024  # bytes a second; less is only keep-alive traffic


class Features:
    """Part of App."""

    def init_features(self):
        self.period_key = "today"
        self.active_only = tk.BooleanVar(master=self.root, value=False)
        self.picked_day = None
        self.graph_range = 0

    # ----- the table ------------------------------------------------------
    def build_traffic_header(self, frame):
        px = self.theme.px
        row = ttk.Frame(frame)
        row.pack(fill="x")
        self.traffic_title = ttk.Label(row, style="Title.TLabel")
        self.traffic_title.pack(side="left")
        titles = [title for _, title in insight.PERIODS]
        self.period_box = ttk.Combobox(
            row, values=titles, state="readonly", width=18)
        self.period_box.current(
            [key for key, _ in insight.PERIODS].index(self.period_key))
        self.period_box.pack(side="right")
        self.period_box.bind("<<ComboboxSelected>>", lambda _: self.set_view(
            insight.PERIODS[self.period_box.current()][0]))
        ttk.Checkbutton(row, text="Только активные", variable=self.active_only,
                        command=self.refresh).pack(side="right", padx=px(12))
        line = ttk.Frame(frame)
        line.pack(fill="x", pady=(px(2), px(6)))
        self.build_filter(line)
        hint = ttk.Label(line, style="Muted.TLabel", justify="left", text=(
            "Учёт идёт, пока программа открыта. Содержимое пакетов не "
            "читается."))
        hint.pack(side="left", fill="x", expand=True)
        # A narrow window wraps the words beside the buttons.
        hint.bind("<Configure>", lambda event:
                  event.widget.config(wraplength=event.width))
        self.update_traffic_title()

    def update_traffic_title(self):
        title = dict(insight.PERIODS)[self.period_key]
        self.traffic_title.config(
            text="Трафик сегодня" if self.period_key == "today"
            else f"Трафик: {title.lower()}")

    def set_view(self, key):
        self.period_key = key
        # Also when the program changes the period, not the list itself.
        self.period_box.current([k for k, _ in insight.PERIODS].index(key))
        self.period_box.selection_clear()
        self.update_traffic_title()
        self.refresh()

    def shown_programs(self):
        """(traffic of the chosen period, names of the rows)."""
        if self.period_key == "today":
            usage, names = self.store.usage(), self.store.names()
        else:
            usage = (self.session_apps if self.period_key == "session"
                     else insight.period_usage(self.store, self.period_key))
            # Blocked and limited programs stay reachable in every period.
            names = (set(usage) | set(self.store.data["blocked"])
                     | set(self.store.data["limits"])
                     | set(self.store.data.get("schedules", {}))
                     | set(self.store.data.get("pinned", {}))
                     | set(self.store.data.get("allow", {}))
                     | set(self.store.data.get("watched_apps", {}))
                     | set(self.store.data.get("upload_caps", {}))
                     | set(self.store.data.get("later", {})))
            rule = self.store.data.get("priority")
            if rule:
                names.add(rule["name"])
        if self.search.get().strip():
            # A search also finds programs that only have rules, and those
            # seen on other days: "Найти функцию" and "Что выросло" name them.
            names = set(names) | {n for n, _ in toolkit.ruled_programs(
                self.store.data)} | set(self.paths) | {
                n for apps in self.store.data["days"].values() for n in apps}
        if self.active_only.get():
            # The chosen row stays, or a button would lose its program.
            chosen = self.tree.selection()
            names = {n for n in names
                     if self.speed.get(n, 0) >= ACTIVE or n in chosen}
        return usage, names

    def top_now(self):
        """(program, bytes a second) that uses the network most, or None."""
        if not self.speed:
            return None
        found = max(self.speed.items(), key=lambda item: item[1])
        return found if found[1] >= ACTIVE else None

    def allowance_line(self):
        allowed = insight.daily_allowance(self.store)
        if allowed is None:
            return ""
        used_up = (self.store.month_used()
                   >= self.store.month_quota() * 1024 * 1024)
        if used_up or not allowed:  # also used up by today alone
            return "\nлимит исчерпан"
        return f"\nв день до {core.human(allowed)}"

    def update_title(self, down, up):
        """A minimized window shows the speed on the taskbar; by choice of
        the user it is shown always. The only place that sets the title."""
        title = f"TrafficGuard {core.VERSION}"
        speeds = f"↓ {self.rate(down)}  ↑ {self.rate(up)}"
        if self.store.data.get("title_speed"):
            title += f" — {speeds}"
        elif self.root.state() == "iconic":
            title += f"  {speeds}"
        if self.root.title() != title:
            self.root.title(title)

    # ----- speed graph ------------------------------------------------------
    def bind_speed_chart(self):
        chart = self.speed_chart
        chart.POINTS = chart.RANGES[self.graph_range][0]
        chart.configure(cursor="hand2")
        chart.bind("<Button-1>", lambda _: self.next_range())

    def next_range(self):
        self.graph_range = (self.graph_range + 1) % len(self.speed_chart.RANGES)
        self.speed_chart.POINTS = self.speed_chart.RANGES[self.graph_range][0]
        self.speed_chart.show(self.samples)

    # ----- history ----------------------------------------------------------
    def pick_day(self, date):
        """A second click on the same day returns to the whole period."""
        self.picked_day = None if date == self.picked_day else date
        self.refresh_history()

    def show_history_data(self):
        rows = self.store.history(self.history_days)
        dates = [date for date, _, _ in rows]
        if self.picked_day not in dates:
            self.picked_day = None
        day = self.picked_day
        self.days_chart.picked = day
        self.days_chart.show(rows)

        total = sum(s + r for _, s, r in rows)
        text = f"Всего: {core.human(total)}"
        price = tariff.cost(total, self.store.data.get("price"))
        if price:
            text += f" ≈ {price}"
        found = insight.stats(rows, unfinished=core.today())
        if found:
            average, (date, size) = found
            text += (f"   ·   в среднем {core.human(average)} в день   ·   "
                     f"максимум {core.human(size)} ({date[8:]}.{date[5:7]})")
        # Full days only: a morning against a whole day always looks smaller.
        yesterday = (datetime.date.today()
                     - datetime.timedelta(days=1)).isoformat()
        change = insight.compare(self.store, self.history_days, yesterday)
        if change is not None:
            text += (f"   ·   {change:+d}% к предыдущим {self.history_days} дн. "
                     "(без сегодня)")
        pace = "" if day else self.pace_line()
        if pace:
            text += f"\n{pace}"
        self.period_total.config(text=text)

        shown = day or core.today()
        label = f"{shown[8:]}.{shown[5:7]}" if day else "сегодня"
        self.hours_chart.title = f"По часам, {label}"
        self.hours_chart.show(
            self.store.data.get("hours", {}).get(shown, [0] * 24))
        if day:
            self.top_chart.title = (f"Программы за {label} (ещё один щелчок "
                                    "по дню — весь период)")
            sent_and_received = self.store.usage(day).items()
            top = sorted(((n, sum(v)) for n, v in sent_and_received),
                         key=lambda item: (-item[1], item[0]))[:8]
        else:
            self.top_chart.title = ("Самые прожорливые программы "
                                    "(щелчок по дню или программе открывает их)")
            top = self.store.top_apps(self.history_days, 8)
        self.top_chart.show(top)

    def copy_summary(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(insight.summary(self.store))
        messagebox.showinfo("Сводка", "Сводка за сегодня скопирована.")

    # ----- connection page --------------------------------------------------
    def save_log(self):
        if not self.log_lines:
            self.say("Журнал пуст: сначала запустите любую проверку.")
            return
        self.save_text("Сохранить журнал", ".txt",
                       f"trafficguard-log-{core.today()}.txt",
                       "\n".join(self.log_lines) + "\n")

    def clear_log(self):
        self.log_lines.clear()
        self.log.config(state="normal")
        self.log.delete("1.0", "end")
        self.log.config(state="disabled")
        self.log_hint.place(relx=0.5, rely=0.5, anchor="center")

    def calculator(self):
        tests = self.store.data.get("speed_tests", [])
        if not tests or tests[-1][1] <= 0:
            self.say("Сначала сделайте «Тест скорости»: расчёт идёт по нему.")
            return
        # askfloat would refuse the comma of the Russian keyboard.
        text = simpledialog.askstring(
            "Сколько качать?", "Размер загрузки, ГБ (например, игры):",
            parent=self.root)
        if text is None:
            return
        size = insight.parse_number(text)
        if size is None or size > 100_000:
            self.say("Не понял размер. Пример: 1,5 или 80.")
            return
        mbit = tests[-1][1]
        seconds = int(insight.transfer_seconds(size, mbit))
        hours, minutes = seconds // 3600, seconds % 3600 // 60
        took = (f"{hours} ч {minutes} мин" if hours else
                f"{minutes} мин" if minutes else f"{seconds} с")
        self.say(f"{size:g} ГБ при {mbit:.1f} Мбит/с: примерно {took}.")
        month = self.store.month()
        if month["mb"]:
            left = max(self.store.month_quota() * 1024 * 1024
                       - self.store.month_used(), 0)
            wanted = size * 1024 ** 3
            self.say(
                f"Остаток месячного лимита {core.human(left)}: "
                + ("хватит." if wanted <= left else
                   f"не хватит {core.human(wanted - left)}."))

    def ping_server(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        host = simpledialog.askstring(
            "Пинг сервера", "Адрес сервера игры или сайта:", parent=self.root,
            initialvalue=self.store.data.get("ping_host", "1.1.1.1"))
        host = insight.split_address(host)[0]  # a pasted link works too
        if not host:
            return
        self.store.data["ping_host"] = host
        self.save()
        self.say(f"Пинг {host}: {PINGS} запросов…")

        def work():
            try:
                address = socket.getaddrinfo(
                    host, None, socket.AF_INET)[0][4][0]
            except (socket.gaierror, UnicodeError):
                raise OSError(f"адрес {host} не найден (пинг работает только "
                              "по IPv4)") from None
            found = winnet.adapters()
            if not found:
                raise OSError("нет подключения к сети")
            source = min(found, key=lambda a: a["total"])["ip"]
            times = []
            for _ in range(PINGS):
                times.append(winnet.ping(source, address))
                time.sleep(0.2)
            return host, address, times

        self.background(work, self.ping_done)

    def ping_done(self, outcome):
        host, address, times = outcome
        found = insight.ping_stats(times)
        if not found:
            self.say(f"{host} ({address}) не отвечает на ping. Многие серверы "
                     "его блокируют — это ещё не значит, что сервер недоступен.")
            return
        self.say(f"{host} ({address}): мин {found['min']:.0f} / средний "
                 f"{found['avg']:.0f} / макс {found['max']:.0f} мс, джиттер "
                 f"{found['jitter']:.0f} мс, потери {found['loss']:.0f}%")
        self.say(insight.ping_verdict(found))

    def upload_test(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        if not messagebox.askyesno(
                "Тест отдачи", f"Отправка на сервер Cloudflare около "
                f"{speed.SECONDS} секунд.\nТрафик расходуется по-настоящему, "
                f"не больше {core.human(speed.UPLOAD_MAX)}.\nЗапустить?"):
            return
        self.say("Измеряю скорость отдачи…")
        self.background(speed.measure_upload, self.upload_done)

    def upload_done(self, result):
        self.store.add_upload_test(time.time(), result["mbit"], result["server"])
        self.budget.up = max(self.budget.up, result["mbit"] * 125_000)
        self.save()
        self.say(f"Скорость отдачи: {result['mbit']:.1f} Мбит/с "
                 f"({result['mbit'] / 8:.1f} МБ/с), сервер {result['server']}, "
                 f"отправлено {core.human(result['bytes'])}.")
