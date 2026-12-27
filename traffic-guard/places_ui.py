"""Window tools added in 1.32; the logic is in places.py."""
import datetime
import threading
import time
from tkinter import messagebox, simpledialog, ttk

import core
import overview
import places
import tools
import winnet
import wlan

RETRY = 60  # seconds before a failed pause is tried again
SCHEDULED = (core.CLOUD, core.GAMES, core.TORRENT, core.UPDATER)


class Places:
    """Part of App; comes first among its bases."""

    net_name = places_window = None
    net_busy = False

    def init_places(self):
        self.net_next = time.monotonic() + places.FIRST_PROBE
        self.metered_retry = {}

    # ----- which network is it ----------------------------------------------
    def probe_network(self):
        """Slow: for a thread. None without a connection."""
        return self.look_at_network()[0]

    def look_at_network(self):
        """(name or None, details of its Wi-Fi, address of the router).
        Slow."""
        adapters = winnet.adapters()
        if not adapters:
            return None, None, None
        try:
            wifi = wlan.wifi()
        except (OSError, AttributeError):
            wifi = {}  # no access: the adapter gives the name
        links = winnet.links()
        return (places.network_name(adapters, links, wifi),
                places.wifi_of(adapters, links, wifi),
                places.main_adapter(adapters, links).get("gateway"))

    def network_watch(self):
        now = time.monotonic()
        if self.net_busy or now < self.net_next:
            return
        # Two PowerShell calls each time: not during a game, unless a metered
        # network has to be recognised.
        if (self.net_name and self.game_quiet()
                and not self.store.data.get("metered")):
            return
        self.net_next, self.net_busy = now + places.PROBE_EVERY, True

        def work():
            try:
                found, wifi, gateway = self.look_at_network()
            except Exception:  # tried again later
                found = wifi = gateway = None
            self.jobs.put(lambda: self.network_found(found, wifi, gateway))

        threading.Thread(target=work, daemon=True).start()

    def network_found(self, name, wifi=None, gateway=None):
        self.net_busy = False
        # A lost connection is not another network.
        if name:
            self.net_name = name

    def places_step(self):
        """Before check_pauses: a pause that is renewed must not expire."""
        self.network_watch()
        flows = self.flows.values()
        places.record(self.store.data, self.net_name,
                      sum(f[0] for f in flows), sum(f[1] for f in flows))
        self.metered_step()
        self.metered_warning()

    # ----- a metered network --------------------------------------------------
    def is_metered(self, name):
        return name in self.store.data.get("metered", {})

    def paused_by_metered(self, name):
        data = self.store.data
        until = data.get("pause", {}).get(name)
        return (until is not None
                and data.get("metered_paused", {}).get(name) == until)

    def paused_by_mode(self, name):
        return self.paused_by_metered(name) or super().paused_by_mode(name)

    def hold_reason(self):
        """(title, text) why the background programs are to be paused now,
        or None."""
        if self.net_name is not None and self.is_metered(self.net_name):
            return "Лимитная сеть", f"«{self.net_name}»"
        return None

    def metered_step(self):
        """Keep the background programs paused while the network is metered.

        Once each: a program opened by hand stays open.
        """
        data = self.store.data
        if self.closing:
            return
        reason = self.hold_reason()
        if not reason:
            # Not known yet: change nothing, unless no network is metered
            # and so its name could not be a reason (the battery was).
            if self.net_name is not None or not data.get("metered"):
                self.lift_metered()
            return
        made = data.setdefault("metered_paused", {})
        pause, now = data.setdefault("pause", {}), time.time()
        changed, added = False, []
        for name, until in list(made.items()):
            if until and pause.get(name) == until:
                if until - now < places.RENEW:
                    pause[name] = made[name] = int(now) + places.HOLD
                    changed = True
            elif until:
                if until <= now:  # ran out while the PC was off: pause anew
                    del made[name]
                else:  # changed by the user or by another rule: theirs now
                    made[name] = 0
                changed = True
        for name in self.background_apps():
            if (name in made
                    or time.monotonic() < self.metered_retry.get(name, 0)):
                continue
            until = int(now) + places.HOLD
            self.start_pause_until(name, until)
            if name in data["blocked"]:
                made[name] = until
                added.append(name)
            else:
                self.metered_retry[name] = time.monotonic() + RETRY
        if changed or added:
            self.save()
        if added:
            self.alert(reason[0], f"{reason[1]}: на паузе "
                       + ", ".join(added) + ".")

    def lift_metered(self):
        """End the pauses this mode has made and nobody has changed since.
        Returns a list of error texts."""
        data = self.store.data
        made = data.pop("metered_paused", None)
        if not made:
            return []
        errors = []
        for name, until in made.items():
            if data.get("pause", {}).get(name) != until:
                continue
            error = self.unblock(name)
            if error:
                errors.append(f"{name}: {error}")
                # Over now: check_pauses tries again at once.
                data["pause"][name] = int(time.time())
        self.save()
        return errors

    def metered_warning(self):
        """Once a day: the metered network has taken more than allowed."""
        data = self.store.data
        mb = data.get("metered", {}).get(self.net_name)
        today = core.today()
        if (not mb or data.get("metered_warned", {}).get(self.net_name) == today
                or places.used(data, self.net_name) < mb * 1024 * 1024):
            return
        data.setdefault("metered_warned", {})[self.net_name] = today
        self.save()
        self.alert("Расход в лимитной сети", f"«{self.net_name}»: за сегодня "
                   f"больше {core.human(mb * 1024 * 1024)}.")

    def set_metered(self, name, on):
        data = self.store.data
        rules = data.setdefault("metered", {})
        if on:
            rules.setdefault(name, 0)
            self.log_event(f"Сеть отмечена лимитной: {name}")
        elif rules.pop(name, None) is not None:
            data.get("metered_warned", {}).pop(name, None)
            self.log_event(f"Сеть больше не лимитная: {name}")
        self.metered_retry.clear()
        self.save()
        self.metered_step()
        self.refresh()

    def set_metered_warning(self, name, mb):
        """0: no warning."""
        self.store.data.setdefault("metered", {})[name] = mb
        self.store.data.get("metered_warned", {}).pop(name, None)
        self.save()

    def toggle_current_metered(self):
        if self.net_name is None:
            messagebox.showinfo(
                "Лимитная сеть", "Сеть ещё не определена. Подождите полминуты "
                "после подключения.")
            return
        on = not self.is_metered(self.net_name)
        if on and not messagebox.askyesno(
                "Лимитная сеть", f"Считать «{self.net_name}» лимитной?\n\nПока "
                "компьютер в ней, облака, торренты, лаунчеры и обновляторы "
                "стоят на паузе. Открытое вручную остаётся открытым."):
            return
        self.set_metered(self.net_name, on)

    # ----- the window of the networks ----------------------------------------
    def show_networks(self):
        if self.places_window and self.places_window.winfo_exists():
            self.places_window.destroy()
        px, data = self.theme.px, self.store.data
        window, box = self.tool_window("Расход по сетям", 1060, 480)
        self.places_window = window
        ttk.Label(box, style="Muted.TLabel", justify="left",
                  wraplength=px(720), text=(
                      f"Сейчас: {self.net_name or 'определяется…'}. В лимитной "
                      "сети (раздача с телефона, гостиница) фоновые программы "
                      "стоят на паузе.")).pack(anchor="w", pady=(px(4), px(10)))
        names = places.known_networks(data, self.net_name)
        if not names:
            ttk.Label(box, text="Трафик по сетям ещё не записан.").pack(
                anchor="w")
            return
        week, month = places.totals(data, 7), places.totals(data, 30)
        table = ttk.Frame(box)
        table.pack(fill="x")
        heads = ("Сеть", "Сегодня", "7 дней", "30 дней", "", "")
        for column, text in enumerate(heads):
            ttk.Label(table, text=text, style="Muted.TLabel").grid(
                row=0, column=column, sticky="w", padx=(0, px(14)))
        self.network_footer(box)
        for row, name in enumerate(names[:9], 1):
            cells = (name[:28], core.human(places.used(data, name)),
                     core.human(week.get(name, 0)),
                     core.human(month.get(name, 0)))
            for column, text in enumerate(cells):
                ttk.Label(table, text=text).grid(
                    row=row, column=column, sticky="w", padx=(0, px(14)),
                    pady=px(2))
            self.network_row(table, row, name)
            on = self.is_metered(name)
            ttk.Button(
                table, text="✓ Лимитная" if on else "Обычная",
                command=lambda n=name, v=not on: self.switch_metered(n, v)
            ).grid(row=row, column=4, sticky="we", padx=(0, px(6)), pady=px(2))
            if on:
                mb = data["metered"][name]
                ttk.Button(
                    table,
                    text=f"Порог: {core.human(mb * 1024 * 1024)}" if mb
                    else "Порог…",
                    command=lambda n=name: self.ask_metered_warning(n)
                ).grid(row=row, column=5, sticky="we", pady=px(2))

    def network_row(self, table, row, name):
        """More cells of one network in the window of the networks."""

    def network_footer(self, box):
        """What stands under the table of the networks."""

    def switch_metered(self, name, on):
        self.set_metered(name, on)
        self.show_networks()

    def ask_metered_warning(self, name):
        mb = self.ask_mb(
            "Порог за день", f"Предупредить, когда в сети «{name}» за день "
            "уйдёт (0 — не предупреждать):",
            self.store.data.get("metered", {}).get(name) or 500)
        if mb is not None:
            self.set_metered_warning(name, mb)
            self.show_networks()

    # ----- one day and the whole time ----------------------------------------
    def ask_day_report(self):
        yesterday = datetime.date.today() - datetime.timedelta(days=1)
        text = simpledialog.askstring(
            "Что было в этот день", "За какой день показать? Например 05.07, "
            "вчера или сегодня.", parent=self.root,
            initialvalue=f"{yesterday:%d.%m.%Y}")
        if text is None:
            return
        date = places.parse_day(text)
        if not date:
            messagebox.showerror(
                "Что было в этот день",
                "Не понял дату или она ещё не наступила. Пример: 05.07.")
            return
        self.text_window("Что было в этот день",
                         places.day_lines(self.store.data, date))

    def show_all_time(self):
        self.text_window("Итоги за всё время", places.all_time_lines(
            self.store.data, self.store.data.get("price")))

    # ----- a schedule for a whole category ------------------------------------
    def schedule_category_apps(self, category):
        data = self.store.data
        names = set(self.paths) | set(data.get("schedules", {}))
        return sorted(n for n in names if overview.kind(n) == category
                      and n not in core.PROTECTED
                      and (self.known_paths(n)
                           or n in data.get("schedules", {})))

    def ask_category_schedule(self, category):
        title = f"Расписание: {category.lower()}"
        names = self.schedule_category_apps(category)
        if not names:
            messagebox.showinfo(
                title, "Программы этой категории ещё не выходили в сеть.")
            return
        text = simpledialog.askstring(
            title, "Когда закрывать сеть этим программам?\n\n"
            + "\n".join(names[:12])
            + "\n\nНапример 09:00-18:00 пн-пт. Пусто — убрать расписания.\n"
            "Их прежние расписания будут заменены.", parent=self.root)
        if text is None:
            return
        new = tools.parse_schedule(text)
        if text.strip() and not new:
            messagebox.showerror(
                title, "Не понял. Примеры: 23:00-07:00, 09:00-18:00 пн-пт")
            return
        errors = self.schedule_category(names, *(new or (None, None)))
        if errors:
            messagebox.showerror(title, "\n".join(errors[:10]))

    def schedule_category(self, names, rule, days=None):
        """rule None removes the schedules. Returns a list of error texts."""
        errors = []
        for name in names:
            error = self.set_schedule(name, list(rule) if rule else None, days)
            if error:
                errors.append(f"{name}: {error}")
        self.log_event(("Расписание задано: " if rule
                        else "Расписание убрано: ") + ", ".join(names))
        self.refresh()
        return errors

    # ----- menu and the search among all functions ---------------------------
    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Сети, дни и категории")
        inner.add_command(label="Расход по сетям…", command=self.show_networks)
        metered = self.net_name is not None and self.is_metered(self.net_name)
        inner.add_command(
            label=("✓ " if metered else "") + "Эта сеть лимитная",
            command=self.toggle_current_metered)
        inner.add_command(label="Что было в этот день…",
                          command=self.ask_day_report)
        inner.add_command(label="Итоги за всё время",
                          command=self.show_all_time)
        inner.add_separator()
        for category in SCHEDULED:
            inner.add_command(
                label=f"Расписание всем: {category.lower()}…",
                command=lambda c=category: self.ask_category_schedule(c))

    def more_functions(self):
        return super().more_functions() + [
            ("Расход по сетям: Wi-Fi, кабель, телефон", self.show_networks),
            ("Эта сеть лимитная: включить или выключить",
             self.toggle_current_metered),
            ("Что было в выбранный день…", self.ask_day_report),
            ("Итоги за всё время", self.show_all_time),
        ] + [(f"Расписание для категории: {c.lower()}…",
              lambda c=c: self.ask_category_schedule(c)) for c in SCHEDULED]
