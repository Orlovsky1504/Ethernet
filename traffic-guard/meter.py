"""Platform independent logic added in 1.13: the traffic meter ("how much does
this call take?") and the texts of the chart and table hints."""
import core

SLEPT = 60        # a longer step means the PC slept: that time is not counted
TOP = 5
STEADY = 30       # seconds before a figure per hour says anything


class Meter:
    """Counts the traffic between "start" and "stop"."""

    def __init__(self):
        self.seconds = 0.0
        self.programs = {}   # name -> [sent, received]
        self.running = True

    def feed(self, flows, elapsed):
        """flows: {name: (sent, received)} of the last step."""
        if not self.running or elapsed > SLEPT:
            return
        self.seconds += elapsed
        for name, (sent, received) in flows.items():
            item = self.programs.setdefault(name, [0, 0])
            item[0] += sent
            item[1] += received

    def totals(self):
        return (sum(p[0] for p in self.programs.values()),
                sum(p[1] for p in self.programs.values()))

    def per_hour(self):
        """Bytes an hour at the pace seen, or None while it is too early."""
        if self.seconds < STEADY:
            return None
        return int(sum(self.totals()) * 3600 / self.seconds)

    def top(self, limit=TOP):
        found = ((name, sum(v)) for name, v in self.programs.items() if sum(v))
        return sorted(found, key=lambda item: (-item[1], item[0]))[:limit]


def clock(seconds):
    hours, rest = divmod(int(seconds), 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}"


def lasts(left, per_hour):
    """How long the rest of the monthly limit holds at this pace."""
    hours = left / per_hour
    if hours >= 48:
        return f"{hours / 24:.0f} дн. непрерывно"
    if hours >= 1:
        return f"{hours:.0f} ч"
    return f"{int(hours * 60)} мин"


def report(meter, left=None):
    """Text of the meter window. left: bytes left of the monthly limit."""
    sent, received = meter.totals()
    lines = [
        f"Время замера: {clock(meter.seconds)}"
        + ("" if meter.running else " (остановлен)"),
        f"Всего: {core.human(sent + received)}",
        f"  скачано {core.human(received)}, отдано {core.human(sent)}",
    ]
    pace = meter.per_hour()
    if pace is None:
        lines.append(f"Расход за час будет виден через {STEADY} с замера.")
    else:
        lines.append(f"За час в таком темпе: {core.human(pace)}")
        if left is not None and pace:
            lines.append(f"Остатка месячного лимита хватит на "
                         f"{lasts(left, pace)}")
    top = meter.top()
    if top:
        lines.append("")
        lines.append("Больше всех:")
        lines += [f"  {name} — {core.human(size)}" for name, size in top]
    return "\n".join(lines)


def day_hint(row):
    """row: (date, sent, received)"""
    date, sent, received = row
    return (f"{date[8:]}.{date[5:7]}: {core.human(sent + received)}  "
            f"(приём {core.human(received)}, отдача {core.human(sent)})")


def hour_hint(hour, total):
    return f"{hour:02d}:00–{(hour + 1) % 24:02d}:00 — {core.human(total)}"


def ping_csv(times):
    """times: ms or None for each check, oldest first."""
    rows = ["check;ms"] + [f"{i};{'' if ms is None else round(ms)}"
                           for i, ms in enumerate(times, 1)]
    return "\n".join(rows) + "\n"
