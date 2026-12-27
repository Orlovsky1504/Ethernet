"""Platform independent logic added in 1.35: all recorded programs, unusual
days, the traffic of the night and the time a file or folder takes to send."""
import csv
import datetime
import io
import os

import core
import insight

UNUSUAL_LEAST_DAYS = 7          # fewer days say nothing about the usual one
UNUSUAL_TIMES = 2               # times the usual day
UNUSUAL_EXTRA = 100 * 1024 ** 2  # or a quiet computer is always "unusual"
NIGHT = (0, 7)                  # hours, the end not included
NIGHT_DAYS = 30
MAX_FILES = 200_000             # of a folder; more would take minutes
TYPICAL_MBIT = (10, 50, 100)


def catalog(data):
    """[{name, first, last, days, total, average}] of every program that has
    used the network in the stored days, the largest first."""
    found = {}
    for date in sorted(data.get("days", {})):
        for name, pair in data["days"][date].items():
            size = sum(pair)
            if not size:
                continue
            item = found.setdefault(name, {
                "name": name, "first": date, "days": 0, "total": 0})
            item["last"] = date
            item["days"] += 1
            item["total"] += size
    for item in found.values():
        item["average"] = item["total"] // item["days"]
    return sorted(found.values(), key=lambda i: (-i["total"], i["name"]))


def catalog_csv(rows):
    text = io.StringIO()
    writer = csv.writer(text, delimiter=";", lineterminator="\n")
    writer.writerow(["program", "first_day", "last_day", "active_days",
                     "total_bytes", "average_bytes"])
    for row in rows:
        name = row["name"]
        if name.startswith(("=", "+", "-", "@")):
            name = "'" + name  # no spreadsheet formulas
        writer.writerow([name, row["first"], row["last"], row["days"],
                         row["total"], row["average"]])
    return text.getvalue()


def dotted(date):
    return f"{date[8:]}.{date[5:7]}.{date[:4]}"


def unusual_days(data, day=None):
    """(usual bytes a day, [(date, bytes, [(program, bytes)])]) with the
    newest first, or None while there are too few days. Today is not over and
    is left out."""
    day = day or core.today()
    days = data.get("days", {})
    totals = {d: sum(sum(p) for p in apps.values())
              for d, apps in days.items() if d < day}
    sizes = sorted(v for v in totals.values() if v)
    if len(sizes) < UNUSUAL_LEAST_DAYS:
        return None
    middle = len(sizes) // 2
    usual = (sizes[middle] + sizes[~middle]) // 2
    found = []
    for date in sorted(totals, reverse=True):
        size = totals[date]
        if size >= UNUSUAL_TIMES * usual and size - usual >= UNUSUAL_EXTRA:
            top = sorted(((n, sum(p)) for n, p in days[date].items()),
                         key=lambda item: (-item[1], item[0]))[:3]
            found.append((date, size, top))
    return usual, found


def unusual_lines(data, day=None):
    result = unusual_days(data, day)
    if result is None:
        return [f"Нужно хотя бы {UNUSUAL_LEAST_DAYS} дней с записанным "
                "трафиком (не считая сегодняшнего)."]
    usual, found = result
    lines = [f"Обычный день: {core.human(usual)} (половина дней меньше, "
             "половина больше).",
             f"Необычный — от {UNUSUAL_TIMES} раз больше обычного.", ""]
    if not found:
        return lines + ["Таких дней не было."]
    for date, size, top in found:
        times = f" — в {size / usual:.1f} раза больше" if usual else ""
        lines.append(f"{dotted(date)}: {core.human(size)}{times}")
        lines += [f"    {core.human(part):>10}  {name}"
                  for name, part in top if part]
    return lines


def in_hours(hour, start, end):
    """Also over midnight: 23..7."""
    return start <= hour < end if start < end else hour >= start or hour < end


def night_usage(data, start, end, day=None, count=NIGHT_DAYS):
    """[(date, bytes of those hours, bytes of all hours)], newest first, of the
    last calendar days that have hours recorded."""
    last = datetime.date.fromisoformat(day or core.today())
    result = []
    for back in range(count):
        date = (last - datetime.timedelta(days=back)).isoformat()
        hours = data.get("hours", {}).get(date)
        if hours and any(hours):
            night = sum(v for h, v in enumerate(hours)
                        if in_hours(h, start, end))
            result.append((date, night, sum(hours)))
    return result


def night_lines(data, start, end, day=None):
    rows = night_usage(data, start, end, day)
    title = f"Ночные часы: с {start:02d}:00 до {end:02d}:00"
    if not rows:
        return [title, "", "Расход по часам пока не записан."]
    night = sum(n for _, n, _ in rows)
    total = sum(t for _, _, t in rows)
    lines = [title, "",
             f"Дней с записями: {len(rows)} (из последних {NIGHT_DAYS}).",
             f"Ночью: {core.human(night)} — {100 * night / total:.0f}% "
             f"из {core.human(total)}.",
             f"В среднем за ночь: {core.human(night // len(rows))}.", "",
             "По дням (ночью / всего):"]
    lines += [f"  {dotted(date)}  {core.human(n):>10} / {core.human(t)}"
              for date, n, t in rows]
    return lines


def path_size(path, limit=MAX_FILES):
    """(bytes, files, complete) of a file or folder. Links are not followed;
    complete is False if something could not be read or there is too much."""
    if os.path.isfile(path):
        return os.path.getsize(path), 1, True
    if not os.path.isdir(path):
        raise OSError("Такого файла или папки нет")
    total, files, problems = 0, 0, []
    for folder, _, names in os.walk(path, onerror=problems.append):
        for name in names:
            if files >= limit:
                return total, files, False
            full = os.path.join(folder, name)
            try:
                if os.path.islink(full):
                    continue
                total += os.path.getsize(full)
            except OSError as error:
                problems.append(error)
                continue
            files += 1
    return total, files, not problems


def span(seconds):
    if seconds < 60:
        return "меньше минуты"
    minutes = round(seconds / 60)
    days, minutes = divmod(minutes, 24 * 60)
    hours, minutes = divmod(minutes, 60)
    if days:
        return f"{days} дн. {hours} ч"
    return f"{hours} ч {minutes} мин" if hours else f"{minutes} мин"


def transfer_lines(data, size, files, complete=True):
    """How long it takes, at the last measured speeds or at typical ones."""
    lines = [f"Размер: {core.human(size)}, файлов: {files}"
             + ("" if complete else " (подсчитано не всё)") + ".", ""]
    for key, title in (("upload_tests", "Отправить"),
                       ("speed_tests", "Скачать")):
        tests = data.get(key) or []
        if tests and tests[-1][1] > 0:
            mbit = tests[-1][1]
            seconds = insight.transfer_seconds(size / 1024 ** 3, mbit)
            lines.append(f"{title} (последний замер {mbit:g} Мбит/с): "
                         f"{span(seconds)}")
        else:
            lines.append(f"{title} (замера ещё не было):")
            lines += [f"    при {mbit} Мбит/с: " + span(
                insight.transfer_seconds(size / 1024 ** 3, mbit))
                for mbit in TYPICAL_MBIT]
    return lines
