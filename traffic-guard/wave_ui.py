"""Window tools added in 1.47; the logic is in wave.py."""
import datetime
import os
import sys
import threading
import time
import urllib.request
from tkinter import messagebox

import core
import insight
import tools
import wave
import winnet
from polish import TRACE

AWAKE = "Не давать компьютеру уснуть, пока идёт загрузка"
ADDRESS = "Сообщать о смене внешнего IP-адреса"
QUOTA = "Остановить программу после объёма"
END = "Закрыть программу"
MONTHS = "Этот месяц против прошлого на то же число"
RETRY = 60  # seconds before a failed pause is tried again


def fetch_address():
    """The external address as text; OSError if it cannot be learnt."""
    request = urllib.request.Request(TRACE, headers={
        "User-Agent": f"TrafficGuard/{core.VERSION}"})
    with urllib.request.urlopen(request, timeout=10) as reply:
        found = insight.parse_trace(reply.read(4096).decode("utf-8", "replace"))
    if not found:
        raise OSError("сервер не сообщил адрес")
    return found[0]


class Wave:
    """Part of App; comes first among its bases."""

    def init_wave(self):
        self.awake = wave.Awake()
        self.awake_set = False    # what Windows has been told
        self.address_next = 0.0
        self.address_asking = False
        self.quota_retry = {}     # name -> when to try the pause again

    def wave_step(self, elapsed):
        flows = self.own_flows()
        self.awake_step(flows, elapsed)
        self.quota_step(flows)
        self.address_step()

    # ----- stay awake while something is downloaded --------------------------
    def awake_step(self, flows, elapsed):
        wanted = (self.store.data.get("keep_awake", False) and self.awake.feed(
            sum(map(sum, flows.values())), elapsed))
        self.hold_awake(wanted)

    def hold_awake(self, wanted):
        if wanted == self.awake_set:
            return
        try:
            winnet.keep_awake(wanted)
        except (OSError, AttributeError):
            return  # tried again with the next step
        self.awake_set = wanted

    def toggle_awake(self):
        data = self.store.data
        data["keep_awake"] = not data.get("keep_awake")
        if not data["keep_awake"]:
            self.awake = wave.Awake()
            self.hold_awake(False)
        self.log_event(f"{AWAKE}: "
                       + ("включено" if data["keep_awake"] else "выключено"))
        messagebox.showinfo(AWAKE, (
            "Включено. Пока скорость держится выше 100 КБ/с, компьютер не "
            "уснёт; через 2 минуты тишины сон снова разрешён. Экран гаснет как "
            "обычно." if data["keep_awake"]
            else "Выключено: компьютер засыпает как обычно."))

    # ----- a volume after which a program is paused --------------------------
    def can_stop_after(self, name):
        return name not in core.PROTECTED and name != core.UNKNOWN

    def set_quota(self, name, mb):
        """mb 0 removes the rule."""
        quotas = self.store.data.setdefault("quotas", {})
        self.quota_retry.pop(name, None)
        if mb > 0:
            size = mb * 1024 * 1024
            quotas[name] = [size, size]
            self.log_event(f"{name}: пауза после ещё {core.limit_size(mb)}")
        elif quotas.pop(name, None):
            self.log_event(f"{name}: остановка по объёму убрана")
        self.save()

    def ask_quota(self, name=None):
        name = name or self.selected()
        if not name:
            return
        if not self.can_stop_after(name):
            messagebox.showinfo(QUOTA, f"Для «{name}» это недоступно.")
            return
        item = self.store.data.get("quotas", {}).get(name)
        left = f"\nСейчас осталось {core.human(item[1])}." if item else ""
        mb = self.ask_mb(
            QUOTA, f"Сколько ещё может скачать и отдать {name}, МБ? Потом "
            f"пауза до конца дня (0 — убрать).{left}")
        if mb is not None:
            self.set_quota(name, mb)

    def quota_step(self, flows):
        data = self.store.data
        quotas = data.get("quotas")
        if not quotas:
            return
        for name in wave.spend(quotas, flows):
            if time.monotonic() < self.quota_retry.get(name, 0):
                continue
            # A block that stays anyway leaves nothing to do.
            closed = (name in data["blocked"] and not self.held(name)
                      and name not in data.get("pause", {}))
            if not closed:
                midnight = int(time.time()) + 60 * tools.minutes_to_midnight(
                    datetime.datetime.now())
                error = self.start_pause_until(name, max(
                    midnight, data.get("pause", {}).get(name, 0)))
                if name not in data["blocked"]:
                    if name not in self.quota_retry:  # told once
                        self.alert(QUOTA, f"{name}: объём израсходован, но "
                                   f"поставить паузу не удалось. {error or ''}")
                    self.quota_retry[name] = time.monotonic() + RETRY
                    continue
                self.alert(QUOTA, f"{name}: заданный объём израсходован, "
                           "пауза до конца дня.")
            del quotas[name]
            self.quota_retry.pop(name, None)
            self.save()

    # ----- close a running program -------------------------------------------
    def why_not_end(self, name, paths):
        """A reason not to close it, or None."""
        windows = os.path.normcase(os.environ.get("SystemRoot",
                                                  r"C:\Windows")) + os.sep
        if (name in core.PROTECTED or name == core.UNKNOWN
                or any(os.path.normcase(p).startswith(windows) for p in paths)):
            return f"«{name}» — часть Windows, закрывать её нельзя."
        own = os.path.normcase(sys.executable)
        if any(os.path.normcase(p) == own for p in paths):
            return "Это сама TrafficGuard: для выхода есть кнопка в меню."
        if not paths:
            return f"Путь к {name} неизвестен."
        return None

    def end_selected(self, name=None):
        name = name or self.selected()
        if not name:
            return
        paths = self.known_paths(name)
        reason = self.why_not_end(name, paths)
        if reason:
            messagebox.showinfo(END, reason)
            return
        if not messagebox.askyesno(END, (
                f"Закрыть {name} принудительно?\n\nНесохранённые данные этой "
                "программы пропадут. Доступ в сеть не меняется: программу "
                "можно запустить снова."), icon="warning", default="no"):
            return
        try:
            closed, failed = winnet.end_program(paths)
        except (OSError, AttributeError) as error:
            messagebox.showerror(END, str(error))
            return
        if closed:
            self.log_event(f"Программа закрыта: {name}")
        if failed:
            messagebox.showerror(END, f"Не удалось закрыть процессов: {failed}.")
        elif not closed:
            messagebox.showinfo(END, f"{name} сейчас не запущена.")

    # ----- the external address ----------------------------------------------
    def address_step(self):
        if (not self.store.data.get("ip_watch") or self.address_asking
                or time.monotonic() < self.address_next):
            return
        self.address_asking = True
        self.address_next = time.monotonic() + wave.IP_EVERY

        def work():  # not self.background: that one is for one thing at a time
            try:
                found = fetch_address()
            except Exception:  # offline: asked again later
                found = None
            self.jobs.put(lambda: self.address_found(found))

        threading.Thread(target=work, daemon=True).start()

    def address_found(self, address):
        self.address_asking = False
        data = self.store.data
        if not address or not data.get("ip_watch"):
            return
        known = dict(data.get("ip_last", {}))
        old = wave.address_change(known, address)
        if known == data.get("ip_last"):
            return
        data["ip_last"] = known
        self.save()
        if old:
            self.alert("Внешний IP-адрес сменился", f"Был {old}, стал "
                       f"{address}. Проверьте VPN и доступ к вашему компьютеру "
                       "извне, если вы ими пользуетесь.")

    def toggle_address_watch(self):
        data = self.store.data
        data["ip_watch"] = not data.get("ip_watch")
        data.pop("ip_last", None)
        self.address_next = 0.0
        self.log_event(f"{ADDRESS}: "
                       + ("включено" if data["ip_watch"] else "выключено"))
        messagebox.showinfo(ADDRESS, (
            "Включено. Раз в 5 минут адрес спрашивается у Cloudflare "
            "(speed.cloudflare.com); о смене придёт уведомление."
            if data["ip_watch"] else "Выключено: адрес больше не "
            "спрашивается."))

    # ----- this month against the previous one --------------------------------
    def show_month_compare(self):
        self.text_window(MONTHS, wave.month_lines(self.store.data))

    # ----- menus, the search among all functions, exit -----------------------
    def wave_functions(self):
        data = self.store.data

        def mark(key, title):
            return ("✓ " if data.get(key) else "") + title

        return [
            (mark("keep_awake", AWAKE), self.toggle_awake),
            (mark("ip_watch", ADDRESS), self.toggle_address_watch),
            (MONTHS, self.show_month_compare),
            (f"{QUOTA}: выбранную…", self.ask_quota),
            (f"{END}: выбранную…", self.end_selected),
            # Listed under "what is switched on" too.
            *((f"✓ {QUOTA}: {name}, осталось {core.human(left)}",
               lambda n=name: self.ask_quota(n))
              for name, (_, left) in sorted(data.get("quotas", {}).items()))]

    def functions(self):
        return super().functions() + self.wave_functions()

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Загрузки, программы и адрес")
        for title, command in self.wave_functions():
            inner.add_command(label=title, command=command)

    def add_allow_menu(self, menu, name):
        """The menu of a program in the table."""
        super().add_allow_menu(menu, name)
        if not self.can_stop_after(name):
            return
        item = self.store.data.get("quotas", {}).get(name)
        menu.add_command(
            label=(f"✓ Пауза после объёма: осталось {core.human(item[1])}…"
                   if item else "Пауза после ещё N МБ…"),
            command=lambda: self.ask_quota(name))
        menu.add_command(label="Закрыть программу…",
                         command=lambda: self.end_selected(name))

    def close(self):
        super().close()
        try:
            closed = not self.root.winfo_exists()
        except Exception:  # the window is gone
            closed = True
        if closed:  # not when the user chose to stay
            self.hold_awake(False)
