"""Logic of the tools added in 1.47: no window, no Windows calls."""
import calendar
import datetime
import ipaddress

import core

AWAKE_SPEED = 100 * 1024  # bytes a second: something is being transferred
AWAKE_AFTER = 5           # seconds of it before the computer is kept awake
AWAKE_QUIET = 120         # seconds of silence before it may sleep again
SLEPT = 30                # a longer step means the computer slept anyway
IP_EVERY = 5 * 60         # seconds between two looks at the external address
TOP_CHANGES = 8


class Awake:
    """Decides from the traffic whether the computer should stay awake."""

    def __init__(self):
        self.busy = self.quiet = 0.0
        self.hold = False

    def feed(self, size, elapsed):
        """size: bytes of the last step. True while sleep is to be put off."""
        if elapsed > SLEPT:
            self.__init__()
        elif size / elapsed >= AWAKE_SPEED:
            self.busy += elapsed
            self.quiet = 0.0
            self.hold = self.hold or self.busy >= AWAKE_AFTER
        else:
            self.quiet += elapsed
            if not self.hold:
                self.busy = 0.0  # only a steady transfer counts
            elif self.quiet >= AWAKE_QUIET:
                self.__init__()
        return self.hold


def spend(quotas, flows):
    """Take the traffic of a step off {name: [allowed, left]} in bytes.
    Returns the programs that have nothing left."""
    for name, (sent, received) in flows.items():
        if name in quotas:
            quotas[name][1] = max(quotas[name][1] - sent - received, 0)
    return sorted(name for name, item in quotas.items() if not item[1])


def address_change(known, address):
    """known: {"4": address, "6": address}, updated. Returns the previous
    address if the new one means another connection, else None.

    Both versions are remembered apart: requests may use one or the other.
    Windows changes the end of an IPv6 address every day, so only the network
    part (/64) of it counts.
    """
    try:
        new = ipaddress.ip_address(address)
    except ValueError:
        return None
    key = str(new.version)
    old, known[key] = known.get(key), str(new)
    if old is None:
        return None
    prefix = 32 if new.version == 4 else 64
    try:
        same = new in ipaddress.ip_network(f"{old}/{prefix}", strict=False)
    except ValueError:  # edited by hand
        return None
    return None if same else old


def _sums(days, year, month, count):
    """{program: bytes} of the first `count` days of a month."""
    found = {}
    for number in range(1, count + 1):
        date = datetime.date(year, month, number).isoformat()
        for name, (sent, received) in days.get(date, {}).items():
            found[name] = found.get(name, 0) + sent + received
    return found


def _change(new, old):
    if not old:
        return "раньше не было"
    percent = round(100 * (new - old) / old)
    return "столько же" if not percent else f"{percent:+d}%"


def month_lines(data, day=None):
    """This calendar month against the same days of the previous one."""
    now = datetime.date.fromisoformat(day or core.today())
    before = now.replace(day=1) - datetime.timedelta(days=1)
    count = min(now.day, calendar.monthrange(before.year, before.month)[1])
    days = data.get("days", {})
    new = _sums(days, now.year, now.month, now.day)
    old = _sums(days, before.year, before.month, count)
    total, earlier = sum(new.values()), sum(old.values())
    lines = [
        f"Этот месяц, 1–{now.day} число: {core.human(total)}",
        f"Прошлый месяц, 1–{count} число: {core.human(earlier)}"]
    if not earlier:
        return lines + ["", "За эти дни прошлого месяца записей нет: сравнить "
                        "пока не с чем."]
    lines.append(f"Изменение: {_change(total, earlier)}")
    if min(days) > before.replace(day=1).isoformat():
        lines += ["", "Внимание: прошлый месяц записан не с первого числа, "
                  "поэтому сравнение неполное."]
    changes = sorted(
        ((name, new.get(name, 0), old.get(name, 0)) for name in {*new, *old}),
        key=lambda row: (-abs(row[1] - row[2]), row[0]))
    lines += ["", "Кто изменился сильнее всего (сейчас ← тогда):"]
    for name, size, was in changes[:TOP_CHANGES]:
        if size != was:
            lines.append(f"  {core.printable(name)}: {core.human(size)} ← "
                         f"{core.human(was)} ({_change(size, was)})")
    return lines + ["", "Сегодняшний день ещё не закончился."]
