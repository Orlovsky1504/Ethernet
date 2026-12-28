"""Window tools added in 1.45; the logic is in vista.py."""
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import core
import insight
import layout
import places
import smart
import tariff
import vista
from dashboard import ctrl_keys

SHARES = "Доли программ"
DAYS = "Дни по расходу"
YEARS = "Итоги по годам"
PAUSE = "Пауза всем"
ALL = "все программы"
# Readable on the dark and on the light theme; the last one is for the others.
COLORS = ("#22b893", "#6c8cff", "#e8a13a", "#ef5f73", "#a77bf3", "#35aee0",
          "#c9629f", "#8a93a6")


class Vista:
    """Part of App; comes first among its bases."""

    shares_window = days_window = years_window = None
    shares_count = 1

    def init_vista(self):
        self.shares_window = self.days_window = self.years_window = None

    # ----- the copy of a row of the main table --------------------------------
    def build_traffic(self, frame):
        super().build_traffic(frame)
        for key in ctrl_keys("c", "с"):
            self.tree.bind(key, lambda _: self.copy_row())

    def copy_row(self):
        chosen = self.tree.selection()
        if not chosen:
            return "break"
        usage, _ = self.shown_programs()
        values = self.row(chosen[0], usage)[0]
        line = tariff.table_text(
            [values[c[0]] for c in self.columns], [], "\t")
        self.copy_text(line.rstrip("\n"))
        return "break"

    # ----- the ring chart of the programs -------------------------------------
    def show_shares(self):
        if self.shares_window and self.shares_window.winfo_exists():
            self.shares_window.destroy()  # counted anew
        self.shares_window, box = self.tool_window(SHARES, 720, 460)
        px = self.theme.px
        bar = ttk.Frame(box)
        bar.pack(fill="x", pady=(px(4), px(8)))
        layout.fit_row(bar, [
            ttk.Button(bar, text=title,
                       command=lambda c=count: self.draw_shares(c))
            for count, title in vista.PERIODS], gap=px(8))
        self.craft_bar(box, ("Копировать", self.copy_shares))
        self.shares_canvas = tk.Canvas(
            box, background=self.theme.c["card"], highlightthickness=0,
            width=1, height=1)
        self.shares_canvas.pack(fill="both", expand=True)
        self.shares_canvas.bind("<Configure>", lambda _: self.draw_shares())
        self.draw_shares()

    def draw_shares(self, count=None):
        if not (self.shares_window and self.shares_window.winfo_exists()):
            return
        self.shares_count = count or self.shares_count
        canvas, px, c = self.shares_canvas, self.theme.px, self.theme.c
        canvas.delete("all")
        width, height = canvas.winfo_width(), canvas.winfo_height()
        if width <= 1:  # not shown yet: drawn again when it is
            width, height = px(680), px(320)
        rows = vista.shares(self.store, self.shares_count)
        title = dict(vista.PERIODS)[self.shares_count]
        if not rows:
            canvas.create_text(width / 2, height / 2, fill=c["muted"],
                               font=self.theme.font(),
                               text=f"{title}: трафика пока нет")
            return
        size = max(min(height - px(32), width * 0.4), px(80))
        left, top = px(16), (height - size) / 2
        ring = (left, top, left + size, top + size)
        start = 90.0
        for index, (name, _, share) in enumerate(rows):
            color = COLORS[-1] if name == vista.OTHERS else COLORS[index]
            extent = -3.6 * share
            if len(rows) == 1:  # Tk draws nothing for an arc of 360 degrees
                canvas.create_oval(*ring, fill=color, outline="")
            else:
                canvas.create_arc(*ring, start=start, extent=extent,
                                  fill=color, outline=c["card"])
            start += extent
        hole = size * 0.22
        canvas.create_oval(left + hole, top + hole, left + size - hole,
                           top + size - hole, fill=c["card"], outline="")
        canvas.create_text(
            left + size / 2, top + size / 2, fill=c["text"], justify="center",
            font=self.theme.font(),
            text=f"{title}\n{core.human(sum(r[1] for r in rows))}")
        x, line = left + size + px(24), px(30)
        y = max((height - line * len(rows)) / 2, px(8)) + line / 2
        for index, (name, taken, share) in enumerate(rows):
            color = COLORS[-1] if name == vista.OTHERS else COLORS[index]
            tag = f"slice{index}"
            canvas.create_rectangle(x, y - px(6), x + px(12), y + px(6),
                                    fill=color, outline="", tags=tag)
            canvas.create_text(
                x + px(20), y, anchor="w", fill=c["text"], tags=tag,
                font=self.theme.font(),
                text=f"{name} — {core.human(taken)} ({share:.0f}%)")
            if name != vista.OTHERS:
                canvas.tag_bind(tag, "<Button-1>",
                                lambda _, n=name: self.reveal_share(n))
            y += line

    def reveal_share(self, name):
        self.reveal(name)
        self.raise_window(self.root)

    def share_lines(self):
        title = dict(vista.PERIODS)[self.shares_count]
        return [f"{SHARES}: {title.lower()}"] + [
            f"{name}: {core.human(size)} ({share:.0f}%)"
            for name, size, share in vista.shares(self.store,
                                                  self.shares_count)]

    def copy_shares(self):
        self.copy_text("\n".join(self.share_lines()))

    # ----- the search of days by their traffic --------------------------------
    def show_heavy_days(self):
        if self.days_window and self.days_window.winfo_exists():
            self.days_window.destroy()
        self.days_window, box = self.tool_window(DAYS, 720, 460)
        px = self.theme.px
        self.days_hint = self.craft_hint(box, "")
        row = ttk.Frame(box)
        row.pack(fill="x", pady=(0, px(8)))
        self.days_least = tk.StringVar(master=self.root, value="1 ГБ")
        self.days_program = tk.StringVar(master=self.root, value=ALL)
        least = ttk.Entry(row, textvariable=self.days_least, width=10)
        program = ttk.Combobox(
            row, textvariable=self.days_program, state="readonly", width=28,
            values=[ALL, *vista.programs(self.store.data)])
        layout.fit_row(row, [
            ttk.Label(row, text="Не меньше", style="Muted.TLabel"), least,
            ttk.Label(row, text="у кого", style="Muted.TLabel"), program],
            gap=px(8))
        self.craft_bar(box, ("Что было в этот день", self.open_heavy_day),
                       ("Копировать", self.copy_heavy_days))
        self.days_tree = table = self.craft_table(box, (
            ("date", "День", 120), ("total", "Всего", 100),
            ("down", "Скачано", 100), ("up", "Отдано", 100),
            ("top", "Больше всех", 220)))
        table.heading("top", anchor="w")
        table.column("top", anchor="w")
        table.bind("<Double-1>", lambda _: self.open_heavy_day())
        table.bind("<Return>", lambda _: self.open_heavy_day())
        for variable in (self.days_least, self.days_program):
            variable.trace_add("write", lambda *_: self.fill_heavy_days())
        self.fill_heavy_days()

    def fill_heavy_days(self):
        if not (self.days_window and self.days_window.winfo_exists()):
            return
        mb = insight.parse_size(self.days_least.get(), core.MAX_LIMIT_MB)
        table = self.days_tree
        table.delete(*table.get_children())
        if mb is None:
            self.days_hint.config(text="Не понял объём. Примеры: 500, 2 ГБ.")
            return
        chosen = self.days_program.get()
        rows = vista.heavy_days(self.store.data, mb * 1024 * 1024,
                                None if chosen == ALL else chosen)
        for row in rows:
            table.insert("", "end", iid=row["date"], values=(
                vista.dotted(row["date"]),
                core.human(row["sent"] + row["received"]),
                core.human(row["received"]), core.human(row["sent"]),
                row["top"]))
        self.apply_sort(table)
        self.days_hint.config(text=(
            f"Найдено дней: {len(rows)} из сохранённых "
            f"{len(self.store.data['days'])}. Двойной щелчок по дню — "
            "подробности."))

    def open_heavy_day(self):
        chosen = self.days_tree.selection()
        if not chosen:
            messagebox.showinfo(DAYS, "Сначала выберите день в списке.",
                                parent=self.days_window)
            return
        self.text_window("Что было в этот день",
                         places.day_lines(self.store.data, chosen[0]))

    def copy_heavy_days(self):
        table = self.days_tree
        headings = ["День", "Всего", "Скачано", "Отдано", "Больше всех"]
        self.copy_text(tariff.table_text(
            headings, [[table.set(item, c) for c in table.cget("columns")]
                       for item in table.get_children()], "\t"))

    # ----- the totals of the years --------------------------------------------
    def show_years(self):
        if self.years_window and self.years_window.winfo_exists():
            self.years_window.destroy()
        self.years_window, box = self.tool_window(YEARS, 700, 380)
        rows = vista.year_rows(self.store.data)
        self.craft_hint(box, (
            "Сумма записанных месяцев каждого года. Учёт идёт, только пока "
            "программа открыта." if rows else "Пока нет записей о трафике."))
        self.craft_bar(box, ("Копировать", self.copy_years),
                       ("CSV…", self.export_years))
        self.years_tree = table = self.craft_table(box, (
            ("year", "Год", 90), ("months", "Месяцев", 80),
            ("total", "Всего", 100), ("down", "Скачано", 100),
            ("up", "Отдано", 100), ("monthly", "В месяц", 100)))
        for row in rows:
            table.insert("", "end", iid=row["year"],
                         values=vista.year_values(row))

    def copy_years(self):
        lines = [YEARS]
        for row in vista.year_rows(self.store.data):
            year, months, total, down, up, monthly = vista.year_values(row)
            lines.append(f"{year}: {total} (скачано {down}, отдано {up}), "
                         f"в месяц {monthly}, месяцев {months}")
        self.copy_text("\n".join(lines))

    def export_years(self):
        self.save_text(
            YEARS, ".csv", f"trafficguard-years-{core.today()}.csv",
            "\ufeff" + vista.years_csv(vista.year_rows(self.store.data)))

    # ----- a pause of everything for a time of one's own ----------------------
    def ask_pause_all(self):
        text = simpledialog.askstring(
            PAUSE, "На сколько закрыть сеть программам?\n"
            "Например: 45, 2 ч, 1ч 30м или 18:30.", parent=self.root)
        if text is None:
            return
        minutes = smart.parse_pause(text)
        if not minutes:
            messagebox.showerror(
                PAUSE, "Не понял время. Примеры: 45, 2 ч, 18:30.")
            return
        self.pause_all(minutes)

    # ----- menu and the search among all functions ----------------------------
    def vista_functions(self):
        return [
            ("Доли программ: кольцевая диаграмма", self.show_shares),
            ("Найти дни по расходу: больше заданного", self.show_heavy_days),
            ("Итоги по годам", self.show_years),
            ("Пауза всем программам на своё время…", self.ask_pause_all)]

    def functions(self):
        return super().functions() + self.vista_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Диаграмма, поиск дней и годы")
        for title, command in self.vista_functions():
            inner.add_command(label=title, command=command)
