"""Window tools added in 1.41; the logic is in craft.py."""
import subprocess
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import core
import craft
import layout
import winnet

# Pages of Windows about the network. Nothing about DNS is among them.
SYSTEM_PAGES = (
    ("состояние сети", "page", "ms-settings:network-status"),
    ("использование данных", "page", "ms-settings:datausage"),
    ("сети Wi-Fi", "page", "ms-settings:network-wifi"),
    ("брандмауэр", "page", "windowsdefender://network/"),
    ("монитор ресурсов", "tool", ("resmon.exe",)),
    ("диспетчер задач", "tool", ("taskmgr.exe",)),
)
COMPARE_PERIODS = ((7, "7 дней"), (30, "30 дней"))


class Craft:
    """Part of App; comes first among its bases."""

    habits_window = compare_window = isp_window = None

    def init_craft(self):
        self.habits_window = self.compare_window = None
        self.isp_window = None

    # ----- every second -------------------------------------------------------
    def craft_step(self):
        level = craft.goal_notice(self.store)
        if level is None:
            return
        self.save()
        line = craft.goal_line(craft.week(self.store))
        self.alert("Цель экономии", line)

    def craft_table(self, box, columns):
        """A table with a scroll bar; columns: (key, title, width)."""
        px = self.theme.px
        holder = ttk.Frame(box)
        holder.pack(fill="both", expand=True)
        table = ttk.Treeview(holder, columns=[c[0] for c in columns],
                             show="headings", selectmode="browse", height=4)
        for index, (key, title, width) in enumerate(columns):
            anchor = "w" if not index else "e"
            table.heading(key, text=title, anchor=anchor)
            table.column(key, width=px(width), minwidth=px(60), anchor=anchor,
                         stretch=not index)
        scroll = ttk.Scrollbar(holder, command=table.yview)
        table.config(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        table.pack(fill="both", expand=True)
        return table

    def craft_hint(self, box, text):
        hint = ttk.Label(box, style="Muted.TLabel", text=text, justify="left")
        hint.pack(anchor="w", fill="x", pady=(0, self.theme.px(8)))
        hint.bind("<Configure>", lambda event:
                  event.widget.config(
                      wraplength=max(event.width - self.theme.px(4), 1)))
        return hint

    def craft_bar(self, box, *buttons):
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(self.theme.px(10), 0))
        layout.fit_row(bar, [ttk.Button(bar, text=text, command=command)
                             for text, command in buttons],
                       gap=self.theme.px(8))

    # ----- programs that are online almost every day --------------------------
    def show_habits(self):
        if self.habits_window and self.habits_window.winfo_exists():
            self.habits_window.destroy()  # counted anew
        self.habits_window, box = self.tool_window(
            "Постоянные качальщики", 660, 460)
        count, rows = craft.habits(self.store)
        self.craft_hint(box, (
            f"Программы, которые выходили в сеть не реже чем через день "
            f"(записано дней: {count}, сегодня не считается). Это первые "
            "кандидаты на лимит или паузу." if count >= craft.HABIT_MIN_DAYS
            else "Привычки видны после трёх дней записи. Зайдите позже."))
        self.craft_bar(box, ("Показать в таблице", self.reveal_habit),
                       ("Копировать", lambda: self.copy_text(
                           "\n".join(self.habit_lines()))))
        self.habits_tree = table = self.craft_table(box, (
            ("app", "Программа", 220), ("days", "Дней", 90),
            ("total", "Всего", 110), ("daily", "В такой день", 120)))
        self.habit_rows = rows
        for name, days, total in rows:
            table.insert("", "end", iid=name, values=(
                name, f"{days} из {count}", core.human(total),
                core.human(total / days)))
        table.bind("<Double-1>", lambda _: self.reveal_habit())
        table.bind("<Return>", lambda _: self.reveal_habit())

    def habit_lines(self):
        return ["Постоянные качальщики"] + [
            f"{name}: {core.human(total)}, дней с трафиком: {days}"
            for name, days, total in self.habit_rows]

    def reveal_habit(self):
        chosen = self.habits_tree.selection()
        if not chosen:
            messagebox.showinfo("Постоянные качальщики",
                                "Сначала выберите программу в списке.",
                                parent=self.habits_window)
            return
        self.reveal(chosen[0])
        self.raise_window(self.root)

    # ----- two programs side by side ------------------------------------------
    def show_compare(self):
        if self.compare_window and self.compare_window.winfo_exists():
            self.compare_window.destroy()
        names = [n for n, _ in self.store.top_apps(core.KEEP_DAYS, 10 ** 6)]
        if len(names) < 2:
            messagebox.showinfo("Сравнить программы",
                                "Пока записано меньше двух программ.")
            return
        px = self.theme.px
        self.compare_window, box = self.tool_window(
            "Сравнить две программы", 640, 500)
        top = ttk.Frame(box)
        top.pack(fill="x", pady=(px(4), px(8)))
        self.compare_names = [tk.StringVar(master=self.root, value=names[i])
                              for i in range(2)]
        self.compare_days = tk.StringVar(master=self.root,
                                         value=COMPARE_PERIODS[0][1])
        choices = [ttk.Combobox(top, textvariable=variable, values=names,
                                state="readonly", width=22)
                   for variable in self.compare_names]
        choices.append(ttk.Combobox(
            top, textvariable=self.compare_days, state="readonly", width=9,
            values=[title for _, title in COMPARE_PERIODS]))
        layout.fit_row(top, choices, gap=px(8))
        for choice in choices:
            choice.bind("<<ComboboxSelected>>",
                        lambda _: self.fill_compare())
        self.compare_total = self.craft_hint(box, "")
        self.craft_bar(box, ("Копировать", lambda: self.copy_text(
            "\n".join(self.compare_lines()))))
        self.compare_tree = self.craft_table(box, (
            ("day", "День", 130), ("first", "Первая", 130),
            ("second", "Вторая", 130)))
        self.fill_compare()

    def compare_data(self):
        first, second = (v.get() for v in self.compare_names)
        days = {title: count for count, title in COMPARE_PERIODS}[
            self.compare_days.get()]
        return first, second, craft.compare(self.store, first, second, days)

    def fill_compare(self):
        first, second, rows = self.compare_data()
        table = self.compare_tree
        table.heading("first", text=first)
        table.heading("second", text=second)
        table.delete(*table.get_children())
        for date, a, b in rows:
            table.insert("", "end", values=(
                f"{date[8:]}.{date[5:7]}", core.human(a), core.human(b)))
        self.compare_total.config(text=(
            f"Всего: {first} — {core.human(sum(r[1] for r in rows))}, "
            f"{second} — {core.human(sum(r[2] for r in rows))}."))

    def compare_lines(self):
        first, second, rows = self.compare_data()
        return [self.compare_total.cget("text"), "", f"День; {first}; {second}"
                ] + [f"{date}; {core.human(a)}; {core.human(b)}"
                     for date, a, b in rows]

    # ----- the weekly goal ----------------------------------------------------
    def ask_goal(self):
        percent = simpledialog.askinteger(
            "Цель экономии на неделю", "На сколько процентов меньше прошлой "
            f"недели тратить? От {craft.GOAL_LOW} до {craft.GOAL_HIGH}, "
            "0 — убрать цель.", parent=self.root,
            initialvalue=self.store.data.get("goal", 10),
            minvalue=0, maxvalue=craft.GOAL_HIGH)
        if percent is None:
            return
        if 0 < percent < craft.GOAL_LOW:
            percent = craft.GOAL_LOW
        data = self.store.data
        data.pop("goal_told", None)
        if not percent:
            data.pop("goal", None)
            self.log_event("Цель экономии убрана")
            return
        data["goal"] = percent
        self.log_event(f"Цель экономии: на {percent}% меньше прошлой недели")
        messagebox.showinfo("Цель экономии",
                            craft.goal_line(craft.week(self.store)))

    def overview_text(self):
        found = craft.week(self.store)
        return super().overview_text() + (
            ["", craft.goal_line(found)] if found else [])

    # ----- the provider -------------------------------------------------------
    def show_provider(self):
        if self.isp_window and self.isp_window.winfo_exists():
            self.raise_window(self.isp_window)
            return
        px = self.theme.px
        self.isp_window, box = self.tool_window("Мой провайдер", 520, 400)
        self.craft_hint(box, (
            "Чтобы не искать договор, когда нет интернета. Хранится только на "
            "этом компьютере и добавляется в «Сведения для техподдержки»."))
        info = self.store.data.get("provider", {})
        self.provider_fields = {}
        for key, title in craft.PROVIDER:
            ttk.Label(box, text=title, style="Muted.TLabel").pack(anchor="w")
            field = self.provider_fields[key] = ttk.Entry(box)
            field.insert(0, info.get(key, ""))
            field.pack(fill="x", pady=(px(2), px(8)))
            field.bind("<Return>", lambda _: self.save_provider())
        self.craft_bar(box, ("Сохранить", self.save_provider),
                       ("Копировать", self.copy_provider))
        self.provider_status = ttk.Label(box, style="Muted.TLabel")
        self.provider_status.pack(side="bottom", anchor="w")

    def save_provider(self):
        info = {key: " ".join(field.get().split())[:core.NOTE_LENGTH]
                for key, field in self.provider_fields.items()}
        info = {key: value for key, value in info.items() if value}
        if info:
            self.store.data["provider"] = info
        else:
            self.store.data.pop("provider", None)
        self.save()
        self.provider_status.config(text="Сохранено.")

    def copy_provider(self):
        self.save_provider()
        lines = craft.provider_lines(self.store.data)
        if lines:
            self.copy_text("\n".join(lines))
        self.provider_status.config(
            text="Скопировано." if lines else "Пока нечего копировать.")

    # ----- pages of Windows ---------------------------------------------------
    def open_system(self, kind, target):
        try:
            if kind == "page":
                winnet.open_page(target)
            else:
                winnet.open_tool(*target)
        except (OSError, AttributeError, subprocess.SubprocessError) as error:
            messagebox.showerror("Не открылось", str(error))

    # ----- menu and the search among all functions ----------------------------
    def craft_functions(self):
        goal = self.store.data.get("goal")
        found = [
            ("Постоянные качальщики: кто в сети каждый день",
             self.show_habits),
            ("Сравнить две программы по дням…", self.show_compare),
            (("✓ " if goal else "") + "Цель экономии на неделю…",
             self.ask_goal),
            ("Мой провайдер: договор и телефон поддержки", self.show_provider),
        ]
        found += [(f"Открыть в Windows: {title}",
                   lambda k=kind, t=target: self.open_system(k, t))
                  for title, kind, target in SYSTEM_PAGES]
        return found

    def functions(self):
        return super().functions() + self.craft_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Привычки, цель, провайдер и Windows")
        for title, command in self.craft_functions():
            inner.add_command(label=title, command=command)
