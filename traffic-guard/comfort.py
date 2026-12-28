"""Window tools added in 1.13: access for a while to a blocked program, the
traffic meter, an action after a download, hints of cut off cells, compact view
and a window that stays on top."""
import subprocess
import time
import tkinter as tk
from tkinter import font as tkfont
from tkinter import messagebox, ttk

import core
import meter
import winnet

ALLOW_TIMES = ((15, "15 минут"), (60, "1 час"), (180, "3 часа"))
ALLOW_RETRY = 60
COUNTDOWN = 60        # seconds to cancel the sleep or the shutdown
AFTER = ((None, "только сообщить"), ("block", "закрыть ей сеть"),
         ("sleep", "усыпить компьютер"), ("off", "выключить компьютер"))
POWER_TITLES = {"sleep": "Компьютер уснёт", "off": "Компьютер выключится"}


class Comfort:
    """Part of App."""

    meter = meter_window = power = power_window = tip = None
    allow_retry, after_actions = {}, {}
    tip_cell = None

    def init_comfort(self):
        self.meter = self.meter_window = None
        self.power = self.power_window = self.tip = self.tip_cell = None
        self.allow_retry = {}    # name -> when to try to block again
        self.after_actions = {}  # name -> "block", "sleep" or "off"

    def comfort_step(self, elapsed):
        self.check_allowed()
        if self.meter:
            self.meter.feed(self.flows, elapsed)
            self.fill_meter()
        self.power_step()

    # ----- access for a while ---------------------------------------------
    def allowed(self, name):
        return name in self.store.data.get("allow", {})

    def can_allow(self, name):
        """Only a block the user made: pauses and limits have their own end."""
        data = self.store.data
        return (name in data["blocked"] and name not in data.get("pause", {})
                and name not in data.get("auto_blocked", {})
                and not self.held(name) and bool(self.known_paths(name)))

    def allow_for(self, name, minutes):
        """Open a blocked program; it is closed again by itself.

        Returns an error text or None.
        """
        if not self.can_allow(name):
            return None
        allow = self.store.data.setdefault("allow", {})
        allow[name] = int(time.time()) + minutes * 60
        try:
            self.store.save()  # the block that is owed is on disk first
        except OSError as error:
            del allow[name]
            return str(error)
        self.allow_retry.pop(name, None)
        error = self.unblock(name)
        if name in self.store.data["blocked"]:
            allow.pop(name, None)
            self.save()
        else:
            self.log_event(f"Доступ на {minutes} мин: {name}")
        return error

    def end_allow(self, name):
        """Close the program again. Returns an error text or None."""
        if not self.allowed(name):
            return None
        self.drop_held(name)
        self.store.data.get("pause", {}).pop(name, None)
        error = self.block(name)
        if name in self.store.data["blocked"]:
            self.store.data["allow"].pop(name, None)
            self.allow_retry.pop(name, None)
            self.log_event(f"Временный доступ закончен: {name}")
        else:
            self.allow_retry[name] = time.monotonic() + ALLOW_RETRY
        self.save()
        return error

    def keep_open(self, name):
        """The user decided not to block the program again."""
        if self.store.data.get("allow", {}).pop(name, None):
            self.allow_retry.pop(name, None)
            self.log_event(f"Блокировка снята насовсем: {name}")
            self.refresh()

    def check_allowed(self):
        now = time.time()
        for name, until in list(self.store.data.get("allow", {}).items()):
            if (now >= until
                    and time.monotonic() >= self.allow_retry.get(name, 0)):
                self.end_allow(name)

    def end_all_allowed(self):
        """Before the exit: nothing would close them afterwards."""
        errors = [f"{n}: {e}" for n in list(self.store.data.get("allow", {}))
                  if (e := self.end_allow(n))]
        if errors:
            messagebox.showerror("Не всё заблокировано снова",
                                 "\n".join(errors))

    def block_again(self, name):
        error = self.end_allow(name)
        self.refresh()
        if error:
            messagebox.showerror("Не удалось заблокировать", error)

    def allow_selected(self, name, minutes):
        error = self.allow_for(name, minutes)
        self.refresh()
        if error:
            messagebox.showerror("Не удалось открыть доступ", error)

    def submenu(self, menu, label):
        c = self.theme.c
        inner = tk.Menu(menu, tearoff=False, background=c["card"],
                        foreground=c["text"], activebackground=c["select"],
                        activeforeground=c["text"], font=self.theme.font())
        menu.add_cascade(label=label, menu=inner)
        return inner

    def add_allow_menu(self, menu, name):
        if self.can_allow(name):
            inner = self.submenu(menu, "Разрешить на время")
            for minutes, title in ALLOW_TIMES:
                inner.add_command(
                    label=f"На {title}",
                    command=lambda m=minutes: self.allow_selected(name, m))
        elif self.allowed(name):
            menu.add_command(label="Заблокировать снова сейчас",
                             command=lambda: self.block_again(name))
            menu.add_command(label="Больше не блокировать",
                             command=lambda: self.keep_open(name))

    # ----- after a download -------------------------------------------------
    def await_with(self, name, action):
        """Watch the download and then do the action; action: see AFTER."""
        if name not in self.awaited:
            self.toggle_await(name)
        if action:
            self.after_actions[name] = action
        else:
            self.after_actions.pop(name, None)
        self.refresh()

    def add_after_menu(self, menu, name):
        inner = self.submenu(
            menu, ("✓ " if name in self.awaited else "") + "После загрузки")
        for action, title in AFTER:
            if action == "block" and name in core.PROTECTED | {core.UNKNOWN}:
                continue
            chosen = (name in self.awaited
                      and self.after_actions.get(name) == action)
            inner.add_command(
                label=("✓ " if chosen else "    ") + title[0].upper()
                + title[1:],
                command=lambda a=action: self.await_with(name, a))
        if name in self.awaited:
            inner.add_command(label="    Не ждать конца загрузки",
                             command=lambda: self.toggle_await(name))

    def download_finished(self, name):
        action = self.after_actions.pop(name, None)
        if action == "block":
            self.drop_held(name)
            self.store.data.get("pause", {}).pop(name, None)
            self.store.data.get("auto_blocked", {}).pop(name, None)
            error = self.block(name)
            if name in self.store.data["blocked"]:
                self.store.data.get("allow", {}).pop(name, None)
                self.log_event(f"Заблокировано после загрузки: {name}")
            if error:
                self.alert("Не удалось заблокировать", f"{name}: {error}")
        elif action:
            # Shutting down wins if two downloads asked for different things.
            self.request_power(action)

    def request_power(self, action, reason=None):
        """Begin the minute before sleep or shutdown. A pending countdown is
        replaced only by a shutdown that outranks its sleep."""
        if self.power and (action != "off" or self.power[0] == "off"):
            return
        self.close_countdown()  # or it keeps the title of the other reason
        self.__dict__.pop("power_reason", None)
        if reason:
            self.power_reason = reason
        self.power = [action, None]

    # (title of the countdown, ending of the journal line)
    power_reason = ("Загрузка закончена", "после загрузки")

    def power_step(self):
        if not self.power:
            return
        action, deadline = self.power
        if any(a in ("sleep", "off") for a in self.after_actions.values()):
            # Another download is still running: the minute to cancel starts
            # anew after it, an old deadline would act at once or be dropped.
            self.power[1] = None
            self.close_countdown()
            return
        if deadline is None:
            self.power[1] = time.monotonic() + COUNTDOWN
            self.show_countdown()
            return
        left = deadline - time.monotonic()
        if left < -meter.SLEPT:
            self.cancel_power()  # the PC slept meanwhile: the moment is gone
        elif left <= 0:
            done = self.power_reason[1]
            self.cancel_power()
            self.log_event(f"{POWER_TITLES[action]} {done}")
            self.save()
            try:
                (winnet.sleep_pc if action == "sleep" else winnet.shutdown_pc)()
            except (OSError, subprocess.SubprocessError) as error:
                self.alert("Не получилось", str(error))
        elif self.power_window and self.power_window.winfo_exists():
            self.power_label.config(
                text=f"{POWER_TITLES[action]} через {int(left + 0.5)} с.")
        else:
            self.show_countdown()  # e.g. after a change of the theme

    def show_countdown(self):
        self.close_countdown()
        px, c = self.theme.px, self.theme.c
        window = self.power_window = tk.Toplevel(self.root, background=c["bg"])
        window.title("TrafficGuard")
        window.resizable(False, False)
        window.attributes("-topmost", True)
        box = ttk.Frame(window, padding=px(20))
        box.pack(fill="both", expand=True)
        ttk.Label(box, text=self.power_reason[0],
                  style="Title.TLabel").pack(anchor="w")
        self.power_label = ttk.Label(
            box, text=f"{POWER_TITLES[self.power[0]]} через {COUNTDOWN} с.")
        self.power_label.pack(anchor="w", pady=px(10))
        ttk.Button(box, text="Отменить", style="Accent.TButton",
                   command=self.cancel_power).pack(anchor="e")
        window.protocol("WM_DELETE_WINDOW", self.cancel_power)
        window.bind("<Escape>", lambda _: self.cancel_power())
        self.root.bell()

    def cancel_power(self):
        self.power = None
        self.__dict__.pop("power_reason", None)
        self.close_countdown()

    def close_countdown(self):
        if self.power_window and self.power_window.winfo_exists():
            self.power_window.destroy()
        self.power_window = None

    # ----- the meter ---------------------------------------------------------
    def show_meter(self):
        if self.meter_window and self.meter_window.winfo_exists():
            self.raise_window(self.meter_window)
            return
        if not self.meter:
            self.meter = meter.Meter()
        px = self.theme.px
        self.meter_window, box = self.tool_window("Замер расхода", 520, 430)
        ttk.Label(box, style="Muted.TLabel", wraplength=px(480), text=(
            "Сколько уходит на звонок, игру или фильм. Окно можно закрыть: "
            "замер продолжится.")).pack(anchor="w", pady=(0, px(8)))
        bar = ttk.Frame(box)
        bar.pack(side="bottom", fill="x", pady=(px(10), 0))
        self.meter_button = ttk.Button(bar, command=self.toggle_meter)
        self.meter_button.pack(side="left")
        ttk.Button(bar, text="Сначала", command=self.reset_meter).pack(
            side="left", padx=px(8))
        ttk.Button(bar, text="Копировать", command=self.copy_meter).pack(
            side="left")
        self.meter_label = ttk.Label(box, justify="left")
        self.meter_label.pack(anchor="w")
        self.fill_meter()

    def meter_text(self):
        quota = self.store.month_quota() * 1024 * 1024
        left = max(quota - self.store.month_used(), 0) if quota else None
        return meter.report(self.meter, left)

    def fill_meter(self):
        if not (self.meter and self.meter_window
                and self.meter_window.winfo_exists()):
            return
        self.meter_button.config(
            text="Остановить" if self.meter.running else "Продолжить")
        self.meter_label.config(text=self.meter_text())

    def toggle_meter(self):
        self.meter.running = not self.meter.running
        self.fill_meter()

    def reset_meter(self):
        self.meter = meter.Meter()
        self.fill_meter()

    def copy_meter(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.meter_text())

    # ----- cells that do not fit ---------------------------------------------
    def bind_cell_hints(self):
        self.tree.bind("<Motion>", self.cell_hint)
        for event in ("<Leave>", "<Button>", "<MouseWheel>"):
            self.tree.bind(event, lambda _: self.hide_hint(), add="+")

    def cut_off(self, item, column):
        """The text of a cell if the column is too narrow for it, else None."""
        text = str(self.tree.set(item, column))
        measure = tkfont.Font(root=self.root, font=self.theme.font()).measure
        room = self.tree.column(column, "width") - self.theme.px(12)
        return text if text and measure(text) > room else None

    def cell_hint(self, event):
        item = self.tree.identify_row(event.y)
        number = self.tree.identify_column(event.x)  # "#1" is the first one
        if not item or number in ("", "#0"):
            self.hide_hint()
            return
        column = self.columns[int(number[1:]) - 1][0]
        if (item, column) == self.tip_cell:
            return
        self.hide_hint()
        self.tip_cell = (item, column)
        text = self.cut_off(item, column)
        if text:
            c, px = self.theme.c, self.theme.px
            self.tip = tk.Toplevel(self.tree)
            self.tip.wm_overrideredirect(True)
            tk.Label(self.tip, text=text, background=c["select"],
                     foreground=c["text"], font=self.theme.font(),
                     padx=px(8), pady=px(4), wraplength=px(520),
                     justify="left").pack()
            self.tip.geometry(f"+{event.x_root + px(12)}+{event.y_root + px(16)}")

    def hide_hint(self):
        if self.tip and self.tip.winfo_exists():
            self.tip.destroy()
        self.tip = self.tip_cell = None

    # ----- look of the window -------------------------------------------------
    def toggle_compact(self):
        """Without the cards and the graph the table gets the whole height."""
        self.store.data["compact"] = not self.store.data.get("compact")
        self.save()
        # Only the layout changes: tool windows and the ping monitor stay.
        self.layout_shown = None
        self.fit_layout()
        self.refresh()

    def toggle_on_top(self):
        self.store.data["on_top"] = not self.store.data.get("on_top")
        self.save()
        self.apply_on_top()

    def apply_on_top(self):
        self.root.attributes("-topmost", bool(self.store.data.get("on_top")))
