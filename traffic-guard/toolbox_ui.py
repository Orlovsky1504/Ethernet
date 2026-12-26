"""Window tools added in 1.17: a cap of the upload of one program, profiles,
quiet hours, availability of services, delay under load, devices of the local
network and what the rest of a limit is enough for."""
import datetime
import subprocess
import threading
import tkinter as tk
from tkinter import messagebox, simpledialog, ttk

import auto
import core
import daily
import speed
import toolbox
import tools
import winnet


class Toolbox:
    """Part of App; comes before AutoLimit and Priority in its bases."""

    devices_window = left_window = None

    def init_toolbox(self):
        self.devices_window = self.left_window = None
        self.device_rows = []  # [(address, mac)] of the last search

    # ----- upload cap -----------------------------------------------------
    def wanted_qos(self, rule, active):
        return toolbox.merge_caps(super().wanted_qos(rule, active),
                                  self.store.data.get("upload_caps", {}))

    def can_cap(self, name):
        return name not in core.PROTECTED and name != core.UNKNOWN

    def set_cap(self, name, kb):
        """kb: KB/s, 0 removes."""
        caps = self.store.data.setdefault("upload_caps", {})
        if kb and self.can_cap(name):
            caps[name] = kb
            self.log_event(f"Лимит отдачи {kb} КБ/с: {name}")
        elif caps.pop(name, None):
            self.log_event(f"Лимит отдачи снят: {name}")
        self.qos_retry, self.qos_failed = 0.0, False
        self.priority_step()
        self.save()

    def ask_cap(self, name=None):
        name = name or self.selected()
        if not name or not self.can_cap(name):
            return
        now = self.store.data.get("upload_caps", {}).get(name)
        text = simpledialog.askstring(
            "Ограничить отдачу", f"Не отдавать быстрее, чем (КБ/с) — {name}.\n"
            "Можно «2 МБ». Пусто или 0 — без ограничения.\n\nWindows умеет "
            "ограничивать только отдачу, не загрузку. Действует, пока "
            "TrafficGuard запущен.", parent=self.root,
            initialvalue=str(now) if now else "")
        if text is None:
            return
        kb = toolbox.parse_cap(text) if text.strip() else 0
        if kb is None:
            messagebox.showerror(
                "Ограничить отдачу", f"Не понял скорость. Нужно от "
                f"{toolbox.MIN_CAP} КБ/с, например 500 или 2 МБ.")
            return
        self.set_cap(name, kb)
        self.refresh()

    def add_cap_menu(self, menu, name):
        kb = self.store.data.get("upload_caps", {}).get(name)
        menu.add_command(
            label=f"Ограничить отдачу… (сейчас {kb} КБ/с)" if kb
            else "Ограничить отдачу…",
            command=lambda: self.ask_cap(name),
            state="normal" if self.can_cap(name) else "disabled")

    # ----- profiles ---------------------------------------------------------
    def save_profile(self, title):
        """Returns an error text or None."""
        title = " ".join(title.split())[:toolbox.PROFILE_NAME]
        if not title:
            return "Нужно название."
        profiles = self.store.data.setdefault("profiles", {})
        if title not in profiles and len(profiles) >= toolbox.PROFILE_LIMIT:
            return f"Не больше {toolbox.PROFILE_LIMIT} профилей."
        profiles[title] = toolbox.make_profile(self.store.data)
        self.log_event(f"Сохранён профиль «{title}»")
        return None

    def apply_profile(self, title):
        """Returns a list of error texts."""
        profile = self.store.data.get("profiles", {}).get(title)
        if profile is None:
            return []
        errors = self.apply_settings(
            toolbox.with_profile(self.store.data, profile))
        wanted = profile.get("auto_limit", False)
        if wanted != bool(self.store.data.get("auto_limit")):
            self.set_auto(wanted)
        self.saver_step()
        self.priority_step()
        self.log_event(f"Включён профиль «{title}»")
        self.refresh()
        return errors

    def ask_delete_profile(self, title):
        if messagebox.askyesno("Профиль", f"Удалить профиль «{title}»?"):
            self.delete_profile(title)

    def delete_profile(self, title):
        if self.store.data.get("profiles", {}).pop(title, None) is not None:
            bound = self.store.data.get("network_profiles", {})
            for network in [n for n, t in bound.items() if t == title]:
                del bound[network]
            self.log_event(f"Удалён профиль «{title}»")

    def ask_save_profile(self):
        title = simpledialog.askstring(
            "Новый профиль", "Название, например «Дом» или «Мобильный».\n"
            "Запомнятся лимиты (кроме месячного), расписания, ограничения "
            "отдачи,\nавто-распределение, экономный и тихий режимы.",
            parent=self.root)
        if title is None:
            return
        error = self.save_profile(title)
        if error:
            messagebox.showerror("Профиль", error)

    def choose_profile(self, title):
        if not messagebox.askyesno(
                "Профиль", f"Включить «{title}»?\n\nТекущие лимиты, расписания "
                "и режимы будут заменены сохранёнными в профиле."):
            return
        errors = self.apply_profile(title)
        if errors:
            messagebox.showerror("Применено не полностью", "\n".join(errors))

    def add_profile_menu(self, menu):
        inner = self.submenu(menu, "Профили")
        titles = sorted(self.store.data.get("profiles", {}))
        for title in titles:
            inner.add_command(label=title,
                              command=lambda t=title: self.choose_profile(t))
        if titles:
            inner.add_separator()
        inner.add_command(label="Сохранить текущие настройки как…",
                          command=self.ask_save_profile)
        if titles:
            self.add_network_menu(inner, titles)
            remove = self.submenu(inner, "Удалить")
            for title in titles:
                remove.add_command(
                    label=title,
                    command=lambda t=title: self.ask_delete_profile(t))

    # ----- quiet hours -----------------------------------------------------
    def quiet_now(self):
        data = self.store.data
        if data.get("quiet") or data.get("focus"):
            return True
        window = data.get("quiet_hours")
        return bool(window and tools.schedule_window(
            window, datetime.datetime.now()))

    def set_quiet_hours(self, text):
        """"23:00-07:00" or empty. False if not understood."""
        if not text.strip():
            self.store.data.pop("quiet_hours", None)
        else:
            window = tools.parse_range(text)
            if not window:
                return False
            self.store.data["quiet_hours"] = window
        self.save()
        return True

    def ask_quiet_hours(self):
        window = self.store.data.get("quiet_hours")
        text = simpledialog.askstring(
            "Тихие часы", "Когда не показывать предупреждения (они останутся в "
            "журнале)?\nНапример 23:00-07:00. Пусто — выключить.",
            parent=self.root, initialvalue=tools.range_text(window).replace(
                "–", "-") if window else "")
        if text is not None and not self.set_quiet_hours(text):
            messagebox.showerror("Тихие часы", "Не понял. Пример: 23:00-07:00")

    # ----- services and delay under load -----------------------------------
    def check_services(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.say("Проверяю популярные сервисы (TCP, порт 443)…")

        def done(results):
            for line in toolbox.service_lines(results):
                self.say(line)

        services = self.services()
        self.background(
            lambda: toolbox.check_services(auto.latency, services), done)

    def load_test(self):
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        if not messagebox.askyesno(
                "Задержка под нагрузкой", "Измерю задержку в покое и во время "
                "теста скорости.\nТрафик расходуется как при обычном тесте "
                f"скорости (до {core.human(speed.MAX_BYTES)}).\nЗапустить?"):
            return
        self.say("Измеряю задержку в покое и под нагрузкой (около 15 секунд)…")

        def done(outcome):
            idle, loaded, result = outcome
            self.speed_done(result)
            self.say(toolbox.load_verdict(idle, loaded))

        self.background(
            lambda: toolbox.under_load(auto.latency, speed.measure), done)

    # ----- devices of the local network -----------------------------------
    def show_devices(self):
        if self.devices_window and self.devices_window.winfo_exists():
            self.raise_window(self.devices_window)
            return
        px = self.theme.px
        self.devices_window, box = self.tool_window("Устройства в сети", 800, 440)
        self.devices_label = ttk.Label(
            box, style="Muted.TLabel", wraplength=px(600), justify="left")
        self.devices_label.pack(fill="x", pady=(0, px(8)))
        self.devices_label.bind("<Configure>", lambda event:
                                event.widget.config(wraplength=event.width))
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        ttk.Button(bar, text="Искать снова", command=self.find_devices).pack(
            side="left")
        ttk.Button(bar, text="Назвать…", command=self.name_device).pack(
            side="left", padx=px(8))
        ttk.Button(bar, text="Копировать", command=self.copy_devices).pack(
            side="left")
        ttk.Button(bar, text="Разбудить", command=self.wake_chosen).pack(
            side="left", padx=px(8))
        ttk.Button(bar, text="Открыть в браузере",
                   command=self.open_chosen_page).pack(side="left")
        table = self.devices_tree = ttk.Treeview(
            box, show="headings", columns=("ip", "mac", "name", "seen"),
            selectmode="browse")
        for key, title, width in (("ip", "Адрес", 130), ("mac", "MAC", 160),
                                  ("name", "Название", 170),
                                  ("seen", "Впервые замечено", 190)):
            table.heading(key, text=title, anchor="w")
            table.column(key, width=px(width))
        table.pack(fill="both", expand=True)
        table.bind("<Double-1>", lambda _: self.name_device())
        self.find_devices()

    def find_devices(self):
        if self.busy:
            self.devices_label.config(
                text="Идёт другая операция. Нажмите «Искать снова» чуть позже.")
            return
        self.devices_label.config(text="Опрашиваю адреса вашей сети…")

        def work():
            found = winnet.adapters()
            if not found:
                raise OSError("нет подключения к сети")
            adapter = min(found, key=lambda a: a["total"])
            own = adapter["ip"]
            toolbox.sweep(
                toolbox.neighbours(own),
                lambda ip: winnet.ping(own, ip, timeout=500))
            rows = toolbox.parse_arp(winnet.arp(own),
                                     own.rsplit(".", 1)[0] + ".")
            return adapter["gateway"], rows

        def failed(text):
            if self.devices_window and self.devices_window.winfo_exists():
                self.devices_label.config(text=text)

        self.background(work, self.devices_found, failed=failed)

    def devices_found(self, outcome):
        self.gateway, rows = outcome
        self.device_rows = toolbox.without_echoes(rows, self.gateway)
        if self.device_rows:
            daily.note_devices(
                self.store.data.setdefault("devices_seen", {}),
                [mac for _, mac in self.device_rows])
            self.save()
        self.fill_devices()

    def device_title(self, address, mac):
        title = self.store.data.get("devices", {}).get(mac, "")
        if address == getattr(self, "gateway", None):
            title = f"{title} (роутер)".strip()
        return title

    def fill_devices(self):
        if not (self.devices_window and self.devices_window.winfo_exists()):
            return
        table = self.devices_tree
        table.delete(*table.get_children())
        seen = self.store.data.get("devices_seen", {})
        for address, mac in self.device_rows:
            table.insert("", "end", iid=address, values=(
                address, mac, self.device_title(address, mac),
                daily.seen_text(seen.get(mac))))
        self.devices_label.config(text=(
            f"Ответили или недавно были видны: {len(self.device_rows)} (без "
            "этого компьютера). Назовите свои устройства — незнакомые будут "
            "без названия. Спящие телефоны могут не отвечать."))

    def set_device_name(self, mac, text):
        names = self.store.data.setdefault("devices", {})
        text = " ".join(text.split())[:core.NOTE_LENGTH]
        if text:
            names[mac] = text
        else:
            names.pop(mac, None)
        self.save()
        self.fill_devices()

    def name_device(self):
        if not (self.devices_window and self.devices_window.winfo_exists()):
            return
        chosen = self.devices_tree.selection()
        if not chosen:
            messagebox.showinfo("Устройства", "Сначала выберите устройство.",
                                parent=self.devices_window)
            return
        mac = dict(self.device_rows).get(chosen[0])
        if not mac:
            return
        text = simpledialog.askstring(
            "Название устройства", f"{chosen[0]}  {mac}\nПусто — убрать.",
            parent=self.devices_window,
            initialvalue=self.store.data.get("devices", {}).get(mac, ""))
        if text is not None:
            self.set_device_name(mac, text)

    def copy_devices(self):
        self.root.clipboard_clear()
        self.root.clipboard_append("\n".join(
            f"{ip}\t{mac}\t{self.device_title(ip, mac)}"
            for ip, mac in self.device_rows))

    # ----- what the rest of the limit is enough for -------------------------
    def show_left(self):
        quota = self.store.month_quota() * 1024 * 1024
        if quota:
            size = max(quota - self.store.month_used(), 0)
            title = f"Остаток месячного лимита: {core.human(size)}"
        else:
            mb = self.ask_mb("На что хватит", "Объём, МБ:", 1024)
            if mb is None:
                return
            size = mb * 1024 * 1024
            title = f"Объём: {core.human(size)}"
        if self.left_window and self.left_window.winfo_exists():
            self.left_window.destroy()
        px = self.theme.px
        self.left_window, box = self.tool_window("На что хватит", 480, 320)
        ttk.Label(box, justify="left", text="\n".join(
            [title, ""] + toolbox.lasts_for(size) + [
                "", "Оценка по типичному расходу сервисов."])).pack(anchor="w")
