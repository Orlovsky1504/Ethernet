"""Window tools added in 1.37; the logic is in compass.py."""
import datetime
import time
import tkinter as tk
from tkinter import messagebox, ttk

import beacon
import compass
import core
import layout


class Compass:
    """Part of App; comes first among its bases."""

    limits_window = limits_body = None
    limits_drawn = None

    def init_compass(self):
        self.limits_window = self.limits_body = self.limits_drawn = None

    # ----- every second -------------------------------------------------------
    def compass_step(self):
        for name, level, mb in compass.app_notices(self.store):
            self.save()
            size = core.human(mb * compass.MB)
            self.alert("Лимит программы за период",
                       f"{name}: израсходовано больше "
                       + (size if level == 100 else
                           f"{core.warn_percent(self.store.data)}% от {size}")
                       + ". Программа не блокируется.")
        before = self.store.data.get("period_seen")
        changed = compass.period_changed(self.store)
        if before != self.store.data.get("period_seen"):
            self.save()
        if changed and self.store.data.get("period_report"):
            found = compass.previous_period(self.store)
            if found:
                size = core.human(found["sent"] + found["received"])
                self.alert("Расчётный период закончился",
                           f"Израсходовано {size}. Подробности — «Итоги "
                           "прошлого расчётного периода» (Ctrl+P).")
        self.fill_limits()

    # ----- every limit at once ------------------------------------------------
    def show_limits(self):
        if self.limits_window and self.limits_window.winfo_exists():
            self.raise_window(self.limits_window)
            return
        px = self.theme.px
        self.limits_window, box = self.tool_window("Все лимиты", 640, 480)
        ttk.Label(box, style="Muted.TLabel", text=(
            "Самые заполненные сверху. Щелчок по строке — изменить.")).pack(
                anchor="w", pady=(0, px(8)))
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        buttons = [
            ttk.Button(bar, text=text, command=command)
            for text, command in (
                ("Лимит на день…", self.total_limit),
                ("Лимит на неделю…", self.ask_week_limit),
                ("Месячный тариф…", self.month_limit))]
        layout.fit_row(bar, buttons, gap=px(8))
        holder = ttk.Frame(box)
        holder.pack(fill="both", expand=True)
        self.limits_body = layout.scrollable(holder, self.theme.c["bg"])
        self.limits_drawn = None
        self.fill_limits()

    def limit_rows(self):
        return compass.all_limits(self.store, beacon.week_used(self.store.data))

    def fill_limits(self):
        body = self.limits_body
        if not (self.limits_window and self.limits_window.winfo_exists()
                and body.winfo_exists()):
            return
        rows = self.limit_rows()
        keys = [(r[0], r[1], r[2]) for r in rows]
        if keys != self.limits_drawn:  # other limits or another order
            self.draw_limits(body, keys)
        c = self.theme.c
        for (_, _, _, used, limit), (line, hint) in zip(rows, self.limit_parts):
            share = used / limit
            line.share = min(share, 1)
            line.color = c["danger" if share >= 1 else
                           "warn" if share >= core.warn_share(self.store.data)
                           else "accent"]
            self.paint_limit(line)
            hint.config(text=compass.limit_text(used, limit))

    @staticmethod
    def paint_limit(line):
        line.delete("all")
        line.create_rectangle(
            0, 0, round(line.winfo_width() * line.share), line.winfo_height(),
            fill=line.color, width=0)

    def draw_limits(self, body, keys):
        self.limits_drawn = keys
        self.limit_parts = []
        for child in body.winfo_children():
            child.destroy()
        px, c = self.theme.px, self.theme.c
        if not keys:
            ttk.Label(body, style="Muted.TLabel",
                      text="Лимиты не заданы.").pack(anchor="w")
        for kind, name, title in keys:
            row = ttk.Frame(body, style="Card.TFrame", padding=px(10))
            row.pack(fill="x", pady=(0, px(6)))
            head = ttk.Label(row, text=title, style="Card.TLabel")
            head.pack(anchor="w")
            line = tk.Canvas(row, height=px(8), width=1, highlightthickness=0,
                             background=c["select"])
            line.pack(fill="x", pady=px(6))
            line.share, line.color = 0, c["accent"]
            line.bind("<Configure>",
                      lambda event: self.paint_limit(event.widget))
            hint = ttk.Label(row, style="CardHint.TLabel", justify="left")
            hint.pack(anchor="w", fill="x")
            hint.bind("<Configure>", lambda event:
                      event.widget.config(wraplength=event.width))
            self.limit_parts.append((line, hint))
            for widget in (row, head, line, hint):
                widget.configure(cursor="hand2")
                widget.bind("<Button-1>", lambda _, k=kind, n=name:
                            self.edit_limit(k, n))
        body.after_idle(body.fit)

    def edit_limit(self, kind, name):
        if kind == "day":
            self.total_limit()
        elif kind == "week":
            self.ask_week_limit()
        elif kind == "month":
            self.month_limit()
        elif kind == "app_period":
            self.ask_period_limit(name)
        elif kind == "app_day":
            self.reveal(name)
            self.raise_window(self.root)
            if self.tree.exists(name):
                self.limit_selected()
        else:
            self.ask_budget()
        self.fill_limits()

    # ----- the limit of a program for the billing period ----------------------
    def ask_period_limit(self, name=None):
        title = "Лимит программы за период"
        name = name or self.selected()
        if not name:
            messagebox.showinfo(
                title, "Сначала выберите программу в таблице «Трафик».")
            return
        used = core.human(compass.period_used(self.store, name))
        mb = self.ask_mb(
            title, f"{name}: за этот расчётный период уже {used}.\n"
            f"Предупредить на {core.warn_percent(self.store.data)}% и "
            "100% от, МБ (0 — убрать).\n"
            "Программу это не блокирует.",
            self.store.data.get("app_period_limits", {}).get(name, 0))
        if mb is not None:
            self.set_period_limit(name, mb)

    def set_period_limit(self, name, mb):
        data = self.store.data
        data.get("app_period_warned", {}).pop(name, None)
        limits = data.setdefault("app_period_limits", {})
        if mb:
            limits[name] = mb
            self.log_event(f"Лимит за период для {name}: "
                           f"{core.human(mb * compass.MB)}")
        elif limits.pop(name, None):
            self.log_event(f"Лимит за период для {name} убран")
        self.save()
        self.refresh()
        self.fill_limits()

    def add_handy_menu(self, menu, name):
        super().add_handy_menu(menu, name)
        mark = "✓ " if name in self.store.data.get(
            "app_period_limits", {}) else ""
        menu.add_command(label=mark + "Лимит за расчётный период…",
                         command=lambda: self.ask_period_limit(name))

    def drop_rules(self, name):
        if name in self.store.data.get("app_period_limits", {}):
            self.set_period_limit(name, 0)
        return super().drop_rules(name)

    # ----- reports --------------------------------------------------------------
    def show_previous_period(self):
        lines = compass.previous_lines(self.store)

        def save():
            self.save_text("Итоги прошлого периода", ".txt",
                           f"trafficguard-period-{core.today()}.txt",
                           "\n".join(lines) + "\n")

        self.text_window("Прошлый расчётный период", lines,
                         extra=(("Сохранить…", save),))

    def toggle_period_report(self):
        self.toggle_setting("period_report", "Итоги по окончании периода")
        self.save()

    def show_against_usual(self):
        self.text_window("Сегодня против обычного",
                         compass.usual_lines(self.store))

    # ----- quiet for a while ----------------------------------------------------
    def quiet_now(self):
        return (bool(compass.quiet_left(self.store.data, time.time()))
                or super().quiet_now())

    def quiet_for(self, minutes):
        """minutes: 0 ends the quiet, None is until the morning."""
        if minutes == 0:
            if self.store.data.pop("quiet_until", None):
                self.log_event("Тишина на время закончена")
                self.save()
            return
        if minutes is None:
            until = compass.until_morning(datetime.datetime.now()).timestamp()
        else:
            until = time.time() + minutes * 60
        self.store.data["quiet_until"] = int(until)
        clock = time.strftime("%H:%M", time.localtime(until))
        self.log_event(f"Без всплывающих уведомлений до {clock}; в журнал "
                       "они записываются")
        self.save()

    # ----- menu and the search among all functions ----------------------------
    def compass_functions(self):
        data = self.store.data
        mark = lambda on: "✓ " if on else ""
        quiet = compass.quiet_left(data, time.time())
        found = [
            ("Все лимиты: что и на сколько израсходовано", self.show_limits),
            (mark(data.get("app_period_limits"))
             + "Лимит программы за расчётный период…", self.ask_period_limit),
            ("Сегодня против обычного: кто тратит больше",
             self.show_against_usual),
            ("Итоги прошлого расчётного периода", self.show_previous_period),
            (mark(data.get("period_report"))
             + "Сообщать итоги, когда период закончился",
             self.toggle_period_report),
            ("Не беспокоить 1 час", lambda: self.quiet_for(60)),
            ("Не беспокоить 3 часа", lambda: self.quiet_for(180)),
            ("Не беспокоить до утра (8:00)", lambda: self.quiet_for(None))]
        if quiet:
            clock = time.strftime(
                "%H:%M", time.localtime(data["quiet_until"]))
            found.append((f"✓ Снова показывать уведомления (тихо до {clock})",
                          lambda: self.quiet_for(0)))
        return found

    def functions(self):
        return super().functions() + self.compass_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Все лимиты, отчёты и тишина")
        for title, command in self.compass_functions():
            inner.add_command(label=title, command=command)
