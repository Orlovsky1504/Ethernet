"""Window tools added in 1.33; the logic is in mobile.py."""
import time
from tkinter import messagebox, ttk

import core
import mobile
import winnet


class Mobile:
    """Part of App; comes first among its bases."""

    def init_mobile(self):
        self.signal_watch = mobile.SignalWatch()
        self.open_told = set()  # networks warned about since the start

    # ----- on battery the background waits ----------------------------------
    def on_battery(self):
        try:
            return winnet.on_battery()
        except (OSError, AttributeError):
            return False

    def hold_reason(self):
        reason = super().hold_reason()
        if reason:
            return reason
        if self.store.data.get("battery_saver") and self.on_battery():
            return "Работа от батареи", "Ноутбук без зарядки"
        return None

    def toggle_battery_saver(self):
        data = self.store.data
        on = not data.get("battery_saver")
        if on and not messagebox.askyesno(
                "Экономия батареи", "Пока ноутбук работает от батареи, облака, "
                "торренты, лаунчеры и обновляторы будут на паузе, а после "
                "подключения зарядки получат сеть обратно. Открытое вручную "
                "остаётся открытым.\n\nВключить?"):
            return
        data["battery_saver"] = on
        self.log_event("Пауза фона на батарее "
                       + ("включена" if on else "выключена"))
        self.metered_retry.clear()
        if not self.hold_reason():
            self.lift_metered()
        self.metered_step()
        self.save()
        self.refresh()

    # ----- the Wi-Fi: a weak signal and no password --------------------------
    def network_found(self, name, wifi=None, gateway=None):
        super().network_found(name, wifi, gateway)
        if name:
            self.check_hotspot(name, gateway)
            self.check_signal(name, wifi)
            self.check_open(name, wifi)

    def check_signal(self, name, wifi, now=None):
        if not self.store.data.get("weak_signal_alert"):
            return
        quality = (wifi or {}).get("quality")
        now = time.monotonic() if now is None else now
        if self.signal_watch.feed(quality, now):
            self.alert("Слабый сигнал Wi-Fi", f"«{name}»: {quality}%. Подойдите "
                       "ближе к роутеру или выберите другой диапазон.")

    def check_open(self, name, wifi):
        if (not self.store.data.get("open_network_alert")
                or (wifi or {}).get("security") != mobile.OPEN
                or name in self.open_told):
            return
        self.open_told.add(name)
        self.alert("Сеть без пароля", f"«{name}» не шифрует передачу: не вводите "
                   "пароли на сайтах без https и по возможности включите VPN.")

    def check_hotspot(self, name, gateway):
        """Once for each network: it looks like a phone, shall it be metered?"""
        data = self.store.data
        told = data.setdefault("hotspot_told", [])
        if (not mobile.is_phone(gateway) or name in told
                or self.is_metered(name)):
            return
        told.append(name)
        del told[:-mobile.TOLD_KEPT]
        self.save()
        self.alert("Похоже на раздачу с телефона", f"«{name}»: чтобы фоновые "
                   "программы не тратили мобильный трафик, отметьте сеть "
                   "лимитной («Найти функцию», Ctrl+P → «лимитная»).")

    def toggle_flag(self, key, title):
        data = self.store.data
        data[key] = not data.get(key)
        if key == "weak_signal_alert":
            self.signal_watch = mobile.SignalWatch()
        else:
            self.open_told.clear()
        self.log_event(f"{title}: " + ("включено" if data[key] else "выключено"))
        self.save()

    # ----- a network over the billing period ----------------------------------
    def period_of_network(self, name):
        start = core.period_start(self.store.month()["day"])
        return start, mobile.period_used(self.store.data, name, start)

    def metered_warning(self):
        super().metered_warning()
        data, name = self.store.data, self.net_name
        mb = data.get("metered_month", {}).get(name)
        if not mb or name not in data.get("metered", {}):
            return
        start, used = self.period_of_network(name)
        if (data.get("metered_month_warned", {}).get(name) == start
                or used < mb * 1024 * 1024):
            return
        data.setdefault("metered_month_warned", {})[name] = start
        self.save()
        self.alert("Расход в лимитной сети", f"«{name}»: за расчётный период "
                   f"больше {core.human(mb * 1024 * 1024)}.")

    def set_period_warning(self, name, mb):
        """0: no warning."""
        data = self.store.data
        if mb:
            data.setdefault("metered_month", {})[name] = mb
        else:
            data.get("metered_month", {}).pop(name, None)
        data.get("metered_month_warned", {}).pop(name, None)
        self.save()

    def ask_period_warning(self, name):
        mb = self.ask_mb(
            "Порог за расчётный период", f"Предупредить, когда в сети «{name}» "
            "за расчётный период уйдёт (0 — не предупреждать):",
            self.store.data.get("metered_month", {}).get(name) or 10240)
        if mb is not None:
            self.set_period_warning(name, mb)
            self.show_networks()

    def network_row(self, table, row, name):
        super().network_row(table, row, name)
        if not self.is_metered(name):
            return
        px = self.theme.px
        mb = self.store.data.get("metered_month", {}).get(name)
        used = core.human(self.period_of_network(name)[1])
        ttk.Button(
            table,
            text=(f"Период: {used} из {core.human(mb * 1024 * 1024)}" if mb
                  else "Порог периода…"),
            command=lambda: self.ask_period_warning(name)
        ).grid(row=row, column=6, sticky="we", padx=(px(6), 0), pady=px(2))

    # ----- the networks as a table --------------------------------------------
    def export_networks(self):
        text = mobile.networks_csv(self.store.data)
        if not text:
            messagebox.showinfo("Расход по сетям", "Пока ничего не записано.")
            return
        self.save_text("Расход по сетям", ".csv",
                       f"trafficguard-networks-{core.today()}.csv",
                       "\ufeff" + text)

    def network_footer(self, box):
        super().network_footer(box)
        ttk.Button(box, text="Сохранить в CSV…",
                   command=self.export_networks).pack(
            anchor="w", pady=(self.theme.px(12), 0))

    # ----- how see-through the mini window is ---------------------------------
    def mini_alpha(self):
        return self.store.data.get("mini_alpha", 93)

    def apply_mini_alpha(self):
        if self.mini:
            self.mini.attributes("-alpha", self.mini_alpha() / 100)

    def show_mini(self):
        super().show_mini()
        self.apply_mini_alpha()

    def set_mini_alpha(self, percent):
        self.store.data["mini_alpha"] = percent
        self.apply_mini_alpha()
        self.save()

    def next_mini_alpha(self):
        steps = core.MINI_ALPHAS
        percent = steps[(steps.index(self.mini_alpha()) + 1) % len(steps)]
        self.set_mini_alpha(percent)
        messagebox.showinfo(
            "Мини-окно", f"Непрозрачность мини-окна: {percent}%.")

    # ----- menu and the search among all functions ----------------------------
    def mobile_functions(self):
        data = self.store.data

        def mark(key, title):
            return ("✓ " if data.get(key) else "") + title

        return [
            (mark("battery_saver", "На батарее — фон на паузу"),
             self.toggle_battery_saver),
            (mark("weak_signal_alert", "Предупреждать о слабом сигнале Wi-Fi"),
             lambda: self.toggle_flag(
                 "weak_signal_alert", "Предупреждение о слабом сигнале")),
            (mark("open_network_alert", "Предупреждать о сети без пароля"),
             lambda: self.toggle_flag(
                 "open_network_alert", "Предупреждение о сети без пароля")),
            ("Расход по сетям: сохранить в CSV…", self.export_networks)]

    def functions(self):
        return super().functions() + self.mobile_functions() + [
            ("Прозрачность мини-окна: сменить", self.next_mini_alpha)]

    def add_home_menu(self, menu):
        super().add_home_menu(menu)
        inner = self.submenu(menu, "Ноутбук и мобильный интернет")
        for title, command in self.mobile_functions():
            inner.add_command(
                label=title if title.startswith("✓") else "    " + title,
                command=command)
        inner.add_separator()
        for percent in core.MINI_ALPHAS:
            mark = "✓ " if percent == self.mini_alpha() else "    "
            inner.add_command(
                label=f"{mark}Мини-окно: непрозрачность {percent}%",
                command=lambda p=percent: self.set_mini_alpha(p))
