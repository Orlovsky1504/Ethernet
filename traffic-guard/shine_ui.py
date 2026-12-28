"""Window tools added in 1.42; the logic is in shine.py."""
import os
import sys
import time
from tkinter import messagebox, simpledialog

import beacon
import core
import dashboard
import insight
import shine


class Shine:
    """Part of App; comes first among its bases."""

    active_window = notes_window = None

    def init_shine(self):
        self.active_window = self.notes_window = None
        self.pulse_now = time.monotonic()
        self.hour_watch = shine.HourWatch()
        self.speed_watch = shine.SpeedWatch()

    # ----- every second -------------------------------------------------------
    def hour_used(self):
        return sum(sent + received for _, sent, received
                   in self.recent.rows(60, self.pulse_now))

    def pulse_step(self, now=None):
        super().pulse_step(now)
        self.pulse_now = time.monotonic() if now is None else now

    def shine_step(self, elapsed):
        data = self.store.data
        limit = data.get("hour_limit_mb", 0) * shine.MB
        if self.hour_watch.feed(self.hour_used() if limit else 0, limit):
            rows = self.recent.rows(60, self.pulse_now)
            self.alert("Лимит за час", (
                f"За последний час израсходовано {core.human(self.hour_used())}"
                f" (порог {core.limit_size(data['hour_limit_mb'])}). Больше "
                f"всех: {rows[0][0]}."))
        own = os.path.basename(sys.executable).lower()  # our speed test
        flows = {n: sum(f) for n, f in self.flows.items() if n != own}
        average = self.speed_watch.feed(
            sum(flows.values()), elapsed, data.get("speed_alert_mbit", 0))
        if average:
            top = max(flows, key=flows.get)
            self.alert("Долгая высокая скорость", (
                f"Уже минуту в среднем {average:.0f} Мбит/с. Сейчас больше "
                f"всех: {top}."))

    # ----- the two new thresholds ---------------------------------------------
    def ask_hour_limit(self):
        mb = self.ask_mb(
            "Лимит за час", "Предупреждать, когда за последние 60 минут "
            "израсходовано больше, МБ (0 — выключить).\nНичего не блокирует.",
            self.store.data.get("hour_limit_mb", 0))
        if mb is not None:
            self.set_hour_limit(mb)

    def set_hour_limit(self, mb):
        data = self.store.data
        self.hour_watch = shine.HourWatch()  # a new limit is news again
        if mb:
            data["hour_limit_mb"] = mb
            self.log_event(f"Лимит за час: {core.limit_size(mb)}")
        elif data.pop("hour_limit_mb", None):
            self.log_event("Лимит за час убран")
        self.save()
        self.fill_limits()

    def ask_speed_alert(self):
        mbit = simpledialog.askinteger(
            "Долгая высокая скорость", "Предупреждать, если скорость целую "
            "минуту не ниже стольких Мбит/с (0 — выключить).",
            parent=self.root, minvalue=0, maxvalue=shine.MAX_SPEED_MBIT,
            initialvalue=self.store.data.get("speed_alert_mbit", 20))
        if mbit is not None:
            self.set_speed_alert(mbit)

    def set_speed_alert(self, mbit):
        data = self.store.data
        self.speed_watch = shine.SpeedWatch()
        if mbit:
            data["speed_alert_mbit"] = mbit
            self.log_event(f"Предупреждение о скорости выше {mbit} Мбит/с")
        elif data.pop("speed_alert_mbit", None):
            self.log_event("Предупреждение о высокой скорости выключено")
        self.save()

    def limit_rows(self):
        rows = super().limit_rows()
        mb = self.store.data.get("hour_limit_mb", 0)
        if mb:
            rows.append(("hour", "", "Все программы за последний час",
                         self.hour_used(), mb * shine.MB))
        return sorted(rows, key=lambda r: (-r[3] / r[4], r[2]))

    def edit_limit(self, kind, name):
        if kind != "hour":
            super().edit_limit(kind, name)
            return
        self.ask_hour_limit()
        self.fill_limits()

    # ----- what is switched on ------------------------------------------------
    def active_functions(self):
        """[(title, action)] of everything that is on right now."""
        return [(title.removeprefix("✓ "), action)
                for title, action in self.functions()
                if title.startswith("✓ ")]

    def show_active(self):
        if self.active_window and self.active_window.winfo_exists():
            self.fill_active()
            self.raise_window(self.active_window)
            return
        self.active_window, box = self.tool_window(
            "Что сейчас включено", 620, 460)
        self.craft_hint(box, (
            "Режимы, правила и предупреждения, которые сейчас действуют. "
            "Двойной щелчок — выключить или изменить."))
        self.craft_bar(box, ("Выключить или изменить", self.switch_active),
                       ("Обновить", self.fill_active),
                       ("Мои правила", self.show_rules))
        self.active_tree = self.craft_table(box, (("title", "Что", 500),))
        self.active_tree.bind("<Double-1>", lambda _: self.switch_active())
        self.active_tree.bind("<Return>", lambda _: self.switch_active())
        self.fill_active()

    def fill_active(self):
        if not (self.active_window and self.active_window.winfo_exists()):
            return
        self.active_found = self.active_functions()
        table = self.active_tree
        table.delete(*table.get_children())
        for index, (title, _) in enumerate(self.active_found):
            table.insert("", "end", iid=str(index), values=(title,))
        if not self.active_found:
            table.insert("", "end", iid="none",
                         values=("Ничего не включено",))

    def switch_active(self):
        chosen = self.active_tree.selection()
        if not chosen or chosen[0] == "none":
            return
        title = self.active_found[int(chosen[0])][0]
        # Found anew: the list may be older than the settings.
        action = dict(self.active_functions()).get(title)
        if action:
            action()
        self.fill_active()

    # ----- the size of a download by its link ---------------------------------
    def ask_link_size(self):
        title = "Размер загрузки по ссылке"
        text = simpledialog.askstring(
            title, "Вставьте прямую ссылку на файл. Сам файл не скачивается.",
            parent=self.root)
        if text is None:
            return
        url = shine.check_link_text(text)
        if not url:
            messagebox.showerror(title, "Нужна ссылка вида "
                                 "https://example.com/file.zip.")
            return

        def done(found):
            size, page = found
            lines = beacon.fit_lines(self.store, size)
            if page:
                lines += ["", "Внимание: ссылка ведёт на веб-страницу, а не "
                              "на файл. Это размер страницы."]
            self.text_window(title, lines)

        def failed(text):
            messagebox.showerror(title, text)

        self.background(lambda: shine.link_size(url), done, failed=failed)

    # ----- quiet hours --------------------------------------------------------
    def show_quiet_hours_report(self):
        self.text_window("Когда лучше качать большое",
                         shine.quiet_lines(self.store))

    # ----- notes to days ------------------------------------------------------
    def show_notes(self):
        if self.notes_window and self.notes_window.winfo_exists():
            self.fill_notes()
            self.raise_window(self.notes_window)
            return
        self.notes_window, box = self.tool_window("Заметки к дням", 700, 440)
        self.craft_hint(box, (
            "Почему в этот день ушло столько: ставили игру, приезжали гости, "
            "не работал интернет. Заметки остаются и после очистки истории."))
        self.craft_bar(box, ("Добавить…", self.ask_note),
                       ("Изменить…", self.edit_day_note),
                       ("Удалить", self.delete_note),
                       ("Копировать", self.copy_notes))
        self.notes_tree = self.craft_table(box, (
            ("note", "Заметка", 340), ("day", "День", 110),
            ("size", "Трафик", 110)))
        self.notes_tree.bind("<Double-1>", lambda _: self.edit_day_note())
        self.notes_tree.bind("<Return>", lambda _: self.edit_day_note())
        self.fill_notes()

    def note_values(self):
        return [(date, (text, f"{date[8:]}.{date[5:7]}.{date[:4]}",
                        "—" if size is None else core.human(size)))
                for date, size, text in shine.note_rows(self.store)]

    def fill_notes(self):
        if not (self.notes_window and self.notes_window.winfo_exists()):
            return
        table = self.notes_tree
        table.delete(*table.get_children())
        for date, values in self.note_values():
            table.insert("", "end", iid=date, values=values)

    def save_note(self, date, text):
        shine.set_note(self.store.data, date, text)
        self.save()
        self.fill_notes()

    def ask_note(self, date=None):
        title = "Заметка к дню"
        if date is None:
            typed = simpledialog.askstring(
                title, "Какой день? Например 5.03 или «вчера». Пусто — "
                "сегодня.", parent=self.notes_window or self.root)
            if typed is None:
                return
            date = shine.parse_day(typed)
            if not date:
                messagebox.showerror(title, "Не понял дату. Будущие дни "
                                     "не подходят.")
                return
        text = simpledialog.askstring(
            title, f"Заметка к {date[8:]}.{date[5:7]}.{date[:4]} (пусто — "
            "убрать):", parent=self.root,
            initialvalue=self.store.data.get("day_notes", {}).get(date, ""))
        if text is not None:
            self.save_note(date, text)

    def chosen_note(self):
        chosen = self.notes_tree.selection()
        if not chosen:
            messagebox.showinfo("Заметки к дням",
                                "Сначала выберите заметку в списке.",
                                parent=self.notes_window)
            return None
        return chosen[0]

    def edit_day_note(self):
        date = self.chosen_note()
        if date:
            self.ask_note(date)

    def delete_note(self):
        date = self.chosen_note()
        if date and messagebox.askyesno("Заметки к дням", "Удалить заметку?",
                                        parent=self.notes_window):
            self.save_note(date, "")

    def copy_notes(self):
        self.copy_text("\n".join(
            f"{day}  {size:>10}  {text}"
            for _, (text, day, size) in self.note_values()))

    # ----- a claim for outages ------------------------------------------------
    def show_claim(self, back):
        title = "Перерасчёт за обрывы"
        if shine.claim_lines(self.store.data, 0, back) is None:
            messagebox.showinfo(title, (
                "За этот месяц обрывов не записано." if
                self.store.data.get("watch") else "Обрывов не записано. "
                "Включите «Следить за связью» на вкладке «Подключение»."))
            return
        typed = simpledialog.askstring(
            title, "Абонентская плата за месяц, ₽ (пусто — без суммы):",
            parent=self.root,
            initialvalue=f"{self.store.data.get('monthly_fee', '')}")
        if typed is None:
            return
        fee = 0
        if typed.strip():
            fee = insight.parse_number(typed)
            if fee is None or not 0 <= fee <= shine.MAX_FEE:
                messagebox.showerror(title, "Нужна сумма числом, например 600.")
                return
        if fee:
            self.store.data["monthly_fee"] = fee
        else:
            self.store.data.pop("monthly_fee", None)
        self.save()
        lines = shine.claim_lines(self.store.data, fee, back)

        def save():
            self.save_text(title, ".txt",
                           f"trafficguard-claim-{core.today()}.txt",
                           "\n".join(lines) + "\n")

        self.text_window(title, lines + [
            "", "— Это черновик. Учтены только обрывы, замеченные пока "
            "TrafficGuard был запущен; право на перерасчёт и его порядок "
            "смотрите в договоре."], extra=(("Сохранить заявление…", save),))

    # ----- menu, hotkey and the search among all functions --------------------
    def bind_hotkeys(self):
        super().bind_hotkeys()
        for key in dashboard.ctrl_keys("i", "sha"):
            self.root.bind(key, lambda _: self.show_active())

    def shine_functions(self):
        data = self.store.data
        hour = data.get("hour_limit_mb", 0)
        mbit = data.get("speed_alert_mbit", 0)
        return [
            ("Что сейчас включено: режимы и предупреждения", self.show_active),
            ("Размер загрузки по ссылке: время и влезет ли в лимит…",
             self.ask_link_size),
            (("✓ " if hour else "") + "Лимит за последний час…",
             self.ask_hour_limit),
            (("✓ " if mbit else "") + "Предупреждать о долгой высокой "
             "скорости…", self.ask_speed_alert),
            ("Когда лучше качать большое: свободные часы",
             self.show_quiet_hours_report),
            ("Заметки к дням: почему был такой расход", self.show_notes),
            ("Перерасчёт за обрывы: заявление за этот месяц…",
             lambda: self.show_claim(0)),
            ("Перерасчёт за обрывы: заявление за прошлый месяц…",
             lambda: self.show_claim(1))]

    def functions(self):
        return super().functions() + self.shine_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Порядок, заметки и ссылки")
        for title, command in self.shine_functions():
            inner.add_command(label=title, command=command)
