"""Added in 1.14: economy mode for a used up limit, pinned programs, a notice
when a chosen program goes online, ending a program, limits typed in GB and a
log of the program's own errors."""
import datetime
import os
import subprocess
import sys
import time
import traceback
from tkinter import messagebox, simpledialog

import core
import insight
import tools
import winnet

SILENCE = 600          # quiet for so long, a watched program "goes online" anew
SAVER_RETRY = 60
ERRORS = "errors.log"
ERRORS_LIMIT = 200 * 1024
# Windows would break without these, on top of those that cannot be blocked.
UNSTOPPABLE = core.PROTECTED | {
    core.UNKNOWN, "dwm.exe", "fontdrvhost.exe", "sihost.exe", "lsaiso.exe",
    "registry", "ctfmon.exe", "conhost.exe", "taskhostw.exe"}


class Handy:
    """Part of App."""

    watch_seen, saver_retry, error_noted = {}, {}, False

    def init_handy(self):
        self.watch_seen = {}    # watched name -> time of its last traffic
        self.saver_retry = {}   # name -> when to try to pause it again
        self.error_noted = False

    # ----- economy mode ----------------------------------------------------
    def used_up(self):
        """Which limit is used up: a text for the notice, or None."""
        total = self.store.data.get("total_limit")
        if total and sum(self.store.totals()) >= total * 1024 * 1024:
            return "Дневной лимит израсходован"
        quota = self.store.month_quota() * 1024 * 1024
        if quota and self.store.month_used() >= quota:
            return "Месячный лимит израсходован"
        return None

    def saver_step(self):
        """Pause background programs until midnight once a limit is used up.

        Once a day for each: a program opened by hand stays open. The pauses
        end when the mode is switched off or the limit is no longer used up.
        """
        data = self.store.data
        reason = self.used_up() if data.get("saver") else None
        if not reason:
            self.lift_saver()
            return
        today, now = core.today(), time.monotonic()
        done = data.setdefault("saver_done", {})
        until = int(time.time()) + 60 * tools.minutes_to_midnight(
            datetime.datetime.now())
        paused = []
        for name in self.background_apps():
            if done.get(name) == today or now < self.saver_retry.get(name, 0):
                continue
            self.start_pause_until(name, until)
            if name in data["blocked"]:
                done[name] = today
                data.setdefault("saver_paused", {})[name] = until
                paused.append(name)
            else:
                self.saver_retry[name] = now + SAVER_RETRY
        if paused:
            self.save()
            self.alert("Экономный режим", f"{reason}. До конца дня "
                       "приостановлены: " + ", ".join(paused) + ".")

    def lift_saver(self):
        """End the pauses this mode has made and nobody has changed since."""
        data, now = self.store.data, time.monotonic()
        made = data.get("saver_paused", {})
        lifted = []
        for name, until in list(made.items()):
            if data.get("pause", {}).get(name) == until:
                if now < self.saver_retry.get(name, 0):
                    continue
                if self.unblock(name):
                    self.saver_retry[name] = now + SAVER_RETRY
                    continue
                data.get("saver_done", {}).pop(name, None)
                lifted.append(name)
            del made[name]
        if lifted:
            self.log_event("Экономный режим снял паузы: " + ", ".join(lifted))

    def toggle_saver(self):
        data = self.store.data
        data["saver"] = not data.get("saver")
        data.pop("saver_done", None)
        self.saver_retry.clear()
        self.saver_step()
        self.save()
        if data["saver"] and not (data.get("total_limit")
                                  or self.store.month()["mb"]):
            messagebox.showinfo(
                "Экономный режим", "Задайте лимит на день или на месяц: "
                "щёлкните по соответствующей карточке.")

    # ----- pinned and watched programs -------------------------------------
    def marked(self, key, name):
        return name in self.store.data.get(key, {})

    def toggle_mark(self, key, name):
        """key: "pinned" or "watched_apps"."""
        marks = self.store.data.setdefault(key, {})
        if not marks.pop(name, None):
            marks[name] = True
        self.watch_seen.pop(name, None)
        self.save()
        self.refresh()

    def pinned_first(self, ordered):
        """The same order with the pinned programs moved to the top."""
        return sorted(ordered, key=lambda n: not self.marked("pinned", n))

    def online_step(self, now=None):
        """Say when a watched program starts to use the network."""
        now = time.monotonic() if now is None else now
        for name in self.store.data.get("watched_apps", {}):
            if not sum(self.flows.get(name, (0, 0))):
                continue
            if now - self.watch_seen.get(name, float("-inf")) >= SILENCE:
                self.alert("Программа вышла в сеть", name)
            self.watch_seen[name] = now

    # ----- ending a program ------------------------------------------------
    def can_end(self, name):
        return (name not in UNSTOPPABLE
                and name != os.path.basename(sys.executable).lower())

    def end_program(self, name):
        if not self.can_end(name) or not messagebox.askyesno(
                "Завершить программу", f"Принудительно закрыть все процессы "
                f"{name}?\n\nНесохранённые данные этой программы пропадут.",
                icon="warning"):
            return
        try:
            winnet.end_program(name)
        except (OSError, subprocess.SubprocessError) as error:
            messagebox.showerror("Не удалось завершить", str(error))
            return
        self.log_event(f"Завершена программа: {name}")

    # ----- the context menu ------------------------------------------------
    def add_handy_menu(self, menu, name):
        for key, on, off in (
                ("pinned", "Открепить", "Закрепить сверху"),
                ("watched_apps", "✓ Сообщать о выходе в сеть",
                 "Сообщать о выходе в сеть")):
            menu.add_command(
                label=on if self.marked(key, name) else off,
                command=lambda k=key: self.toggle_mark(k, name))
        menu.add_command(
            label="Завершить программу…",
            command=lambda: self.end_program(name),
            state="normal" if self.can_end(name) else "disabled")

    # ----- a volume typed by the user --------------------------------------
    def ask_mb(self, title, prompt, initial=None):
        """MB from "500", "1,5 ГБ" or "1 ТБ"; None if cancelled or unclear."""
        text = simpledialog.askstring(
            title, f"{prompt}\nМожно с единицей: 500, 1,5 ГБ, 1 ТБ.",
            parent=self.root,
            initialvalue="" if initial is None else str(initial))
        if text is None:
            return None
        mb = insight.parse_size(text, core.MAX_LIMIT_MB)
        if mb is None:
            messagebox.showerror(title, "Не понял объём. Примеры: 500, 2 ГБ.")
        return mb

    # ----- errors of the program itself ------------------------------------
    def report_error(self, kind, value, trace):
        """A windowed exe has no console: keep the error where it can be read."""
        path = os.path.join(os.path.dirname(self.store.path), ERRORS)
        text = "".join(traceback.format_exception(kind, value, trace))
        try:
            old = os.path.getsize(path) if os.path.exists(path) else 0
            # The same failure repeats every second: the file must not grow on.
            with open(path, "w" if old > ERRORS_LIMIT else "a",
                      encoding="utf-8", errors="replace") as f:
                f.write(f"--- {datetime.datetime.now():%d.%m.%Y %H:%M:%S}, "
                        f"{core.VERSION}\n{text}\n")
        except OSError:
            return
        if not self.error_noted:
            self.error_noted = True
            self.alert("Ошибка программы", f"Подробности записаны в {path}")
