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
               "cover_all")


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


def range_text(rule):
    return "{:02d}:{:02d}–{:02d}:{:02d}".format(
        *divmod(rule[0], 60), *divmod(rule[1], 60))


def schedule_window(rule, now):
    """(start, end) of the window that contains now, or None.

    A window whose end is before its start goes over midnight.
    """
    midnight = now.replace(hour=0, minute=0, second=0, microsecond=0)
    for day in (-1, 0):  # it may have started yesterday
        start = midnight + datetime.timedelta(days=day, minutes=rule[0])
        length = (rule[1] - rule[0]) % (24 * 60)
        end = start + datetime.timedelta(minutes=length)
        if start <= now < end:
            return start, end
    return None


def minutes_to_midnight(now):
    seconds = (datetime.datetime.combine(
        now.date() + datetime.timedelta(days=1), datetime.time()) - now
    ).total_seconds()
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
    clean = core.clean_state(loaded)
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
