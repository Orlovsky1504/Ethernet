"""Window tools added in 1.25; the logic is in outlook.py."""
import os
import subprocess
from tkinter import messagebox, simpledialog, ttk
import tkinter as tk

import care
import core
import home
import outlook
import radar
import winnet
import wlan

PAUSE_ALL = (15, 60)  # minutes


class Outlook:
    """Part of App; comes before Radar in its bases."""

    period_window = away_window = guest_window = None

    def init_outlook(self):
        self.period_window = self.away_window = self.guest_window = None
        self.away = outlook.Away()

    # ----- traffic of chosen dates --------------------------------------------
    def ask_period(self):
        text = simpledialog.askstring(
            "Расход за даты", "За какие даты посчитать?\n"
            "Например: 01.07-15.07, вчера или 10 (последние 10 дней).",
            parent=self.root, initialvalue="7")
        if text is None:
            return
        found = outlook.parse_period(text)
        if not found:
            messagebox.showerror(
                "Расход за даты", f"Не понял даты. Пример: 01.07-15.07 или "
                f"число дней от 1 до {core.KEEP_DAYS}.")
            return
        self.show_period(*found)

    def show_period(self, first, last):
        if self.period_window and self.period_window.winfo_exists():
            self.period_window.destroy()
        field = self.text_window(
            "Расход за даты", outlook.period_lines(self.store, first, last),
            (("Другие даты…", self.ask_period),
             ("В CSV…", lambda: self.save_period(first, last))))
        self.period_window = field.winfo_toplevel()

    def save_period(self, first, last):
        text = outlook.period_csv(self.store, first, last)
        if not text:
            messagebox.showinfo("Расход за даты", "За эти даты трафика нет.")
            return
        self.save_text("Расход за даты", ".csv",
                       f"trafficguard-{first}_{last}.csv", "\ufeff" + text)

    # ----- pause of everything ------------------------------------------------
    def pause_all(self, minutes):
        """Unlike "only this program" a single act: later ones are not closed."""
        names = [n for n in self.solo_targets("")
                 if not self.is_priority(n) and not self.is_solo(n)]
        if not names:
            messagebox.showinfo(
                "Пауза всем", "Нет программ, которые можно приостановить.")
            return
        listed = "\n".join(names[:15])
        if len(names) > 15:
            listed += f"\n… и ещё {len(names) - 15}"
        if not messagebox.askyesno(
                "Пауза всем", f"На {minutes} мин закрыть сеть этим программам?"
                f"\n\n{listed}\n\nСлужбы Windows не трогаются. Вернуть раньше "
                "можно кнопкой «Снять все паузы»."):
            return
        errors, paused = [], []
        for name in names:
            error = self.start_pause(name, minutes)
            if error:
                errors.append(f"{name}: {error}")
            else:
                paused.append(name)
        if paused:
            self.log_event(f"Пауза всем на {minutes} мин: " + ", ".join(paused))
        self.refresh()
        if errors:
            messagebox.showerror("Не всё приостановлено",
                                 "\n".join(errors[:10]))

    # ----- while nobody is at the computer ------------------------------------
    def home_step(self, elapsed):
        super().home_step(elapsed)
        if elapsed > 60:  # the PC slept
            return
        try:
            idle = winnet.idle_seconds()
        except (OSError, AttributeError):
            return
        if idle >= outlook.AWAY_AFTER:
            self.away.feed(self.flows, elapsed)

    def show_away(self):
        if self.away_window and self.away_window.winfo_exists():
            self.away_window.destroy()
        field = self.text_window("Пока вас не было",
                                 outlook.away_lines(self.away))
        self.away_window = field.winfo_toplevel()

    # ----- protection ---------------------------------------------------------
    def check_safety(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.show_page("route")
        self.say("Проверяю защиту: брандмауэр, Wi-Fi и открытые порты…")

        def program(pid):
            path = winnet.process_path(pid)
            if path:
                return core.printable(os.path.basename(path).lower())
            return "system" if pid == 4 else core.UNKNOWN

        def asked(question):
            try:
                return question()
            except (OSError, AttributeError, ImportError, ValueError,
                    subprocess.SubprocessError):
                return None

        def work():
            return outlook.safety_lines(
                asked(winnet.firewall_off),
                asked(wlan.wifi),
                asked(lambda: home.saved_networks(wlan.profiles())),
                asked(lambda: care.open_ports(winnet.connections(), program)),
                care.RISKY)

        self.background(work, self.say_lines)

    # ----- a guest network ----------------------------------------------------
    def ask_guest(self):
        text = simpledialog.askstring(
            "Пароль для гостевой сети", "Как назвать гостевую сеть Wi-Fi?",
            parent=self.root, initialvalue="Guest")
        if text is None:
            return
        name = outlook.network_name(text)
        if not name:
            messagebox.showerror("Пароль для гостевой сети",
                                 "Имя сети — от 1 до 32 байт (до 16 русских букв).")
            return
        self.show_guest(name)

    def show_guest(self, name):
        if self.guest_window and self.guest_window.winfo_exists():
            self.guest_window.destroy()
        px, c = self.theme.px, self.theme.c
        self.guest_window, box = self.tool_window("Гостевая сеть", 460, 540)
        ttk.Label(box, style="Muted.TLabel", wraplength=px(420), justify="left",
                  text=("Роутер программа не меняет: включите на нём гостевую "
                        "сеть с этими именем и паролем. Пароль нигде не "
                        "сохраняется.")).pack(anchor="w", pady=(0, px(8)))
        label = ttk.Label(box, justify="left", font=(self.theme.mono, 12))
        label.pack(anchor="w")
        bar = ttk.Frame(box)
        bar.pack(anchor="w", pady=px(8))
        canvas = tk.Canvas(box, width=px(260), height=px(260),
                           highlightthickness=0, background=c["bg"])
        canvas.pack(anchor="w")
        current = {}

        def renew():
            current["password"] = outlook.new_password()
            current["qr"] = home.wifi_qr_text(
                {"ssid": name, "password": current["password"],
                 "security": "WPA"})
            label.config(text=f"Сеть:   {name}\nПароль: {current['password']}")
            self.draw_qr(current["qr"], canvas)

        def copy():
            self.root.clipboard_clear()
            self.root.clipboard_append(current["password"])

        def save():
            self.save_text("QR-код сети", ".svg", "wifi-guest.svg",
                           radar.qr_svg(current["qr"]))

        for text, command in (("Другой пароль", renew),
                              ("Копировать пароль", copy),
                              ("QR в файл…", save)):
            ttk.Button(bar, text=text, command=command, width=0).pack(
                side="left", padx=(0, px(8)))
        renew()

    # ----- menus and the search of functions ----------------------------------
    def outlook_functions(self):
        return (("Расход за выбранные даты…", self.ask_period),
                ("Пока вас не было: кто пользовался сетью", self.show_away),
                ("Проверка защиты: брандмауэр, Wi-Fi, порты",
                 self.check_safety),
                ("Пароль и QR для гостевой сети…", self.ask_guest),
                *((f"Пауза всем программам на {m} минут",
                   lambda m=m: self.pause_all(m)) for m in PAUSE_ALL))

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Отчёты, пауза и защита")
        for label, command in self.outlook_functions():
            inner.add_command(label=label, command=command)

    def more_functions(self):
        return super().more_functions() + list(self.outlook_functions())
