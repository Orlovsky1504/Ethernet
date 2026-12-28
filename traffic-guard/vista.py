"""Platform independent logic added in 1.45: shares of the programs for the
ring chart, the search of days by their traffic and the totals of the years."""
import csv
import datetime
import io

import analysis
import core

SLICES = 6  # programs shown on their own; the others are one more slice
OTHERS = "остальные"
PERIODS = ((1, "Сегодня"), (7, "7 дней"), (30, "30 дней"))


def shares(store, count, day=None):
    """[(program or OTHERS, bytes, share of 100)] of the last `count` days,
    the largest first and the others last."""
    now = datetime.date.fromisoformat(day or core.today())
    sizes = {}
    for back in range(count):
        date = (now - datetime.timedelta(days=back)).isoformat()
        for name, (sent, received) in store.usage(date).items():
            sizes[name] = sizes.get(name, 0) + sent + received
    found = sorted(((n, s) for n, s in sizes.items() if s),
                   key=lambda item: (-item[1], item[0]))
    total = sum(size for _, size in found)
    # A single program left over is shown by its name, not as "the others".
    if len(found) > SLICES + 1:
        rest = sum(size for _, size in found[SLICES:])
        found = found[:SLICES] + [(OTHERS, rest)]
    return [(name, size, 100 * size / total) for name, size in found]


def programs(data):
    """Names of all programs that have a record on some stored day."""
    return sorted({name for apps in data.get("days", {}).values()
                   for name in apps})


def heavy_days(data, least, program=None):
    """[{date, sent, received, top}] of the days with at least `least` bytes,
    the newest first. program: count only this one; top: the program that
    took the most that day."""
    rows = []
    for date in sorted(data.get("days", {}), reverse=True):
        apps = data["days"][date]
        chosen = ([apps[program]] if program in apps
                  else [] if program else list(apps.values()))
        sent = sum(pair[0] for pair in chosen)
        received = sum(pair[1] for pair in chosen)
        if not sent + received or sent + received < least:
            continue
        top = program or max(sorted(apps), key=lambda n: sum(apps[n]))
        rows.append({"date": date, "sent": sent, "received": received,
                     "top": top})
    return rows


def dotted(date):
    """"2026-03-05" -> "05.03.2026"."""
    return f"{date[8:]}.{date[5:7]}.{date[:4]}"


def year_rows(data):
    """[{year, months, sent, received}] of everything remembered, the newest
    year first."""
    years = {}
    for month, sent, received in analysis.months(data):
        item = years.setdefault(month[:4], [0, 0, 0])
        item[0] += 1
        item[1] += sent
        item[2] += received
    return [{"year": year, "months": months, "sent": sent,
             "received": received}
            for year, (months, sent, received) in sorted(years.items(),
                                                         reverse=True)]


def year_values(row):
    """The cells of one year: year, months, total, down, up, a month."""
    total = row["sent"] + row["received"]
    return (row["year"], row["months"], core.human(total),
            core.human(row["received"]), core.human(row["sent"]),
            core.human(total / row["months"]))


def years_csv(rows):
    text = io.StringIO()
    writer = csv.writer(text, delimiter=";", lineterminator="\n")
    writer.writerow(["year", "months_recorded", "sent_bytes",
                     "received_bytes"])
    for row in rows:
        writer.writerow([row[k] for k in
                         ("year", "months", "sent", "received")])
    return text.getvalue()
