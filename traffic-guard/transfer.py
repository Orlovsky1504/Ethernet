"""Platform independent logic added in 1.43: the log of large transfers, the
record speeds, the time left until a limit at the present speed and the wait
for a free channel."""
import collections
import csv
import datetime

import core

MB = 1024 * 1024

ACTIVE = 100 * 1024      # bytes a second: slower is no transfer
QUIET = 20               # seconds of silence that end a transfer
SLEPT = 5                # a longer step means the PC slept
DEFAULT_MB = 50          # smaller transfers are not written down
KEEP = 200

PEAK_STEPS = 3           # a record is an average: one late event is no speed

RATE_SECONDS = 60        # the present speed is that of the last minute
RATE_LEAST = 10          # fewer seconds say nothing
RATE_SLOW = 10 * 1024    # bytes a second: slower never reaches a limit

FREE_SPEED = 100 * 1024  # below this the channel counts as free
FREE_FOR = 30            # for so many seconds


# ----- the log of large transfers ----------------------------------------------

class Tracker:
    """Turns the traffic of every second into transfers of programs.

    A record is [start in unix time, seconds, program, sent, received,
    fastest bytes a second].
    """

    def __init__(self):
        self.open = {}

    def feed(self, flows, elapsed, now, least):
        """flows: {program: (sent, received)} of the last step. Returns the
        records that ended now and hold at least `least` bytes."""
        if elapsed > SLEPT:
            return self.flush(least)
        for item in self.open.values():
            item["quiet"] += elapsed
        for name, (sent, received) in flows.items():
            speed = (sent + received) / elapsed
            item = self.open.get(name)
            if speed < ACTIVE:
                if item:  # a slow moment inside of a transfer
                    item["waiting"][0] += sent
                    item["waiting"][1] += received
                continue
            if not item:
                item = self.open[name] = {
                    "start": now - elapsed, "seconds": 0.0, "quiet": elapsed,
                    "sent": 0, "received": 0, "peak": 0, "waiting": [0, 0]}
            # The pause before this second belongs to the transfer after all.
            item["seconds"] += item["quiet"]
            item["quiet"] = 0.0
            item["sent"] += sent + item["waiting"][0]
            item["received"] += received + item["waiting"][1]
            item["waiting"] = [0, 0]
            item["peak"] = max(item["peak"], speed)
        done = []
        for name in [n for n, i in self.open.items() if i["quiet"] >= QUIET]:
            done += _record(name, self.open.pop(name), least)
        return done

    def flush(self, least):
        """End everything, e.g. on exit or after sleep."""
        done = []
        for name, item in self.open.items():
            done += _record(name, item, least)
        self.open = {}
        return done


def _record(name, item, least):
    if not least or item["sent"] + item["received"] < least:
        return []
    return [[int(item["start"]), max(round(item["seconds"]), 1), name,
             item["sent"], item["received"], int(item["peak"])]]


def threshold_mb(data):
    """Transfers from this size on are written down; 0: the log is off."""
    return data.get("transfer_mb", DEFAULT_MB)


def keep(data, records):
    if records:
        log = data.setdefault("transfers", [])
        log.extend(records)
        del log[:-KEEP]


def length(seconds):
    hours, rest = divmod(int(seconds), 3600)
    if hours:
        return f"{hours} ч {rest // 60} мин"
    return f"{rest // 60} мин {rest % 60} с" if rest >= 60 else f"{rest} с"


def when(stamp):
    try:
        return datetime.datetime.fromtimestamp(stamp).strftime("%d.%m %H:%M")
    except (OverflowError, OSError, ValueError):
        return "?"


def direction(sent, received):
    return "загрузка" if received >= sent else "отдача"


def row(record):
    """(when, program, direction, size, duration, average bytes a second,
    fastest) of a record."""
    start, seconds, name, sent, received, peak = record
    size = sent + received
    return (when(start), name, direction(sent, received), core.human(size),
            length(seconds), size / seconds, peak)


def _safe(text):  # a name must not become a formula of a spreadsheet
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def _stamp(start):
    try:
        return f"{datetime.datetime.fromtimestamp(start):%Y-%m-%d %H:%M:%S}"
    except (OverflowError, OSError, ValueError):
        return "?"


def export_csv(data, path):
    with open(path, "w", encoding="utf-8-sig", errors="replace",
              newline="") as f:
        out = csv.writer(f, delimiter=";")
        out.writerow(["start", "seconds", "program", "sent_bytes",
                      "received_bytes", "peak_bytes_per_second"])
        for start, seconds, name, sent, received, peak in data.get(
                "transfers", []):
            out.writerow([_stamp(start), seconds, _safe(name), sent,
                          received, peak])


# ----- record speeds ------------------------------------------------------------

class Peaks:
    """The fastest download and upload of today and of all time.

    data["peaks"]: {"day": date, "today": {kind: record}, "ever": {...}} with
    kind "down" or "up" and record [bytes a second, unix time, program].
    """

    def __init__(self):
        self.steps = collections.deque(maxlen=PEAK_STEPS)

    def feed(self, data, flows, elapsed, now, day=None):
        """True if a record was broken."""
        if elapsed > SLEPT or elapsed < 0.5:
            self.steps.clear()
            return False
        self.steps.append((elapsed, flows))
        if len(self.steps) < PEAK_STEPS:
            return False
        seconds = sum(step for step, _ in self.steps)
        day = day or core.today()
        broken = False
        for kind, index in (("down", 1), ("up", 0)):
            sizes = collections.Counter()
            for _, found in self.steps:
                for name, flow in found.items():
                    sizes[name] += flow[index]
            speed = int(sum(sizes.values()) / seconds)
            if speed < ACTIVE:
                continue
            peaks = data.setdefault("peaks", {})
            if peaks.get("day") != day:
                peaks["day"], peaks["today"] = day, {}
            record = [speed, int(now), max(sizes, key=sizes.get)]
            for span in ("today", "ever"):
                best = peaks.setdefault(span, {})
                if speed > best.get(kind, [0])[0]:
                    best[kind] = record
                    broken = True
        return broken


def peak_lines(data, rate, day=None):
    """rate: bytes a second -> text in the units of the user."""
    peaks = data.get("peaks", {})
    today = peaks.get("today", {}) if peaks.get("day") == (
        day or core.today()) else {}
    lines = []
    for title, found in (("Сегодня", today),
                         ("За всё время", peaks.get("ever", {}))):
        lines.append(title + ":")
        for kind, label in (("down", "скачивание"), ("up", "отдача")):
            if kind in found:
                speed, stamp, name = found[kind]
                lines.append(f"  {label}: {rate(speed)}  —  {when(stamp)}, "
                             f"больше всех {name}")
            else:
                lines.append(f"  {label}: пока нет")
        lines.append("")
    lines.append("Рекорд — это средняя скорость за несколько секунд подряд, "
                 "по всем программам вместе.")
    return lines


# ----- when a limit will be reached ---------------------------------------------

class Rate:
    """The traffic of the last minute."""

    def __init__(self):
        self.steps = collections.deque()
        self.seconds = 0.0

    def add(self, flows, elapsed):
        if elapsed > SLEPT:
            self.steps.clear()
            self.seconds = 0.0
            return
        self.steps.append((elapsed, {n: s + r for n, (s, r) in flows.items()}))
        self.seconds += elapsed
        while self.seconds - self.steps[0][0] >= RATE_SECONDS:
            self.seconds -= self.steps.popleft()[0]

    def speed(self, wanted=None):
        """Bytes a second of the programs that wanted(name) accepts, of all
        without it; None while too little was seen."""
        if self.seconds < RATE_LEAST:
            return None
        size = sum(size for _, found in self.steps
                   for name, size in found.items()
                   if wanted is None or wanted(name))
        return size / self.seconds


def _wanted(kind, name):
    if kind in ("app_day", "app_period"):
        return lambda program: program == name
    if kind == "category":
        return lambda program: core.HINTS.get(program) == name
    return None


def limit_forecast(rows, rate, now=None):
    """[(seconds left or None, title, text)] for the limits that are not over
    yet, the soonest first.

    rows: (kind, name, title, used, limit) as of the window with all limits.
    """
    now = now or datetime.datetime.now()
    midnight = datetime.datetime.combine(
        now.date() + datetime.timedelta(days=1), datetime.time())
    # Timestamps: the clocks may change before midnight.
    to_midnight = midnight.timestamp() - now.timestamp()
    found = []
    for kind, name, title, used, limit in rows:
        # The hour slides: what leaves it cannot be foreseen.
        if kind == "hour" or used >= limit:
            continue
        speed = rate.speed(_wanted(kind, name))
        if speed is None or speed < RATE_SLOW:
            continue
        left = (limit - used) / speed
        rest = core.human(limit - used)
        if kind in ("app_day", "category", "day") and left > to_midnight:
            found.append((None, title, f"до конца дня не кончится, "
                                       f"осталось {rest}"))
        elif left > 86400:
            found.append((None, title, f"хватит больше чем на сутки, "
                                       f"осталось {rest}"))
        else:
            found.append((left, title, f"кончится через "
                          f"{length(max(left, 1))}, осталось {rest}"))
    return sorted(found, key=lambda r: (r[0] is None, r[0] or 0, r[1]))


# ----- waiting for a free channel -----------------------------------------------

class FreeChannel:
    """True once the speed stayed low for half a minute."""

    def __init__(self):
        self.held = 0.0

    def feed(self, size, elapsed):
        if elapsed > SLEPT or size / elapsed >= FREE_SPEED:
            self.held = 0.0
            return False
        self.held += elapsed
        return self.held >= FREE_FOR
