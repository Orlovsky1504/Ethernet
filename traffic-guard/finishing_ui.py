"""Window tools added in 1.34; the logic is in finishing.py."""
import datetime
import os
from tkinter import messagebox, ttk

import core
import finishing


class Finishing:
    """Part of App; comes first among its bases."""

    news_window = None

    def init_finishing(self):
        self.news_window = None
        try:  # left over by a start that happened while nothing was running
            os.remove(self.show_request_path())
        except OSError:
            pass
        self.root.bind("<Unmap>", self.minimized_to_mini, add="+")

    # ----- a second start of the program ------------------------------------
    def show_request_path(self):
        return os.path.join(os.path.dirname(self.store.path),
                            finishing.SHOW_REQUEST)

    def show_request_step(self):
        path = self.show_request_path()
        if not os.path.exists(path):
            return
        os.remove(path)  # tells the second start that it was heard
        self.bring_to_front()

    def bring_to_front(self):
        if self.mini:
            self.hide_mini()
        if self.root.state() in ("iconic", "withdrawn"):
            self.root.deiconify()  # a maximized window stays maximized
        self.root.lift()
        on_top = self.root.attributes("-topmost")
        self.root.attributes("-topmost", True)
        self.root.attributes("-topmost", on_top)
        self.root.focus_force()

    # ----- the size of the interface ----------------------------------------
    def zoom(self):
        return self.store.data.get("zoom", 100)

    def set_zoom(self, percent):
        if percent == self.zoom():
            return
        mini = bool(self.mini)
        self.remember_ui()
        widths = self.store.data.get("ui", {}).get("widths", {})
        for column, width in widths.items():  # pixels: they do not follow
            widths[column] = min(round(width * percent / self.zoom()), 2000)
        self.store.data["zoom"] = percent
        self.save()
        self.build()  # also removes the mini window
        px = self.theme.px
        self.root.minsize(
            min(px(980), self.root.winfo_screenwidth() - px(40)),
            min(px(640), self.root.winfo_screenheight() - px(80)))
        self.refresh()
        if mini:
            self.show_mini()

    def step_zoom(self, step):
        """step: -1 smaller, 1 larger, 0 the usual size."""
        if not step:
            self.set_zoom(100)
            return
        at = core.ZOOMS.index(self.zoom()) + step
        self.set_zoom(core.ZOOMS[min(max(at, 0), len(core.ZOOMS) - 1)])

    def bind_hotkeys(self):
        super().bind_hotkeys()
        for step, keys in ((1, ("equal", "plus", "KP_Add")),
                           (-1, ("minus", "KP_Subtract")),
                           (0, ("Key-0", "KP_0"))):
            for key in keys:
                self.root.bind(f"<Control-{key}>",
                               lambda _, s=step: self.step_zoom(s))

    # ----- the daily limit ---------------------------------------------------
    def limit_pace_line(self, limit, used):
        clock = finishing.runs_out_at(limit - used, self.samples,
                                      datetime.datetime.now())
        return f"\nхватит до {clock}" if clock else ""

    def quick_limit(self, name, mb):
        auto = (mb > 0 and name not in core.PROTECTED and name != core.UNKNOWN
                and messagebox.askyesno(
                    "Лимит", f"Блокировать {name} автоматически при "
                    "превышении?\n(«Нет» — только предупредить)"))
        error = self.apply_limit(name, mb, auto)
        self.refresh()
        if error:
            messagebox.showerror("Не удалось разблокировать", error)

    def add_handy_menu(self, menu, name):
        super().add_handy_menu(menu, name)
        inner = self.submenu(menu, "Быстрый лимит на день")
        current = self.store.data["limits"].get(name, {}).get("mb", 0)
        for mb, title in (*finishing.QUICK_LIMITS, (0, "Без лимита")):
            mark = "✓ " if mb == current else "    "
            inner.add_command(label=mark + title,
                              command=lambda m=mb: self.quick_limit(name, m))

    # ----- the mini window in place of a minimized one -----------------------
    def minimized_to_mini(self, event):
        # Every widget inside reports here too.
        if (event.widget is self.root
                and self.store.data.get("mini_on_minimize")):
            self.root.after_idle(self.mini_if_minimized)

    def mini_if_minimized(self):
        if not self.mini and self.root.state() == "iconic":
            self.show_mini()

    def toggle_setting(self, key, title):
        data = self.store.data
        data[key] = not data.get(key)
        self.log_event(f"{title}: " + ("включено" if data[key] else "выключено"))

    # ----- what is new -------------------------------------------------------
    def announce_version(self):
        """Once after an update; nothing on a fresh installation."""
        data = self.store.data
        seen = data.get("seen_version")
        if seen == core.VERSION:
            return
        data["seen_version"] = core.VERSION
        self.save()
        if seen is not None or data["days"]:
            self.show_news()

    def show_news(self):
        if self.news_window and self.news_window.winfo_exists():
            self.news_window.destroy()
        px = self.theme.px
        window, box = self.tool_window(f"Что нового в {core.VERSION}", 620, 430)
        self.news_window = window
        for line in finishing.NEWS:
            ttk.Label(box, text="•  " + line, justify="left",
                      wraplength=px(560)).pack(anchor="w", pady=(px(8), 0))
        ttk.Button(box, text="Понятно", style="Accent.TButton",
                   command=window.destroy).pack(anchor="e", side="bottom")

    # ----- menu and the search among all functions ---------------------------
    def finishing_functions(self):
        data = self.store.data

        def entry(key, title):
            return (("✓ " if data.get(key) else "") + title,
                    lambda: self.toggle_setting(key, title))

        return [
            entry("mini_on_minimize",
                  "Сворачивать в маленький счётчик скорости"),
            entry("silent_alerts", "Уведомления без звука"),
            ("Что нового в этой версии", self.show_news)]

    def functions(self):
        return super().functions() + self.finishing_functions() + [
            ("Масштаб интерфейса: крупнее", lambda: self.step_zoom(1)),
            ("Масштаб интерфейса: мельче", lambda: self.step_zoom(-1)),
            ("Масштаб интерфейса: обычный", lambda: self.step_zoom(0))]

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Вид и удобство")
        for title, command in self.finishing_functions():
            inner.add_command(
                label=title if title.startswith("✓") else "    " + title,
                command=command)
        inner.add_separator()
        for percent in core.ZOOMS:
            mark = "✓ " if percent == self.zoom() else "    "
            inner.add_command(label=f"{mark}Масштаб {percent}%",
                              command=lambda p=percent: self.set_zoom(p))
