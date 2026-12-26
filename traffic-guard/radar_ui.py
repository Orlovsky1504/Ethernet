"""Window tools added in 1.24; the logic is in radar.py."""
import subprocess
import time
import tkinter as tk
from tkinter import messagebox, ttk

import core
import home
import radar
import wlan

SIGNAL_EVERY = 1000  # ms between two looks at the signal
SIGNAL_POINTS = 120
NO_ACCESS = ("Windows не даёт смотреть сети Wi-Fi. Включите: Параметры → "
             "Конфиденциальность и защита → Расположение, в том числе доступ "
             "для классических приложений.")


class Radar:
    """Part of App; comes before Home in its bases."""

    signal_window = hours_window = None
    signal_after = None
    eta = None  # (title, seconds) of the limit that ends first

    def init_radar(self):
        self.signal_window = self.hours_window = self.signal_after = None
        self.signal_samples = []
        self.eta = None

    # ----- the time left of a limit ------------------------------------------
    def limits_left(self):
        """[(title, bytes left)] of every limit of the whole PC."""
        found = []
        total = self.store.data.get("total_limit")
        if total:
            found.append(("Лимит дня",
                          total * 1024 * 1024 - sum(self.store.totals())))
        if self.store.month()["mb"]:
            found.append(("Лимит месяца",
                          self.store.month_quota() * 1024 * 1024
                          - self.store.month_used()))
        budget = self.store.data.get("budget")
        if budget:
            found.append(("Бюджет",
                          budget["mb"] * 1024 * 1024 - budget["used"]))
        return found

    def home_step(self, elapsed):
        super().home_step(elapsed)
        speed = radar.average_speed(self.samples)
        self.eta = (radar.soonest_end(self.limits_left(), speed)
                    if speed >= radar.ETA_MIN_SPEED else None)

    def home_status(self):
        text = super().home_status()
        if self.eta:
            title, seconds = self.eta
            text += f"\n{title}: ещё\n  {radar.eta_text(seconds)}"
        return text

    # ----- Wi-Fi channels ----------------------------------------------------
    def scan_wifi(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.show_page("route")
        self.say("Слушаю соседние сети Wi-Fi (несколько секунд)…")

        def work():
            try:
                found = wlan.networks()
                connected = wlan.wifi()
            except PermissionError:
                return [NO_ACCESS]
            own = next((i["ssid"] for i in connected.values()
                        if i.get("ssid")), None)
            return radar.scan_lines(found, own)

        self.background(work, self.say_lines)

    # ----- the signal --------------------------------------------------------
    def show_signal(self):
        if self.signal_window and self.signal_window.winfo_exists():
            self.raise_window(self.signal_window)
            return
        self.stop_signal()
        px, c = self.theme.px, self.theme.c
        self.signal_window, box = self.tool_window("Сигнал Wi-Fi", 520, 380)
        ttk.Label(box, style="Muted.TLabel", wraplength=px(480), text=(
            "Пройдите с ноутбуком по комнатам: график покажет, где ловит "
            "лучше.")).pack(anchor="w", pady=(0, px(8)))
        self.signal_label = ttk.Label(box, style="Title.TLabel")
        self.signal_label.pack(anchor="w")
        self.signal_hint = ttk.Label(box, style="Muted.TLabel",
                                     wraplength=px(480), justify="left")
        self.signal_hint.pack(anchor="w", pady=(0, px(8)))
        self.signal_canvas = tk.Canvas(box, height=px(160),
                                       highlightthickness=0,
                                       background=c["card"])
        self.signal_canvas.pack(fill="both", expand=True)
        self.signal_samples = []
        self.signal_step()

    def stop_signal(self):
        if self.signal_after:
            self.root.after_cancel(self.signal_after)
            self.signal_after = None

    def signal_step(self):
        self.stop_signal()  # never two series of looks at once
        window = self.signal_window
        if not (window and window.winfo_exists()):
            return  # closed: nothing is asked any more
        try:
            found = wlan.wifi()
            problem = None
        except PermissionError:
            found, problem = {}, NO_ACCESS
        except (OSError, AttributeError):
            found, problem = {}, None
        info = next(iter(found.values()), None)
        if info:
            quality = info["quality"]
            self.signal_samples.append(quality)
            del self.signal_samples[:-SIGNAL_POINTS]
            self.signal_label.config(
                text=f"{quality}% — {radar.signal_verdict(quality)}")
            facts = [core.printable(info["ssid"]), info.get("band"),
                     f"канал {info['channel']}" if info.get("channel")
                     else None,
                     f"{info['rssi']} дБм" if info.get("rssi") else None]
            self.signal_hint.config(
                text=" · ".join(f for f in facts if f) + "\n"
                + radar.signal_summary(self.signal_samples))
        else:
            self.signal_label.config(text="Нет сигнала")
            self.signal_hint.config(
                text=problem or "Этот компьютер сейчас не подключён по Wi-Fi.")
        self.draw_signal()
        self.signal_after = self.root.after(SIGNAL_EVERY, self.signal_step)

    def draw_signal(self):
        canvas, c = self.signal_canvas, self.theme.c
        canvas.delete("all")
        width = max(canvas.winfo_width(), 2)
        height = max(canvas.winfo_height(), 2)
        for share in (25, 50, 75):
            y = height - height * share / 100
            canvas.create_line(0, y, width, y, fill=c["bg"])
        step = width / (SIGNAL_POINTS - 1)
        points = [(width - (len(self.signal_samples) - 1 - i) * step,
                   height - 2 - (height - 4) * value / 100)
                  for i, value in enumerate(self.signal_samples)]
        if len(points) > 1:
            canvas.create_line(*[v for p in points for v in p],
                               fill=c["down"], width=self.theme.px(2))

    # ----- rules of programs that are gone -----------------------------------
    def clean_rules(self):
        found = radar.stale_rules(self.store.data)
        if not found:
            messagebox.showinfo(
                "Уборка правил", "Правил для удалённых программ не найдено.")
            return
        listed = "\n".join(f"{name}: {', '.join(kinds)}"
                           for name, kinds in found[:15])
        if len(found) > 15:
            listed += f"\n… и ещё {len(found) - 15}"
        if not messagebox.askyesno(
                "Уборка правил", "Файлов этих программ на месте больше нет. "
                f"Убрать их правила и пометки?\n\n{listed}\n\nЕсли программа "
                "просто переехала (обновилась) и нужна, нажмите «Нет».",
                icon="warning"):
            return
        errors = self.forget_rules([name for name, _ in found])
        if errors:
            messagebox.showerror("Убрано не всё", "\n".join(errors[:10]))

    def forget_rules(self, names):
        """Remove every rule of these programs. Returns error texts; a program
        whose firewall rule stays keeps all its rules."""
        data, errors, removed = self.store.data, [], []
        for name in names:
            if name in data["blocked"]:
                try:
                    error = self.unblock(name)
                except (OSError, subprocess.SubprocessError) as problem:
                    error = str(problem)
                if error:
                    errors.append(f"{name}: {error}")
                    continue
            for key in ([k for k, _ in radar.RULE_KEYS]
                        + ["schedule_days", "schedule_done", "allow", "later",
                           "pause", "auto_blocked", "saver_done", "paths"]):
                if key != "blocked":
                    data.get(key, {}).pop(name, None)
            if data.get("priority", {}).get("name") == name:
                self.clear_priority()
            self.drop_retry(name)
            removed.append(name)
        if removed:
            self.qos_retry = 0.0  # an upload limit may be gone
            self.priority_step()
            self.log_event("Убраны правила удалённых программ: "
                           + ", ".join(removed))
        self.save()
        self.refresh()
        return errors

    # ----- the hours of the week ----------------------------------------------
    def show_week_hours(self):
        if self.hours_window and self.hours_window.winfo_exists():
            self.hours_window.destroy()
        px, c = self.theme.px, self.theme.c
        self.hours_window, box = self.tool_window("Дни и часы", 760, 390)
        table, days = radar.week_hours(self.store.data.get("hours", {}))
        ttk.Label(box, style="Muted.TLabel", text=(
            f"Средний трафик по часам за {days} полных дн. Чем ярче клетка, "
            "тем больше.")).pack(anchor="w", pady=(0, px(8)))
        ttk.Label(box, justify="left",
                  text="\n".join(radar.week_summary(table))).pack(
                      side="bottom", anchor="w", pady=(px(8), 0))
        canvas = self.hours_canvas = tk.Canvas(
            box, highlightthickness=0, background=c["card"],
            width=px(700), height=px(220))
        canvas.pack(fill="both", expand=True)
        canvas.bind("<Configure>", lambda _: self.draw_week_hours(table))

    def draw_week_hours(self, table):
        canvas, c, px = self.hours_canvas, self.theme.c, self.theme.px
        canvas.delete("all")
        left, top = px(36), px(20)
        wide = (canvas.winfo_width() - left - px(8)) / 24
        tall = (canvas.winfo_height() - top - px(8)) / 7
        peak = max(map(max, table)) or 1
        low = [v >> 8 for v in canvas.winfo_rgb(c["bg"])]
        high = [v >> 8 for v in canvas.winfo_rgb(c["down"])]
        font = (self.theme.mono, 8)
        for hour in range(0, 24, 3):
            canvas.create_text(left + wide * (hour + 0.5), px(10), font=font,
                               text=f"{hour:02d}", fill=c["muted"])
        for weekday, row in enumerate(table):
            y = top + tall * weekday
            canvas.create_text(px(18), y + tall / 2, font=font,
                               text=radar.WEEKDAYS[weekday], fill=c["muted"])
            for hour, size in enumerate(row):
                # The root keeps quiet hours visible next to a huge one.
                share = (size / peak) ** 0.5
                color = "#" + "".join(
                    f"{round(a + (b - a) * share):02x}"
                    for a, b in zip(low, high))
                x = left + wide * hour
                canvas.create_rectangle(x + 1, y + 1, x + wide - 1,
                                        y + tall - 1, fill=color, width=0)

    # ----- the QR code for guests ---------------------------------------------
    def save_wifi_qr(self):
        network = self.chosen_network()
        text = network and home.wifi_qr_text(network)
        if not text:
            return
        if network["password"] and not messagebox.askyesno(
                "QR-код в файл", "В картинке будет пароль сети: прочитать его "
                "сможет каждый, у кого она есть. Сохранить?",
                parent=self.wifi_window):
            return
        safe = "".join(ch if ch.isalnum() or ch in "-_." else "_"
                       for ch in core.printable(network["ssid"]))
        try:
            picture = radar.qr_svg(text)
        except (ValueError, UnicodeError) as error:
            messagebox.showerror("QR-код в файл", str(error))
            return
        self.save_text("QR-код сети", ".svg", f"wifi-{safe}.svg", picture)

    # ----- menus and the search of functions ----------------------------------
    def radar_functions(self):
        return (("Соседние сети Wi-Fi и лучший канал", self.scan_wifi),
                ("Сигнал Wi-Fi: где лучше ловит", self.show_signal),
                ("Расход по дням недели и часам", self.show_week_hours),
                ("Уборка правил удалённых программ…", self.clean_rules))

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Wi-Fi, часы и уборка")
        for label, command in self.radar_functions():
            inner.add_command(label=label, command=command)

    def more_functions(self):
        return super().more_functions() + list(self.radar_functions())
