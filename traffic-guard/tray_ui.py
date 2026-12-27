"""Window tools added in 1.38: the icon by the clock, hotkeys of the whole
system and a daily limit that follows the tariff. Windows calls are in
tray.py."""
import os
import queue
import sys
import tkinter as tk
from tkinter import messagebox

import core
import insight
import tray

POLL = 150  # ms between two looks at what was clicked
MB = 1024 * 1024


class Tray:
    """Part of App; comes first among its bases."""

    tray_icon = tray_after = None
    tray_acting = False
    tray_factory = staticmethod(tray.TrayIcon) if os.name == "nt" else None

    def init_tray(self):
        self.tray_icon = self.tray_after = None
        self.tray_items = []

    # ----- the icon -----------------------------------------------------------
    def start_tray(self):
        """After the window is built. Without the icon nothing is hidden."""
        data = self.store.data
        wanted = not data.get("tray_off") or data.get("global_keys")
        if self.tray_icon or not wanted or not self.tray_factory:
            return
        # With the icon switched off the window is there for the keys only.
        hidden = {"visible": False} if data.get("tray_off") else {}
        try:
            self.tray_icon = self.tray_factory(
                lambda: self.tray_items, **hidden)
        except OSError:
            self.report_error(*sys.exc_info())
            return
        self.update_tray()
        if data.get("global_keys"):
            self.tray_icon.set_hotkeys(True)
        self.poll_tray()

    def stop_tray(self):
        if self.tray_after:
            try:
                self.root.after_cancel(self.tray_after)
            except tk.TclError:
                pass
            self.tray_after = None
        if self.tray_icon:
            self.tray_icon.stop()
            self.tray_icon = None

    def poll_tray(self):
        self.tray_after = None
        if not self.tray_icon:
            return
        try:
            action = self.tray_icon.events.get_nowait()
        except queue.Empty:
            action = None
        # Planned first: an action may open a box and wait for an answer.
        self.tray_after = self.root.after(POLL, self.poll_tray)
        if not action or (self.tray_acting and action != "open"):
            return  # a box of the previous choice still waits for an answer
        nested, self.tray_acting = self.tray_acting, True
        try:
            self.tray_action(action)
        finally:
            self.tray_acting = nested

    def tray_action(self, action):
        if action == "open":
            self.bring_to_front()
        elif action == "toggle":
            if self.window_hidden():
                self.bring_to_front()
            else:
                self.hide_to_tray()
        elif action == "mini":
            if self.mini:
                self.hide_mini()
            else:
                self.show_mini()
        elif action == "game":
            self.toggle_game()
        elif action == "quiet":
            self.quiet_for(0 if self.quiet_now() else 60)
        elif action == "lift":
            self.bring_to_front()
            self.lift_pauses()
        elif action == "free":
            self.bring_to_front()  # it asks before it pauses
            self.free_channel()
        elif action == "exit":
            self.exit_program()
        self.update_tray()

    def exit_program(self):
        if self.store.data.get("pause"):
            self.bring_to_front()  # a question about the pauses follows
        self.close()

    def tray_menu_items(self):
        return [
            ("open", "Открыть TrafficGuard", True),
            ("mini", "Мини-окно", True),
            (None, "", False),
            ("free", "Освободить канал: фон на паузу", True),
            ("lift", "Снять все паузы", bool(self.store.data.get("pause"))),
            ("game", "Игровой режим: включить или выключить", True),
            ("quiet", "Вернуть уведомления" if self.quiet_now()
             else "Не беспокоить 1 час", True),
            (None, "", False),
            ("exit", "Выход", True)]

    def tray_shares(self):
        """used / limit of the limits of all programs together."""
        data, shares = self.store.data, []
        if data.get("total_limit"):
            shares.append(sum(self.store.totals())
                          / (data["total_limit"] * MB))
        quota = self.store.month_quota()
        if quota:
            shares.append(self.store.month_used() / (quota * MB))
        return shares

    def tray_tip(self):
        down, up = self.samples[-1] if self.samples else (0, 0)
        today = core.human(sum(self.store.totals()))
        limit = self.store.data.get("total_limit")
        if limit:
            today += f" из {core.limit_size(limit)}"
        lines = ["TrafficGuard", f"Сегодня: {today}",
                 f"↓ {self.rate(down)}  ↑ {self.rate(up)}"]
        quota = self.store.month_quota()
        if quota:
            lines.append(
                f"Тариф: осталось "
                f"{core.human(max(quota * MB - self.store.month_used(), 0))}")
        return "\n".join(lines)

    def update_tray(self):
        if not self.tray_icon:
            return
        self.tray_items = self.tray_menu_items()
        state = ("idle" if not self.monitor.alive()
                 else tray.level(self.tray_shares(),
                                core.warn_share(self.store.data)))
        self.tray_icon.update(self.tray_tip(), state)

    def tray_step(self):
        self.follow_tariff()
        self.update_tray()

    # ----- the window and the icon --------------------------------------------
    def can_hide(self):
        """Only with an icon to come back by."""
        return bool(self.tray_icon and self.tray_icon.added
                    and not self.store.data.get("tray_off"))

    def window_hidden(self):
        return self.root.state() in ("iconic", "withdrawn")

    def hide_to_tray(self):
        if self.mini:
            return
        if not self.can_hide():
            self.root.iconify()
            return
        self.remember_ui()
        self.save()
        self.root.withdraw()

    def window_closed(self):
        """The cross of the window."""
        if not (self.store.data.get("close_to_tray") and self.can_hide()):
            self.close()
            return
        self.hide_to_tray()
        if not self.store.data.get("tray_told"):
            self.store.data["tray_told"] = True
            self.save()
            self.tray_icon.notify(
                "TrafficGuard работает дальше",
                "Учёт и лимиты действуют. Открыть или выйти — значок у часов.")

    def minimized_to_mini(self, event):
        super().minimized_to_mini(event)
        if (event.widget is self.root
                and self.store.data.get("minimize_to_tray")
                and not self.store.data.get("mini_on_minimize")):
            self.root.after_idle(self.tray_if_minimized)

    def tray_if_minimized(self):
        if self.root.state() == "iconic" and self.can_hide():
            self.hide_to_tray()

    def start_hidden(self):
        """A start with Windows: into the tray if the user keeps it there."""
        data = self.store.data
        if ((data.get("minimize_to_tray") or data.get("close_to_tray"))
                and self.can_hide()):
            self.root.withdraw()
        else:
            self.root.iconify()

    def tray_alert(self, title, text):
        """Called by App.alert(): a hidden window shows no warnings."""
        if self.tray_icon and self.window_hidden() and not self.quiet_now():
            self.tray_icon.notify(
                title, text, bool(self.store.data.get("silent_alerts")))

    # ----- settings -----------------------------------------------------------
    def toggle_tray_icon(self):
        off = not self.store.data.get("tray_off")
        self.store.data["tray_off"] = off
        self.log_event("Значок в трее: " + ("выключен" if off else "включён"))
        if off and self.root.state() == "withdrawn" \
                and not self.mini:
            self.root.deiconify()
        self.stop_tray()
        self.start_tray()

    def toggle_close_to_tray(self):
        self.toggle_setting("close_to_tray", "Крестик сворачивает в трей")
        self.need_icon("close_to_tray")

    def toggle_minimize_to_tray(self):
        self.toggle_setting("minimize_to_tray", "Сворачивать в трей")
        self.need_icon("minimize_to_tray")

    def need_icon(self, key):
        """A way into the tray without the icon would do nothing."""
        if self.store.data.get(key) and self.store.data.get("tray_off"):
            self.toggle_tray_icon()

    def toggle_global_keys(self):
        self.toggle_setting("global_keys", "Горячие клавиши из любой программы")
        on = self.store.data["global_keys"]
        if not self.tray_icon:
            self.start_tray()  # it takes the keys itself
        failed = self.tray_icon.set_hotkeys(on) if self.tray_icon else []
        if not on:
            return
        lines = [title for _, _, _, title in tray.HOTKEYS]
        if failed:
            lines += ["", "Заняты другой программой и не работают:", *failed]
        messagebox.showinfo("Горячие клавиши", "\n".join(lines))

    # ----- a daily limit that follows the tariff ------------------------------
    def follow_tariff(self):
        """The limit of the day is the rest of the tariff over the days left."""
        data = self.store.data
        if not data.get("auto_day_limit"):
            return
        allowed = insight.daily_allowance(self.store)
        if allowed is None:  # no tariff: the last figure stays
            return
        mb = min(max(allowed // MB, 1), core.MAX_LIMIT_MB)
        today = core.today()
        if data.get("auto_day_limit_day") != today:
            self.store.set_total_limit(mb)  # a new day is news again
            data["auto_day_limit_day"] = today
        elif data.get("total_limit") != mb:
            data["total_limit"] = mb  # what was said today stays said
        else:
            return
        self.save()

    def toggle_auto_day_limit(self):
        if (not self.store.data.get("auto_day_limit")
                and not self.store.month()["mb"]):
            messagebox.showinfo(
                "Дневной лимит из тарифа", "Сначала задайте тариф: щёлкните по "
                "карточке «За месяц».")
            return
        self.store.data.pop("auto_day_limit_day", None)
        self.toggle_setting("auto_day_limit", "Дневной лимит из тарифа")
        self.follow_tariff()
        self.refresh()

    # ----- menu and the search among all functions ----------------------------
    def tray_functions(self):
        data = self.store.data

        def mark(on):
            return "✓ " if on else ""

        return [
            (mark(not data.get("tray_off")) + "Значок в трее у часов",
             self.toggle_tray_icon),
            (mark(data.get("close_to_tray")) + "Крестик сворачивает в трей",
             self.toggle_close_to_tray),
            (mark(data.get("minimize_to_tray")) + "Сворачивать в трей",
             self.toggle_minimize_to_tray),
            (mark(data.get("global_keys"))
             + "Горячие клавиши из любой программы", self.toggle_global_keys),
            (mark(data.get("auto_day_limit"))
             + "Дневной лимит сам: остаток тарифа по дням",
             self.toggle_auto_day_limit),
            ("Выйти из TrafficGuard", self.exit_program)]

    def functions(self):
        return super().functions() + self.tray_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Трей, клавиши и лимит из тарифа")
        for title, command in self.tray_functions():
            inner.add_command(
                label=title if title.startswith("✓") else "    " + title,
                command=command)
