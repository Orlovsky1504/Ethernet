"""Window tools added in 1.18: focus time, the reminder of the payment,
profiles by Wi-Fi network and the user's own sites."""
import time
from tkinter import messagebox, simpledialog

import core
import daily
import toolbox
import wlan

NETWORK_EVERY = 30   # seconds between two looks at the Wi-Fi network
RETRY = 60


class Daily:
    """Part of App."""

    network_checked = float("-inf")

    def init_daily(self):
        self.network_checked = float("-inf")
        self.focus_retry = {}    # name -> when to try to pause it again

    # ----- focus ------------------------------------------------------------
    def focus_minutes(self):
        return daily.focus_left(self.store.data.get("focus"), time.time())

    def start_focus(self, minutes):
        """Pause the background programs and keep warnings quiet for a while.

        The pauses end by themselves like any other.
        """
        self.end_focus()
        self.focus_retry.clear()
        self.store.data["focus"] = {
            "until": int(time.time()) + minutes * 60, "paused": {}}
        self.focus_step()
        self.log_event(f"Фокус на {minutes} мин")
        self.refresh()

    def focus_step(self):
        data = self.store.data
        focus = data.get("focus")
        if not focus:
            return
        if time.time() >= focus["until"]:
            self.end_focus()
            self.alert("Фокус закончен",
                       "Фоновые программы снова могут выходить в сеть.")
            return
        changed = False
        for name in self.background_apps():
            # Once each: a program opened by hand stays open.
            if (name in focus["paused"]
                    or time.monotonic() < self.focus_retry.get(name, 0)):
                continue
            self.start_pause_until(name, focus["until"])
            if name in data["blocked"]:
                focus["paused"][name] = focus["until"]
                changed = True
            else:
                self.focus_retry[name] = time.monotonic() + RETRY
        if changed:
            self.save()

    def end_focus(self):
        """Lift the pauses the focus has made and nobody has changed since."""
        data = self.store.data
        focus = data.pop("focus", None)
        if not focus:
            return
        for name, until in focus["paused"].items():
            if data.get("pause", {}).get(name) == until:
                if self.unblock(name):
                    # Over now: check_pauses tries again at once.
                    data["pause"][name] = int(time.time())
        self.save()

    def stop_focus(self):
        self.end_focus()
        self.log_event("Фокус остановлен")
        self.refresh()

    def add_focus_menu(self, menu):
        left = self.focus_minutes()
        if left:
            menu.add_command(label=f"✓ Закончить фокус (ещё {left} мин)",
                             command=self.stop_focus)
            return
        inner = self.submenu(menu, "Фокус: фон на паузу, без уведомлений")
        for minutes in daily.FOCUS_TIMES:
            inner.add_command(label=f"На {minutes} минут",
                              command=lambda m=minutes: self.start_focus(m))

    # ----- reminder of the payment ------------------------------------------
    def payment_step(self):
        data = self.store.data
        rule = data.get("pay")
        # Not marked while quiet: the reminder must not be lost in the journal.
        if (not rule or data.get("pay_reminded") == core.today()
                or self.quiet_now()):
            return
        text = daily.payment_notice(rule)
        if text:
            data["pay_reminded"] = core.today()
            self.save()
            self.alert("Оплата интернета", text)

    def set_payment(self, text):
        """Empty removes. False if not understood."""
        data = self.store.data
        if (text or "").strip() in ("", "0"):
            data.pop("pay", None)
        else:
            rule = daily.parse_payment(text)
            if not rule:
                return False
            data["pay"] = rule
        data.pop("pay_reminded", None)
        self.save()
        return True

    def ask_payment(self):
        rule = self.store.data.get("pay")
        text = simpledialog.askstring(
            "Оплата интернета", "Какого числа платить и, если хотите, "
            "пометка.\nНапример: 15 600 ₽ Ростелеком. Напомню за 2 дня.\n"
            "Пусто — не напоминать.", parent=self.root,
            initialvalue=f"{rule['day']} {rule['text']}".strip()
            if rule else "")
        if text is not None and not self.set_payment(text):
            messagebox.showerror(
                "Оплата интернета", "Сначала число от 1 до 31, например 15.")

    # ----- profiles by Wi-Fi network ------------------------------------------
    def current_network(self):
        """The name of the connected Wi-Fi network, or None."""
        try:
            found = wlan.wifi()
        except (OSError, AttributeError):
            return None  # no access or not Windows
        return next((info["ssid"] for info in found.values()
                     if info.get("ssid")), None)

    def network_step(self, now=None):
        """Switch the profile when the PC joins another bound network."""
        data = self.store.data
        bound = data.get("network_profiles")
        now = time.monotonic() if now is None else now
        if not bound or now - self.network_checked < NETWORK_EVERY:
            return
        self.network_checked = now
        network = self.current_network()
        # A lost signal is not another network.
        if not network or network == data.get("network_last"):
            return
        data["network_last"] = network
        self.save()
        title = bound.get(network)
        if title not in data.get("profiles", {}):
            return
        errors = self.apply_profile(title)
        self.alert("Профиль по сети", f"Сеть «{network}»: включён профиль "
                   f"«{title}»." + "".join(f"\n{e}" for e in errors))

    def bind_network(self, title):
        """title None: the current network switches nothing any more."""
        network = self.current_network()
        if not network:
            messagebox.showinfo(
                "Профиль по сети", "Сеть Wi-Fi не определена. Подключитесь по "
                "Wi-Fi; в Windows 11 также нужен доступ к расположению.")
            return
        data = self.store.data
        bound = data.setdefault("network_profiles", {})
        if title:
            bound[network] = title
            # The current settings stay until the network is joined again.
            data["network_last"] = network
            self.log_event(f"Сеть «{network}» → профиль «{title}»")
            messagebox.showinfo(
                "Профиль по сети", f"При подключении к «{network}» будет "
                f"включаться «{title}».")
        elif bound.pop(network, None):
            self.log_event(f"Сеть «{network}» больше не меняет профиль")
        self.save()

    def add_network_menu(self, menu, titles):
        inner = self.submenu(menu, "Включать при этой сети Wi-Fi")
        for title in titles:
            inner.add_command(label=title,
                              command=lambda t=title: self.bind_network(t))
        inner.add_separator()
        inner.add_command(label="Ничего не переключать",
                          command=lambda: self.bind_network(None))

    # ----- own sites --------------------------------------------------------
    def services(self):
        return toolbox.SERVICES + tuple(
            (host, host) for host in [
                h for h in self.store.data.get("sites", [])
                if daily.is_site(h)][:daily.MAX_SITES])

    def set_sites(self, text):
        """False if a name is not understood or there are too many."""
        found = daily.parse_sites(text)
        if found is None:
            return False
        if found:
            self.store.data["sites"] = found
        else:
            self.store.data.pop("sites", None)
        self.save()
        return True

    def ask_sites(self):
        text = simpledialog.askstring(
            "Свои сайты", f"Что ещё проверять вместе с популярными сервисами? "
            f"До {daily.MAX_SITES} адресов через запятую,\nнапример "
            "gosuslugi.ru, mail.example.com. Пусто — только популярные.",
            parent=self.root,
            initialvalue=", ".join(self.store.data.get("sites", [])))
        if text is None:
            return
        if not self.set_sites(text):
            messagebox.showerror(
                "Свои сайты", f"Нужны имена вида example.com, не больше "
                f"{daily.MAX_SITES}.")
            return
        self.say(f"Своих сайтов в проверке: "
                 f"{len(self.store.data.get('sites', []))}.")
