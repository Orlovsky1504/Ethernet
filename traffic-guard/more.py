"""Window tools added in 1.10: event journal, quiet mode, notes and hidden
programs, "tell me when the download ends", ping monitor, traffic by weekday
and the check of a program file."""
import collections
import threading
import time
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import auto
import core
import insight
import journal
import meter
import tariff
import winnet
from widgets import PingChart, TopChart

PING_STEP = 1            # seconds between two checks of the ping monitor
PING_POINTS = 120
DEFAULT_PORT = 443


class More:
    """Part of App."""

    awaited = {}
    journal_window = week_window = ping_window = ping_stop = None

    def init_more(self):
        self.awaited = {}          # name -> journal.DownloadWatch
        self.show_hidden = tk.BooleanVar(master=self.root, value=False)
        self.journal_window = self.week_window = None
        self.ping_window = self.ping_stop = None
        self.ping_times = collections.deque(maxlen=PING_POINTS)

    def close_more(self):
        """Before the widgets are rebuilt or destroyed."""
        self.stop_ping()
        self.stop_signal()
        self.signal_window = self.hours_window = None
        self.journal_window = self.week_window = self.ping_window = None
        self.budget_window = self.meter_window = None
        self.rules_window = self.records_window = None
        self.power_window = None
        self.devices_window = self.left_window = None
        self.palette_window = None

    def tool_window(self, title, width, height):
        px, c = self.theme.px, self.theme.c
        window = tk.Toplevel(self.root, background=c["bg"])
        window.title(f"{title} — TrafficGuard")
        # A large size of the interface must not push it off the screen.
        window.geometry(
            f"{min(px(width), window.winfo_screenwidth() - 20)}x"
            f"{min(px(height), window.winfo_screenheight() - 60)}")
        window.bind("<Escape>", lambda _: window.destroy())
        box = ttk.Frame(window, padding=px(16))
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=title, style="Title.TLabel").pack(anchor="w")
        window.focus_set()
        return window, box

    # ----- journal ----------------------------------------------------------
    def log_event(self, text):
        journal.add_event(self.store.data, time.time(), text)
        self.save()
        self.fill_journal()

    def show_journal(self):
        if self.journal_window and self.journal_window.winfo_exists():
            self.raise_window(self.journal_window)
            return
        px, c = self.theme.px, self.theme.c
        self.journal_window, box = self.tool_window("Журнал событий", 680, 460)
        ttk.Label(box, style="Muted.TLabel", text=(
            "Предупреждения, блокировки и обрывы связи, новые сверху.")).pack(
                anchor="w", pady=(0, px(8)))
        search = ttk.Frame(box)
        search.pack(fill="x", pady=(0, px(8)))
        ttk.Label(search, text="Найти", style="Muted.TLabel").pack(side="left")
        self.journal_query = tk.StringVar(master=self.root)
        ttk.Entry(search, textvariable=self.journal_query, width=30).pack(
            side="left", padx=px(8))
        self.journal_query.trace_add("write", lambda *_: self.fill_journal())
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        ttk.Button(bar, text="Сохранить…", command=self.save_journal).pack(
            side="left")
        ttk.Button(bar, text="Очистить", command=self.clear_journal).pack(
            side="left", padx=px(8))
        self.journal_text = tk.Text(
            box, wrap="word", font=(self.theme.mono, 10), background=c["card"],
            foreground=c["text"], relief="flat", highlightthickness=0,
            padx=px(10), pady=px(8))
        self.journal_text.pack(fill="both", expand=True)
        self.fill_journal()

    def fill_journal(self):
        if not (self.journal_window and self.journal_window.winfo_exists()):
            return
        lines = journal.event_lines(self.store.data.get("events", []))
        query = self.journal_query.get().strip()
        lines = tariff.find_lines(lines, query)
        self.journal_text.config(state="normal")
        self.journal_text.delete("1.0", "end")
        self.journal_text.insert("end", "\n".join(lines) or (
            "Ничего не найдено." if query else "Событий пока нет."))
        self.journal_text.config(state="disabled")

    def save_journal(self):
        lines = journal.event_lines(self.store.data.get("events", []))
        self.save_text("Сохранить журнал событий", ".txt",
                       f"trafficguard-events-{core.today()}.txt",
                       "\n".join(lines) + "\n")

    def clear_journal(self):
        if messagebox.askyesno("Журнал", "Удалить все записи журнала?",
                               parent=self.journal_window):
            self.store.data.pop("events", None)
            self.save()
            self.fill_journal()

    def toggle_quiet(self):
        self.store.data["quiet"] = not self.store.data.get("quiet")
        self.save()
        self.refresh()

    # ----- end of a download ------------------------------------------------
    def toggle_await(self, name=None):
        name = name or self.selected()
        if not name:
            return
        if self.awaited.pop(name, None) is None:
            self.awaited[name] = journal.DownloadWatch()
        self.after_actions.pop(name, None)
        self.refresh()

    def download_step(self, elapsed):
        for name, watched in list(self.awaited.items()):
            # Silence of a paused program, or of a stopped monitor, says
            # nothing about its download.
            if name in self.store.data["blocked"] or not self.monitor.alive():
                watched.quiet = 0.0
                continue
            if watched.feed(self.flows.get(name, (0, 0))[1], elapsed):
                del self.awaited[name]
                self.download_finished(name)
                self.alert("Загрузка закончена",
                           f"{name} затих. Получено за время наблюдения: "
                           f"{core.human(watched.total)}.")

    # ----- notes and hidden programs ----------------------------------------
    def edit_note(self, name=None):
        name = name or self.selected()
        if not name:
            return
        text = simpledialog.askstring(
            "Пометка", f"Что это за программа — {name}?\nПусто — убрать "
            "пометку.", parent=self.root,
            initialvalue=self.store.data.get("notes", {}).get(name, ""))
        if text is not None:
            self.set_note(name, text)

    def set_note(self, name, text):
        notes = self.store.data.setdefault("notes", {})
        text = core.printable(" ".join(text.split())[:core.NOTE_LENGTH])
        if text:
            notes[name] = text
        else:
            notes.pop(name, None)
        self.save()
        self.refresh()

    def toggle_hidden(self, name=None):
        name = name or self.selected()
        if not name:
            return
        hidden = self.store.data.setdefault("hidden", {})
        if not hidden.pop(name, None):
            hidden[name] = True
        self.save()
        self.refresh()

    def unhide_all(self):
        self.store.data.pop("hidden", None)
        self.save()
        self.refresh()

    def visible(self, names, query):
        """The names without hidden ones. A search, a block and the priority
        bring a hidden program back: nothing may be closed out of sight."""
        hidden = self.store.data.get("hidden", {})
        if query or not hidden or self.show_hidden.get():
            return names
        return {n for n in names if n not in hidden
                or n in self.store.data["blocked"] or self.is_priority(n)}

    # ----- check of a program file ------------------------------------------
    def check_file(self):
        name = self.selected()
        paths = self.known_paths(name) if name else []
        if not paths:
            return
        path = paths[-1]

        def done(sha256):
            self.root.clipboard_clear()
            self.root.clipboard_append(sha256)
            if messagebox.askyesno(
                    "Проверка файла", f"{path}\n\nSHA-256 (уже в буфере "
                    f"обмена):\n{sha256}\n\nОткрыть отчёт VirusTotal? Файл не "
                    "отправляется: в адресе только эта сумма."):
                try:
                    winnet.open_page(journal.virustotal_url(sha256))
                except (OSError, AttributeError) as error:
                    messagebox.showerror("Не удалось открыть", str(error))

        self.background(lambda: journal.file_sha256(path), done,
                        failed=lambda text: messagebox.showerror(
                            "Проверка файла", text))

    def publisher_line(self, path):
        """Who the file says it is from; not a check of its signature."""
        try:
            info = winnet.file_info(path)
        except (OSError, AttributeError):
            return ""
        found = " — ".join(v for v in (info.get("CompanyName"),
                                       info.get("FileDescription")) if v)
        return f"По свойствам файла: {found}" if found else ""

    # ----- traffic by weekday ------------------------------------------------
    def show_weekdays(self):
        if self.week_window and self.week_window.winfo_exists():
            self.week_window.destroy()
        px = self.theme.px
        self.week_window, box = self.tool_window("По дням недели", 620, 380)
        found = journal.weekday_averages(self.store)
        counted = sum(count for _, _, count in found)
        ttk.Label(box, style="Muted.TLabel", text=(
            f"Средний расход по полным дням с учётом: {counted}. Сегодня не "
            "входит.")).pack(anchor="w", pady=(0, px(8)))
        ttk.Button(box, text="Карта по часам…",
                   command=self.show_week_hours).pack(
                       side="bottom", anchor="w", pady=(px(8), 0))
        chart = TopChart(box, self.theme, 250)
        chart.title = "В среднем за день"
        chart.pack(fill="both", expand=True)
        chart.show([(f"{name}  (дней: {count})", size)
                    for name, size, count in found] if counted else [])

    # ----- ping monitor ------------------------------------------------------
    def show_ping(self):
        if self.ping_window and self.ping_window.winfo_exists():
            self.raise_window(self.ping_window)
            return
        px = self.theme.px
        self.ping_window, box = self.tool_window("Монитор задержки", 640, 390)
        ttk.Label(box, style="Muted.TLabel", wraplength=px(600), text=(
            "Время TCP-соединения с сервером раз в секунду. Сравните во время "
            "игры, звонка или загрузки.")).pack(anchor="w", pady=(0, px(8)))
        bar = ttk.Frame(box)
        bar.pack(fill="x", pady=(0, px(8)))
        self.ping_entry = ttk.Entry(bar, width=28)
        self.ping_entry.insert(0, self.store.data.get("ping_host", "1.1.1.1"))
        self.ping_entry.pack(side="left")
        ttk.Button(bar, text="Начать заново", command=self.start_ping).pack(
            side="left", padx=px(8))
        self.ping_entry.bind("<Return>", lambda _: self.start_ping())
        self.ping_label = ttk.Label(box)
        self.ping_label.pack(anchor="w")
        self.ping_chart = PingChart(box, self.theme, 180)
        ttk.Button(bar, text="Сохранить замеры…", command=self.save_ping).pack(
            side="left")
        self.ping_chart.pack(fill="both", expand=True, pady=(px(8), 0))
        window = self.ping_window
        window.bind("<Destroy>", lambda event: (
            self.stop_ping() if event.widget is window else None))
        self.start_ping()

    def start_ping(self):
        host, port = insight.split_address(self.ping_entry.get())
        if not host:
            self.ping_label.config(text="Введите адрес сервера.")
            return
        self.stop_ping()
        self.ping_times.clear()
        self.ping_chart.show([])
        target = ((host, port or DEFAULT_PORT),)
        self.ping_label.config(text=f"{host}, порт {target[0][1]}: измеряю…")
        stop = self.ping_stop = threading.Event()

        def loop():
            while not stop.is_set():
                try:
                    ms = auto.latency(target)
                except (ValueError, OverflowError):  # an impossible name
                    ms = None
                self.jobs.put(lambda ms=ms: self.ping_result(stop, ms))
                stop.wait(PING_STEP)

        threading.Thread(target=loop, daemon=True).start()

    def save_ping(self):
        self.save_text("Сохранить замеры", ".csv",
                       f"trafficguard-ping-{core.today()}.csv",
                       meter.ping_csv(list(self.ping_times)))

    def stop_ping(self):
        if self.ping_stop:
            self.ping_stop.set()
            self.ping_stop = None

    def ping_result(self, stop, ms):
        if stop is not self.ping_stop or stop.is_set():
            return
        self.ping_times.append(ms)
        self.ping_chart.show(self.ping_times)
        found = insight.ping_stats(list(self.ping_times))
        if not found:
            self.ping_label.config(text="Сервер не отвечает на этом порту.")
            return
        self.ping_label.config(text=(
            f"мин {found['min']:.0f} / средняя {found['avg']:.0f} / макс "
            f"{found['max']:.0f} мс, джиттер {found['jitter']:.0f} мс, без "
            f"ответа {found['loss']:.0f}%\n{insight.ping_verdict(found)}"))
