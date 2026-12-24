"""TrafficGuard: desktop traffic monitor and connection optimizer."""
import ctypes
import os
import queue
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, simpledialog, ttk

import core
import winnet
from etw import TrafficMonitor

TARGETS = ("1.1.1.1", "8.8.8.8", "77.88.8.8")
DATA = os.path.join(os.environ.get("APPDATA", "."), "TrafficGuard", "state.json")


class App:
    def __init__(self, root, data_path=DATA):
        self.root = root
        self.store = core.Store(data_path)
        self.retry_unblock = 0.0
        self.pids = {}           # pid -> (name, time of lookup)
        self.paths = self.store.data.setdefault("paths", {})  # name -> exe paths
        self.speed = {}
        self.jobs = queue.Queue()
        self.busy = False
        self.last = self.saved = time.monotonic()
        self.monitor = TrafficMonitor()

        root.title(f"TrafficGuard {core.VERSION}")
        root.geometry("900x560")
        tabs = ttk.Notebook(root)
        tabs.pack(fill="both", expand=True)
        self.build_traffic(tabs)
        self.build_route(tabs)

        try:
            self.monitor.start()
        except OSError as error:
            messagebox.showerror("Мониторинг не запущен", str(error))
        if self.store.damaged_copy:
            messagebox.showwarning(
                "Файл данных повреждён", "Статистика начата заново. Копия старого "
                f"файла: {self.store.damaged_copy}\nПроверьте правила TrafficGuard_* "
                "в брандмауэре Windows.")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.tick()

    # ----- traffic tab -------------------------------------------------
    def build_traffic(self, tabs):
        frame = ttk.Frame(tabs, padding=8)
        tabs.add(frame, text="Трафик")
        self.summary = ttk.Label(frame, font=("Segoe UI", 11, "bold"))
        self.summary.pack(anchor="w", pady=(0, 6))

        columns = (("app", "Программа", 190), ("speed", "Сейчас", 90),
                   ("down", "Скачано", 90), ("up", "Отдано", 90),
                   ("limit", "Лимит/день", 90), ("note", "Примечание", 280))
        self.tree = ttk.Treeview(frame, show="headings",
                                 columns=[c[0] for c in columns])
        for key, title, width in columns:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width)
        self.tree.tag_configure("blocked", foreground="#b00020")
        self.tree.pack(fill="both", expand=True)

        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=(8, 0))
        for text, command in (("Заблокировать", self.block_selected),
                              ("Разблокировать", self.unblock_selected),
                              ("Лимит…", self.limit_selected),
                              ("Отключить раздачу обновлений Windows", self.p2p),
                              ("Экспорт в CSV…", self.export)):
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=(0, 6))

    def name_of(self, pid):
        cached = self.pids.get(pid)
        now = time.monotonic()
        if cached and now - cached[1] < 10:  # PIDs are reused by Windows
            return cached[0]
        path = winnet.process_path(pid)
        if path:
            name = os.path.basename(path).lower()
            known = self.paths.setdefault(name, [])
            if path not in known:
                known.append(path)
                del known[:-5]
        elif pid == 4:
            name = "system"
        else:
            name = cached[0] if cached else "неизвестные (завершённые)"
        self.pids[pid] = (name, now)
        return name

    def tick(self):
        try:
            now = time.monotonic()
            elapsed = max(now - self.last, 0.1)
            self.last = now
            current = {}
            for pid, (sent, received) in self.monitor.drain().items():
                name = self.name_of(pid)
                self.store.add(name, sent, received)
                current[name] = current.get(name, 0) + sent + received
            self.speed = {k: v / elapsed for k, v in current.items()}
            self.refresh()
            self.check_limits()
            if now - self.saved > 30:
                self.save()
            while not self.jobs.empty():
                self.root.after(0, self.jobs.get())
        finally:  # one failure must not stop the accounting for good
            self.root.after(1000, self.tick)

    def refresh(self):
        usage = self.store.usage()
        names = self.store.names()
        ordered = sorted(names, key=lambda n: -sum(usage.get(n, (0, 0))))
        for position, name in enumerate(ordered):
            sent, received = usage.get(name, (0, 0))
            rule = self.store.data["limits"].get(name)
            blocked = name in self.store.data["blocked"]
            note = "ЗАБЛОКИРОВАНО" if blocked else core.HINTS.get(name, "")
            if not note and sent > 50 * 1024 * 1024 and sent > 2 * received:
                note = "Много отдаёт — проверьте, нужно ли"
            values = (name, core.human(self.speed.get(name, 0)) + "/с",
                      core.human(received), core.human(sent),
                      f"{rule['mb']} МБ" if rule else "", note)
            tags = ("blocked",) if blocked else ()
            if self.tree.exists(name):
                self.tree.item(name, values=values, tags=tags)
            else:
                self.tree.insert("", "end", iid=name, values=values, tags=tags)
            self.tree.move(name, "", position)
        for item in self.tree.get_children():
            if item not in names:
                self.tree.delete(item)
        total = sum(sum(v) for v in usage.values())
        self.summary.config(
            text=f"Сегодня: {core.human(total)}    Сейчас: "
                 f"{core.human(sum(self.speed.values()))}/с"
                 + ("" if self.monitor.alive() else "    ⚠ МОНИТОРИНГ НЕ РАБОТАЕТ"))

    def selected(self):
        choice = self.tree.selection()
        if not choice:
            messagebox.showinfo("TrafficGuard", "Сначала выберите программу в списке.")
            return None
        return choice[0]

    def known_paths(self, name):
        return [p for p in self.paths.get(name, []) if os.path.exists(p)]

    def block(self, name):
        """Block every known copy of the program. Returns an error text or None."""
        if name in core.PROTECTED:
            return f"{name} нельзя блокировать: пропадёт сеть или перестанет работать Windows."
        paths = self.known_paths(name)
        if not paths:
            return f"Путь к {name} неизвестен. Дождитесь, пока программа выйдет в сеть."
        saved = self.store.data["blocked"].setdefault(name, [])
        error_text = None
        try:
            for path in paths:
                winnet.block(path)
                if path not in saved:
                    saved.append(path)
        except (OSError, subprocess.SubprocessError) as error:
            error_text = str(error)
            if not saved:
                del self.store.data["blocked"][name]
        self.save()
        return error_text

    def unblock(self, name):
        """Remove the rules. Paths whose rule remains stay listed as blocked."""
        remaining, error_text = [], None
        for path in self.store.data["blocked"].get(name, []):
            try:
                winnet.unblock(path)
            except (OSError, subprocess.SubprocessError) as error:
                remaining.append(path)
                error_text = str(error)
        if remaining:
            self.store.data["blocked"][name] = remaining
        else:
            self.store.data["blocked"].pop(name, None)
            self.store.data.get("auto_blocked", {}).pop(name, None)
        self.save()
        return error_text

    def block_selected(self):
        name = self.selected()
        if not name:
            return
        paths = "\n".join(self.known_paths(name))
        if messagebox.askyesno("Блокировка", f"Закрыть доступ в сеть для {name}?\n\n{paths}"):
            self.store.data.get("auto_blocked", {}).pop(name, None)
            error = self.block(name)
            if error:
                messagebox.showerror("Не удалось заблокировать", error)

    def unblock_selected(self):
        name = self.selected()
        if name:
            error = self.unblock(name)
            if error:
                messagebox.showerror("Не удалось разблокировать", error)

    def limit_selected(self):
        name = self.selected()
        if not name:
            return
        mb = simpledialog.askinteger(
            "Дневной лимит", f"Лимит для {name}, МБ в день (0 — убрать):",
            minvalue=0, parent=self.root)
        if mb is None:
            return
        auto = mb > 0 and name not in core.PROTECTED and messagebox.askyesno(
            "Лимит", "Блокировать автоматически при превышении?\n"
            "(«Нет» — только предупредить)")
        self.store.set_limit(name, mb, auto)
        # A block made by the old limit is lifted if the new one allows traffic.
        if name in self.store.data.get("auto_blocked", {}) and not (
                auto and self.store.limit_reached(name)):
            error = self.unblock(name)
            if error:
                messagebox.showerror("Не удалось разблокировать", error)
        self.save()

    def export(self):
        path = filedialog.asksaveasfilename(
            parent=self.root, defaultextension=".csv", filetypes=[("CSV", "*.csv")],
            initialfile=f"trafficguard-{core.today()}.csv")
        if path:
            try:
                self.store.export_csv(path)
            except OSError as error:
                messagebox.showerror("Не удалось сохранить", str(error))

    def check_limits(self):
        auto = self.store.data.setdefault("auto_blocked", {})
        if time.monotonic() >= self.retry_unblock:
            for name, day in list(auto.items()):
                if day != core.today() and self.unblock(name):  # new day
                    self.retry_unblock = time.monotonic() + 300
        for name, rule in self.store.exceeded():
            error = None
            if rule["block"] and name not in self.store.data["blocked"]:
                error = self.block(name)
                if name in self.store.data["blocked"]:
                    auto[name] = core.today()
            suffix = " Доступ закрыт." if name in self.store.data["blocked"] else ""
            if error:
                suffix += f"\n{error}"
            self.save()
            self.root.bell()
            self.root.after(50, lambda n=name, m=rule["mb"], s=suffix:
                            messagebox.showwarning(
                                "Лимит превышен", f"{n}: больше {m} МБ за сегодня.{s}"))

    def p2p(self):
        try:
            data = self.store.data
            if "p2p_before" in data:
                if messagebox.askyesno("Раздача обновлений", "Уже отключена. Вернуть как было?"):
                    winnet.set_p2p_policy(data.pop("p2p_before"))
            elif messagebox.askyesno(
                    "Раздача обновлений", "Запретить Windows раздавать обновления "
                    "другим компьютерам? Сами обновления продолжат скачиваться."):
                before = winnet.get_p2p_policy()
                winnet.set_p2p_policy(0)
                data["p2p_before"] = before
            self.save()
        except OSError as error:
            messagebox.showerror("Ошибка", str(error))

    # ----- route tab ---------------------------------------------------
    def build_route(self, tabs):
        frame = ttk.Frame(tabs, padding=8)
        tabs.add(frame, text="Маршрут")
        ttk.Label(frame, wraplength=850, text=(
            "Проверяет каждое подключение с интернетом (кабель, Wi-Fi, телефон) "
            "и может сделать лучшее основным. MTU подбирает размер пакета без "
            "фрагментации. Маршруты у провайдера программа изменить не может. "
            "При включённом VPN сначала отключите его.")).pack(anchor="w")
        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=8)
        for text, command in (("Проверить и выбрать лучший", self.check_routes),
                              ("Подобрать MTU", self.check_mtu),
                              ("Вернуть настройки", self.restore)):
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=(0, 6))
        self.log = tk.Text(frame, state="disabled", wrap="word", font=("Consolas", 10))
        self.log.pack(fill="both", expand=True)

    def say(self, text):
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.config(state="disabled")

    def background(self, work, done):
        """Run slow work in a thread; deliver the result to the UI thread."""
        if self.busy:
            self.say("Подождите, идёт предыдущая операция…")
            return
        self.busy = True

        def finish(callback, value):
            self.busy = False
            callback(value)

        def runner():
            try:
                result = work()
                self.jobs.put(lambda: finish(done, result))
            except Exception as error:
                message = f"Ошибка: {error}"
                self.jobs.put(lambda: finish(self.say, message))

        threading.Thread(target=runner, daemon=True).start()

    def check_routes(self):
        self.say("Измеряю (около минуты в худшем случае)…")

        def work():
            found = winnet.adapters()
            results = {}
            for a in found:
                times, sent = [], 0
                for _ in range(8):
                    for target in TARGETS:
                        sent += 1
                        rtt = winnet.ping(a["ip"], target)
                        if rtt is not None:
                            times.append(rtt)
                    time.sleep(0.1)
                results[a["index"]] = core.score(times, sent)
            return found, results

        self.background(work, self.routes_done)

    def routes_done(self, outcome):
        found, results = outcome
        if not found:
            self.say("Подключений с интернетом не найдено.")
            return
        for a in found:
            r = results[a["index"]]
            self.say(f"{a['name']}: " + (
                f"пинг {r['avg']:.0f} мс, джиттер {r['jitter']:.0f} мс, "
                f"потери {r['loss']:.0f}%" if r else "нет ответа на ping"))
        current = min(found, key=lambda a: a["total"])["index"]
        best = core.best_route(results, current)
        if len(found) < 2:
            self.say("Подключение одно — выбирать не из чего.")
        elif best is None:
            self.say("Заметно лучшего варианта нет, ничего не меняю.")
        else:
            chosen = next(a for a in found if a["index"] == best)
            if messagebox.askyesno("Маршрут", f"Сделать «{chosen['name']}» основным?\n"
                                   "Если это мобильный интернет, учтите тариф."):
                self.apply_route(found, chosen)

    def apply_route(self, found, chosen):
        saved = self.store.data.setdefault("metrics", {})
        for a in found:  # remember originals only once
            saved.setdefault(a["name"], None if a["auto"] else a["metric"])
        self.save()

        def work():
            for a in found:
                winnet.set_metric(a["index"], 5 if a is chosen else 100)

        self.background(work, lambda _: self.say(f"Основное: {chosen['name']}."))

    def check_mtu(self):
        self.say("Подбираю MTU…")

        def work():
            found = winnet.adapters()
            if not found:
                return None
            a = min(found, key=lambda x: x["total"])

            def fits(size):
                return any(winnet.ping(a["ip"], "1.1.1.1", size, True) is not None
                           for _ in range(3))

            return a, core.find_mtu(fits)

        self.background(work, self.mtu_done)

    def mtu_done(self, outcome):
        if outcome is None or outcome[1] is None:
            self.say("Не удалось измерить (нет подключения или ping заблокирован).")
            return
        a, mtu = outcome
        self.say(f"{a['name']}: сейчас MTU {a['mtu']}, проходит без фрагментации {mtu}.")
        if mtu >= a["mtu"]:
            self.say("Менять нечего.")
        elif messagebox.askyesno("MTU", f"Установить MTU {mtu} для «{a['name']}»?"):
            self.store.data.setdefault("mtu", {}).setdefault(a["name"], a["mtu"])
            self.save()
            self.background(lambda: winnet.set_mtu(a["index"], mtu),
                            lambda _: self.say(f"MTU изменён на {mtu}."))

    def restore(self):
        metrics = dict(self.store.data.get("metrics", {}))
        mtus = dict(self.store.data.get("mtu", {}))
        if not metrics and not mtus:
            self.say("Программа ничего не меняла.")
            return

        def work():
            failed = []
            # Indexes can change after a reboot, so settings are kept by name.
            current = winnet.interfaces()
            for key, group, apply in (("metrics", metrics, winnet.set_metric),
                                      ("mtu", mtus, winnet.set_mtu)):
                for name, value in group.items():
                    index = current.get(name, name if name.isdigit() else None)
                    try:
                        if index is None:
                            raise OSError("adapter not found")
                        apply(index, value)
                    except (OSError, subprocess.SubprocessError):
                        failed.append((key, name))
            return failed

        def done(failed):
            for key, group in (("metrics", metrics), ("mtu", mtus)):
                self.store.data[key] = {i: v for i, v in group.items()
                                        if (key, i) in failed}
            self.save()
            self.say("Часть адаптеров отключена — подключите их и повторите."
                     if failed else "Исходные настройки возвращены.")

        self.background(work, done)

    # -------------------------------------------------------------------
    def save(self):
        self.saved = time.monotonic()
        try:
            self.store.save()
        except OSError:
            pass

    def close(self):
        self.save()
        self.monitor.stop()
        self.root.destroy()


def main():
    if os.name != "nt":
        sys.exit("TrafficGuard работает только в Windows 10/11.")
    if not ctypes.windll.shell32.IsUserAnAdmin():
        args = sys.argv[1:] if getattr(sys, "frozen", False) else [os.path.abspath(__file__)]
        ctypes.windll.shell32.ShellExecuteW(
            None, "runas", sys.executable, subprocess.list2cmdline(args), None, 1)
        return
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "Global\\TrafficGuard")
    if ctypes.windll.kernel32.GetLastError() == 183:  # already running
        ctypes.windll.user32.MessageBoxW(None, "TrafficGuard уже запущен.", "TrafficGuard", 0)
        return
    root = tk.Tk()
    App(root)
    root.mainloop()
    del mutex


if __name__ == "__main__":
    main()
