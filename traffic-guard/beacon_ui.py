"""Window tools added in 1.36; the logic is in beacon.py."""
from tkinter import messagebox, simpledialog

import beacon
import core
import insight


class Beacon:
    """Part of App; comes first among its bases."""

    titled = None  # the speed now shown in the title of the window

    def init_beacon(self):
        self.titled = None

    # ----- every second -------------------------------------------------------
    def beacon_step(self):
        self.title_step()
        found = beacon.week_notice(self.store.data)
        if found:
            level, mb = found
            self.save()
            size = core.human(mb * 1024 * 1024)
            self.alert("Лимит на неделю",
                       f"Израсходовано больше {size} за неделю." if level == 100
                       else f"Израсходовано больше 80% от {size} за неделю.")

    def title_step(self):
        """The speed in the title is seen on the taskbar of Windows."""
        base = f"TrafficGuard {core.VERSION}"
        if self.store.data.get("title_speed"):
            down, up = self.samples[-1] if self.samples else (0, 0)
            text = f"{base} — ↓ {self.rate(down)}  ↑ {self.rate(up)}"
        else:
            text = base
        if text != (self.titled or base):
            self.root.title(text)
        self.titled = text

    def toggle_title_speed(self):
        self.toggle_setting("title_speed", "Скорость в заголовке окна")
        self.title_step()
        self.save()

    # ----- the tools ------------------------------------------------------------
    def show_period_programs(self):
        def export():
            self.save_text("Расчётный период по программам", ".csv",
                           f"trafficguard-period-{core.today()}.csv",
                           "\ufeff" + beacon.period_csv(self.store))

        self.text_window("Расчётный период по программам",
                         beacon.period_lines(self.store),
                         extra=(("Сохранить в CSV…", export),))

    def ask_fit(self):
        title = "Влезет ли загрузка"
        text = simpledialog.askstring(
            title, "Сколько нужно скачать, МБ?\nМожно с единицей: 500, "
            "1,5 ГБ, 1 ТБ.", parent=self.root)
        if text is None:
            return
        mb = insight.parse_size(text, core.MAX_LIMIT_MB)
        if not mb:
            messagebox.showerror(title, "Не понял объём. Примеры: 500, 2 ГБ.")
            return
        self.text_window(title, beacon.fit_lines(self.store, mb * 1024 * 1024))

    def set_mark(self):
        if self.store.data.get("mark") and not messagebox.askyesno(
                "Отметка", "Отметка уже есть. Начать отсчёт заново?"):
            return
        self.store.data["mark"] = beacon.make_mark(self.store.data)
        self.save()
        self.log_event("Поставлена отметка для подсчёта трафика")
        messagebox.showinfo(
            "Отметка", "Отсчёт пошёл. Он сохраняется и после перезапуска: "
            "«Трафик с отметки» покажет, сколько ушло.")

    def show_since_mark(self):
        mark = self.store.data.get("mark")
        if not mark:
            messagebox.showinfo(
                "Трафик с отметки", "Отметки ещё нет. Поставьте её: «Отметка: "
                "считать трафик с этого момента».")
            return
        self.text_window("Трафик с отметки",
                         beacon.mark_lines(self.store.data, mark))

    def ask_week_limit(self):
        mb = self.ask_mb(
            "Лимит на неделю", "Предупредить, когда с понедельника будет "
            "израсходовано, МБ\n(0 — убрать).",
            self.store.data.get("week_limit", 0))
        if mb is None:
            return
        self.set_week_limit(mb)

    def set_week_limit(self, mb):
        data = self.store.data
        data.pop("week_warned", None)  # the new volume is news again
        if mb:
            data["week_limit"] = mb
            used = core.human(beacon.week_used(data))
            self.log_event(f"Лимит на неделю: {core.human(mb * 1024 * 1024)}, "
                           f"уже израсходовано {used}")
        else:
            data.pop("week_limit", None)
            self.log_event("Лимит на неделю убран")
        self.save()

    def show_speed_trend(self):
        self.text_window("Тренд скорости", beacon.trend_lines(self.store.data))

    # ----- menu and the search among all functions ----------------------------
    def beacon_functions(self):
        data = self.store.data

        def mark(key):
            return "✓ " if data.get(key) else ""

        return [
            ("Расчётный период по программам: доли, цена, изменения",
             self.show_period_programs),
            ("Влезет ли загрузка в лимит…", self.ask_fit),
            ("Отметка: считать трафик с этого момента", self.set_mark),
            ("Трафик с отметки", self.show_since_mark),
            (mark("week_limit") + "Лимит на неделю…", self.ask_week_limit),
            ("Тренд скорости: стала ли связь хуже", self.show_speed_trend),
            (mark("title_speed") + "Скорость в заголовке окна и на панели задач",
             self.toggle_title_speed)]

    def functions(self):
        return super().functions() + self.beacon_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Лимиты, отметки и тренды")
        for title, command in self.beacon_functions():
            inner.add_command(label=title, command=command)
