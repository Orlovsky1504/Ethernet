"""Window tools added in 1.12: the billing period, bought packages and the
price of traffic, the daily norm, the table as text and new copies of blocked
programs."""
from tkinter import filedialog, messagebox, simpledialog, ttk

import core
import insight
import tariff
from widgets import BudgetChart


class Plus:
    """Part of App."""

    budget_window = None

    def init_plus(self):
        self.budget_window = None

    # ----- the billing period ------------------------------------------------
    def show_budget(self):
        if self.budget_window and self.budget_window.winfo_exists():
            self.raise_window(self.budget_window)
            return
        px = self.theme.px
        self.budget_window, box = self.tool_window("Расчётный период", 760, 520)
        self.budget_label = ttk.Label(box, justify="left")
        self.budget_label.pack(anchor="w", pady=(px(4), px(8)))
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        for text, command in (("Лимит на месяц…", self.month_limit),
                              ("Докупил пакет…", self.buy_package),
                              ("Цена за ГБ…", self.ask_price),
                              ("На что хватит?", self.show_left),
                              ("У оператора…", self.ask_remaining)):
            ttk.Button(bar, text=text, command=command).pack(
                side="left", padx=(0, px(8)))
        self.budget_chart = BudgetChart(box, self.theme, 260)
        self.budget_chart.pack(fill="both", expand=True)
        self.fill_budget()

    def fill_budget(self):
        if not (self.budget_window and self.budget_window.winfo_exists()):
            return
        found = tariff.period(self.store)
        used, quota = found["used"], found["quota"]
        dates = "{}.{} – {}.{}".format(
            found["start"][8:], found["start"][5:7],
            found["end"][8:], found["end"][5:7])
        lines = [f"{dates}, осталось дней: {found['left']} (с сегодняшним)"]
        if quota:
            line = f"Израсходовано {core.human(used)} из {core.human(quota)}"
            package = self.store.package()
            if package:
                line += f" (в том числе пакет {package} МБ)"
            lines.append(line)
            carry = self.store.carry()
            if carry:
                lines.append(
                    f"Поправка по данным оператора: {'+' if carry > 0 else '−'}"
                    f"{core.human(abs(carry))}")
            lines.append(
                (f"Осталось {core.human(quota - used)}" if used < quota
                 else f"Перерасход {core.human(used - quota)}")
                + (f" · в день до "
                   f"{core.human(insight.daily_allowance(self.store))}"
                   if used < quota else " · лимит исчерпан"))
        else:
            lines.append(f"Израсходовано {core.human(used)}. Лимит не задан.")
        price = self.store.data.get("price")
        ahead = self.forecast_line().strip()
        if price:
            lines.append(f"Стоимость ≈ {tariff.cost(used, price)}"
                         + (f" · {ahead}" if ahead else ""))
        elif ahead:
            lines.append(ahead[0].upper() + ahead[1:])
        self.budget_label.config(text="\n".join(lines))
        self.budget_chart.show(found["points"], quota)

    def buy_package(self):
        if not self.store.month()["mb"]:
            messagebox.showinfo(
                "Пакет трафика", "Сначала задайте лимит на месяц: пакет "
                "добавляется к нему.")
            return
        mb = self.ask_mb(
            "Пакет трафика", "Сколько МБ докуплено в этом расчётном периоде?\n"
            f"Сейчас добавлено: {self.store.package()} МБ. 0 — убрать пакет.")
        if mb is None:
            return
        self.store.add_package(mb)
        self.log_event(f"Добавлен пакет {mb} МБ" if mb else "Пакет убран")
        self.refresh()

    def ask_price(self):
        now = self.store.data.get("price")
        # askfloat would refuse the comma of the Russian keyboard.
        text = simpledialog.askstring(
            "Цена трафика", "Сколько стоит 1 ГБ, ₽? Пусто или 0 — не считать.",
            parent=self.root, initialvalue=f"{now:g}" if now else "")
        if text is None:
            return
        price = insight.parse_number(text)
        if price is not None and price <= core.MAX_PRICE:
            self.store.data["price"] = price
        elif insight.is_off(text):
            self.store.data.pop("price", None)
        else:
            messagebox.showerror("Цена трафика", "Не понял цену. Пример: 12,5")
            return
        self.save()
        self.refresh()
        if self.page == "history":
            self.refresh_history()

    # ----- the daily norm -------------------------------------------------
    def toggle_day_norm(self):
        data = self.store.data
        data["day_norm"] = not data.get("day_norm")
        data.pop("norm_day", None)
        self.save()
        if data["day_norm"] and not self.store.month()["mb"]:
            messagebox.showinfo(
                "Дневная норма", "Норма считается из месячного лимита. Задайте "
                "его, щёлкнув по карточке «За месяц».")

    def norm_step(self):
        """Once a day: today took more than an even share of what is left."""
        data = self.store.data
        if not data.get("day_norm") or data.get("norm_day") == core.today():
            return
        found = tariff.over_norm(self.store)
        if found:
            data["norm_day"] = core.today()
            self.save()
            self.alert("Дневная норма превышена",
                       f"Сегодня {core.human(found[0])} при норме "
                       f"{core.human(found[1])}. Если так пойдёт дальше, "
                       "месячного лимита не хватит.")

    # ----- new copies of blocked programs ----------------------------------
    def toggle_cover_all(self):
        data = self.store.data
        data["cover_all"] = not data.get("cover_all")
        self.retry_paths.clear()
        self.save()

    # ----- the table as text -------------------------------------------------
    def table_rows(self):
        """(headings, rows) as the table shows them now."""
        headings = [title for _, title, _ in self.columns]
        rows = [self.tree.item(item, "values")
                for item in self.tree.get_children()]
        return headings, rows

    def table_menu(self):
        menu = self.new_menu()
        menu.add_command(label="Копировать таблицу", command=self.copy_table)
        menu.add_command(label="Сохранить таблицу в CSV…",
                         command=self.save_table)
        button = self.table_button
        self.popup(menu, button.winfo_rootx(),
                   button.winfo_rooty() + button.winfo_height())

    def copy_table(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(
            tariff.table_text(*self.table_rows(), "\t"))

    def save_table(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile=f"trafficguard-table-{core.today()}.csv")
        if not path:
            return
        try:
            with open(path, "w", encoding="utf-8-sig", errors="replace",
                      newline="") as f:
                f.write(tariff.table_text(*self.table_rows(), ";"))
        except OSError as error:
            messagebox.showerror("Не удалось сохранить", str(error))
