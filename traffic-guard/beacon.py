"""Platform independent logic added in 1.36: the billing period by program,
whether a download fits the limits, a mark to count from, a weekly limit and
the trend of the speed."""
import csv
import datetime
import io
import time

import core
import insight
import tariff

TREND_LAST = 5       # the latest tests
TREND_BEFORE = 15    # compared with this many before them
TREND_LEAST = 3      # fewer earlier tests say nothing
TREND_CHANGE = 0.15  # smaller differences are the usual scatter
TOP = 30


def _date(text):
    return datetime.date.fromisoformat(text)


def _sums(days, first, last):
    """{program: bytes} of the stored days from first to last."""
    found = {}
    for date, apps in days.items():
        if first <= date <= last:
            for name, pair in apps.items():
                found[name] = found.get(name, 0) + sum(pair)
    return found


# ----- the billing period by program -----------------------------------------

def period_programs(store, day=None):
    """The billing period so far against the same number of days of the one
    before: {"start", "before_start", "before_end", "complete", "rows"}.

    rows: [(program, bytes, bytes before)], the largest first. "before" is
    None for every row if nothing of the earlier period is stored.
    """
    day = day or core.today()
    start_day = store.month()["day"]
    start = core.period_start(start_day, day)
    last_of_before = _date(start) - datetime.timedelta(days=1)
    before_start = core.period_start(start_day, last_of_before.isoformat())
    passed = _date(day) - _date(start)
    before_end = min(_date(before_start) + passed, last_of_before).isoformat()
    days = store.data["days"]
    now = _sums(days, start, day)
    known = any(before_start <= d <= before_end for d in days)
    before = _sums(days, before_start, before_end)
    names = {n for n, size in now.items() if size}
    rows = sorted(((n, now[n], before.get(n, 0) if known else None)
                   for n in names), key=lambda r: (-r[1], r[0]))
    return {"start": start, "before_start": before_start,
            "before_end": before_end,
            # Recording began later: the earlier figure is too small.
            "complete": known and min(days) <= before_start,
            "rows": rows}


def _dotted(date):
    return f"{date[8:]}.{date[5:7]}"


def _change(now, before):
    if before is None:
        return ""
    if not before:
        return "новое"
    percent = round(100 * (now - before) / before)
    return f"{percent:+d}%" if percent else "как было"


def period_lines(store, day=None):
    day = day or core.today()
    found = period_programs(store, day)
    rows, price = found["rows"], store.data.get("price")
    lines = [f"Расчётный период с {_dotted(found['start'])} по "
             f"{_dotted(day)}."]
    if not rows:
        return lines + ["", "За этот период ничего не записано."]
    total = sum(size for _, size, _ in rows)
    money = f", это {tariff.cost(total, price)}" if price else ""
    lines.append(f"Всего: {core.human(total)}{money}.")
    if rows[0][2] is None:
        lines.append("За прошлый период данных нет — сравнивать не с чем.")
    else:
        lines.append(f"Изменение — к тем же дням прошлого периода "
                     f"({_dotted(found['before_start'])}–"
                     f"{_dotted(found['before_end'])}).")
        if not found["complete"]:
            lines.append("Он записан не полностью: рост может быть завышен.")
    lines.append("")
    for name, size, before in rows[:TOP]:
        line = f"{core.human(size):>10}  {100 * size / total:5.1f}%  "
        if price:
            line += f"{tariff.cost(size, price):>10}  "
        change = _change(size, before)
        lines.append(line + name + (f"  ({change})" if change else ""))
    if len(rows) > TOP:
        rest = sum(size for _, size, _ in rows[TOP:])
        lines.append(f"{core.human(rest):>10}  ещё программ: {len(rows) - TOP}")
    return lines


def period_csv(store, day=None):
    text = io.StringIO()
    writer = csv.writer(text, delimiter=";", lineterminator="\n")
    writer.writerow(["program", "bytes", "bytes_previous_period"])
    for name, size, before in period_programs(store, day)["rows"]:
        if name.startswith(("=", "+", "-", "@")):
            name = "'" + name  # no spreadsheet formulas
        writer.writerow([name, size, "" if before is None else before])
    return text.getvalue()


# ----- will a download fit ----------------------------------------------------

def fit_lines(store, size, day=None):
    """What a download of this many bytes does to the limits, and how long it
    takes at the last measured speed."""
    day = day or core.today()
    lines = [f"Загрузка {core.human(size)}", ""]
    tests = [t for t in store.data.get("speed_tests", []) if t[1] > 0]
    if tests:
        seconds = insight.transfer_seconds(size / 1024 ** 3, tests[-1][1])
        minutes = max(round(seconds / 60), 1)
        spent = (f"{minutes // 60} ч {minutes % 60} мин" if minutes >= 60
                 else f"{minutes} мин")
        lines.append(f"По времени: около {spent} "
                     f"(последний замер {tests[-1][1]:g} Мбит/с).")
    else:
        lines.append("По времени: сначала сделайте тест скорости.")
    limits = []
    total = store.data.get("total_limit", 0) * 1024 * 1024
    if total:
        limits.append(("Дневной лимит", total, sum(store.totals(day))))
    week = store.data.get("week_limit", 0) * 1024 * 1024
    if week:
        limits.append(("Недельный лимит", week, week_used(store.data, day)))
    quota = store.month_quota(day) * 1024 * 1024
    if quota:
        limits.append(("Месячный лимит", quota, store.month_used(day)))
    for title, limit, used in limits:
        left = max(limit - used, 0)
        if size <= left:
            lines.append(f"✓ {title}: влезает, останется "
                         f"{core.human(left - size)}.")
        else:
            lines.append(f"✗ {title}: не хватает {core.human(size - left)} "
                         f"(осталось {core.human(left)}).")
    if not limits:
        lines.append("Лимиты не заданы — ограничений по объёму нет.")
    price = store.data.get("price")
    if price:
        lines.append(f"Стоимость по цене гигабайта: {tariff.cost(size, price)}.")
    return lines


# ----- a mark to count from ---------------------------------------------------

def make_mark(data, now=None):
    """Remembers the moment: the day and what was counted in it until now."""
    now = time.time() if now is None else now
    day = datetime.date.fromtimestamp(now).isoformat()
    return {"time": int(now), "day": day,
            "seen": {n: list(c) for n, c in data["days"].get(day, {}).items()}}


def since_mark(data, mark):
    """{program: [sent, received]} counted after the mark."""
    sums = {}
    for date, apps in data["days"].items():
        if date < mark["day"]:
            continue
        for name, pair in apps.items():
            item = sums.setdefault(name, [0, 0])
            item[0] += pair[0]
            item[1] += pair[1]
    # Without the day of the mark there is nothing to take the snapshot from.
    seen = mark["seen"] if mark["day"] in data["days"] else {}
    for name, pair in seen.items():
        if name in sums:  # not below zero after statistics were removed
            sums[name] = [max(a - b, 0) for a, b in zip(sums[name], pair)]
    return {n: c for n, c in sums.items() if sum(c)}


def mark_lines(data, mark):
    when = time.strftime("%d.%m.%Y %H:%M", time.localtime(mark["time"]))
    found = since_mark(data, mark)
    sent = sum(c[0] for c in found.values())
    received = sum(c[1] for c in found.values())
    lines = [f"С отметки {when}", "",
             f"Всего: {core.human(sent + received)} (скачано "
             f"{core.human(received)}, отдано {core.human(sent)})"]
    if data["days"] and min(data["days"]) > mark["day"]:
        lines.append(f"Дни старше {core.KEEP_DAYS} уже удалены: сумма неполная.")
    if found:
        lines.append("")
        top = sorted(found.items(), key=lambda i: (-sum(i[1]), i[0]))
        lines += [f"{core.human(sum(c)):>10}  {n}" for n, c in top[:TOP]]
    return lines


# ----- the limit of a week ----------------------------------------------------

def week_start(day=None):
    """The Monday of the week of the day."""
    date = _date(day or core.today())
    return (date - datetime.timedelta(days=date.weekday())).isoformat()


def week_used(data, day=None):
    day = day or core.today()
    return sum(_sums(data["days"], week_start(day), day).values())


def week_notice(data, day=None):
    """(100 or 80, limit in MB) newly reached this week, else None. Remembers
    what was said in data["week_warned"]."""
    mb = data.get("week_limit", 0)
    if not mb:
        return None
    day = day or core.today()
    used, limit = week_used(data, day), mb * 1024 * 1024
    # 80 stands for "the early warning was given", whatever its share.
    level = (100 if used >= limit
             else 80 if used >= core.warn_share(data) * limit else 0)
    if not level:
        return None
    monday = week_start(day)
    told = data.get("week_warned")
    if told and told[0] == monday and told[1] >= level:
        return None
    data["week_warned"] = [monday, level]
    return level, mb


# ----- the trend of the speed -------------------------------------------------

def _median(values):
    ordered = sorted(values)
    middle = len(ordered) // 2
    return (ordered[middle] + ordered[-middle - 1]) / 2


def trend_lines(data):
    lines = []
    for key, title in (("speed_tests", "Загрузка"), ("upload_tests", "Отдача")):
        speeds = [t[1] for t in data.get(key, []) if t[1] > 0]
        recent = speeds[-TREND_LAST:]
        earlier = speeds[:-TREND_LAST][-TREND_BEFORE:]
        if len(earlier) < TREND_LEAST:
            need = TREND_LAST + TREND_LEAST
            lines.append(f"{title}: мало замеров ({len(speeds)} из {need}).")
            continue
        now, before = _median(recent), _median(earlier)
        change = (now - before) / before
        verdict = ("стало медленнее" if change <= -TREND_CHANGE
                   else "стало быстрее" if change >= TREND_CHANGE
                   else "без заметных изменений")
        lines.append(f"{title}: {verdict} — сейчас обычно {now:.1f} Мбит/с, "
                     f"раньше {before:.1f} ({change:+.0%}).")
    lines += ["", f"Сравниваются последние {TREND_LAST} замеров с "
              f"предыдущими (до {TREND_BEFORE}); берётся середина ряда, чтобы "
              "один неудачный замер не портил картину."]
    return lines
