"""Extra tools of the window: details of a program, schedules, notices about
new programs, diagnosis, report and backup of the settings."""
import datetime
import os
import socket
import subprocess
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import core
import smart
import tariff
import tools
import watch
import winnet
from widgets import DaysChart

SCHEDULE_RETRY = 60
NAMES_TO_TRY = ("github.com", "ya.ru", "microsoft.com")
DETAIL_DAYS = 30


def resolves(hosts=NAMES_TO_TRY):
    """True if Windows finds the address of at least one well known site."""
    for host in hosts:
        try:
            socket.getaddrinfo(host, 443)
            return True
        except OSError:
            pass
    return False


class Extras:
    """Part of App."""

    def init_extras(self):
        self.schedule_retry = {}
        self.details = None
        # Programs seen before this start are not "new".
        self.known_programs = set(self.paths)
        for apps in self.store.data["days"].values():
            self.known_programs.update(apps)

    # ----- schedules ------------------------------------------------------
    def current_window(self, name):
        """(stamp, end as unix time) of the active window, or None."""
        rule = self.store.data.get("schedules", {}).get(name)
        window = rule and tools.schedule_window(
            rule, datetime.datetime.now(),
            self.store.data.get("schedule_days", {}).get(name))
        if not window:
            return None
        return (window[0].isoformat(timespec="minutes"),
                int(window[1].timestamp()))

    def scheduled_until(self, name):
        """End of the pause if it was made by the schedule, else None."""
        window = self.current_window(name)
        data = self.store.data
        if (window and data.get("schedule_done", {}).get(name) == window[0]
                and data.get("pause", {}).get(name) == window[1]):
            return window[1]
        return None

    def schedule_step(self):
        """Pause programs whose daily window has begun.

        Once per window: a program opened by hand stays open until the next.
        """
        data = self.store.data
        for name in list(data.get("schedules", {})):
            window = self.current_window(name)
            if not window or name in core.PROTECTED:
                continue
            stamp, end = window
            done = data.setdefault("schedule_done", {})
            if (done.get(name) == stamp
                    or (name in data["blocked"] and not self.held(name))
                    or name in data.get("allow", {})
                    or not self.known_paths(name)
                    or time.monotonic() < self.schedule_retry.get(name, 0)):
                continue
            done[name] = stamp  # saved together with the path
            self.start_pause_until(name, end)
            if name not in data["blocked"]:
                done.pop(name, None)
                self.schedule_retry[name] = time.monotonic() + SCHEDULE_RETRY
            else:
                self.log_event(f"Пауза по расписанию: {name}")

    def skip_schedule(self, names):
        """The user opened these by hand: not again in the current window."""
        for name in names:
            window = self.current_window(name)
            if window:
                self.store.data.setdefault("schedule_done", {})[name] = window[0]

    def schedule_text(self, name):
        """"23:00–07:00 пн–пт" of a program that has a schedule."""
        data = self.store.data
        days = tools.days_text(data.get("schedule_days", {}).get(name))
        return (tools.range_text(data["schedules"][name])
                + (f" {days}" if days else ""))

    def set_schedule(self, name, rule, days=None):
        """rule: [start, end] in minutes, or None; days: weekdays, all if
        empty. Returns an error or None."""
        data = self.store.data
        error = None
        if self.scheduled_until(name):
            error = self.unblock(name)
        data.get("schedule_done", {}).pop(name, None)
        self.schedule_retry.pop(name, None)
        if rule:
            data.setdefault("schedules", {})[name] = rule
        else:
            data.get("schedules", {}).pop(name, None)
        if rule and days:
            data.setdefault("schedule_days", {})[name] = days
        else:
            data.get("schedule_days", {}).pop(name, None)
        self.schedule_step()
        self.save()
        return error

    def ask_schedule(self, name=None):
        name = name or self.selected()
        if not name:
            return
        if name in core.PROTECTED or name == core.UNKNOWN:
            messagebox.showinfo(
                "Расписание", f"Для «{name}» расписание задать нельзя.")
            return
        rule = self.store.data.get("schedules", {}).get(name)
        text = simpledialog.askstring(
            "Расписание", f"В какие часы каждый день закрывать сеть для {name}?"
            "\nНапример 23:00-07:00 или 09:00-18:00 пн-пт (будни, сб, вс)."
            "\nПусто — убрать расписание.\n"
            "Действует, пока TrafficGuard запущен.", parent=self.root,
            initialvalue=self.schedule_text(name).replace("–", "-") if rule
            else "")
        if text is None:
            return
        new = tools.parse_schedule(text)
        if text.strip() and not new:
            messagebox.showerror(
                "Расписание", "Не понял. Примеры: 23:00-07:00, "
                "09:00-18:00 пн-пт")
            return
        error = self.set_schedule(name, *(new or (None,)))
        self.refresh()
        if error:
            messagebox.showerror("Не удалось разблокировать", error)

    def pause_today(self):
        self.pause_selected(tools.minutes_to_midnight(datetime.datetime.now()))

    def pause_custom(self):
        name = self.selected()
        if not name:
            return
        text = simpledialog.askstring(
            "Пауза", "Насколько закрыть сеть?\nМинуты (45), часы (2 ч, 1ч 30м) "
            "или время, до которого (18:30).", parent=self.root,
            initialvalue="30")
        if text is None:
            return
        minutes = smart.parse_pause(text)
        if minutes is None:
            messagebox.showerror(
                "Пауза", "Не понял. Примеры: 45, 2 ч, 18:30 (не дольше суток).")
            return
        # The table may have changed while the box was open.
        self.pause_selected(minutes, name)

    # ----- new programs ---------------------------------------------------
    def notify_step(self):
        new = sorted(set(self.paths) - self.known_programs)
        if not new:
            return
        self.known_programs.update(new)
        if self.store.data.get("notify_new"):
            self.alert("Новая программа в сети", "\n".join(
                f"{n}  ({self.paths[n][-1]})" if self.paths[n] else n
                for n in new[:5])
                + (f"\n… и ещё {len(new) - 5}" if len(new) > 5 else ""))

    def toggle_notify(self):
        self.store.data["notify_new"] = not self.store.data.get("notify_new")
        self.save()
        self.update_notify_button()

    def update_notify_button(self):
        self.notify_button.config(
            text="✓ Новые в сети" if self.store.data.get("notify_new")
            else "○ Новые в сети")

    # ----- details of one program ------------------------------------------
    def show_details(self):
        name = self.selected()
        if not name:
            return
        self.close_details()
        px, c = self.theme.px, self.theme.c
        window = self.details = tk.Toplevel(self.root, background=c["bg"])
        window.title(f"{name} — TrafficGuard")
        # A large size of the interface must not push it off the screen.
        window.geometry(
            f"{min(px(620), window.winfo_screenwidth() - 20)}x"
            f"{min(px(600), window.winfo_screenheight() - 60)}")
        window.bind("<Escape>", lambda _: self.close_details())
        box = ttk.Frame(window, padding=px(16))
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=name, style="Title.TLabel").pack(anchor="w")
        history = self.store.app_history(name, DETAIL_DAYS)
        sums = [core.human(sum(s + r for _, s, r in history[-n:]))
                for n in (1, 7, DETAIL_DAYS)]
        ttk.Label(box, text="Сегодня: {}   ·   7 дней: {}   ·   30 дней: {}"
                  .format(*sums)).pack(anchor="w")
        rule = self.store.data.get("schedules", {}).get(name)
        paths = self.known_paths(name)
        info = "\n".join(paths) or "Путь к программе неизвестен."
        facts = tariff.program_facts(self.store, name)
        if facts:
            info += "\n" + facts
        if rule:
            info += f"\nРасписание: сеть закрыта {self.schedule_text(name)}"
        publisher = self.publisher_line(paths[-1]) if paths else ""
        if publisher:
            info += "\n" + publisher
        ttk.Label(box, text=info, style="Muted.TLabel", justify="left",
                  wraplength=px(580)).pack(anchor="w", pady=(px(4), px(8)))
        chart = DaysChart(box, self.theme, 160)
        chart.pack(fill="x")
        chart.show(history)
        bar = ttk.Frame(box)
        bar.pack(fill="x", pady=px(8))
        ttk.Label(bar, text="Соединения сейчас").pack(side="left")
        ttk.Button(bar, text="Обновить", command=lambda: self.load_connections(
            name)).pack(side="right")
        ttk.Button(bar, text="История в CSV…",
                   command=lambda: self.save_app_history(name)).pack(
                       side="right", padx=(0, px(8)))
        ttk.Button(bar, text="Расписание…", command=lambda: (
            self.close_details(), self.ask_schedule(name))).pack(
                side="right", padx=(0, px(8)))
        self.connections = tk.Text(
            box, height=6, wrap="none", font=(self.theme.mono, 10),
            background=c["card"], foreground=c["text"], relief="flat",
            highlightthickness=0, padx=px(10), pady=px(8))
        self.connections.pack(fill="both", expand=True)
        self.load_connections(name)

    def close_details(self):
        if self.details and self.details.winfo_exists():
            self.details.destroy()
        self.details = None

    def show_connections(self, window, lines):
        if window is not self.details or not window.winfo_exists():
            return  # closed or replaced while netstat was running
        self.connections.config(state="normal")
        self.connections.delete("1.0", "end")
        self.connections.insert("end", "\n".join(lines))
        self.connections.config(state="disabled")

    def load_connections(self, name):
        window = self.details
        self.show_connections(window, ["Читаю…"])

        def work():
            try:
                mine = {}
                found = []
                for item in winnet.connections():
                    pid = item[4]
                    if pid not in mine:
                        path = winnet.process_path(pid)
                        # PID 4 is the Windows kernel; it has no file.
                        mine[pid] = (os.path.basename(path).lower() == name
                                     if path else pid == 4 and name == "system")
                    if mine[pid]:
                        found.append(item)
                lines = tools.connection_lines(found) or [
                    "Открытых соединений нет."]
            except (OSError, AttributeError, subprocess.SubprocessError) as e:
                lines = [f"Не удалось прочитать: {e}"]
            self.jobs.put(lambda: self.show_connections(window, lines))

        threading.Thread(target=work, daemon=True).start()

    # ----- why is there no internet ----------------------------------------
    def diagnose(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Проверяю: подключение, роутер, интернет, имена сайтов…")

        def work():
            found = winnet.adapters()
            router = False
            if found:
                a = min(found, key=lambda x: x["total"])
                router = any(winnet.ping(a["ip"], a["gateway"]) is not None
                             for _ in range(3))
            internet = watch.online()
            return found, router, internet, internet and resolves()

        self.background(work, self.diagnose_done)

    def diagnose_done(self, outcome):
        found, router, internet, names = outcome

        def mark(ok):
            return "да" if ok else "нет"

        self.say(f"  подключение: {mark(found)}, роутер отвечает: "
                 f"{mark(router)}, интернет: {mark(internet)}, имена сайтов: "
                 f"{mark(names) if internet else 'не проверялись'}")
        self.say(tools.diagnosis(bool(found), router, internet, names))
        blocked = len(self.store.data["blocked"])
        if blocked:
            self.say(f"Кстати, TrafficGuard сейчас закрыл сеть программам: "
                     f"{blocked}. Если не работает только одна — проверьте её "
                     "в списке.")

    # ----- report and backup -----------------------------------------------
    def save_text(self, title, extension, initial, text):
        path = filedialog.asksaveasfilename(
            parent=self.root, title=title, defaultextension=extension,
            filetypes=[(extension[1:].upper(), "*" + extension)],
            initialfile=initial)
        if not path:
            return False
        try:
            with open(path, "w", encoding="utf-8", errors="replace") as f:
                f.write(text)
        except OSError as error:
            messagebox.showerror("Не удалось сохранить", str(error))
            return False
        return True

    def export_report(self):
        self.save_text("Отчёт", ".html", f"trafficguard-{core.today()}.html",
                       tools.report_html(self.store, self.history_days))

    def export_settings(self):
        self.save_text("Сохранить настройки", ".json",
                       "trafficguard-settings.json",
                       tools.backup_text(self.store.data))

    def import_settings(self):
        path = filedialog.askopenfilename(
            parent=self.root, title="Загрузить настройки",
            filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            if os.path.getsize(path) > 2 * 1024 * 1024:
                raise ValueError("файл слишком большой")
            with open(path, encoding="utf-8-sig") as f:
                settings = tools.read_backup(f.read())
        except (OSError, ValueError) as error:
            messagebox.showerror("Не удалось загрузить", str(error))
            return
        if not messagebox.askyesno(
                "Загрузить настройки", "Заменить лимиты, расписания и отметки "
                "авто-режима настройками из файла?\n\n"
                f"Лимитов: {len(settings.get('limits', {}))}, расписаний: "
                f"{len(settings.get('schedules', {}))}."):
            return
        errors = self.apply_settings(settings)
        self.update_notify_button()
        self.refresh()
        if errors:
            messagebox.showerror("Загружено не полностью", "\n".join(errors))

    def apply_settings(self, settings):
        """Returns a list of error texts."""
        data, errors = self.store.data, []
        if "pay" in settings and settings["pay"] != data.get("pay"):
            data.pop("pay_reminded", None)
        limits = settings.get("limits", {})
        for name in set(data["limits"]) | set(limits):
            new = limits.get(name)
            if new and (name in core.PROTECTED or name == core.UNKNOWN):
                new = {"mb": new["mb"], "block": False}
            if data["limits"].get(name) != new:
                error = self.apply_limit(
                    name, new["mb"] if new else 0, bool(new and new["block"]))
                if error:
                    errors.append(f"{name}: {error}")
        total = settings.get("total_limit", 0)
        if total != data.get("total_limit", 0):
            self.store.set_total_limit(total)
            if "auto_day_limit" not in settings:  # an older file
                data.pop("auto_day_limit", None)
        if settings.get("auto_day_limit"):
            data.pop("auto_day_limit_day", None)  # counted anew at once
        month = settings.get("month_limit")
        if month and month != data.get("month_limit"):
            self.store.set_month_limit(month["mb"], month["day"])
        elif not month and self.store.month()["mb"]:
            # Replaced like the other limits; the first day of the month stays.
            self.store.set_month_limit(0, self.store.month()["day"])
        data["auto_rules"] = {
            n: m for n, m in settings.get("auto_rules", {}).items()
            if n not in core.PROTECTED}
        schedules = settings.get("schedules", {})
        weekdays = settings.get("schedule_days", {})
        for name in set(data.get("schedules", {})) | set(schedules):
            new = None if name in core.PROTECTED else schedules.get(name)
            days = weekdays.get(name) if new else None
            if (data.get("schedules", {}).get(name) != new
                    or data.get("schedule_days", {}).get(name) != days):
                error = self.set_schedule(name, new, days)
                if error:
                    errors.append(f"{name}: {error}")
        step = data.get("milestone_mb")
        data["notify_new"] = settings.get("notify_new", False)
        for key in ("upload_alert", "speed_bits", "notes", "hidden", "quiet",
                    "daily_digest", "price", "day_norm", "cover_all", "pinned",
                    "watched_apps", "saver", "skip_lan", "auto_update",
                    "tariff_mbit", "download_alert", "upload_caps",
                    "quiet_hours", "devices", "profiles", "network_profiles",
                    "pay", "sites",
                    "milestone_mb", "weekly", "online_alert",
                    "unusual_alert", "device_watch", "speed_daily",
                    "game_opts", "game_custom", "game_excluded",
                    "lag_ms", "away_mb", "theme_auto",
                    "metered", "metered_month", "battery_saver",
                    "weak_signal_alert", "open_network_alert", "mini_alpha",
                    "mini_on_minimize", "silent_alerts", "title_speed",
                    "week_limit", "app_period_limits", "period_report",
                    "warn_percent", "favorites", "category_limits",
                    "tray_off", "close_to_tray", "minimize_to_tray",
                    "global_keys", "auto_day_limit", "download_mb", "goal",
                    "provider", "hour_limit_mb", "speed_alert_mbit",
                    "day_notes", "monthly_fee",
                    "transfer_mb", "transfer_alert", "upload_day_mb"):
            if key in settings:  # an older file says nothing about them
                data[key] = settings[key]
        if "upload_day_mb" in settings:
            data.pop("upload_day_told", None)
        if "week_limit" in settings:
            data.pop("week_warned", None)
        if "category_limits" in settings:
            data.pop("category_warned", None)
        if "goal" in settings:
            data.pop("goal_told", None)
        if "app_period_limits" in settings:
            data.pop("app_period_warned", None)
        self.monitor.skip_lan = bool(data.get("skip_lan"))
        self.stop_tray()  # the icon and the keys as the file says
        self.start_tray()
        if data.get("milestone_mb") != step:
            # What is used already is not news, the same as when typed.
            self.set_milestone(data.get("milestone_mb", 0))
        self.save()
        return errors

    def settings_menu(self):
        menu = self.new_menu()
        menu.add_command(label="Найти функцию… (Ctrl+P)",
                         command=self.show_palette)
        menu.add_separator()
        menu.add_command(label="Сохранить в файл…", command=self.export_settings)
        menu.add_command(label="Загрузить из файла…",
                         command=self.import_settings)
        self.add_profile_menu(menu)
        self.add_focus_menu(menu)
        self.add_assist_menu(menu)
        self.add_home_menu(menu)
        self.add_guard_menu(menu)
        menu.add_command(
            label=("✓ " if self.store.data.get("budget") else "")
            + "Разовый бюджет трафика…", command=self.ask_budget)
        menu.add_command(
            label=("✓ " if self.store.data.get("pay") else "")
            + "Напомнить об оплате интернета…", command=self.ask_payment)
        menu.add_separator()
        for key, label, command in (
                ("speed_bits", "Скорость в Мбит/с", self.toggle_bits),
                ("upload_alert", "Предупреждать о большой отдаче",
                 self.toggle_upload_alert),
                ("download_alert", "Предупреждать о большой загрузке",
                 self.toggle_download_alert),
                ("unusual_alert", "Предупреждать о необычном расходе",
                 self.toggle_unusual),
                ("device_watch", "Сообщать о новых устройствах в сети",
                 self.toggle_device_watch),
                ("quiet", "Тихий режим (только в журнал)", self.toggle_quiet),
                ("quiet_hours", "Тихие часы…", self.ask_quiet_hours),
                ("daily_digest", "Итоги вчерашнего дня при запуске",
                 self.toggle_digest),
                ("speed_daily", "Замер скорости раз в день…",
                 self.toggle_daily_speed),
                ("day_norm", "Предупреждать о превышении дневной нормы",
                 self.toggle_day_norm),
                ("cover_all", "Закрывать новые копии заблокированных",
                 self.toggle_cover_all),
                ("saver", "Экономный режим: лимит исчерпан — фон на паузу",
                 self.toggle_saver)):
            mark = "✓ " if self.store.data.get(key) else "    "
            menu.add_command(label=mark + label, command=command)
        menu.add_separator()
        hidden = len(self.store.data.get("hidden", {}))
        menu.add_checkbutton(
            label=f"Показать скрытые программы ({hidden})",
            variable=self.show_hidden, command=self.refresh,
            state="normal" if hidden else "disabled")
        menu.add_command(label="Вернуть все скрытые", command=self.unhide_all,
                         state="normal" if hidden else "disabled")
        for key, label, command in (
                ("compact", "Компактный вид (Ctrl+K)", self.toggle_compact),
                ("on_top", "Окно поверх остальных", self.toggle_on_top)):
            mark = "✓ " if self.store.data.get(key) else "    "
            menu.add_command(label=mark + label, command=command)
        self.add_toolkit_settings(menu)
        menu.add_separator()
        menu.add_command(label="Цена за гигабайт…", command=self.ask_price)
        menu.add_command(label="Очистить историю трафика…",
                         command=self.clear_statistics)
        menu.add_command(label="Горячие клавиши (F1)", command=self.show_help)
        button = self.settings_button
        self.popup(menu, button.winfo_rootx() + button.winfo_width(),
                   button.winfo_rooty())
