"""Window tools added in 1.44; the logic is in order.py."""

import core
import order

WEEKS = "Расход по неделям"


class Order:
    """Part of App; comes first among its bases."""

    weeks_window = None
    sortable = None

    def init_order(self):
        self.weeks_window = None
        self.sortable = []  # tables that were sorted by a heading

    # ----- sorting of the tables by their headings ---------------------------
    def make_sortable(self, table):
        table.sorted_by = None  # (column, descending)
        for column in table.cget("columns"):
            table.heading(column, command=lambda t=table, c=str(column):
                          self.sort_table(t, c))

    def sort_table(self, table, column):
        """A click on a heading: sort by it, again: the other way round."""
        before = table.sorted_by
        if before and before[0] == column:
            descending = not before[1]
        else:  # numbers: the largest first; names: from "а" to "я"
            descending = column != str(table.cget("columns")[0])
        table.sorted_by = (column, descending)
        if table not in self.sortable:
            self.sortable.append(table)
        self.apply_sort(table)

    def apply_sort(self, table):
        if not getattr(table, "sorted_by", None) or not table.winfo_exists():
            return
        column, descending = table.sorted_by
        columns = [str(c) for c in table.cget("columns")]
        items = table.get_children()
        names = column == columns[0] and column in ("app", "name")
        ordered = order.sorted_items(
            [(item, table.set(item, column)) for item in items], descending,
            names)
        if list(items) != ordered:
            for place, item in enumerate(ordered):
                table.move(item, "", place)
        for key in columns:
            title = order.without_arrow(str(table.heading(key, "text")))
            if key == column:
                title += order.ARROWS[descending]
            table.heading(key, text=title)

    def sort_step(self):
        """Tables that are refilled keep the chosen order."""
        if not self.sortable:
            return
        self.sortable = [t for t in self.sortable if t.winfo_exists()]
        for table in self.sortable:
            self.apply_sort(table)

    def craft_table(self, box, columns):
        table = super().craft_table(box, columns)
        self.make_sortable(table)
        return table

    def show_rules(self):
        fresh = not (self.rules_window and self.rules_window.winfo_exists())
        super().show_rules()
        if fresh:
            self.make_sortable(self.rules_tree)

    def show_pulse(self):
        before = getattr(self, "pulse_table", None)
        super().show_pulse()
        if self.pulse_table is not before:
            self.make_sortable(self.pulse_table)

    def fill_transfers(self):
        super().fill_transfers()
        if self.transfers_window and self.transfers_window.winfo_exists():
            self.apply_sort(self.transfers_tree)

    def fill_compare(self):
        super().fill_compare()
        self.apply_sort(self.compare_tree)

    # ----- totals of the weeks ------------------------------------------------
    def show_weeks(self):
        if self.weeks_window and self.weeks_window.winfo_exists():
            self.weeks_window.destroy()  # counted anew
        self.weeks_window, box = self.tool_window(WEEKS, 760, 420)
        rows = order.week_rows(self.store)
        self.craft_hint(box, (
            "Недели с понедельника по воскресенье из сохранённой истории. "
            "Изменение — по среднему за записанный день против прошлой "
            "недели." if rows else "Пока нет записей о трафике."))
        self.craft_bar(box, ("Копировать", self.copy_weeks),
                       ("CSV…", self.export_weeks))
        self.weeks_tree = table = self.craft_table(box, (
            ("week", "Неделя", 130), ("days", "Дней", 55),
            ("total", "Всего", 95), ("down", "Скачано", 95),
            ("up", "Отдано", 95), ("daily", "В день", 95),
            ("change", "Изменение", 95)))
        for row in rows:
            table.insert("", "end", iid=row["start"],
                         values=order.week_values(row))

    def copy_weeks(self):
        lines = [WEEKS]
        rows = order.week_rows(self.store)
        if self.weeks_window and self.weeks_window.winfo_exists():
            shown = list(self.weeks_tree.get_children())  # as sorted there
            rows.sort(key=lambda r: shown.index(r["start"])
                      if r["start"] in shown else len(shown))
        for row in rows:
            week, days, total, down, up, daily, change = order.week_values(row)
            lines.append(f"{week}: {total} (скачано {down}, отдано {up}), "
                         f"в день {daily}, дней {days}, изменение {change}")
        self.copy_text("\n".join(lines))

    def export_weeks(self):
        self.save_text(WEEKS, ".csv", f"trafficguard-weeks-{core.today()}.csv",
                       "\ufeff" + order.weeks_csv(order.week_rows(self.store)))

    # ----- the daily limit of the upload --------------------------------------
    def upload_day_step(self):
        data = self.store.data
        if not data.get("upload_day_mb"):
            return
        mb = order.upload_reached(data, self.store.totals()[0], core.today())
        if mb:
            self.save()
            self.alert("Лимит отдачи", "За сегодня отдано больше "
                       f"{core.limit_size(mb)}.")

    def set_upload_day(self, mb):
        """0 switches the warning off."""
        data = self.store.data
        data.pop("upload_day_told", None)  # the new limit may be reported
        if mb:
            data["upload_day_mb"] = mb
        else:
            data.pop("upload_day_mb", None)
        self.save()

    def ask_upload_day(self):
        mb = self.ask_mb(
            "Лимит отдачи за день", "Предупредить, когда все программы вместе "
            "отдадут за день столько МБ (0 — не предупреждать):",
            self.store.data.get("upload_day_mb", 0))
        if mb is not None:
            self.set_upload_day(mb)

    # ----- every text window can be saved -------------------------------------
    def text_window(self, title, lines, extra=()):
        lines, extra = list(lines), tuple(extra)
        if not any(label.startswith("Сохранить") for label, _ in extra):
            extra += (("Сохранить…", lambda: self.save_text(
                title, ".txt", f"trafficguard-{core.today()}.txt",
                "\n".join(lines) + "\n")),)
        return super().text_window(title, lines, extra)

    # ----- the mini window ----------------------------------------------------
    def mini_opened(self):
        super().mini_opened()
        self.mini.bind("<Double-1>", lambda _: self.hide_mini())

    def move_mini(self, which):
        if not self.mini:
            return
        self.mini.update_idletasks()
        x, y = order.corner(
            which, self.mini.winfo_reqwidth(), self.mini.winfo_reqheight(),
            self.mini.winfo_screenwidth(), self.mini.winfo_screenheight())
        self.mini.geometry(f"+{x}+{y}")
        self.store.data.setdefault("ui", {})["mini"] = [x, y]
        self.save()

    def build_mini_menu(self):
        menu = super().build_mini_menu()
        inner = self.submenu(menu, "Поставить в угол экрана")
        for which, title in order.CORNERS:
            inner.add_command(label=title,
                              command=lambda w=which: self.move_mini(w))
        return menu

    # ----- menu and the search among all functions ----------------------------
    def order_functions(self):
        mb = self.store.data.get("upload_day_mb")
        return [
            ("Расход по неделям: сравнить недели", self.show_weeks),
            ((f"✓ Лимит отдачи за день: {core.limit_size(mb)}…" if mb
              else "Лимит отдачи за день…"), self.ask_upload_day),
            ("Журнал загрузок: итоги по программам",
             self.show_transfer_summary)]

    def functions(self):
        return super().functions() + self.order_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Недели и отдача")
        for title, command in self.order_functions():
            inner.add_command(label=title, command=command)
