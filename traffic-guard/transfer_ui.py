"""Window tools added in 1.43; the logic is in transfer.py."""
import os
import platform
import sys
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import core
import dashboard
import handy
import order
import transfer

TITLE = "Журнал загрузок"
ERROR_LINES = 40


class Transfers:
    """Part of App; comes first among its bases."""

    transfers_window = None
    channel_wait = tracker = None
    transfers_query = None
    transfer_shown = ()  # the records behind the rows of the table
    own_traffic = None

    def init_transfers(self):
        self.transfers_window = None
        self.channel_wait = None      # set while the user waits
        self.tracker = transfer.Tracker()
        self.peaks = transfer.Peaks()
        self.minute_rate = transfer.Rate()

    # ----- every second -------------------------------------------------------
    def own_flows(self):
        """Without our own speed test: it is no download of the user.

        Only the traffic of this process is left out: run from the sources,
        other Python programs share the name of its file."""
        flows = dict(self.flows)
        if self.own_traffic:
            name, sent, received = self.own_traffic
            all_sent, all_received = flows.pop(name, (0, 0))
            rest = (max(all_sent - sent, 0), max(all_received - received, 0))
            if any(rest):
                flows[name] = rest
        return flows

    def transfer_step(self, elapsed, now=None):
        data = self.store.data
        now = time.time() if now is None else now
        flows = self.own_flows()
        self.minute_rate.add(flows, elapsed)
        self.peaks.feed(data, flows, elapsed, now)  # saved with the rest
        done = self.tracker.feed(
            flows, elapsed, now, transfer.threshold_mb(data) * transfer.MB)
        if done:
            self.keep_transfers(done)
        if self.channel_wait and self.channel_wait.feed(
                sum(sum(f) for f in flows.values()), elapsed):
            self.channel_wait = None
            self.alert("Канал свободен", (
                "Уже полминуты почти ничего не качается и не отдаётся: можно "
                "начинать звонок или игру."))

    def keep_transfers(self, done):
        transfer.keep(self.store.data, done)
        self.save()
        self.fill_transfers()
        if not self.store.data.get("transfer_alert"):
            return
        for record in done:
            _, name, way, size, lasted, _, _ = transfer.row(record)
            self.alert(f"Закончилась {way}", f"{name}: {size} за {lasted}.")

    def end_transfers(self):
        """On exit: what is still running is written down."""
        if self.tracker:
            transfer.keep(self.store.data, self.tracker.flush(
                transfer.threshold_mb(self.store.data) * transfer.MB))

    def forget_running(self, name=None):
        """The statistics were removed: nor is what still runs written."""
        if not self.tracker:
            return
        if name is None:
            self.tracker.open.clear()
        else:
            self.tracker.open.pop(name, None)
        self.peaks.steps.clear()
        self.fill_transfers()

    # ----- the window with the log --------------------------------------------
    def show_transfers(self):
        if self.transfers_window and self.transfers_window.winfo_exists():
            self.fill_transfers()
            self.raise_window(self.transfers_window)
            return
        self.transfers_window, box = self.tool_window(TITLE, 900, 480)
        self.transfers_hint = self.craft_hint(box, "")
        px = self.theme.px
        search = ttk.Frame(box)
        search.pack(fill="x", pady=(0, px(8)))
        ttk.Label(search, text="Найти программу", style="Muted.TLabel").pack(
            side="left")
        self.transfers_query = tk.StringVar(master=self.root)
        ttk.Entry(search, textvariable=self.transfers_query, width=24).pack(
            side="left", padx=px(8))
        self.transfers_query.trace_add(
            "write", lambda *_: self.fill_transfers())
        self.craft_bar(box, ("Показать в таблице", self.reveal_transfer),
                       ("По программам", self.show_transfer_summary),
                       ("Копировать", self.copy_transfers),
                       ("CSV…", self.export_transfers),
                       ("Порог…", self.ask_transfer_size),
                       ("Очистить…", self.clear_transfers))
        self.transfers_tree = table = self.craft_table(box, (
            ("app", "Программа", 190), ("when", "Начало", 100),
            ("way", "Что", 85), ("size", "Объём", 90),
            ("time", "Длилось", 110), ("speed", "В среднем", 110),
            ("peak", "Пик", 110)))
        table.bind("<Double-1>", lambda _: self.reveal_transfer())
        table.bind("<Return>", lambda _: self.reveal_transfer())
        self.fill_transfers()

    def found_transfers(self):
        """[(iid, record)] that fit the search, the newest first. iid: the
        place counted from the newest of all records."""
        records = list(enumerate(
            reversed(self.store.data.get("transfers", []))))
        window = self.transfers_window
        if not (window and window.winfo_exists() and self.transfers_query):
            return records
        query = self.transfers_query.get().strip().lower()
        query = order.search_variant(query, [r[2] for _, r in records])
        return [(i, r) for i, r in records if query in r[2].lower()]

    def transfer_values(self, record):
        when, name, way, size, lasted, average, peak = transfer.row(record)
        return (name, when, way, size, lasted, self.rate(average),
                self.rate(peak))

    def transfer_rows(self):
        """Values of the table, the newest first."""
        return [self.transfer_values(r) for _, r in self.found_transfers()]

    def fill_transfers(self):
        if not (self.transfers_window and self.transfers_window.winfo_exists()):
            return
        size = transfer.threshold_mb(self.store.data)
        found = self.found_transfers()
        total = sum(r[3] + r[4] for _, r in found)
        self.transfers_hint.config(text=(
            f"Загрузки и отдачи от {core.limit_size(size)}: кто, когда и "
            "сколько. Запись появляется, когда передача закончилась."
            if size else "Журнал выключен. Включите его кнопкой «Порог…».")
            + (f" Показано: {len(found)}, всего {core.human(total)}."
               if found else " Пока записей нет."
               if not self.store.data.get("transfers")
               else " Ничего не найдено."))
        table = self.transfers_tree
        # A new record shifts the places: the chosen one is found again.
        chosen = [self.transfer_shown[int(i)] for i in table.selection()
                  if int(i) < len(self.transfer_shown)]
        table.delete(*table.get_children())
        for index, record in found:
            table.insert("", "end", iid=str(index),
                         values=self.transfer_values(record))
        self.transfer_shown = list(
            reversed(self.store.data.get("transfers", [])))
        for index, record in found:
            if chosen and record is chosen[0]:
                table.selection_set(str(index))

    def show_transfer_summary(self):
        records = [r for _, r in self.found_transfers()]
        lines = [f"{name}: {core.human(size)}, записей {count}, "
                 f"всего {transfer.length(seconds)}"
                 for name, count, size, seconds
                 in order.transfer_summary(records)]
        self.text_window("Загрузки по программам",
                         lines or ["В журнале загрузок пока нет записей."])

    def reveal_transfer(self):
        chosen = self.transfers_tree.selection()
        if not chosen:
            messagebox.showinfo(TITLE, "Сначала выберите запись в списке.",
                                parent=self.transfers_window)
            return
        # Not from the cells: Tcl would turn a name like "1e3" into a number.
        record = self.store.data["transfers"][-1 - int(chosen[0])]
        self.reveal(record[2])
        self.raise_window(self.root)

    def copy_transfers(self):
        found = self.found_transfers()
        window = self.transfers_window
        if window and window.winfo_exists():  # in the order of the table
            records = {str(i): (i, r) for i, r in found}
            found = [records[i] for i in self.transfers_tree.get_children()
                     if i in records]
        self.copy_text("\n".join(
            [TITLE] + [f"{when}  {name}: {way} {size} за {lasted}, {speed}"
                       for name, when, way, size, lasted, speed, _
                       in (self.transfer_values(r) for _, r in found)]))

    def export_transfers(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, title=TITLE, defaultextension=".csv",
            filetypes=[("CSV", "*.csv")],
            initialfile=f"trafficguard-transfers-{core.today()}.csv")
        if not path:
            return
        try:
            transfer.export_csv(self.store.data, path)
        except OSError as error:
            messagebox.showerror("Не удалось сохранить", str(error))

    def clear_transfers(self):
        if not messagebox.askyesno(TITLE, "Удалить все записи журнала?",
                                   parent=self.transfers_window or self.root):
            return
        self.store.data.pop("transfers", None)
        self.save()
        self.fill_transfers()

    def ask_transfer_size(self):
        mb = self.ask_mb(
            TITLE, "Записывать загрузки и отдачи от скольких МБ "
            "(0 — не записывать)?", transfer.threshold_mb(self.store.data))
        if mb is not None:
            self.set_transfer_size(mb)

    def set_transfer_size(self, mb):
        data = self.store.data
        if mb == transfer.DEFAULT_MB:
            data.pop("transfer_mb", None)
        else:
            data["transfer_mb"] = mb
        self.save()
        self.fill_transfers()

    def toggle_transfer_alert(self):
        data = self.store.data
        data["transfer_alert"] = not data.get("transfer_alert")
        if data["transfer_alert"] and not transfer.threshold_mb(data):
            self.set_transfer_size(transfer.DEFAULT_MB)  # or nothing to tell
        self.save()

    def toggle_channel_wait(self):
        self.channel_wait = (None if self.channel_wait
                             else transfer.FreeChannel())
        messagebox.showinfo("Свободный канал", (
            "Сообщу, когда полминуты почти ничего не будет качаться и "
            "отдаваться." if self.channel_wait
            else "Больше не жду свободного канала."))

    # ----- speeds and limits ---------------------------------------------------
    def show_peaks(self):
        self.text_window("Рекорды скорости",
                         transfer.peak_lines(self.store.data, self.rate))

    def forecast_of_limits(self):
        return transfer.limit_forecast(self.limit_rows(), self.minute_rate)

    def show_limit_forecast(self):
        speed = self.minute_rate.speed()
        if not self.limit_rows():
            lines = ["Ни одного лимита не задано."]
        elif speed is None:
            lines = ["Скорость ещё измеряется, откройте через несколько "
                     "секунд."]
        else:
            lines = [f"{name}: {text}."
                     for _, name, text in self.forecast_of_limits()]
            if lines:
                lines += ["", "Если скорость останется такой же, как за "
                              f"последнюю минуту (всего {self.rate(speed)})."]
            else:
                lines = ["Сейчас почти ничего не качается (или лимиты уже "
                         "превышены): при такой скорости они не кончатся."]
        self.text_window("Когда кончится лимит", lines)

    def overview_text(self):
        lines = super().overview_text()
        soon = [r for r in self.forecast_of_limits() if r[0] is not None]
        if soon:
            _, name, text = soon[0]
            lines += ["", f"При нынешней скорости — {name}: {text}."]
        return lines

    # ----- a report about a fault of this program ------------------------------
    def fault_lines(self):
        path = os.path.join(os.path.dirname(self.store.path), handy.ERRORS)
        try:
            with open(path, "rb") as f:
                f.seek(max(os.path.getsize(path) - 65536, 0))
                errors = f.read().decode("utf-8", "replace").splitlines()
        except OSError:
            errors = []
        return [
            f"TrafficGuard {core.VERSION}",
            f"Система: {platform.platform()}",
            "Учёт трафика: " + ("работает" if self.monitor.alive()
                                else "не работает"),
            "Брандмауэр выключен: " + (", ".join(self.firewall_off) or "нет"),
            f"Запуск: {'exe' if getattr(sys, 'frozen', False) else 'из кода'}",
            "", "Последние ошибки:",
        ] + (errors[-ERROR_LINES:] or ["ошибок не записано"])

    def show_fault_report(self):
        self.text_window("Отчёт об ошибке программы", self.fault_lines() + [
            "", "— Приложите этот текст к сообщению об ошибке на GitHub. "
            "Перед отправкой проверьте: в путях к файлам может быть имя "
            "пользователя Windows."])

    # ----- menu, hotkey and the search among all functions --------------------
    def bind_hotkeys(self):
        super().bind_hotkeys()
        for key in dashboard.ctrl_keys("y", "en"):
            self.root.bind(key, lambda _: self.show_transfers())

    def transfer_functions(self):
        data = self.store.data
        return [
            ("Журнал загрузок: кто, когда и сколько скачал",
             self.show_transfers),
            (("✓ " if data.get("transfer_alert") else "")
             + "Сообщать, когда большая загрузка закончилась",
             self.toggle_transfer_alert),
            (("✓ " if self.channel_wait else "")
             + "Сообщить, когда канал освободится",
             self.toggle_channel_wait),
            ("Рекорды скорости: сегодня и за всё время", self.show_peaks),
            ("Когда кончится лимит при нынешней скорости",
             self.show_limit_forecast),
            ("Отчёт об ошибке программы", self.show_fault_report)]

    def functions(self):
        return super().functions() + self.transfer_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Загрузки, скорости и прогноз")
        for title, command in self.transfer_functions():
            inner.add_command(label=title, command=command)
