"""Platform independent logic added in 1.16: totals by month, what has grown in
a week, speed against the tariff and a report for the provider."""
import datetime
import time

import core

WEEK = 7
GROWTH_ROWS = 30


def months(data):
    """[(\"YYYY-MM\", sent, received)], oldest first.

    The days are kept for two months only; the archive remembers the rest. A
    month that is still fully in the days is never shown smaller than they are.
    """
    found = {m: list(v) for m, v in data.get("archive", {}).items()}
    for month, (sent, received) in core.month_sums(data["days"]).items():
        item = found.setdefault(month, [0, 0])
        item[0], item[1] = max(item[0], sent), max(item[1], received)
    return [(m, *found[m]) for m in sorted(found) if sum(found[m])]


def month_title(month):
    """"2026-03" -> "03.2026"."""
    return f"{month[5:7]}.{month[:4]}"


def growth(store, day=None):
    """What the last finished week took compared with the week before.

    None while the earlier week has no record at all, else a list of
    (program, bytes before, bytes now), the largest growth first. Today is not
    over, so it belongs to neither week.
    """
    today = datetime.date.fromisoformat(day or core.today())

    def week(first_back):
        sums = {}
        dates = [(today - datetime.timedelta(days=first_back + i)).isoformat()
                 for i in range(WEEK)]
        for date in dates:
            for name, pair in store.usage(date).items():
                sums[name] = sums.get(name, 0) + sum(pair)
        return sums, any(date in store.data["days"] for date in dates)

    now, _ = week(1)
    before, recorded = week(1 + WEEK)
    if not recorded:
        return None
    rows = [(n, before.get(n, 0), now.get(n, 0)) for n in set(now) | set(before)]
    rows = [r for r in rows if r[1] != r[2]]
    return sorted(rows, key=lambda r: (r[1] - r[2], r[0]))[:GROWTH_ROWS]


def change_text(before, now):
    sign = "+" if now >= before else "−"
    text = sign + core.human(abs(now - before))
    if before:
        text += f" ({sign}{abs(now - before) * 100 / before:.0f}%)"
    else:
        text += " (новое)"
    return text


def share_of_tariff(mbit, tariff):
    """"63% тарифа", or "" without a tariff."""
    return f"{mbit * 100 / tariff:.0f}% тарифа" if tariff else ""


def speed_rows(data, key="speed_tests"):
    """[(\"dd.mm HH:MM\", Mbit/s)] of the kept tests, the newest first."""
    return [(time.strftime("%d.%m %H:%M", time.localtime(when)), mbit)
            for when, mbit, _ in reversed(data.get(key, []))]


def _length(seconds):
    hours, rest = divmod(int(seconds), 3600)
    if hours:
        return f"{hours} ч {rest // 60} мин"
    return f"{rest // 60} мин {rest % 60} с" if rest >= 60 else f"{rest} с"


def provider_report(data, days=30, now=None):
    """Plain text about outages and measured speed, for a support request.

    Only what was recorded is said: outages are seen while the program runs
    and watches the connection, so no share of "uptime" is claimed.
    """
    now = time.time() if now is None else now
    since = now - days * 86400

    def stamp(when, form="%d.%m.%Y %H:%M"):
        return time.strftime(form, time.localtime(when))

    lines = [f"Отчёт о связи за {days} дн. (TrafficGuard, {stamp(now)})", ""]
    outages = [o for o in data.get("outages", []) if o[1] >= since]
    if outages:
        total = sum(end - start for start, end in outages)
        longest = max(outages, key=lambda o: o[1] - o[0])
        lines.append(f"Обрывов интернета: {len(outages)}, всего без связи "
                     f"{_length(total)}.")
        lines.append(f"Самый долгий: {stamp(longest[0])}, "
                     f"{_length(longest[1] - longest[0])}.")
        for start, end in outages:
            same = stamp(start, "%x") == stamp(end, "%x")
            until = stamp(end, "%H:%M" if same else "%d.%m.%Y %H:%M")
            lines.append(f"  {stamp(start)} — {until}  "
                         f"({_length(end - start)})")
    else:
        lines.append("Обрывов не записано.")
    tariff = data.get("tariff_mbit")
    if tariff:
        lines += ["", f"Скорость по тарифу: {tariff:g} Мбит/с."]
    for key, title in (("speed_tests", "Загрузка"), ("upload_tests", "Отдача")):
        tests = [t for t in data.get(key, []) if t[0] >= since]
        if not tests:
            continue
        rates = [t[1] for t in tests]
        average = sum(rates) / len(rates)
        line = (f"{title}: замеров {len(rates)}, средняя {average:.1f} Мбит/с, "
                f"от {min(rates):.1f} до {max(rates):.1f}")
        # A tariff names the download speed; upload is often another figure.
        if tariff and key == "speed_tests":
            line += f"; в среднем {share_of_tariff(average, tariff)}"
        lines += ["", line + "."]
        lines += [f"  {stamp(when)}  {mbit:.1f} Мбит/с ({server})"
                  for when, mbit, server in tests]
    lines += ["", "Обрывы учитываются, только пока программа запущена и "
              "включено «Следить за связью»."]
    return "\n".join(lines)
