"""Platform independent parts of the extra tools: schedules, connections,
reports, backup of settings and "why is there no internet"."""
import datetime
import html
import json
import re

import core

BACKUP_MARK = "trafficguard_backup"
BACKUP_KEYS = ("limits", "total_limit", "month_limit", "auto_rules",
               "schedules", "notify_new", "speed_bits", "upload_alert",
               "notes", "hidden", "quiet", "daily_digest", "price", "day_norm",
               "cover_all", "schedule_days", "pinned", "watched_apps",
                "saver", "skip_lan", "auto_update",
               "tariff_mbit", "download_alert", "upload_caps", "quiet_hours",
               "devices", "profiles", "network_profiles", "pay", "sites",
                "milestone_mb", "weekly", "online_alert", "unusual_alert",
                "device_watch", "speed_daily", "game_opts", "game_custom",
               "game_excluded", "lag_ms", "away_mb", "theme_auto",
               "metered", "metered_month", "battery_saver",
               "weak_signal_alert", "open_network_alert", "mini_alpha",
               "mini_on_minimize", "silent_alerts",
               "title_speed", "week_limit", "warn_percent", "favorites", "category_limits",
               "download_mb", "goal", "provider", "hour_limit_mb",
               "speed_alert_mbit", "day_notes", "monthly_fee",
               "transfer_mb", "transfer_alert", "upload_day_mb",
               "app_period_limits", "period_report",
               "tray_off", "close_to_tray", "minimize_to_tray", "global_keys",
               "auto_day_limit")


def parse_range(text):
    """[start, end] in minutes after midnight for "23:00-07:00", else None."""
    match = re.fullmatch(
        r"\s*(\d{1,2})[:.](\d\d)\s*[-–—]\s*(\d{1,2})[:.](\d\d)\s*", text or "")
    if not match:
        return None
    h1, m1, h2, m2 = map(int, match.groups())
    if h1 > 23 or h2 > 23 or m1 > 59 or m2 > 59:
        return None
    start, end = h1 * 60 + m1, h2 * 60 + m2
    return None if start == end else [start, end]


DAY_NAMES = ("пн", "вт", "ср", "чт", "пт", "сб", "вс")
DAY_WORDS = {"будни": range(5), "выходные": range(5, 7)}


def parse_days(text):
    """[0..6] for "пн-пт", "сб, вс" or "будни"; [] for every day, None if
    the text is not understood."""
    days = set()
    for part in re.split(r"[,;\s]+", re.sub(r"\s*[-–—]\s*", "-", text.lower())):
        if not part:
            continue
        if part in DAY_WORDS:
            days.update(DAY_WORDS[part])
            continue
        ends = part.split("-")
        if len(ends) > 2 or any(e not in DAY_NAMES for e in ends):
            return None
        first, last = DAY_NAMES.index(ends[0]), DAY_NAMES.index(ends[-1])
        # "пт-пн" goes over the end of the week.
        days.update((first + i) % 7 for i in range((last - first) % 7 + 1))
    return [] if len(days) == 7 else sorted(days)


def parse_schedule(text):
    """([start, end], days) for "23:00-07:00 пн-пт", else None."""
    match = re.fullmatch(
        r"\s*(\d{1,2}[:.]\d\d\s*[-–—]\s*\d{1,2}[:.]\d\d)(\s.*)?", text or "")
    if not match:
        return None
    rule, days = parse_range(match[1]), parse_days(match[2] or "")
    return None if rule is None or days is None else (rule, days)


def days_text(days):
    """"пн–пт" or "сб, вс"; "" for every day."""
    if not days:
        return ""
    days = sorted(days)
    if len(days) > 2 and days[-1] - days[0] == len(days) - 1:
        return f"{DAY_NAMES[days[0]]}–{DAY_NAMES[days[-1]]}"
    return ", ".join(DAY_NAMES[d] for d in days)


def range_text(rule):
    return "{:02d}:{:02d}–{:02d}:{:02d}".format(
        *divmod(rule[0], 60), *divmod(rule[1], 60))


def schedule_window(rule, now, days=None):
    """(start, end) of the window that contains now, or None.

    A window whose end is before its start goes over midnight. days: the
    weekdays on which a window may start; None or empty for all of them.
    """
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for day in (-1, 0):  # it may have started yesterday
        start = midnight + datetime.timedelta(days=day, minutes=rule[0])
        length = (rule[1] - rule[0]) % (24 * 60)
        end = start + datetime.timedelta(minutes=length)
        if start <= now < end and (not days or start.weekday() in days):
            return start, end
    return None


def minutes_to_midnight(now):
    # Timestamps, not clock faces: on the night the clocks change the day has
    # 23 or 25 hours.
    seconds = datetime.datetime.combine(
        now.date() + datetime.timedelta(days=1), datetime.time()
    ).timestamp() - now.timestamp()
    return max(int(-(-seconds // 60)), 1)


def parse_netstat(text):
    """[(protocol, local, remote, state, pid)] from "netstat -ano".

    Only the data lines are read: the headings are translated by Windows.
    """
    result = []
    for line in text.splitlines():
        parts = line.split()
        if len(parts) == 5 and parts[0] == "TCP" and parts[4].isdigit():
            result.append(("TCP", parts[1], parts[2], parts[3], int(parts[4])))
        elif len(parts) == 4 and parts[0] == "UDP" and parts[3].isdigit():
            result.append(("UDP", parts[1], parts[2], "", int(parts[3])))
    return result


def connection_lines(connections, limit=200):
    """Readable lines: connections to others first, then open ports."""
    remote, ports = [], []
    for protocol, local, other, state, _ in connections:
        # A listener has no peer. Its state word is translated by some
        # editions of Windows, so the empty address decides.
        if protocol == "TCP" and state != "LISTENING" and not other.endswith(":0"):
            remote.append(f"TCP  {other}  {state}")
        else:
            ports.append(f"{protocol}  открытый порт {local.rsplit(':', 1)[-1]}")
    lines = sorted(set(remote)) + sorted(set(ports))
    if len(lines) > limit:
        lines = lines[:limit] + [f"… и ещё {len(lines) - limit}"]
    return lines


def report_html(store, days, day=None):
    """A page with the traffic of the last days, for printing or sending."""
    history = store.history(days, day)
    total = sum(s + r for _, s, r in history)
    peak = max([s + r for _, s, r in history] + [1])
    rows = "".join(
        f"<tr><td>{date}</td><td>{core.human(received)}</td>"
        f"<td>{core.human(sent)}</td><td><div style=\"width:"
        f"{100 * (sent + received) / peak:.1f}%\"></div></td></tr>"
        for date, sent, received in history)
    apps = "".join(
        f"<tr><td>{html.escape(name)}</td><td>{core.human(size)}</td>"
        f"<td>{100 * size / max(total, 1):.0f}%</td></tr>"
        for name, size in store.top_apps(days, 20, day))
    return (
        "<!doctype html><html lang=\"ru\"><meta charset=\"utf-8\">"
        "<title>TrafficGuard: отчёт</title><style>"
        "body{font:14px 'Segoe UI',sans-serif;max-width:760px;margin:32px auto;"
        "padding:0 16px;color:#161c26}table{width:100%;border-collapse:collapse;"
        "margin-bottom:24px}td,th{padding:5px 8px;text-align:left;"
        "border-bottom:1px solid #d6dce5}td div{height:8px;background:#0b8f6e}"
        "</style>"
        f"<h1>Трафик за {days} дн.</h1><p>Период: {history[0][0]} — "
        f"{history[-1][0]}. Всего: <b>{core.human(total)}</b>.</p>"
        "<h2>Программы</h2><table><tr><th>Программа</th><th>Трафик</th>"
        f"<th>Доля</th></tr>{apps}</table><h2>По дням</h2><table><tr>"
        "<th>День</th><th>Скачано</th><th>Отдано</th><th style=\"width:45%\">"
        f"</th></tr>{rows}</table></html>")


def backup_text(data):
    saved = {key: data[key] for key in BACKUP_KEYS if key in data}
    return json.dumps({BACKUP_MARK: 1, **saved}, indent=1)


def read_backup(text):
    """The usable settings of a backup file. ValueError if it is not one."""
    try:
        loaded = json.loads(text.lstrip("\ufeff"))
    except (ValueError, RecursionError):
        raise ValueError("файл повреждён или это не файл настроек") from None
    if not isinstance(loaded, dict) or loaded.get(BACKUP_MARK) != 1:
        raise ValueError("это не файл настроек TrafficGuard")
    clean = core.showable(core.clean_state(loaded))
    return {key: clean[key] for key in BACKUP_KEYS if key in clean}


def diagnosis(connected, router, internet, names):
    """What most likely is wrong, in one or two sentences."""
    if internet and names:
        return "Интернет работает: серверы отвечают, имена сайтов находятся."
    if internet:
        return ("Серверы отвечают по адресу, но имена сайтов не находятся: "
                "похоже на сбой DNS. TrafficGuard его не меняет — перезагрузите "
                "роутер или обратитесь к провайдеру.")
    if not connected:
        return ("Нет подключения к сети: проверьте кабель, Wi-Fi и режим "
                "«В самолёте».")
    if router:
        return ("Роутер отвечает, а интернет — нет: перезагрузите роутер; если "
                "не поможет, дело на стороне провайдера.")
    return ("Не отвечают ни роутер, ни интернет: переподключитесь к сети и "
            "перезагрузите роутер.")
