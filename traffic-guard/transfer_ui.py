"""Window tools added in 1.43; the logic is in transfer.py."""
import os
import platform
import sys
import time
from tkinter import filedialog, messagebox

import core
import dashboard
import handy
import transfer

TITLE = "Журнал загрузок"
ERROR_LINES = 40


class Transfers:
    """Part of App; comes first among its bases."""

    transfers_window = None
    channel_wait = tracker = None

    def init_transfers(self):
        self.transfers_window = None
        self.channel_wait = None      # set while the user waits
        self.tracker = transfer.Tracker()
        self.peaks = transfer.Peaks()
        self.minute_rate = transfer.Rate()

    # ----- every second -------------------------------------------------------
    def own_flows(self):
        """Without our own speed test: it is no download of the user."""
        own = os.path.basename(sys.executable).lower()
        return {n: f for n, f in self.flows.items() if n != own}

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
        self.transfers_window, box = self.tool_window(TITLE, 840, 480)
        self.transfers_hint = self.craft_hint(box, "")
        self.craft_bar(box, ("Показать в таблице", self.reveal_transfer),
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

    def transfer_rows(self):
        """Values of the table, the newest first."""
        rows = []
        for record in reversed(self.store.data.get("transfers", [])):
            when, name, way, size, lasted, average, peak = transfer.row(record)
            rows.append((name, when, way, size, lasted, self.rate(average),
                         self.rate(peak)))
        return rows

    def fill_transfers(self):
        if not (self.transfers_window and self.transfers_window.winfo_exists()):
            return
        size = transfer.threshold_mb(self.store.data)
        rows = self.transfer_rows()
        self.transfers_hint.config(text=(
            f"Загрузки и отдачи от {core.limit_size(size)}: кто, когда и "
            "сколько. Запись появляется, когда передача закончилась."
            if size else "Журнал выключен. Включите его кнопкой «Порог…».")
            + ("" if rows else " Пока записей нет."))
        table = self.transfers_tree
        chosen = table.selection()
        table.delete(*table.get_children())
        for index, values in enumerate(rows):
            table.insert("", "end", iid=str(index), values=values)
        if chosen and table.exists(chosen[0]):
            table.selection_set(chosen[0])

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
        self.copy_text("\n".join(
            [TITLE] + [f"{when}  {name}: {way} {size} за {lasted}, {speed}"
                       for name, when, way, size, lasted, speed, _
                       in self.transfer_rows()]))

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
