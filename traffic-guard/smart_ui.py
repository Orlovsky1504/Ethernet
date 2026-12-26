"""Window tools added in 1.20: the search among all functions, the warning
about unusual use and the watch for new devices in the network."""
import threading
import time
import tkinter as tk
from tkinter import messagebox, ttk

import care
import core
import daily
import helpers
import smart
import toolbox
import winnet

UNUSUAL_EVERY = 60     # seconds between two looks at the day
DEVICES_EVERY = 600    # seconds between two looks at the network
DEVICE_PINGS = 4


class Smart:
    """Part of App."""

    palette_window = None
    unusual_checked = device_checked = float("-inf")
    device_scanning = False

    def init_smart(self):
        self.palette_window = None
        self.unusual_checked = self.device_checked = float("-inf")
        self.device_scanning = False

    # ----- unusual use ------------------------------------------------------
    def unusual_step(self, now=None):
        """Once a day for each program that takes far more than it usually
        does."""
        data = self.store.data
        now = time.monotonic() if now is None else now
        if (not data.get("unusual_alert")
                or now - self.unusual_checked < UNUSUAL_EVERY):
            return
        self.unusual_checked = now
        today = core.today()
        done = {n: d for n, d in data.get("unusual_done", {}).items()
                if d == today}
        news = [item for item in smart.unusual(self.store)
                if item[0] not in done]
        if not news:
            return
        done.update((item[0], today) for item in news)
        data["unusual_done"] = done
        self.save()
        self.alert("Необычный расход", "\n".join(
            f"{name}: сегодня {core.human(size)}, обычно за день "
            f"{core.human(usual)}." for name, size, usual in news[:5]))

    def toggle_unusual(self):
        data = self.store.data
        data["unusual_alert"] = not data.get("unusual_alert")
        data.pop("unusual_done", None)
        self.unusual_checked = float("-inf")
        self.save()

    def pace_line(self):
        text = smart.pace_text(smart.usual_by_now(self.store))
        if not text:
            return ""
        return f"{text}, к концу дня около {core.human(care.day_end(self.store))}"

    # ----- new devices in the network ---------------------------------------
    def scan_network(self):
        """(gateway, [(address, mac)]). Slow: for a thread."""
        found = winnet.adapters()
        if not found:
            raise OSError("нет подключения к сети")
        adapter = min(found, key=lambda a: a["total"])
        own = adapter["ip"]
        toolbox.sweep(toolbox.neighbours(own),
                      lambda ip: winnet.ping(own, ip, timeout=500))
        rows = toolbox.parse_arp(winnet.arp(own),
                                 own.rsplit(".", 1)[0] + ".")
        return adapter["gateway"], rows

    def device_step(self, now=None):
        now = time.monotonic() if now is None else now
        if (not self.store.data.get("device_watch") or self.device_scanning
                or now - self.device_checked < DEVICES_EVERY):
            return
        self.device_checked, self.device_scanning = now, True

        # Not self.background(): the buttons of the window must stay usable.
        def work():
            try:
                found = self.scan_network()
            except Exception:  # no network is no news; tried again later
                found = None
            self.jobs.put(lambda: self.device_watch_done(found))

        threading.Thread(target=work, daemon=True).start()

    def device_watch_done(self, found):
        self.device_scanning = False
        data = self.store.data
        if not found or not data.get("device_watch"):
            return
        gateway, rows = found
        rows = toolbox.without_echoes(rows, gateway)
        seen = data.setdefault("devices_seen", {})
        # A network with an unknown router is another network (a café, a
        # hotel): everything there is new and none of it is news.
        known = dict(rows).get(gateway) in seen
        new = [(address, mac) for address, mac in rows if mac not in seen]
        if not new:
            return
        daily.note_devices(seen, [mac for _, mac in rows])
        self.save()
        self.gateway, self.device_rows = gateway, rows
        self.fill_devices()
        if known:
            names = data.get("devices", {})
            self.alert("Новое устройство в сети", "\n".join(
                f"{address}  {mac}  {names.get(mac, '')}".rstrip()
                for address, mac in new[:5])
                + (f"\n… и ещё {len(new) - 5}" if len(new) > 5 else ""))

    def toggle_device_watch(self):
        data = self.store.data
        data["device_watch"] = not data.get("device_watch")
        self.device_checked = float("-inf")
        self.save()
        if data["device_watch"]:
            messagebox.showinfo(
                "Новые устройства", "Раз в 10 минут TrafficGuard будет "
                "опрашивать адреса вашей сети (ping) и сообщит, если появится "
                "незнакомое устройство.\nПервый просмотр только запоминает "
                "то, что уже подключено.")

    def ping_chosen(self):
        found = self.chosen_device()
        if not found:
            return
        address = found[0]
        if self.busy:
            self.devices_label.config(
                text="Идёт другая операция. Повторите чуть позже.")
            return
        self.devices_label.config(text=f"Пинг {address}…")

        def show(text):
            if self.devices_window and self.devices_window.winfo_exists():
                self.devices_label.config(text=text)

        def work():
            adapters = winnet.adapters()
            if not adapters:
                raise OSError("нет подключения к сети")
            own = min(adapters, key=lambda a: a["total"])["ip"]
            return [winnet.ping(own, address) for _ in range(DEVICE_PINGS)]

        def done(times):
            good = [t for t in times if t is not None]
            show(f"{address}: отвечает {len(good)} из {len(times)}, в среднем "
                 f"{sum(good) / len(good):.0f} мс." if good else
                 f"{address} не отвечает на ping (многие телефоны и "
                 "компьютеры его не принимают).")

        self.background(work, done, failed=show)

    # ----- search among all functions ---------------------------------------
    def functions(self):
        """[(title, action)] of everything the window can do."""
        data = self.store.data

        def mark(key, title):
            return ("✓ " if data.get(key) else "") + title

        def route(command):
            """Its results appear in the log of the connection page."""
            def run():
                self.show_page("route")
                command()
            return run

        found = [
            ("Страница: Трафик", lambda: self.show_page("traffic")),
            ("Страница: История", lambda: self.show_page("history")),
            ("Страница: Подключение", lambda: self.show_page("route")),
            ("Журнал событий", self.show_journal),
            ("Мои правила: блокировки, лимиты, расписания", self.show_rules),
            ("Расчётный период и пакеты", self.show_budget),
            ("Замер расхода", self.show_meter),
            ("Мини-окно", self.show_mini),
            ("Добавить программу из файла", self.ask_program),
            ("Освободить канал: фон на паузу", self.free_channel),
            ("Снять все паузы", self.lift_pauses),
            ("Разблокировать всё", self.unblock_all),
            (mark("auto_limit", "Авто-распределение канала"),
             self.toggle_auto),
            ("Лимит на день (общий)", self.total_limit),
            ("Лимит на месяц, тариф трафика", self.month_limit),
            ("Цена за гигабайт", self.ask_price),
            (mark("saver", "Экономный режим"), self.toggle_saver),
            (mark("unusual_alert", "Предупреждать о необычном расходе"),
             self.toggle_unusual),
            (mark("device_watch", "Сообщать о новых устройствах в сети"),
             self.toggle_device_watch),
            (mark("upload_alert", "Предупреждать о большой отдаче"),
             self.toggle_upload_alert),
            (mark("download_alert", "Предупреждать о большой загрузке"),
             self.toggle_download_alert),
            (mark("notify_new", "Сообщать о новых программах"),
             self.toggle_notify),
            (mark("quiet", "Тихий режим"), self.toggle_quiet),
            ("Тихие часы", self.ask_quiet_hours),
            ("Напоминания о расходе каждые…", self.ask_milestone),
            ("Напомнить об оплате интернета", self.ask_payment),
            ("Итоги прошлой недели", self.show_week),
            ("Рекорды", self.show_records),
            ("Расход по дням недели", self.show_weekdays),
            ("Расход по категориям", self.show_kinds),
            ("Календарь трафика", self.show_calendar),
            ("Итоги по месяцам", self.show_months),
            ("Что выросло за неделю", self.show_growth),
            ("Экспорт истории в CSV", self.export),
            ("Отчёт о трафике (HTML)", self.export_report),
            ("Сводка за сегодня в буфер обмена", self.copy_summary),
            ("Сохранить настройки в файл", self.export_settings),
            ("Загрузить настройки из файла", self.import_settings),
            ("Сменить тему: светлая или тёмная", self.toggle_theme),
            (mark("compact", "Компактный вид"), self.toggle_compact),
            (mark("on_top", "Окно поверх остальных"), self.toggle_on_top),
            ("Открыть папку данных", self.open_data_folder),
            ("Проверить обновления", self.check_update),
            ("Горячие клавиши", self.show_help),
        ]
        found += [(title, route(command)) for title, command in (
            ("Тест скорости", self.speed_test),
            ("Тест отдачи", self.upload_test),
            ("История замеров скорости", self.show_speed_tests),
            ("Сколько качать: время загрузки", self.calculator),
            ("Мой внешний IP-адрес", self.my_address),
            ("Скорость по тарифу", self.ask_tariff),
            ("График замеров", self.show_speed_graph),
            ("Отчёт для провайдера", self.show_provider_report),
            ("Связь с роутером, Wi-Fi", self.check_link),
            ("Почему нет интернета?", self.diagnose),
            ("Пинг сервера", self.ping_server),
            ("Проверить порт", self.check_port),
            ("Проверить сайт и сертификат", self.check_site),
            ("Маршрут до сервера", self.trace_route),
            ("Ждать сервер", self.toggle_waiting),
            ("Выбрать лучшее подключение", self.check_routes),
            ("Подобрать MTU", self.check_mtu),
            ("Вернуть настройки адаптеров", self.restore),
            ("Следить за связью", self.toggle_watch),
            ("Журнал обрывов", self.show_outages),
            ("Монитор пинга", self.show_ping),
            ("Кто сейчас в сети: соединения", self.show_online),
            ("Устройства в сети", self.show_devices),
            ("Сервисы доступны?", self.check_services),
            ("Пинг под нагрузкой", self.load_test),
            ("Свои сайты для проверки", self.ask_sites),
            ("Страница роутера", self.open_router),
            ("Разбудить компьютер (Wake-on-LAN)", self.ask_wake))]
        if self.focus_minutes():
            found.append(("Закончить фокус", self.stop_focus))
        else:
            found += [(f"Фокус на {m} минут", lambda m=m: self.start_focus(m))
                      for m in daily.FOCUS_TIMES]
        found += self.more_functions()
        found += [(f"Программа: {name}", lambda n=name: self.reveal(n))
                  for name in sorted(self.store.names() | set(self.paths))]
        return found

    def show_palette(self):
        if self.palette_window and self.palette_window.winfo_exists():
            self.palette_window.destroy()
        px, c = self.theme.px, self.theme.c
        window, box = self.tool_window("Все функции", 560, 460)
        self.palette_window = window
        ttk.Label(box, style="Muted.TLabel", text=(
            "Начните печатать. Enter — выполнить, Esc — закрыть.")).pack(
                anchor="w", pady=(0, px(8)))
        self.palette_query = tk.StringVar(master=self.root)
        entry = self.palette_entry = ttk.Entry(
            box, textvariable=self.palette_query)
        entry.pack(fill="x", pady=(0, px(8)))
        self.palette_list = tk.Listbox(
            box, font=self.theme.font(), background=c["card"],
            foreground=c["text"], selectbackground=c["select"],
            selectforeground=c["text"], relief="flat", highlightthickness=0,
            activestyle="none", exportselection=False)
        self.palette_list.pack(fill="both", expand=True)
        self.palette_all = self.functions()
        self.palette_query.trace_add("write", lambda *_: self.fill_palette())
        entry.bind("<Down>", lambda _: self.move_palette(1))
        entry.bind("<Up>", lambda _: self.move_palette(-1))
        entry.bind("<Return>", lambda _: self.run_palette())
        self.palette_list.bind("<Return>", lambda _: self.run_palette())
        self.palette_list.bind("<Double-1>", lambda _: self.run_palette())
        self.fill_palette()
        entry.focus_set()

    def fill_palette(self):
        titles = [title for title, _ in self.palette_all]
        self.palette_found = helpers.recent_first(
            titles, smart.search(titles, self.palette_query.get()),
            self.store.data.get("recent", []))
        self.palette_list.delete(0, "end")
        for index in self.palette_found:
            self.palette_list.insert("end", titles[index])
        if self.palette_found:
            self.palette_list.selection_set(0)

    def move_palette(self, step):
        if self.palette_found:
            chosen = self.palette_list.curselection()
            at = (chosen[0] + step if chosen else 0) % len(self.palette_found)
            self.palette_list.selection_clear(0, "end")
            self.palette_list.selection_set(at)
            self.palette_list.see(at)
        return "break"

    def run_palette(self):
        chosen = self.palette_list.curselection()
        if not chosen:
            return
        title, action = self.palette_all[self.palette_found[chosen[0]]]
        self.store.data["recent"] = helpers.remember(
            self.store.data.get("recent", []), title)
        self.save()
        self.palette_window.destroy()
        self.palette_window = None
        self.root.focus_set()
        action()
