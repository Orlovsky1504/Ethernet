"""Automatic sharing of the channel between the user and background programs.

The program measures the connection (a short speed test, the peaks of real
traffic and the delay to public servers) and decides how much the background
may use. Upload is limited by Windows QoS. Windows cannot limit the download
speed of a program, so a program that takes more than its share is closed for
a while, which keeps its average down. Windows Update has a limit of its own,
the Delivery Optimization policy.
"""
import collections
import socket
import threading
import time
from tkinter import messagebox, ttk

import core
import game
import speed
import watch
import winnet

DEFAULT_CAPACITY = 1_000_000  # bytes a second assumed until something is known
MIN_CAPACITY = 32 * 1024
MIN_DOWN = 10 * 1024          # the background is slowed, never starved
MIN_UP = 8 * 1024
BUSY_SHARE = 0.1              # of the channel while the user is at work
IDLE_SHARE = 0.5              # and while nobody needs it
BURST = 5                     # seconds of its share a program may take at once
HOLD_MIN, HOLD_MAX = 10, 60   # seconds of one pause
ACTIVE_FOR = 120              # a program counts as active after its traffic
BUSY_FOR = 30
INPUT_FOR = 60                # keyboard or mouse used: the user is here
RETRY = 60
PING_INTERVAL = 3
CHECK_SECONDS, CHECK_BYTES = 5, 15 * 1024 * 1024  # the short speed test
QOS_STEPS = (64_000, 128_000, 256_000, 512_000, 1_000_000, 2_000_000,
             4_000_000, 8_000_000, 16_000_000, 32_000_000)
QOS_EVERY = 30                # PowerShell is not run for every small change
UPDATES_EVERY = 60


def rate_step(bits):
    """The largest step that does not exceed the rate (at least the first)."""
    return max((s for s in QOS_STEPS if s <= bits), default=QOS_STEPS[0])


def latency(targets=watch.TARGETS, timeout=2):
    """Milliseconds to open a TCP connection, or None."""
    for host, port in targets:
        try:  # the name lookup is not part of the delay
            found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError:
            continue
        for *_, address in found:
            start = time.monotonic()
            try:
                with socket.create_connection(address[:2], timeout):
                    return (time.monotonic() - start) * 1000
            except OSError:
                pass
    return None


class Budget:
    """Estimate of the channel and what of it the background may take."""

    def __init__(self, capacity=None):
        self.delays = collections.deque(maxlen=60)
        self.window = collections.deque(maxlen=3)  # (down, up) a second
        self.measured(capacity or DEFAULT_CAPACITY)

    def measured(self, capacity):
        """A speed test result in bytes a second."""
        self.down = max(capacity, MIN_CAPACITY)
        self.up = max(self.down / 4, MIN_CAPACITY)  # until upload is seen
        self.factor = 1.0
        self.cut_at = float("-inf")

    def traffic(self, down, up):
        """What went through now: the channel is at least that wide."""
        self.window.append((down, up))
        if len(self.window) == self.window.maxlen:
            self.down = max(self.down, sum(w[0] for w in self.window) / 3)
            self.up = max(self.up, sum(w[1] for w in self.window) / 3)

    def baseline(self):
        seen = [d for d in self.delays if d is not None]
        return min(seen) if len(seen) >= 3 else None

    def congested(self):
        """The delay grew: a queue has built up, the channel is full."""
        base = self.baseline()
        if base is None:
            return False
        limit = max(base + 100, base * 2)
        return sum(d is None or d > limit for d in list(self.delays)[-3:]) >= 2

    def delay(self, ms, now):
        self.delays.append(ms)
        if not self.congested():
            self.factor = min(1.0, self.factor + 0.05)
        elif now - self.cut_at >= 10:
            self.cut_at = now
            self.factor = max(0.25, self.factor / 2)
            # A full channel shows how wide it really is, e.g. after moving
            # from home Wi-Fi to mobile internet.
            if self.window:
                seen = sum(w[0] for w in self.window) / len(self.window)
                if seen > self.down * 0.2:
                    self.down = max(seen, self.down * 0.7, MIN_CAPACITY)

    def limits(self, busy):
        """(download, upload) of the whole background, bytes a second."""
        share = (BUSY_SHARE if busy else IDLE_SHARE) * self.factor
        return (max(self.down * share, MIN_DOWN), max(self.up * share, MIN_UP))


class AutoLimit:
    """Part of App; comes before Priority in the list of its bases."""

    auto_until, auto_note, flows = {}, "", {}
    auto_stop = None
    budget = None

    def init_auto(self):
        self.auto_until = {}    # name -> end of its pause (monotonic)
        self.auto_debt = {}     # name -> bytes taken above its share
        self.auto_seen = {}     # name -> time of its last traffic
        self.auto_retry = {}
        self.auto_skipped = set()  # unblocked by hand during this session
        self.auto_rate = QOS_STEPS[0]
        self.auto_rate_at = self.updates_at = float("-inf")
        self.auto_throttled = ()
        self.busy_seen = float("-inf")
        self.flows = {}         # name -> (sent, received) of the last tick
        tests = self.store.data.get("speed_tests", [])
        recent = tests and time.time() - tests[-1][0] < 86400
        self.budget = Budget(tests[-1][1] * 125_000 if recent else None)
        if self.store.data.get("auto_limit"):
            self.qos_applied = None  # limits left by a crash are replaced
            self.start_latency()

    # ----- what is held --------------------------------------------------
    def held(self, name):
        """Closed by the priority or the automatic mode, not by the user."""
        return (name in self.store.data.get("priority_blocked", {})
                or name in self.store.data.get("auto_held", {}))

    def drop_held(self, name):
        """Someone else takes over the block. True if it was held."""
        found = self.held(name)
        self.store.data.get("priority_blocked", {}).pop(name, None)
        self.store.data.get("auto_held", {}).pop(name, None)
        return found

    def auto_skip(self, names):
        """The user opened these by hand: leave them alone."""
        for name in names:
            if name in self.store.data.get("auto_held", {}):
                self.auto_skipped.add(name)

    def game_active(self):  # the game mode (game_ui.py) answers for real
        return False

    def game_holds_updates(self):
        return False

    # ----- the decision ---------------------------------------------------
    def auto_managed(self, foreground=None):
        """Background programs the automatic mode may slow down or pause."""
        data = self.store.data
        marks = data.get("auto_rules", {})
        names = set(core.BACKGROUND) | {n for n, m in marks.items() if m == "bg"}
        names -= {n for n, m in marks.items() if m == "keep"}
        names -= core.PROTECTED | self.auto_skipped | {foreground}
        names -= set(data.get("allow", {}))  # opened by the user for a while
        names -= {(data.get("solo") or {}).get("name")}  # the one left online
        rule = data.get("priority")
        if rule:  # a game may depend on its launcher
            names -= {rule["name"]} | {n for n, kind in core.HINTS.items()
                                       if kind == core.GAMES}
            if self.priority_active():
                names -= set(core.priority_targets(rule))
        playing = (data.get("game") or {}).get("name")
        if playing:  # neither the game nor the launcher it needs
            names -= {playing, *game.LAUNCHER_OF.get(playing, ())}
        held = data.get("auto_held", {})
        return {n for n in names
                if (n in held or n not in data["blocked"])
                and self.known_paths(n)}

    def auto_step(self, elapsed):
        if self.closing:
            return
        data, now = self.store.data, time.monotonic()
        if not data.get("auto_limit"):
            for name in list(data.get("auto_held", {})):
                self.auto_release(name)
            if ("do_before" in data and now >= self.updates_at
                    and not self.game_holds_updates()):
                self.updates_at = now + UPDATES_EVERY
                self.restore_updates()
            return

        foreground, away = self.user_state()
        managed = self.auto_managed(foreground)
        down = sum(f[1] for f in self.flows.values()) / elapsed
        up = sum(f[0] for f in self.flows.values()) / elapsed
        other = sum(sum(f) for n, f in self.flows.items()
                    if n not in managed) / elapsed
        if other >= max(20 * 1024, 0.05 * self.budget.down):
            self.busy_seen = now
        busy = (now - self.busy_seen < BUSY_FOR or away < INPUT_FOR
                or self.priority_active() or self.game_active())
        self.budget.traffic(down, up)
        limit_down, limit_up = self.budget.limits(busy)

        for name in managed:
            if sum(self.flows.get(name, (0, 0))):
                self.auto_seen[name] = now
        held = data.get("auto_held", {})
        active = {n for n in managed if n in held
                  or now - self.auto_seen.get(n, float("-inf")) < ACTIVE_FOR}
        share = limit_down / max(len(active), 1)

        for name in list(data.get("auto_held", {})):
            # Also after a crash: nothing is known about the end of the pause.
            if name not in managed or now >= self.auto_until.get(name, 0):
                self.auto_release(name)
        for name in list(self.auto_debt):
            if name not in managed:
                del self.auto_debt[name]
        for name in sorted(managed):
            debt = (self.auto_debt.get(name, 0)
                    + self.flows.get(name, (0, 0))[1] - share * elapsed)
            debt = self.auto_debt[name] = min(max(debt, 0), share * HOLD_MAX)
            if (debt > share * BURST and name not in data["blocked"]
                    and now >= self.auto_retry.get(name, 0)):
                self.auto_hold(name, min(max(debt / share, HOLD_MIN), HOLD_MAX))

        self.auto_upload(active, limit_up, now)
        if now >= self.updates_at:
            self.updates_at = now + UPDATES_EVERY
            self.limit_updates(limit_down)
        self.auto_note = (
            f"канал ≈ {self.budget.down * 8 / 1e6:.1f} Мбит/с, "
            f"фону до {core.human(limit_down)}/с"
            + (" · связь перегружена" if self.budget.congested() else ""))

    def auto_upload(self, active, limit_up, now):
        """Which programs get an upload limit, and how large."""
        names = tuple(sorted(active))
        if names != self.auto_throttled or now - self.auto_rate_at >= QOS_EVERY:
            self.auto_throttled, self.auto_rate_at = names, now
            self.auto_rate = rate_step(limit_up * 8 / max(len(names), 1))

    def auto_hold(self, name, seconds):
        data = self.store.data
        held = data.setdefault("auto_held", {})
        held[name] = True  # saved together with the path
        error = self.block(name)
        if name not in data["blocked"]:
            held.pop(name, None)
        else:
            self.auto_until[name] = time.monotonic() + seconds
        if error:
            self.auto_retry[name] = time.monotonic() + RETRY

    def auto_release(self, name):
        now = time.monotonic()
        if now < self.auto_retry.get(name, 0):
            return
        if self.unblock(name):
            self.auto_retry[name] = now + RETRY
        else:
            self.auto_until.pop(name, None)
            self.auto_debt.pop(name, None)  # the pause has paid for it

    def user_state(self):
        """(program in the front window or None, seconds without input)."""
        try:
            return winnet.foreground_name(), winnet.idle_seconds()
        except (OSError, AttributeError):
            return None, 0.0  # unknown: assume the user is here

    def wanted_qos(self, rule, active):
        data = self.store.data
        if not data.get("auto_limit"):
            wanted = super().wanted_qos(rule, active)
            tests = data.get("speed_tests", [])
            if not tests:
                return wanted
            # 1 Mbit/s for each program is too much for a narrow channel.
            bits = rate_step(min(tests[-1][1] * 1e6 * 0.025, 1_000_000))
            return tuple((n, bits if k == "throttle" else k)
                         for n, k in wanted)
        first = ((rule["name"], "priority"),) if rule else ()
        return first + tuple((n, self.auto_rate) for n in self.auto_throttled
                             if not rule or n != rule["name"])

    # ----- Windows Update -------------------------------------------------
    def limit_updates(self, bytes_per_second):
        data = self.store.data
        # Rounded down to a power of two: not rewritten at every small change.
        kb = 1 << max(int(bytes_per_second // 1024).bit_length() - 1, 3)
        try:
            current = winnet.get_update_limit()
            if "do_before" not in data:
                data["do_before"] = current
                try:
                    self.store.save()  # the original is on disk first
                except OSError:
                    del data["do_before"]
                    raise
            if current != kb:
                winnet.set_update_limit(kb)
        except OSError:
            pass  # programs are still limited; tried again in a minute

    def restore_updates(self):
        """None, or why the Windows Update setting could not be returned."""
        data = self.store.data
        if "do_before" not in data:
            return None
        try:
            winnet.set_update_limit(data["do_before"])
        except OSError as error:
            return str(error)
        del data["do_before"]
        self.save()
        return None

    # ----- on, off, exit --------------------------------------------------
    def start_latency(self):
        stop = self.auto_stop = threading.Event()

        def loop():
            while not stop.is_set():
                ms = latency()
                self.jobs.put(lambda ms=ms: self.latency_result(stop, ms))
                stop.wait(PING_INTERVAL)

        threading.Thread(target=loop, daemon=True).start()

    def latency_result(self, stop, ms):
        if stop is self.auto_stop and not stop.is_set():
            self.budget.delay(ms, time.monotonic())

    def set_auto(self, on):
        self.store.data["auto_limit"] = on
        self.auto_debt.clear()
        self.auto_retry.clear()
        self.auto_skipped.clear()
        self.auto_throttled, self.auto_note = (), ""
        self.auto_rate_at = self.updates_at = float("-inf")
        self.qos_retry, self.qos_failed = 0.0, False
        if self.auto_stop:
            self.auto_stop.set()
            self.auto_stop = None
        if on:
            self.start_latency()
        self.auto_step(1.0)
        self.priority_step()
        self.save()

    def toggle_auto(self):
        if self.store.data.get("auto_limit"):
            self.set_auto(False)
            self.refresh()
            return
        if not messagebox.askyesno(
                "Авто-распределение", "Программа сама оценит скорость канала "
                "и решит, сколько отдать фоновым программам: около 10%, пока "
                "вы за компьютером, и до половины, когда он свободен.\n\n"
                "Отдачу ограничивает Windows. Скорость загрузки программе "
                "Windows ограничить не даёт, поэтому фоновая программа, "
                "взявшая больше своей доли, ставится на паузу на 10–60 секунд. "
                "Программа в активном окне не трогается.\n\n"
                "Нужен включённый брандмауэр. Включить?"):
            return
        check = not self.busy and messagebox.askyesno(
            "Проверка канала", "Замерить скорость сейчас? Это до "
            f"{core.human(CHECK_BYTES)} трафика.\n\n«Нет» — программа оценит "
            "канал по вашему обычному трафику.")
        self.set_auto(True)
        if check:
            self.check_channel()
        self.refresh()

    def check_channel(self):
        def done(result):
            self.updates_at = float("-inf")
            self.speed_done(result)

        self.say("Проверяю скорость канала для авто-распределения…")
        self.background(lambda: speed.measure(
            seconds=CHECK_SECONDS, warmup=1, max_bytes=CHECK_BYTES), done)

    def mark_auto(self, name, mark):
        """mark: "bg" (limit it), "keep" (never touch) or None (the list)."""
        rules = self.store.data.setdefault("auto_rules", {})
        if mark:
            rules[name] = mark
        else:
            rules.pop(name, None)
        self.auto_skipped.discard(name)
        self.save()
        self.refresh()

    def end_auto(self):
        """On exit nothing stays closed or limited; the switch is kept."""
        if self.auto_stop:
            self.auto_stop.set()
        errors = [f"{n}: {e}" for n in list(self.store.data.get("auto_held", {}))
                  if (e := self.unblock(n))]
        error = self.restore_updates()
        if error:
            errors.append(f"Обновления Windows: {error}")
        if errors:
            messagebox.showerror("Авто-распределение снято не полностью",
                                 "\n".join(errors))

    # ----- the line above the table ---------------------------------------
    def build_auto_bar(self, frame):
        px = self.theme.px
        bar = ttk.Frame(frame)
        bar.pack(fill="x", pady=(0, px(4)), before=self.table_holder)
        self.auto_button = ttk.Button(bar, command=self.toggle_auto)
        self.auto_button.pack(side="right")
        self.auto_label = ttk.Label(bar, justify="left")
        self.auto_label.pack(side="left", fill="x", expand=True)
        self.auto_label.bind("<Configure>", lambda event:
                             event.widget.config(wraplength=event.width))

    def update_auto_bar(self):
        on = self.store.data.get("auto_limit")
        self.auto_button.config(
            text="✓ Авто-распределение" if on else "⚡ Авто-распределение")
        self.auto_label.config(
            text=("Авто: " + (self.auto_note or "проверяю канал…")) if on else
            "Фоновые программы забивают канал? Включите авто-распределение",
            foreground=self.theme.c["accent" if on else "muted"])
