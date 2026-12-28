"""Platform independent logic added in 1.44: sorting of the tables by their
headings, the totals of the weeks, the search typed with the wrong keyboard
layout and the daily limit of the upload."""
import csv
import datetime
import io
import re

import core
import smart

MB = 1024 * 1024
ARROWS = (" ▲", " ▼")
CORNERS = (("lt", "Слева сверху"), ("rt", "Справа сверху"),
           ("lb", "Слева снизу"), ("rb", "Справа снизу"))
EDGE = 12          # pixels between the mini window and the edge of the screen
TASKBAR = 60       # pixels left free below it

_UNITS = {"Б": 1, "КБ": 1024, "МБ": MB, "ГБ": 1024 * MB,
          "ТБ": 1024 * 1024 * MB}
_SIZE = re.compile(r"^([+−-]?\d+(?:[.,]\d+)?) ?(Б|КБ|МБ|ГБ|ТБ)(?:/с)?(?!\w)")
_BITS = re.compile(r"^([+−-]?\d+(?:[.,]\d+)?) ?Мбит/с")
_TIME = re.compile(r"^(?:(\d+) ч)? ?(?:(\d+) мин)? ?(?:(\d+) с)?$")
_DATE = re.compile(r"^(\d\d)\.(\d\d)(?:\.(\d{4}))?(?: (\d\d):(\d\d))?(?:–.*)?$")
_ISO = re.compile(r"^(\d{4})-(\d\d)-(\d\d)$")
_NUMBER = re.compile(r"^([+−-]?\d+(?:[.,]\d+)?)(?: ?%| из \d+| мс| дн\.)?$")


def _float(text):
    return float(text.replace(",", ".").replace("−", "-"))


def natural(text):
    """"file2" before "file10", without regard to case."""
    return tuple((1, int(part), "") if part.isdecimal() else (0, 0, part)
                 for part in re.split(r"(\d+)", text.casefold()) if part)


def _day(match, today):
    day, month, year, hour, minute = match.groups()
    try:
        found = datetime.datetime(int(year or today.year), int(month),
                                  int(day), int(hour or 0), int(minute or 0))
        # A date without a year that is still to come was in the last one.
        if not year and found.date() > today:
            found = found.replace(year=today.year - 1)
    except ValueError:
        return None
    return found.toordinal() + (found.hour * 60 + found.minute) / 1440


def value_of(text, today=None):
    """The number a cell of a table stands for, or None for plain text."""
    today = today or datetime.date.today()
    text = str(text).strip()
    found = _SIZE.match(text)
    if found:
        return _float(found[1]) * _UNITS[found[2]]
    found = _BITS.match(text)
    if found:
        return _float(found[1]) * 125_000
    found = _TIME.match(text)
    if found and any(found.groups()):
        hours, minutes, seconds = (int(v or 0) for v in found.groups())
        return hours * 3600 + minutes * 60 + seconds
    found = _DATE.match(text)
    if found:
        return _day(found, today)
    found = _ISO.match(text)
    if found:
        try:
            return datetime.date(*map(int, found.groups())).toordinal()
        except ValueError:
            return None
    found = _NUMBER.match(text)
    return _float(found[1]) if found else None


def sorted_items(cells, descending, names=False, today=None):
    """[item] in the order of its cell; empty cells are always last.

    cells: [(item, text)]; names: the column holds names, "1e3" is no number.
    """
    filled, empty = [], []
    for item, text in cells:
        text = str(text).strip()
        if text in ("", "—", "?"):
            empty.append(item)
            continue
        value = None if names else value_of(text, today)
        key = (1, (), natural(text)) if value is None else (0, (value,), ())
        filled.append((key, item))
    filled.sort(key=lambda pair: pair[0], reverse=descending)
    return [item for _, item in filled] + empty


def without_arrow(title):
    for arrow in ARROWS:
        title = title.removesuffix(arrow)
    return title


def search_variant(query, texts):
    """The query as typed, or, when that finds nothing, as typed with the
    other keyboard layout: "сркщьу" finds "chrome"."""
    if not query:
        return query
    lowered = [text.lower() for text in texts]
    for variant in (query, *(query.translate(t) for t in smart.LAYOUTS)):
        if any(variant in text for text in lowered):
            return variant
    return query


# ----- totals of the weeks ---------------------------------------------------

def week_rows(store, day=None):
    """[{"start", "end", "days", "sent", "received", "change"}] of the weeks
    with a record, the newest first. change: per cent of the daily average
    against the week before, None without one."""
    day = day or core.today()
    weeks = {}
    for date in store.data["days"]:
        if date > day:
            continue
        now = datetime.date.fromisoformat(date)
        start = now - datetime.timedelta(days=now.weekday())
        item = weeks.setdefault(start, [0, 0, 0])
        sent, received = store.totals(date)
        item[0] += sent
        item[1] += received
        item[2] += 1
    rows = []
    for start in sorted(weeks, reverse=True):
        sent, received, days = weeks[start]
        before = weeks.get(start - datetime.timedelta(days=7))
        change = None
        if before and before[0] + before[1]:
            usual = (before[0] + before[1]) / before[2]
            change = round(100 * ((sent + received) / days - usual) / usual)
        rows.append({"start": start.isoformat(),
                     "end": (start + datetime.timedelta(days=6)).isoformat(),
                     "days": days, "sent": sent, "received": received,
                     "change": change})
    return rows


def week_values(row):
    """The cells of one week: period, days, total, down, up, a day, change."""
    total = row["sent"] + row["received"]
    start, end = row["start"], row["end"]
    change = row["change"]
    return (f"{start[8:]}.{start[5:7]}–{end[8:]}.{end[5:7]}", row["days"],
            core.human(total), core.human(row["received"]),
            core.human(row["sent"]), core.human(total / row["days"]),
            "—" if change is None else f"{change:+d}%")


def weeks_csv(rows):
    text = io.StringIO()
    writer = csv.writer(text, delimiter=";", lineterminator="\n")
    writer.writerow(["week_start", "week_end", "days_recorded", "sent_bytes",
                     "received_bytes"])
    for row in rows:
        writer.writerow([row[k] for k in
                         ("start", "end", "days", "sent", "received")])
    return text.getvalue()


# ----- the log of transfers by program ---------------------------------------

def transfer_summary(records):
    """[(program, count, bytes, seconds)] with the largest first."""
    found = {}
    for _, seconds, name, sent, received, _ in records:
        item = found.setdefault(name, [0, 0, 0])
        item[0] += 1
        item[1] += sent + received
        item[2] += seconds
    return sorted(((name, *item) for name, item in found.items()),
                  key=lambda r: (-r[2], r[0]))


# ----- the daily limit of the upload -----------------------------------------

def upload_reached(data, sent, day):
    """The limit in MB if the upload of today has newly reached it."""
    mb = data.get("upload_day_mb")
    if not mb or sent < mb * MB or data.get("upload_day_told") == day:
        return None
    data["upload_day_told"] = day
    return mb


# ----- the place of the mini window ------------------------------------------

def corner(which, width, height, screen_width, screen_height):
    """(x, y) of a window of this size in a corner: "lt", "rt", "lb", "rb"."""
    x = EDGE if which[0] == "l" else screen_width - width - EDGE
    y = EDGE if which[1] == "t" else screen_height - height - TASKBAR
    return max(x, 0), max(y, 0)
