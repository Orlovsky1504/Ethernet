"""Platform independent logic added in 1.24: busy Wi-Fi channels, the signal
of the own network, the time left of a limit at the present speed, rules of
programs that are gone and the hours of the week that take the most."""
import datetime
import ntpath
import os

import core
import qr

# ----- Wi-Fi channels ---------------------------------------------------------

CHOICES_24 = (1, 6, 11)  # the channels of 2.4 GHz that do not overlap
CHOICES_5 = (36, 40, 44, 48, 149, 153, 157, 161)  # no radar pauses on these


def channel_of(khz):
    """(band, channel number) of a centre frequency, or None."""
    mhz = round(khz / 1000)
    if mhz == 2484:
        return "2,4 ГГц", 14
    if 2412 <= mhz <= 2472:
        return "2,4 ГГц", (mhz - 2407) // 5
    if 5160 <= mhz <= 5885:
        return "5 ГГц", (mhz - 5000) // 5
    if 5955 <= mhz <= 7115:
        return "6 ГГц", (mhz - 5950) // 5
    return None


def overlap(band, a, b):
    """How much two channels disturb each other, 0..1."""
    if band == "2,4 ГГц":  # 20 MHz wide, centres 5 MHz apart
        return max(0, 5 - abs(a - b)) / 5
    return 1.0 if a == b else 0.0


def channel_load(networks, band, channel):
    """Sum of the signals of the networks that use or touch the channel."""
    return sum(n["quality"] / 100 * overlap(band, channel, n["channel"])
               for n in networks if n["band"] == band)


def best_channel(networks, band, choices):
    return min(choices, key=lambda c: (channel_load(networks, band, c), c))


def scan_lines(found, own=None):
    """found: [{"ssid", "quality", "khz"}] of every access point heard.
    own: the name of the network this PC is on; it is not a neighbour."""
    networks = []
    for item in found:
        place = channel_of(item["khz"])
        if place:
            networks.append({**item, "band": place[0], "channel": place[1]})
    if not networks:
        return ["Сетей Wi-Fi не слышно. Проверьте, что Wi-Fi включён, а в "
                "Windows 11 разрешён доступ к расположению."]
    others = [n for n in networks if not own or n["ssid"] != own]
    lines = [f"Точек доступа рядом: {len(networks)}"
             + (f", из них не ваших: {len(others)}" if own else ""), ""]
    for n in sorted(networks, key=lambda n: (-n["quality"], n["ssid"])):
        name = core.printable(n["ssid"]) or "(скрытая сеть)"
        mark = "● " if own and n["ssid"] == own else "  "
        lines.append(f"{mark}{n['quality']:3}%  {n['band']:>7}  канал "
                     f"{n['channel']:<3}  {name}")
    lines.append("")
    mine = next((n for n in sorted(networks, key=lambda n: -n["quality"])
                 if own and n["ssid"] == own), None)
    for band, choices in (("2,4 ГГц", CHOICES_24), ("5 ГГц", CHOICES_5)):
        if not any(n["band"] == band for n in networks):
            continue
        best = best_channel(others, band, choices)
        text = f"{band}: свободнее всего канал {best}"
        if mine and mine["band"] == band:
            now = channel_load(others, band, mine["channel"])
            # A small difference is not worth the trouble.
            if now - channel_load(others, band, best) < 0.3:
                text = (f"{band}: ваш канал {mine['channel']} — менять "
                        "незачем")
            else:
                text += (f" (ваш {mine['channel']} занят заметнее: смените "
                         "канал в настройках роутера)")
        lines.append("→ " + text + ".")
    lines.append("Оценка по силе сигналов соседей; их нагрузку и ширину "
                 "каналов Windows здесь не показывает.")
    return lines


# ----- the signal of the own network ------------------------------------------

def signal_verdict(quality):
    if quality >= 75:
        return "отличный сигнал"
    if quality >= 55:
        return "хороший сигнал"
    if quality >= 35:
        return "слабоватый: скорость может падать"
    return "плохой: подойдите ближе к роутеру"


def signal_summary(samples):
    """samples: qualities 0..100 heard so far."""
    if not samples:
        return ""
    return (f"за замер: мин. {min(samples)}% · в среднем "
            f"{round(sum(samples) / len(samples))}% · макс. {max(samples)}%")


# ----- the time left of a limit -----------------------------------------------

ETA_SAMPLES = 60            # seconds the speed is averaged over
ETA_ENOUGH = 20             # fewer seconds say too little
ETA_MIN_SPEED = 100 * 1024  # bytes a second; slower is no hurry
ETA_HORIZON = 6 * 3600      # later than this is not worth a line


def average_speed(samples):
    """Bytes a second of the last samples [(down, up)], or 0."""
    recent = list(samples)[-ETA_SAMPLES:]
    if len(recent) < ETA_ENOUGH:
        return 0
    return sum(down + up for down, up in recent) / len(recent)


def soonest_end(limits, speed):
    """limits: [(title, bytes left)]. (title, seconds) of the one that ends
    first at this speed, or None if none ends soon."""
    if speed < ETA_MIN_SPEED:
        return None
    found = [(left / speed, title) for title, left in limits if left > 0]
    if not found:
        return None
    seconds, title = min(found)
    return (title, seconds) if seconds <= ETA_HORIZON else None


def eta_text(seconds):
    minutes = int(seconds // 60)
    if minutes < 1:
        return "меньше минуты"
    if minutes < 60:
        return f"≈{minutes} мин"
    return f"≈{minutes // 60} ч {minutes % 60} мин"


# ----- rules of programs that are gone ----------------------------------------

RULE_KEYS = (("blocked", "блокировка"), ("limits", "лимит"),
             ("schedules", "расписание"), ("upload_caps", "лимит отдачи"),
             ("auto_rules", "отметка авто-режима"), ("notes", "пометка"),
             ("pinned", "закреплена"), ("watched_apps", "слежение"),
             ("hidden", "скрыта"))
RECENT_DAYS = 7


def drive_present(path):
    """False for a file on a drive that is not connected right now."""
    drive = ntpath.splitdrive(path)[0]
    return not drive or os.path.exists(drive + "\\")


def stale_rules(data, day=None, exists=os.path.exists, present=drive_present):
    """[(program, [kinds of rules])] whose every known file is gone.

    Left out: programs without a known path, on a disconnected drive, or
    online in the last days (they may just have been updated).
    """
    day = day or core.today()
    since = (datetime.date.fromisoformat(day)
             - datetime.timedelta(days=RECENT_DAYS - 1)).isoformat()
    recent = {name for date, apps in data["days"].items() if date >= since
              for name in apps}
    found = {}
    for key, title in RULE_KEYS:
        for name in data.get(key, {}):
            found.setdefault(name, []).append(title)
    result = []
    for name, kinds in sorted(found.items()):
        paths = data.get("paths", {}).get(name, [])
        paths = [*paths, *data["blocked"].get(name, [])]
        if (not paths or name in recent or name in core.PROTECTED
                or name == core.UNKNOWN
                or any(exists(p) or not present(p) for p in paths)):
            continue
        result.append((name, kinds))
    return result


# ----- the hours of the week --------------------------------------------------

WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
NIGHT = range(0, 7)  # many night tariffs are within these hours


def week_hours(hours, day=None):
    """(table 7×24 of average bytes, finished days counted) from
    {date: [bytes of each hour]}. Today is not over and is left out."""
    day = day or core.today()
    sums, counts = [[0] * 24 for _ in range(7)], [0] * 7
    for date, row in hours.items():
        if date < day:
            weekday = datetime.date.fromisoformat(date).weekday()
            counts[weekday] += 1
            sums[weekday] = [a + b for a, b in zip(sums[weekday], row)]
    table = [[v // counts[i] if counts[i] else 0 for v in sums[i]]
             for i in range(7)]
    return table, sum(counts)


def week_summary(table):
    """Lines about the heaviest hour and the share of the night."""
    total = sum(map(sum, table))
    if not total:
        return ["Пока нет ни одного полного дня с трафиком."]
    size, weekday, hour = max((size, -w, -h) for w, row in enumerate(table)
                              for h, size in enumerate(row))
    weekday, hour = -weekday, -hour
    night = sum(row[h] for row in table for h in NIGHT)
    return [f"Самое тяжёлое время: {WEEKDAYS[weekday]}, {hour:02d}:00–"
            f"{(hour + 1) % 24:02d}:00, в среднем {core.human(size)}.",
            f"Ночью (00:00–07:00) уходит {100 * night / total:.0f}% трафика."]


# ----- the QR code as a picture -----------------------------------------------

def qr_svg(text, dot=8):
    """An SVG picture of the QR code of the text; prints at any size."""
    grid = qr.encode(text)
    side = (len(grid) + 8) * dot  # 4 white modules around, scanners need them
    squares = "".join(
        f"M{(x + 4) * dot},{(y + 4) * dot}h{dot}v{dot}h-{dot}z"
        for y, row in enumerate(grid) for x, dark in enumerate(row) if dark)
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{side}" '
            f'height="{side}" viewBox="0 0 {side} {side}">'
            f'<rect width="{side}" height="{side}" fill="#fff"/>'
            f'<path fill="#000" d="{squares}"/></svg>\n')
