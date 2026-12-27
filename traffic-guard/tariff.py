"""Platform independent logic added in 1.12: cost of traffic, the billing
period day by day, the daily norm, facts about a program, the table as text
and the search in the journal."""
import datetime

import core
import insight

CURRENCY = "₽"


def cost(size, price):
    """"1 234,50 ₽" for the bytes at a price per gigabyte, "" without one."""
    if not price:
        return ""
    text = f"{size / 1024 ** 3 * price:,.2f}"
    return text.replace(",", " ").replace(".", ",") + " " + CURRENCY


def period(store, day=None):
    """The billing period that contains the day, for the chart and its text.

    "points" has one item for every date of the period: (date, bytes used
    from its start up to the end of that date, or None for a future date).
    """
    day = day or core.today()
    start_day = store.month()["day"]
    start = core.period_start(start_day, day)
    left = insight.days_left(start_day, day)  # today included
    first = datetime.date.fromisoformat(start)
    last = (datetime.date.fromisoformat(day)
            + datetime.timedelta(days=left - 1))
    points, used = [], 0
    carry = store.carry(day)  # the correction by the figure of the operator
    for offset in range((last - first).days + 1):
        date = (first + datetime.timedelta(days=offset)).isoformat()
        if date <= day:
            used += sum(store.totals(date))
            points.append((date, max(used + carry, 0)))
        else:
            points.append((date, None))
    return {"start": start, "end": last.isoformat(), "used": store.month_used(day),
            "left": left, "points": points,
            "quota": store.month_quota(day) * 1024 * 1024}


def over_norm(store, day=None):
    """(used today, allowed for today) when the allowance is exceeded.

    A used up monthly limit has a warning of its own, so it is not repeated.
    """
    day = day or core.today()
    allowed = insight.daily_allowance(store, day)
    used = sum(store.totals(day))
    return (used, allowed) if allowed and used > allowed else None


def program_facts(store, name, day=None):
    """A line about the stored history of one program, or ""."""
    day = day or core.today()
    sizes = {date: sum(apps[name]) for date, apps in store.data["days"].items()
             if name in apps and date <= day and sum(apps[name])}
    if not sizes:
        return ""
    first = min(sizes)
    biggest = max(sizes, key=lambda date: (sizes[date], date))
    return (f"В истории с {first[8:]}.{first[5:7]} · дней в сети: "
            f"{len(sizes)} · в среднем {core.human(sum(sizes.values()) // len(sizes))}"
            f" за такой день · максимум {core.human(sizes[biggest])} "
            f"({biggest[8:]}.{biggest[5:7]})")


def _cell(value, separator):
    text = " ".join(str(value).split())  # no tabs or line breaks in a cell
    if text.startswith(("=", "+", "-", "@")):
        text = "'" + text  # no spreadsheet formulas
    if separator in text or '"' in text:
        text = '"' + text.replace('"', '""') + '"'
    return text


def table_text(headings, rows, separator):
    """The table as it is shown: ";" for a CSV file, a tab for pasting."""
    return "".join(separator.join(_cell(v, separator) for v in row) + "\n"
                   for row in (headings, *rows))


def find_lines(lines, query):
    """Lines that contain every word of the query, in any letter case."""
    words = (query or "").lower().split()
    return [line for line in lines
            if all(word in line.lower() for word in words)]
