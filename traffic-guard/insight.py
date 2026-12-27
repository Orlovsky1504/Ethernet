"""Platform independent numbers behind the 1.8 tools: periods of the table,
daily allowance, statistics, download time, ping and the text summary."""
import datetime
import re

import core

PERIODS = (("today", "Сегодня"), ("session", "С запуска"),
           ("yesterday", "Вчера"), ("week", "7 дней"),
           ("days30", "30 дней"), ("billing", "Расчётный период"))


def _date(day):
    return datetime.date.fromisoformat(day or core.today())


def _back(last, count):
    return [(last - datetime.timedelta(days=i)).isoformat()
            for i in range(count - 1, -1, -1)]


def period_dates(key, start_day=1, day=None):
    """The dates of a period of the table, oldest first."""
    now = _date(day)
    if key == "yesterday":
        return [(now - datetime.timedelta(days=1)).isoformat()]
    if key == "billing":
        start = _date(core.period_start(start_day, now.isoformat()))
        return _back(now, (now - start).days + 1)
    return _back(now, {"week": 7, "days30": 30}.get(key, 1))


def period_usage(store, key, day=None):
    """{program: [sent, received]} summed over the period."""
    sums = {}
    for date in period_dates(key, store.month()["day"], day):
        for name, (sent, received) in store.usage(date).items():
            item = sums.setdefault(name, [0, 0])
            item[0] += sent
            item[1] += received
    return sums


def days_left(start_day, day=None):
    """Days of the billing month that are left, today included."""
    now = _date(day)
    start = _date(core.period_start(start_day, now.isoformat()))
    # No period is longer than 31 days, so 32 days on is in the next one.
    following = _date(core.period_start(
        start_day, (start + datetime.timedelta(days=32)).isoformat()))
    return (following - now).days


def daily_allowance(store, day=None):
    """Bytes a day that keep the month within its limit, or None without one.

    The rest of the limit, counted from this morning, over the days that are
    left: the figure does not shrink while today's share is being used.
    """
    rule = store.month()
    if not rule["mb"]:
        return None
    day = day or core.today()
    before = max(store.month_used(day) - sum(store.totals(day)), 0)
    quota = store.month_quota(day) * 1024 * 1024
    return max(quota - before, 0) // days_left(rule["day"], day)


def stats(history, unfinished=None):
    """(average a day, (date, bytes) of the largest day) or None.

    Days before the first recorded one are not counted into the average, and
    neither is the unfinished day if there are others.
    """
    sizes = [(date, sent + received) for date, sent, received in history]
    while sizes and not sizes[0][1]:
        del sizes[0]
    if not sizes:
        return None
    full = [s for date, s in sizes if date != unfinished]
    full = full or [s for _, s in sizes]
    return (sum(full) // len(full),
            max(sizes, key=lambda item: item[1]))


def transfer_seconds(gigabytes, mbit):
    """How long a download takes at the measured speed."""
    return gigabytes * 1024 ** 3 / (mbit * 125_000)


def ping_stats(times):
    """times: ms or None per attempt. None if nothing answered."""
    good = [t for t in times if t is not None]
    if not good:
        return None
    steps = [abs(a - b) for a, b in zip(good, good[1:])]
    return {"min": min(good), "max": max(good),
            "avg": sum(good) / len(good),
            "jitter": sum(steps) / max(len(steps), 1),
            "loss": 100 * (len(times) - len(good)) / len(times)}


def ping_verdict(found):
    if found["loss"] > 3 or found["avg"] > 150 or found["jitter"] > 30:
        return "Плохо для игр и звонков: будут рывки и задержки."
    if found["loss"] > 0 or found["avg"] > 70 or found["jitter"] > 10:
        return "Терпимо: звонки пройдут, в быстрых играх задержка заметна."
    return "Отлично подходит для игр и звонков."


def summary(store, day=None):
    """Plain text about today, to paste into a chat or a ticket."""
    day = day or core.today()
    sent, received = store.totals(day)
    lines = [f"TrafficGuard, {day}",
             f"Сегодня: {core.human(sent + received)} (скачано "
             f"{core.human(received)}, отдано {core.human(sent)})"]
    month = store.month()
    used = store.month_used(day)
    line = f"За расчётный период: {core.human(used)}"
    if month["mb"]:
        line += f" из {core.human(store.month_quota(day) * 1024 * 1024)}"
    if store.data.get("price"):
        import tariff  # it imports this module
        line += f", стоимость ≈ {tariff.cost(used, store.data['price'])}"
    lines.append(line)
    top = sorted(store.usage(day).items(), key=lambda i: (-sum(i[1]), i[0]))
    if top:
        lines.append("Больше всего сегодня:")
        lines += [f"  {name}: {core.human(sum(v))}" for name, v in top[:5]]
    return "\n".join(lines)


def bit_rate(speed):
    """Bytes a second as providers count them: decimal bits."""
    bits = speed * 8
    if bits < 1000:
        return f"{bits:.0f} бит/с"
    if round(bits / 1000, 1) < 1000:
        return f"{bits / 1000:.1f} Кбит/с"
    if round(bits / 1e6, 1) < 100:
        return f"{bits / 1e6:.1f} Мбит/с"
    if round(bits / 1e6) < 1000:  # no decimal: it has to fit on a card
        return f"{bits / 1e6:.0f} Мбит/с"
    return f"{bits / 1e9:.1f} Гбит/с"


def is_off(text):
    """Empty or zero, however it is written: "", "0", "0,00"."""
    compact = "".join((text or "").split()).replace(",", ".")
    return not compact or bool(re.fullmatch(r"0+(\.0*)?|\.0+", compact))


def parse_number(text):
    """A positive number typed with a comma or a dot, else None."""
    try:
        # split() also drops the no-break spaces of copied prices.
        value = float("".join((text or "").split()).replace(",", "."))
    except ValueError:
        return None
    return value if 0 < value < float("inf") else None


UNITS = {"": 1, "м": 1, "мб": 1, "m": 1, "mb": 1,
         "г": 1024, "гб": 1024, "g": 1024, "gb": 1024,
         "т": 1024 ** 2, "тб": 1024 ** 2, "t": 1024 ** 2, "tb": 1024 ** 2}


def parse_size(text, highest):
    """Whole MB from "500", "1,5 ГБ" or "1 TB"; 0 is allowed, else None."""
    compact = "".join((text or "").split()).lower().replace(",", ".")
    number = compact.rstrip("".join(set("".join(UNITS))))
    factor = UNITS.get(compact[len(number):])
    try:
        value = float(number)
    except ValueError:
        return None
    if factor is None or not 0 <= value * factor <= highest:
        return None
    mb = round(value * factor)
    return None if value and not mb else mb  # "0,1" must not remove a limit


def split_address(text):
    """(host, port or None) from what people paste: a link, "host:port"."""
    text = (text or "").strip()
    if "://" in text:
        text = text.split("://", 1)[1]
    for mark in "/?#":
        text = text.split(mark, 1)[0]
    text = text.rsplit("@", 1)[-1]
    port = None
    if text.startswith("["):              # [IPv6]:port
        host, _, rest = text[1:].partition("]")
        digits = rest[1:] if rest.startswith(":") else ""
    elif text.count(":") == 1:
        host, digits = text.split(":")
    else:
        host, digits = text, ""
    if digits.isascii() and digits.isdigit() and 0 < int(digits) < 65536:
        port = int(digits)
    return host.strip(), port


def join_address(host, port):
    """The opposite of split_address: an IPv6 address needs brackets."""
    return f"[{host}]:{port}" if ":" in host else f"{host}:{port}"


def parse_trace(text):
    """(address, country or "") from Cloudflare's trace page, else None."""
    fields = dict(line.split("=", 1) for line in text.splitlines()
                  if "=" in line)
    address = fields.get("ip", "")
    if not address or len(address) > 45 or set(address.lower()) - set(
            "0123456789abcdef.:"):
        return None
    country = fields.get("loc", "")
    return address, country if len(country) == 2 and country.isalpha() else ""


def compare(store, count, day=None):
    """Change in percent of the last days against the same number before
    them, or None if the earlier days are not fully recorded."""
    if count * 2 > core.KEEP_DAYS:
        return None
    dates = period_dates("today", day=day)
    dates = _back(_date(dates[0]), count * 2)
    recorded = store.data["days"]
    if not recorded or min(recorded) > dates[0]:
        return None
    before = sum(sum(store.totals(d)) for d in dates[:count])
    now = sum(sum(store.totals(d)) for d in dates[count:])
    return round(100 * (now - before) / before) if before else None


def program_summary(store, name, paths, day=None):
    """Plain text about one program, to paste into a chat."""
    history = store.app_history(name, 30, day)
    lines = [name]
    for count, title in ((1, "Сегодня"), (7, "7 дней"), (30, "30 дней")):
        sent = sum(s for _, s, _ in history[-count:])
        received = sum(r for _, _, r in history[-count:])
        lines.append(f"{title}: {core.human(sent + received)} (скачано "
                     f"{core.human(received)}, отдано {core.human(sent)})")
    return "\n".join(lines + list(paths))
