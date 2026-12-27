"""Window tools added in 1.29; the logic is in voyage.py."""
import os
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import core
import voyage

SHARE_LOOK = 500  # ms between two looks at the download counter


class Voyage:
    """Part of App; comes first in its bases."""

    share = share_window = suggest_window = None

    # ----- delay to regions --------------------------------------------------
    def check_regions(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Измеряю задержку до регионов мира…")

        def done(results):
            self.say("Задержка до регионов измерена.")
            self.text_window("Пинг по регионам", voyage.region_lines(results))

        self.background(voyage.region_delays, done)

    # ----- traffic for a trip ------------------------------------------------
    def ask_trip(self):
        days = simpledialog.askinteger(
            "Трафик в поездку", "Сколько дней в поездке?", parent=self.root,
            minvalue=1, maxvalue=voyage.MAX_TRIP_DAYS)
        if not days:
            return
        listed = "\n".join(f"{number}. {title}" for number, (title, _)
                           in enumerate(voyage.USES, 1))
        text = simpledialog.askstring(
            "Трафик в поездку",
            f"Часов в день на каждое, через пробел:\n\n{listed}\n\n"
            "Например: 1 2 1 0 1", parent=self.root)
        if text is None:
            return
        hours = voyage.parse_hours(text)
        if not hours:
            messagebox.showerror(
                "Трафик в поездку", "Не понял. Нужны числа от 0 до 24 через "
                "пробел, в сумме не больше 24 часов.")
            return
        self.text_window("Трафик в поездку", voyage.trip_lines(days, hours))

    # ----- limits from the history -------------------------------------------
    def show_suggested_limits(self):
        found = voyage.suggest_limits(self.store)
        if not found:
            messagebox.showinfo(
                "Подобрать лимиты", "Предлагать нечего: нужны программы без "
                f"лимита, выходившие в сеть не меньше {voyage.SUGGEST_MIN_DAYS} "
                f"дней из последних {voyage.SUGGEST_DAYS} и тратящие обычно от "
                f"{voyage.SUGGEST_MIN_MB} МБ в день.")
            return
        if self.suggest_window and self.suggest_window.winfo_exists():
            self.suggest_window.destroy()
        px = self.theme.px
        self.suggest_window, box = self.tool_window("Подобрать лимиты", 620, 480)
        ttk.Label(box, style="Muted.TLabel", justify="left", wraplength=px(580),
                  text=("Лимит — в полтора раза больше обычного дня. Он только "
                        "предупреждает; блокировку можно включить в таблице.")
                  ).pack(anchor="w", pady=(px(4), px(10)))
        rows = []
        for name, mb, usual in found:
            chosen = tk.BooleanVar(master=self.suggest_window, value=True)
            ttk.Checkbutton(
                box, variable=chosen,
                text=f"{name}: {mb} МБ в день (обычно {core.human(usual)})"
            ).pack(anchor="w", pady=px(2))
            rows.append((name, mb, chosen))
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x")
        ttk.Button(
            bar, text="Поставить отмеченные", style="Accent.TButton",
            command=lambda: self.apply_suggested(
                [(n, mb) for n, mb, chosen in rows if chosen.get()])
        ).pack(side="left")

    def apply_suggested(self, chosen):
        set_now = []
        for name, mb in chosen:
            if name not in self.store.data["limits"]:  # set in the meantime
                self.apply_limit(name, mb, False)
                set_now.append(f"{name} {mb} МБ")
        if set_now:
            self.log_event("Поставлены дневные лимиты: " + ", ".join(set_now))
        if self.suggest_window and self.suggest_window.winfo_exists():
            self.suggest_window.destroy()
        self.refresh()

    # ----- history from CSV --------------------------------------------------
    def import_history(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Загрузить историю из CSV",
            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        try:
            days, bad = voyage.read_history(path)
        except (OSError, ValueError) as error:
            messagebox.showerror("Не удалось загрузить", str(error))
            return
        if not days:
            messagebox.showinfo("История из CSV", "Подходящих записей нет.")
            return
        if not messagebox.askyesno(
                "История из CSV", f"В файле дней: {len(days)} "
                f"({min(days)} … {max(days)}). Добавить их к истории?\n\n"
                "Уже записанное не удваивается. Хранятся последние "
                f"{core.KEEP_DAYS} дня."):
            return
        added = voyage.merge_history(self.store, days)
        self.save()
        self.log_event(f"Из CSV загружено записей: {added}")
        self.refresh()
        if self.page == "history":
            self.refresh_history()
        messagebox.showinfo(
            "История из CSV", f"Добавлено или дополнено записей: {added}."
            + (f"\nПропущено непонятных строк: {bad}." if bad else ""))

    # ----- one file to a phone -----------------------------------------------
    def send_file(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Какой файл передать на телефон?")
        if not path:
            return
        address = voyage.local_address()
        if not address:
            messagebox.showerror(
                "Файл на телефон", "Нет адреса в домашней сети. Подключитесь к "
                "Wi-Fi или кабелю и выключите VPN.")
            return
        self.stop_share()
        try:
            self.share = voyage.FileShare(path, address)
        except OSError as error:
            messagebox.showerror("Файл на телефон", str(error))
            return
        self.log_event(
            f"Файл открыт для скачивания в вашей сети: {os.path.basename(path)}")
        self.show_share(path)

    def show_share(self, path):
        share, px = self.share, self.theme.px
        window, box = self.tool_window("Файл на телефон", 440, 620)
        self.share_window = window
        name = core.printable(os.path.basename(path))
        ttk.Label(box, justify="left", wraplength=px(400), text=(
            f"{name}\n\nНаведите камеру телефона, подключённого к той же сети. "
            "Ссылка работает 10 минут, пока открыто это окно. Передача не "
            "шифруется: не используйте в чужих сетях.\nЕсли страница не "
            "открывается, разрешите TrafficGuard в окне брандмауэра Windows.")
        ).pack(anchor="w", pady=(px(6), 0))
        status = ttk.Label(box, style="Muted.TLabel")
        status.pack(side="bottom", anchor="w")
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(8), px(8)))

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(share.url)

        ttk.Button(bar, text="Копировать ссылку", command=copy).pack(side="left")
        ttk.Button(bar, text="Остановить", command=window.destroy).pack(
            side="right")
        canvas = tk.Canvas(box, width=px(280), height=px(280),
                           highlightthickness=0, background="white")
        canvas.pack(pady=px(8))
        self.draw_qr(share.url, canvas)

        def look():
            if not window.winfo_exists():
                return
            status.config(text=(f"Скачиваний: {share.downloads}" if share.open
                                else "Время вышло, ссылка больше не работает."))
            if share.open:
                window.after(SHARE_LOOK, look)

        def closed(event):
            if event.widget is window:  # not one of its children
                share.stop()

        window.bind("<Destroy>", closed, add="+")
        look()

    def stop_share(self):
        if self.share:
            self.share.stop()
            self.share = None
        if self.share_window and self.share_window.winfo_exists():
            self.share_window.destroy()

    # ----- menu and the search among all functions --------------------------
    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Поездка, лимиты и файлы")
        for label, command in (
                ("Подобрать лимиты по истории…", self.show_suggested_limits),
                ("Загрузить историю из CSV…", self.import_history),
                ("Трафик в поездку…", self.ask_trip),
                ("Передать файл на телефон…", self.send_file)):
            inner.add_command(label=label, command=command)
    def more_functions(self):
        def route(command):
            def run():
                self.show_page("route")
                command()
            return run

        return super().more_functions() + [
            ("Пинг по регионам мира (для игр)", route(self.check_regions)),
            ("Передать файл на телефон (QR)…", self.send_file),
            ("Сколько трафика взять в поездку…", self.ask_trip),
            ("Подобрать лимиты по истории", self.show_suggested_limits),
            ("Загрузить историю из CSV…", self.import_history)]
