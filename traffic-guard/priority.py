"""Network priority for one game or program.

Windows cannot reorder incoming traffic, so the mode does what can be done
from one PC: marks the program's packets (DSCP, for routers and Wi-Fi that
honour it), slows the upload of known background programs and, if asked,
closes the network to clouds, torrents and updaters. The slowing and closing
last only while the chosen program is using the network.
"""
import os
import threading
import time
from tkinter import messagebox, ttk

import core
import winnet

ACTIVE_SPEED = 1024   # bytes a second; less is a keep-alive, not a game
IDLE = 120            # loading screens and menus must not end the mode
RETRY = 60


class Priority:
    """Part of App; uses its store, block(), unblock() and jobs queue."""

    qos_applied, qos_thread, closing = (), None, False

    def init_priority(self):
        self.priority_seen = float("-inf")
        self.priority_skipped = set()  # unblocked by hand during this session
        self.priority_retry = {}
        self.qos_applied = ()          # None: unknown after a failure
        self.qos_thread = None
        self.qos_retry = 0.0
        self.qos_failed = False
        self.closing = False

    def is_priority(self, name):
        rule = self.store.data.get("priority")
        return bool(rule) and rule["name"] == name

    def priority_active(self):
        return (bool(self.store.data.get("priority"))
                and time.monotonic() - self.priority_seen < IDLE)

    def priority_step(self):
        """Bring firewall and QoS in line with the chosen priority."""
        if self.closing:
            return
        data = self.store.data
        rule = data.get("priority")
        now = time.monotonic()
        if rule and self.speed.get(rule["name"], 0) >= ACTIVE_SPEED:
            self.priority_seen = now
        active = self.priority_active()
        if not active:
            self.priority_skipped.clear()
        wanted = core.priority_targets(rule) if active else []
        solo = (data.get("solo") or {}).get("name")  # asked for by the user
        wanted = [n for n in wanted if n != solo]

        for name in list(data.get("priority_blocked", {})):
            if name not in wanted and now >= self.priority_retry.get(name, 0):
                if self.unblock(name):
                    self.priority_retry[name] = now + RETRY
        for name in wanted:
            # Blocks made by the user, a limit or a pause are left alone.
            if (name in data["blocked"] or name in self.priority_skipped
                    or name in data.get("allow", {})  # opened by the user
                    or now < self.priority_retry.get(name, 0)
                    or not self.known_paths(name)):
                continue
            held = data.setdefault("priority_blocked", {})
            held[name] = True  # saved together with the path
            error = self.block(name)
            if name not in data["blocked"]:
                held.pop(name, None)
            if error:
                self.priority_retry[name] = now + RETRY
        self.sync_qos(self.wanted_qos(rule, active))

    def wanted_qos(self, rule, active):
        return core.qos_policies(rule, active)

    def sync_qos(self, wanted):
        """PowerShell takes seconds, so it runs beside the window."""
        if (wanted == self.qos_applied or time.monotonic() < self.qos_retry
                or (self.qos_thread and self.qos_thread.is_alive())):
            return
        self.qos_applied = None  # until the answer arrives

        def work():
            try:
                winnet.set_qos(wanted)
            except OSError as error:
                self.jobs.put(lambda text=str(error): self.qos_done(None, text))
            else:
                self.jobs.put(lambda: self.qos_done(wanted))

        self.qos_thread = threading.Thread(target=work, daemon=True)
        self.qos_thread.start()

    def qos_done(self, applied, error=None):
        self.qos_applied = applied
        if error is None:
            self.qos_failed = False
            return
        self.qos_retry = time.monotonic() + RETRY
        if not self.qos_failed:  # say it once, not every minute
            self.qos_failed = True
            self.alert("Приоритет", "Windows не приняла правила приоритета "
                       f"(QoS):\n{error}")

    def set_priority(self, name, hard):
        data = self.store.data
        if self.held(name):
            self.unblock(name)
        data["priority"] = {"name": name, "hard": hard}
        self.priority_seen, self.qos_retry = float("-inf"), 0.0
        self.qos_failed = False
        self.priority_skipped.clear()
        self.priority_retry.clear()
        self.priority_step()
        self.save()

    def clear_priority(self):
        self.store.data.pop("priority", None)
        self.qos_retry = 0.0
        self.priority_retry.clear()
        self.priority_step()
        self.save()
        self.refresh()

    def toggle_priority(self):
        name = self.selected()
        if not name:
            return
        if self.is_priority(name):
            self.clear_priority()
            return
        data = self.store.data
        if (name in core.PROTECTED or not self.known_paths(name)
                or (name in data["blocked"] and not self.held(name))):
            messagebox.showinfo(
                "Приоритет", "Выберите обычную программу, которая уже выходила "
                "в сеть и не заблокирована.")
            return
        hard = messagebox.askyesnocancel(
            "Приоритет сети", f"Отдать приоритет: {name}\n\n"
            "Пока программа использует сеть, фоновым облакам, торрентам, "
            "лаунчерам и службам обновления ограничивается отдача (не выше "
            "1 Мбит/с, на узком канале меньше).\n\n"
            "Ещё и временно закрыть сеть облакам, торрентам и службам "
            "обновления? Только это освобождает скорость загрузки.\n\n"
            "«Да» — закрывать, «Нет» — только ограничить отдачу.")
        if hard is None:
            return
        self.offer_nla()
        self.set_priority(name, hard)
        self.refresh()

    def offer_nla(self):
        if os.name != "nt":
            return
        try:
            before = winnet.get_nla()
            if before == "1" or not messagebox.askyesno(
                    "Метка приоритета", "Чтобы Windows помечала пакеты этой "
                    "программы и в домашней сети (метку понимают Wi-Fi и часть "
                    "роутеров), нужно изменить один параметр реестра. Он "
                    "подействует после перезагрузки. Вернуть можно кнопкой "
                    "«Вернуть настройки».\n\nИзменить?"):
                return
            self.store.data.setdefault("nla_before", before)
            self.store.save()  # the original is on disk before the change
            winnet.set_nla("1")
        except OSError as error:
            messagebox.showerror("Метка приоритета", str(error))

    def restore_nla(self):
        """True if there was something to return."""
        if "nla_before" not in self.store.data:
            return False
        try:
            winnet.set_nla(self.store.data["nla_before"])
        except OSError as error:
            self.say(f"Ошибка: {error}")
        else:
            del self.store.data["nla_before"]
            self.save()
            self.say("Параметр метки приоритета возвращён (подействует после "
                     "перезагрузки).")
        return True

    def end_priority(self):
        """On exit nothing of the mode stays; the choice itself is kept."""
        self.closing = True
        errors = [f"{n}: {e}" for n in list(
            self.store.data.get("priority_blocked", {}))
            if (e := self.unblock(n))]
        if self.qos_thread:
            self.qos_thread.join(timeout=70)
        if self.qos_applied != ():
            try:
                winnet.set_qos(())
            except OSError as error:
                errors.append(f"QoS (исчезнет после перезагрузки): {error}")
        if errors:
            messagebox.showerror("Приоритет снят не полностью",
                                 "\n".join(errors))

    # ----- the line above the table --------------------------------------
    def build_priority_bar(self, frame):
        px = self.theme.px
        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=(0, px(4)), before=self.table_holder)
        self.priority_button = ttk.Button(
            bar, text="★ Отдать приоритет", style="Accent.TButton",
            command=self.toggle_priority, state="disabled")
        self.priority_button.pack(side="right")
        self.priority_off = ttk.Button(bar, text="Снять",
                                       command=self.clear_priority)
        self.priority_label = ttk.Label(bar, justify="left")
        self.priority_label.pack(side="left", fill="x", expand=True)
        # Wrap to the room that is left, whatever the window size and scaling.
        self.priority_label.bind("<Configure>", lambda event:
                                 event.widget.config(wraplength=event.width))

    def update_priority_bar(self):
        rule = self.store.data.get("priority")
        if not rule:
            self.priority_off.pack_forget()
            self.priority_label.config(
                text="Приоритет сети: выберите игру или программу в списке",
                foreground=self.theme.c["muted"])
            return
        if not self.priority_active():
            state = "ждёт выхода в сеть"
        elif rule["hard"]:
            state = "фоновые приостановлены"
        else:
            state = "отдача фоновых ограничена"
        self.priority_label.config(text=f"★ {rule['name']}: {state}",
                                   foreground=self.theme.c["accent"])
        if not self.priority_off.winfo_manager():
            self.priority_off.pack(side="right", padx=(0, self.theme.px(8)),
                                   before=self.priority_label)
