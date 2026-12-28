"""Platform independent logic: statistics, limits, hints, route scoring."""
import calendar
import csv
import datetime
import json
import math
import os
import shutil
import time

VERSION = "1.47.0"
MAX_MTU = 1500  # the largest value find_mtu() can measure
UNKNOWN = "неизвестные (завершённые)"  # traffic of no known program
NAMELESS = "(без имени)"  # a program saved under an empty name
TOTAL = "*total*"  # key of the overall limit in "alerted"; no file has "*"
MAX_LIMIT_MB = 10 ** 9
MAX_PRICE = 10 ** 6  # of one gigabyte
MONTH = "*month*"  # key of the monthly limit in "alerted" and "warned"
KEEP_DAYS = 62  # a billing month is never longer than what is stored
KEEP_MONTHS = 120  # totals of calendar months outlive the days
KEEP_SPEED_TESTS = 20
KEEP_OUTAGES = 200
KEEP_EVENTS = 200
EVENT_LENGTH = 300
NOTE_LENGTH = 100
FORECAST_DAYS = 3  # fewer days of data say too little about the rest
WARN_SHARE = 0.8      # the early warning, unless the user chose another
WARN_CHOICES = (50, 70, 80, 90)  # per cent of a limit
MAX_FAVORITES = 12

PROTECTED = {
    "system", "svchost.exe", "lsass.exe", "services.exe", "wininit.exe",
    "winlogon.exe", "csrss.exe", "smss.exe", "explorer.exe",
}

CLOUD = "Облачная синхронизация"
GAMES = "Игры: обновления в фоне"
TORRENT = "Торрент: раздаёт другим"
UPDATER = "Служба обновления"

HINTS = {
    **dict.fromkeys((
        "onedrive.exe", "dropbox.exe", "googledrivefs.exe", "yandexdisk2.exe",
        "megasync.exe", "iclouddrive.exe", "icloudservices.exe"), CLOUD),
    **dict.fromkeys((
        "steam.exe", "epicgameslauncher.exe", "battle.net.exe",
        "eadesktop.exe", "eabackgroundservice.exe", "upc.exe",
        "galaxyclient.exe", "riotclientservices.exe", "gamecenter.exe",
        "lgc.exe", "wgc.exe"), GAMES),
    **dict.fromkeys((
        "qbittorrent.exe", "utorrent.exe", "bittorrent.exe",
        "transmission-qt.exe", "deluge.exe", "mediaget.exe"), TORRENT),
    **dict.fromkeys((
        "googleupdate.exe", "updater.exe", "microsoftedgeupdate.exe",
        "adobearm.exe", "onedrivestandaloneupdater.exe"), UPDATER),
    "ccxprocess.exe": "Фоновый процесс Adobe",
    "phoneexperiencehost.exe": "Связь с телефоном",
    "widgets.exe": "Виджеты Windows",
    "svchost.exe": "Службы Windows (обновления и др.)",
}

# "Free the channel" pauses these and nothing else.
BACKGROUND = frozenset(
    name for name, kind in HINTS.items()
    if kind in (CLOUD, GAMES, TORRENT, UPDATER))


# Priority mode: launchers are only slowed, a game may depend on them.
CLOSABLE = frozenset(
    name for name, kind in HINTS.items() if kind in (CLOUD, TORRENT, UPDATER))


def priority_targets(rule):
    """Programs that lose the network while a "hard" priority is active."""
    if not rule or not rule["hard"]:
        return []
    return sorted(CLOSABLE - {rule["name"]})


def qos_policies(rule, active):
    """((program, "priority" or "throttle")) Windows should have right now."""
    if not rule:
        return ()
    slowed = sorted(BACKGROUND - {rule["name"]}) if active else []
    return ((rule["name"], "priority"), *((n, "throttle") for n in slowed))


def warn_percent(data):
    """At how many per cent of a limit the early warning comes."""
    return data.get("warn_percent", round(100 * WARN_SHARE))


def warn_share(data):
    return warn_percent(data) / 100


def human(n):
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if round(n, 0 if unit == "Б" else 1) < 1024 or unit == "ГБ":
            return f"{n:.0f} {unit}" if unit == "Б" else f"{n:.1f} {unit}"
        n /= 1024


def limit_size(mb):
    """A limit the way it reads best: "500 МБ", "2 ГБ", "1,5 ГБ"."""
    if mb < 1024:
        return f"{mb} МБ"
    return human(mb * 1024 * 1024).replace(".0 ", " ")


def printable(name):
    """NTFS allows file names with a lone surrogate, which Tk cannot show: the
    table would stop updating. Such a character is replaced."""
    return name.encode("utf-16", "surrogatepass").decode("utf-16", "replace")


def showable(state):
    """The state with every text safe for Tk, for the window: names saved
    before 1.22, or edited by hand, may hold a lone surrogate or be empty.
    Paths of files stay exact."""
    def named(key):
        # For Tk "" is the root of a table: a program called so stopped it
        # from updating. Renamed, not dropped: it may hold firewall rules.
        return printable(key) or NAMELESS

    def clean(value):
        if isinstance(value, str):
            return printable(value)
        if isinstance(value, list):
            return [clean(v) for v in value]
        if isinstance(value, dict):
            return {named(k): clean(v) for k, v in value.items()}
        return value

    result = {}
    for key, value in state.items():
        if key not in ("paths", "blocked") or not isinstance(value, dict):
            result[printable(key)] = clean(value)
            continue
        merged = result[key] = {}
        for name, paths in value.items():
            name = named(name)
            if name in merged:  # no path and so no firewall rule may be lost
                paths = _texts(merged[name]) + _texts(paths)
            merged[name] = paths
    for key in ("priority", "solo"):  # rules that name one program
        if isinstance(result.get(key), dict) and result[key].get("name") == "":
            result[key]["name"] = NAMELESS
    return result


def today():
    return datetime.date.today().isoformat()


KNOWN = ("days", "limits", "blocked", "alerted", "paths", "auto_blocked",
         "metrics", "mtu", "total_limit", "theme", "p2p_before",
         "month_limit", "pause", "warned", "autostart", "retry", "watch",
         "speed_tests", "outages", "priority", "priority_blocked", "nla_before",
         "auto_limit", "auto_held", "auto_rules", "do_before", "schedules",
         "schedule_done", "notify_new", "hours", "upload_tests", "ping_host",
         "speed_bits", "upload_alert", "ui", "events", "notes", "hidden",
         "quiet", "daily_digest", "digest_day", "extra", "price", "day_norm",
         "norm_day", "cover_all", "allow", "compact", "on_top", "pinned",
         "watched_apps", "saver", "saver_done", "schedule_days", "skip_lan",
         "auto_update", "update_day", "saver_paused", "archive",
         "tariff_mbit", "download_alert", "upload_caps", "profiles",
         "quiet_hours", "devices", "focus", "pay", "pay_reminded", "sites",
         "network_profiles", "network_last", "devices_seen",
         "milestone_mb", "milestone_done", "weekly", "weekly_day",
         "online_alert", "wol", "later", "unusual_alert", "unusual_done",
         "device_watch", "speed_daily", "speed_day", "recent",
         "last_adapter", "budget", "solo", "game", "game_opts",
         "game_custom", "game_excluded", "game_sessions",
         "carry", "lag_ms", "away_mb", "theme_auto",
         "net_usage", "metered", "metered_paused", "metered_warned",
         "metered_month", "metered_month_warned", "battery_saver",
         "weak_signal_alert", "open_network_alert", "mini_alpha",
         "hotspot_told", "zoom", "mini_on_minimize", "silent_alerts",
         "seen_version", "title_speed", "week_limit", "week_warned", "mark",
         "app_period_limits", "app_period_warned", "period_seen",
         "period_report", "quiet_until", "tray_off", "close_to_tray",
         "minimize_to_tray", "global_keys", "tray_told", "auto_day_limit",
         "auto_day_limit_day", "warn_percent", "favorites",
         "category_limits", "category_warned", "category_paused",
         "download_mb", "goal", "goal_told", "provider", "hour_limit_mb",
         "speed_alert_mbit", "day_notes", "monthly_fee", "transfers",
         "transfer_mb", "transfer_alert", "peaks", "upload_day_mb",
         "upload_day_told", "new_limit", "weekly_report",
         "weekly_report_done", "keep_awake", "ip_watch", "ip_last",
         "quotas")
ZOOMS = (90, 100, 115, 130, 150)  # per cent, the size of the interface
MINI_ALPHAS = (100, 93, 80, 60)  # per cent the mini window is opaque


def _count(value, high=2 ** 63):
    return type(value) is int and 0 <= value <= high  # bool is not a number


def _is_date(value):
    try:
        day = datetime.date.fromisoformat(value)
        # Nothing was recorded outside of these years, and at the ends of the
        # calendar "a week before" is no date at all.
        return day.isoformat() == value and 1970 <= day.year <= 9000
    except (TypeError, ValueError):
        return False


def _texts(value):
    if isinstance(value, str):  # a single path written without a list
        value = [value]
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def _speed_test(item):
    """[unix time, Mbit/s, server]"""
    return (isinstance(item, list) and len(item) == 3 and _count(item[0], 2 ** 33)
            and type(item[1]) in (int, float) and 0 <= item[1] < 10 ** 7
            and isinstance(item[2], str))


def _outage(item):
    """[unix time of the loss, unix time of the return]"""
    return (isinstance(item, list) and len(item) == 2
            and all(_count(t, 2 ** 33) for t in item) and item[0] <= item[1])


def _event(item):
    """[unix time, text]"""
    return (isinstance(item, list) and len(item) == 2 and _count(item[0], 2 ** 33)
            and isinstance(item[1], str) and len(item[1]) <= EVENT_LENGTH)


def _window(value):
    """[start, end] of a schedule in minutes after midnight."""
    return (isinstance(value, list) and len(value) == 2
            and all(_count(v, 24 * 60 - 1) for v in value)
            and value[0] != value[1])


def _weekdays(value):
    """Days of a schedule, Monday is 0."""
    return (isinstance(value, list) and bool(value)
            and all(_count(v, 6) for v in value)
            and len(set(value)) == len(value))


def _layout(ui):
    """How the window was left: page, table, size and place."""
    def one_of(*values):
        return lambda v: isinstance(v, str) and v in values

    checks = {
        "page": one_of("traffic", "history", "route", "games"),
        "filter": one_of("all", "background", "blocked", "limited", "noted"),
        "period": one_of("today", "yesterday", "week", "days30", "billing"),
        "history_days": lambda v: _count(v) and v in (7, 30, KEEP_DAYS),
        "sort": lambda v: (isinstance(v, list) and len(v) == 2
                           and one_of("app", "speed", "down", "up", "today",
                                      "limit", "note")(v[0])
                           and isinstance(v[1], bool)),
        "geometry": lambda v: isinstance(v, str) and len(v) < 40,
        "mini": lambda v: (isinstance(v, list) and len(v) == 2
                           and all(type(n) is int for n in v)),
        "zoomed": lambda v: isinstance(v, bool),
        "active_only": lambda v: isinstance(v, bool),
        "widths": lambda v: (isinstance(v, dict) and all(
            k in ("speed", "down", "up", "today", "limit")
            and _count(n, 2000) and n for k, n in v.items())),
    }
    return {k: v for k, v in ui.items() if k in checks and checks[k](v)}


def _retrying(action, attempts=5):
    """Antivirus and indexers hold a file for a moment; Windows then refuses
    to open or replace it."""
    for attempt in range(1, attempts):
        try:
            return action()
        except PermissionError:
            time.sleep(0.05 * attempt)
    return action()


def period_start(start_day, day=None):
    """First date of the billing month that contains the day.

    A start day that a month does not have (31 in April) means its last day.
    """
    now = datetime.date.fromisoformat(day or today())

    def begin(year, month):
        last = calendar.monthrange(year, month)[1]
        return datetime.date(year, month, min(start_day, last))

    start = begin(now.year, now.month)
    if now < start:
        previous = now.replace(day=1) - datetime.timedelta(days=1)
        start = begin(previous.year, previous.month)
    return start.isoformat()


def month_sums(days):
    """{"YYYY-MM": [sent, received]} of {date: {program: [sent, received]}}."""
    sums = {}
    for date, apps in days.items():
        item = sums.setdefault(date[:7], [0, 0])
        for sent, received in apps.values():
            item[0] += sent
            item[1] += received
    return sums


def _clean_games(loaded, data, section):
    """The settings, the history and the running state of the game mode."""
    import game  # it needs this module: imported when used

    if "game_opts" in loaded:
        switches = {key for key, _, _ in game.OPTIONS}
        data["game_opts"] = section("game_opts", lambda k, v: (
            (k in switches and isinstance(v, bool))
            or (k == "break_min" and _count(v, game.BREAK_MAX))
            or (k == "day_min" and _count(v, game.DAY_MAX))
            or (k == "overlay_at" and isinstance(v, list) and len(v) == 2
                and all(type(n) is int for n in v))))
    if "game_custom" in loaded:
        data["game_custom"] = section("game_custom", lambda _, s: (
            isinstance(s, str) and 0 < len(s) <= NOTE_LENGTH))
    if "game_excluded" in loaded:
        data["game_excluded"] = section(
            "game_excluded", lambda _, v: v is True)
    if isinstance(loaded.get("game_sessions"), list):
        data["game_sessions"] = [
            s for s in loaded["game_sessions"] if game.valid_session(s)]
    running = loaded.get("game")
    if (isinstance(running, dict) and isinstance(running.get("name"), str)
            and _count(running.get("since"), 2 ** 33)
            and isinstance(running.get("paused"), dict)):
        data["game"] = {
            "name": running["name"], "since": running["since"],
            "manual": running.get("manual") is True,
            "paused": {n: t for n, t in running["paused"].items()
                       if _count(t)}}


def _transfer(record):
    """[start, seconds, program, sent, received, fastest bytes a second]."""
    return (isinstance(record, list) and len(record) == 6
            and _count(record[0], 2 ** 33) and _count(record[1], 2 ** 33)
            and record[1] > 0 and isinstance(record[2], str) and bool(record[2])
            and all(map(_count, record[3:])))


def _peaks(value):
    def best(found):
        if not isinstance(found, dict):
            return {}
        return {k: r for k, r in found.items() if k in ("down", "up")
                and isinstance(r, list) and len(r) == 3 and _count(r[0])
                and _count(r[1], 2 ** 33) and isinstance(r[2], str)}

    clean = {"ever": best(value.get("ever"))}
    if _is_date(value.get("day")):
        clean["day"], clean["today"] = value["day"], best(value.get("today"))
    return clean


def clean_state(loaded):
    """Keep every usable value of a state file and drop the rest."""
    def section(key, keep):
        value = loaded.get(key, {})
        if not isinstance(value, dict):
            return {}
        return {k: v for k, v in value.items() if keep(k, v)}

    days = section("days", lambda k, v: _is_date(k) and isinstance(v, dict))
    data = {
        "days": {day: {n: c for n, c in apps.items() if isinstance(c, list)
                       and len(c) == 2 and all(map(_count, c))}
                 for day, apps in days.items()},
        "limits": {
            n: {"mb": r["mb"], "block": r.get("block") is True}
            for n, r in section("limits", lambda _, r: isinstance(r, dict)).items()
            if _count(r.get("mb"), MAX_LIMIT_MB) and r["mb"]},
        "blocked": {n: _texts(p) for n, p in
                    section("blocked", lambda _, p: _texts(p)).items()},
        "alerted": section("alerted", lambda _, d: isinstance(d, str)),
    }
    if "hours" in loaded:
        data["hours"] = section("hours", lambda k, v: (
            _is_date(k) and isinstance(v, list) and len(v) == 24
            and all(map(_count, v))))
    if "archive" in loaded:
        data["archive"] = section("archive", lambda k, v: (
            _is_date(k + "-01") and isinstance(v, list) and len(v) == 2
            and all(map(_count, v))))
    if "upload_caps" in loaded:
        data["upload_caps"] = section("upload_caps", lambda _, v: (
            _count(v, 10_000_000) and v >= 8))
    if "devices" in loaded:
        data["devices"] = section("devices", lambda _, s: (
            isinstance(s, str) and 0 < len(s) <= NOTE_LENGTH))
    if "network_profiles" in loaded:
        data["network_profiles"] = section(
            "network_profiles", lambda _, t: isinstance(t, str) and bool(t))
    if "devices_seen" in loaded:
        data["devices_seen"] = section(
            "devices_seen", lambda _, d: d == "" or _is_date(d))
    if isinstance(loaded.get("sites"), list):
        data["sites"] = [s for s in loaded["sites"] if isinstance(s, str) and s]
    if isinstance(loaded.get("recent"), list):
        data["recent"] = [t for t in loaded["recent"] if isinstance(t, str)]
    if isinstance(loaded.get("last_adapter"), str):
        data["last_adapter"] = loaded["last_adapter"]
    if isinstance(loaded.get("network_last"), str):
        data["network_last"] = loaded["network_last"]
    pay = loaded.get("pay")
    if (isinstance(pay, dict) and _count(pay.get("day"), 31) and pay["day"]
            and isinstance(pay.get("text"), str)):
        data["pay"] = {"day": pay["day"], "text": pay["text"][:NOTE_LENGTH]}
    focus = loaded.get("focus")
    if (isinstance(focus, dict) and _count(focus.get("until"))
            and isinstance(focus.get("paused"), dict)):
        data["focus"] = {"until": focus["until"], "paused": {
            n: t for n, t in focus["paused"].items() if _count(t)}}
    solo = loaded.get("solo")
    if (isinstance(solo, dict) and _count(solo.get("until"), 2 ** 33)
            and isinstance(solo.get("name"), str)
            and isinstance(solo.get("paused"), dict)):
        data["solo"] = {"name": solo["name"], "until": solo["until"], "paused": {
            n: t for n, t in solo["paused"].items() if _count(t)}}
    _clean_games(loaded, data, section)
    if "net_usage" in loaded:
        data["net_usage"] = {
            day: {n: c for n, c in found.items() if isinstance(c, list)
                  and len(c) == 2 and all(map(_count, c))}
            for day, found in section("net_usage", lambda k, v: (
                _is_date(k) and isinstance(v, dict))).items()}
    for key, keep in (
            ("metered", lambda _, mb: _count(mb, MAX_LIMIT_MB)),
            ("metered_paused", lambda _, t: _count(t)),
            ("metered_warned", lambda _, d: _is_date(d)),
            ("metered_month", lambda _, mb: _count(mb, MAX_LIMIT_MB) and mb),
            ("metered_month_warned", lambda _, d: _is_date(d))):
        if key in loaded:
            data[key] = section(key, keep)
    carry = loaded.get("carry")
    if (isinstance(carry, dict) and type(carry.get("bytes")) is int
            and abs(carry["bytes"]) < 2 ** 63 and _is_date(carry.get("start"))):
        data["carry"] = {"bytes": carry["bytes"], "start": carry["start"]}
    lag = loaded.get("lag_ms")
    if _count(lag, 2000) and lag >= 20:
        data["lag_ms"] = lag
    away = loaded.get("away_mb")
    if _count(away, MAX_LIMIT_MB) and away:
        data["away_mb"] = away
    budget = loaded.get("budget")
    if (isinstance(budget, dict) and _count(budget.get("mb"), MAX_LIMIT_MB)
            and budget["mb"] and _count(budget.get("used"))):
        data["budget"] = {"mb": budget["mb"], "used": budget["used"],
                          "warned": budget.get("warned") is True}
    step = loaded.get("milestone_mb")
    if _count(step, MAX_LIMIT_MB) and step:
        data["milestone_mb"] = step
    done = loaded.get("milestone_done")
    if (isinstance(done, list) and len(done) == 2 and _is_date(done[0])
            and _count(done[1])):
        data["milestone_done"] = done
    if isinstance(loaded.get("wol"), str):
        data["wol"] = loaded["wol"][:NOTE_LENGTH]
    if "later" in loaded:
        data["later"] = section("later", lambda _, t: _count(t, 2 ** 33))
    if _window(loaded.get("quiet_hours")):
        data["quiet_hours"] = loaded["quiet_hours"]
    if "profiles" in loaded:
        data["profiles"] = {
            title: _profile(value) for title, value in section(
                "profiles", lambda _, v: isinstance(v, dict)).items()}
    tariff = loaded.get("tariff_mbit")
    if type(tariff) in (int, float) and 0 < tariff <= 10 ** 6:
        data["tariff_mbit"] = tariff
    if isinstance(loaded.get("ping_host"), str):
        data["ping_host"] = loaded["ping_host"]
    for key, keep in (
            ("paths", lambda _, p: isinstance(p, list)),
            ("auto_blocked", lambda _, d: _is_date(d)),
            ("retry", lambda _, d: _is_date(d)),
            ("metrics", lambda _, m: m is None or _count(m)),
            ("pause", lambda _, t: _count(t)),
            ("allow", lambda _, t: _count(t)),
            ("warned", lambda _, d: isinstance(d, str)),
            ("priority_blocked", lambda _, d: d is True),
            ("auto_held", lambda _, d: d is True),
            ("auto_rules", lambda _, m: m in ("bg", "keep")),
            ("schedules", lambda _, w: _window(w)),
            ("schedule_done", lambda _, s: isinstance(s, str)),
            ("notes", lambda _, s: isinstance(s, str) and 0 < len(s) <= NOTE_LENGTH),
            ("hidden", lambda _, h: h is True),
            ("pinned", lambda _, h: h is True),
            ("watched_apps", lambda _, h: h is True),
            ("saver_done", lambda _, d: _is_date(d)),
            ("unusual_done", lambda _, d: _is_date(d)),
            ("saver_paused", lambda _, t: _count(t)),
            ("schedule_days", lambda _, d: _weekdays(d)),
            ("mtu", lambda _, m: _count(m))):
        if key in loaded:
            data[key] = section(key, keep)
    if "paths" in data:
        data["paths"] = {n: _texts(p) for n, p in data["paths"].items()}
    total = loaded.get("total_limit")
    if _count(total, MAX_LIMIT_MB) and total:
        data["total_limit"] = total
    month = loaded.get("month_limit")
    if (isinstance(month, dict) and _count(month.get("mb"), MAX_LIMIT_MB)
            and _count(month.get("day"), 31) and month["day"]):
        data["month_limit"] = {"mb": month["mb"], "day": month["day"]}
    priority = loaded.get("priority")
    if (isinstance(priority, dict) and isinstance(priority.get("name"), str)
            and priority["name"] and isinstance(priority.get("hard"), bool)):
        data["priority"] = {"name": priority["name"], "hard": priority["hard"]}
    if "nla_before" in loaded and (
            loaded["nla_before"] is None or isinstance(loaded["nla_before"], str)):
        data["nla_before"] = loaded["nla_before"]
    if isinstance(loaded.get("ui"), dict):
        data["ui"] = _layout(loaded["ui"])
    for key in ("theme_auto", "autostart", "watch", "auto_limit", "notify_new",
                "speed_bits", "upload_alert", "quiet", "daily_digest", "day_norm",
                "cover_all", "compact", "on_top", "saver", "skip_lan",
                "auto_update", "download_alert", "weekly", "online_alert",
                "unusual_alert", "device_watch", "speed_daily",
                "battery_saver", "weak_signal_alert", "open_network_alert",
                "mini_on_minimize", "silent_alerts", "title_speed",
                "tray_off", "close_to_tray", "minimize_to_tray",
                "global_keys", "tray_told", "auto_day_limit"):
        if isinstance(loaded.get(key), bool):
            data[key] = loaded[key]
    for key, keep in (("speed_tests", _speed_test), ("outages", _outage),
                      ("upload_tests", _speed_test), ("events", _event)):
        if isinstance(loaded.get(key), list):
            data[key] = [item for item in loaded[key] if keep(item)]
    for key in ("digest_day", "norm_day", "update_day", "pay_reminded",
                "weekly_day", "speed_day", "auto_day_limit_day"):
        if _is_date(loaded.get(key)):
            data[key] = loaded[key]
    extra = loaded.get("extra")
    if (isinstance(extra, dict) and _count(extra.get("mb"), MAX_LIMIT_MB)
            and extra["mb"] and _is_date(extra.get("start"))):
        data["extra"] = {"mb": extra["mb"], "start": extra["start"]}
    price = loaded.get("price")
    if type(price) in (int, float) and 0 < price <= MAX_PRICE:
        data["price"] = price
    if isinstance(loaded.get("hotspot_told"), list):
        data["hotspot_told"] = [
            n for n in loaded["hotspot_told"] if isinstance(n, str) and n]
    alpha = loaded.get("mini_alpha")
    if _count(alpha, 100) and alpha in MINI_ALPHAS:
        data["mini_alpha"] = alpha
    zoom = loaded.get("zoom")
    if _count(zoom) and zoom in ZOOMS:
        data["zoom"] = zoom
    if isinstance(loaded.get("seen_version"), str):
        data["seen_version"] = loaded["seen_version"][:NOTE_LENGTH]
    if loaded.get("theme") in ("dark", "light"):
        data["theme"] = loaded["theme"]
    upload = loaded.get("upload_day_mb")
    if _count(upload, MAX_LIMIT_MB) and upload:
        data["upload_day_mb"] = upload
    if _is_date(loaded.get("upload_day_told")):
        data["upload_day_told"] = loaded["upload_day_told"]
    week = loaded.get("week_limit")
    if _count(week, MAX_LIMIT_MB) and week:
        data["week_limit"] = week
    told = loaded.get("week_warned")
    if (isinstance(told, list) and len(told) == 2 and _is_date(told[0])
            and _count(told[1], 100)):
        data["week_warned"] = told
    mark = loaded.get("mark")
    if (isinstance(mark, dict) and _count(mark.get("time"), 2 ** 33)
            and _is_date(mark.get("day")) and isinstance(mark.get("seen"), dict)):
        data["mark"] = {"time": mark["time"], "day": mark["day"], "seen": {
            n: c for n, c in mark["seen"].items() if isinstance(c, list)
            and len(c) == 2 and all(map(_count, c))}}
    if "app_period_limits" in loaded:
        data["app_period_limits"] = section(
            "app_period_limits",
            lambda _, mb: _count(mb, MAX_LIMIT_MB) and mb)
    if "app_period_warned" in loaded:
        data["app_period_warned"] = section(
            "app_period_warned", lambda _, v: (
                isinstance(v, list) and len(v) == 2 and _is_date(v[0])
                and _count(v[1], 100)))
    seen = loaded.get("period_seen")
    if (isinstance(seen, list) and len(seen) == 2 and _count(seen[0], 31)
            and seen[0] and _is_date(seen[1])):
        data["period_seen"] = seen
    if isinstance(loaded.get("period_report"), bool):
        data["period_report"] = loaded["period_report"]
    large = loaded.get("download_mb")
    if _count(large, MAX_LIMIT_MB) and large:
        data["download_mb"] = large
    goal = loaded.get("goal")
    if _count(goal, 90) and goal >= 5:
        data["goal"] = goal
    told = loaded.get("goal_told")
    if (isinstance(told, list) and len(told) == 2 and _is_date(told[0])
            and _count(told[1], 100)):
        data["goal_told"] = told
    if "provider" in loaded:
        data["provider"] = section("provider", lambda k, v: (
            k in ("name", "phone", "contract", "note")
            and isinstance(v, str) and 0 < len(v) <= NOTE_LENGTH))
    hour = loaded.get("hour_limit_mb")
    if _count(hour, MAX_LIMIT_MB) and hour:
        data["hour_limit_mb"] = hour
    mbit = loaded.get("speed_alert_mbit")
    if _count(mbit, 100_000) and mbit:
        data["speed_alert_mbit"] = mbit
    if "day_notes" in loaded:
        data["day_notes"] = section("day_notes", lambda k, v: (
            _is_date(k) and isinstance(v, str) and 0 < len(v) <= NOTE_LENGTH))
    fee = loaded.get("monthly_fee")
    if type(fee) in (int, float) and 0 < fee <= 10 ** 7:
        data["monthly_fee"] = fee
    if isinstance(loaded.get("transfers"), list):
        data["transfers"] = [r for r in loaded["transfers"] if _transfer(r)]
    size = loaded.get("transfer_mb")
    if _count(size, MAX_LIMIT_MB):  # 0: the log is switched off
        data["transfer_mb"] = size
    if isinstance(loaded.get("transfer_alert"), bool):
        data["transfer_alert"] = loaded["transfer_alert"]
    if isinstance(loaded.get("peaks"), dict):
        data["peaks"] = _peaks(loaded["peaks"])
    percent = loaded.get("warn_percent")
    if _count(percent, 100) and percent in WARN_CHOICES:
        data["warn_percent"] = percent
    if isinstance(loaded.get("favorites"), list):
        data["favorites"] = [
            t for t in loaded["favorites"] if isinstance(t, str) and t
        ][:MAX_FAVORITES]
    if "category_limits" in loaded:
        data["category_limits"] = section(
            "category_limits", lambda _, v: (
                isinstance(v, dict) and _count(v.get("mb"), MAX_LIMIT_MB)
                and v["mb"] > 0 and isinstance(v.get("pause"), bool)))
    if "category_warned" in loaded:
        data["category_warned"] = section(
            "category_warned", lambda _, v: (
                isinstance(v, list) and len(v) == 2 and _is_date(v[0])
                and _count(v[1], 100)))
    if "category_paused" in loaded:
        data["category_paused"] = section(
            "category_paused", lambda _, v: (
                isinstance(v, list) and len(v) == 2 and isinstance(v[0], str)
                and _count(v[1], 2 ** 33)))
    rule = loaded.get("new_limit")
    if (isinstance(rule, dict) and _count(rule.get("mb"), MAX_LIMIT_MB)
            and rule["mb"]):
        data["new_limit"] = {"mb": rule["mb"],
                             "block": rule.get("block") is True}
    if isinstance(loaded.get("weekly_report"), bool):
        data["weekly_report"] = loaded["weekly_report"]
    if _is_date(loaded.get("weekly_report_done")):
        data["weekly_report_done"] = loaded["weekly_report_done"]
    for key in ("keep_awake", "ip_watch"):
        if isinstance(loaded.get(key), bool):
            data[key] = loaded[key]
    if "ip_last" in loaded:
        data["ip_last"] = section("ip_last", lambda k, v: (
            k in ("4", "6") and isinstance(v, str) and 0 < len(v) <= 45))
    if "quotas" in loaded:  # [allowed, left] in bytes
        data["quotas"] = section("quotas", lambda _, v: (
            isinstance(v, list) and len(v) == 2 and all(map(_count, v))))
    if _count(loaded.get("quiet_until"), 2 ** 33):
        data["quiet_until"] = loaded["quiet_until"]
    for key in ("p2p_before", "do_before"):
        if key in loaded and (loaded[key] is None or _count(loaded[key])):
            data[key] = loaded[key]
    return data


def _profile(value):
    """A saved set of rules and modes, cleaned like the settings themselves."""
    keys = ("limits", "total_limit", "schedules", "schedule_days",
            "auto_rules", "upload_caps", "saver", "quiet", "auto_limit",
            "auto_day_limit")
    # Only known keys go in: a profile can never hold further profiles.
    clean = clean_state({k: value[k] for k in keys if k in value})
    return {k: clean[k] for k in keys if k in clean}


class Store:
    """Daily totals, limits and blocked programs kept in one JSON file."""

    def __init__(self, path):
        self.path = path
        self.data = {"days": {}, "limits": {}, "blocked": {}, "alerted": {}}
        self.damaged_copy = None
        self.restored = False  # damaged, and taken from the daily copy
        try:
            with _retrying(lambda: open(path, encoding="utf-8-sig")) as f:
                loaded = json.load(f)  # utf-8-sig: Notepad adds a BOM
            if not isinstance(loaded, dict):
                raise ValueError("unexpected state layout")
            data = clean_state(loaded)
            # Anything dropped or repaired: keep the original for the user.
            if any(data.get(k) != v for k, v in loaded.items()
                   if k in data or k in KNOWN):
                self.damaged_copy = self._free_copy_name()
                shutil.copyfile(path, self.damaged_copy)
            # Sections of a newer version are passed through untouched.
            self.data = {**loaded, **data}
            for key in set(KNOWN) - set(data):
                self.data.pop(key, None)
        except FileNotFoundError:
            pass
        except (ValueError, RecursionError):
            # Keep the damaged file: it may list programs that are blocked.
            self.damaged_copy = self._free_copy_name()
            os.replace(path, self.damaged_copy)
            self.restored = self._restore_backup()
            if self.restored:  # at once: the damaged file has been moved away
                try:
                    self.save()
                except OSError:
                    pass  # tried again with the next save of the program

    def _restore_backup(self):
        """Take the data of the daily copy; True if it could be used."""
        try:
            with open(self.path + ".bak", encoding="utf-8-sig") as f:
                loaded = json.load(f)
            if not isinstance(loaded, dict):
                return False
            self.data = clean_state(loaded)
        except (OSError, ValueError, RecursionError):
            return False
        return True

    def _back_up(self):
        """Once a day, from the file that has just been written well."""
        copy = self.path + ".bak"
        try:
            if (os.path.exists(copy) and datetime.date.fromtimestamp(
                    os.path.getmtime(copy)).isoformat() == today()):
                return
            shutil.copyfile(self.path, copy + ".tmp")
            os.replace(copy + ".tmp", copy)
        except (OSError, OverflowError, ValueError):
            pass  # the data itself is saved; the copy is tried next time

    def _free_copy_name(self):
        stamp = f"{self.path}.damaged-{today()}"
        name, number = stamp, 1
        while os.path.exists(name):  # keep earlier copies
            number += 1
            name = f"{stamp}-{number}"
        return name

    def add(self, name, sent, received, day=None, hour=None):
        day = day or today()
        if hour is not None:
            hours = self.data.setdefault("hours", {})
            hours.setdefault(day, [0] * 24)[hour] += sent + received
        archive = self.data.get("archive")
        if archive is None:  # first run of this version: take what is stored
            archive = self.data["archive"] = month_sums(self.data["days"])
        month = archive.setdefault(day[:7], [0, 0])
        month[0] += sent
        month[1] += received
        apps = self.data["days"].setdefault(day, {})
        item = apps.setdefault(name, [0, 0])
        item[0] += sent
        item[1] += received

    def usage(self, day=None):
        return self.data["days"].get(day or today(), {})

    def names(self, day=None):
        """Apps to list: active today, blocked, or having a limit."""
        return (set(self.usage(day)) | set(self.data["blocked"])
                | set(self.data["limits"]) | set(self.data.get("schedules", {}))
                | set(self.data.get("allow", {}))
                | set(self.data.get("pinned", {}))
                | set(self.data.get("watched_apps", {}))
                | set(self.data.get("upload_caps", {}))
                | set(self.data.get("later", {}))
                | set(self.data.get("quotas", {}))
                | set(self.data.get("app_period_limits", {}))
                | self._priority_name())

    def _priority_name(self):
        rule = self.data.get("priority")
        return {rule["name"]} if rule else set()

    def limit_reached(self, name, day=None):
        rule = self.data["limits"].get(name)
        total = sum(self.usage(day).get(name, [0, 0]))
        return bool(rule) and total >= rule["mb"] * 1024 * 1024

    def exceeded(self, day=None):
        """Apps that newly crossed their daily limit.

        Reported once a day, also across restarts, so that a program the user
        has unblocked by hand is not blocked again.
        """
        day = day or today()
        result = []
        for name, rule in self.data["limits"].items():
            if self.limit_reached(name, day) and self.data["alerted"].get(name) != day:
                self.data["alerted"][name] = day
                result.append((name, rule))
        return result

    def set_limit(self, name, mb, auto_block):
        self._forget(name)
        if mb > 0:
            self.data["limits"][name] = {"mb": mb, "block": auto_block}
        else:
            self.data["limits"].pop(name, None)

    def totals(self, day=None):
        """(sent, received) of all programs for one day."""
        apps = self.usage(day).values()
        return sum(a[0] for a in apps), sum(a[1] for a in apps)

    def history(self, count=30, day=None):
        """[(date, sent, received)] for the last calendar days, oldest first."""
        last = datetime.date.fromisoformat(day or today())
        dates = [(last - datetime.timedelta(days=i)).isoformat()
                 for i in range(count - 1, -1, -1)]
        return [(d, *self.totals(d)) for d in dates]

    def app_history(self, name, count=30, day=None):
        """[(date, sent, received)] of one program, oldest first."""
        return [(d, *self.usage(d).get(name, (0, 0)))
                for d, _, _ in self.history(count, day)]

    def top_apps(self, count=30, limit=10, day=None):
        """[(name, bytes)] with the most traffic over the last days."""
        sums = {}
        for date, _, _ in self.history(count, day):
            for name, (sent, received) in self.usage(date).items():
                sums[name] = sums.get(name, 0) + sent + received
        return sorted(sums.items(), key=lambda item: (-item[1], item[0]))[:limit]

    def set_total_limit(self, mb):
        self._forget(TOTAL)
        if mb > 0:
            self.data["total_limit"] = mb
        else:
            self.data.pop("total_limit", None)

    def total_exceeded(self, day=None):
        """The overall limit in MB if it was newly crossed today, else None."""
        day = day or today()
        mb = self.data.get("total_limit")
        if (not mb or sum(self.totals(day)) < mb * 1024 * 1024
                or self.data["alerted"].get(TOTAL) == day):
            return None
        self.data["alerted"][TOTAL] = day
        return mb

    def _forget(self, key):
        """A changed limit may be reported again."""
        self.data["alerted"].pop(key, None)
        self.data.get("warned", {}).pop(key, None)

    def month(self):
        """{"mb": limit or 0, "day": first day of the billing month}."""
        return self.data.get("month_limit", {"mb": 0, "day": 1})

    def month_recorded(self, day=None):
        """Traffic of the billing month that this program has counted."""
        day = day or today()
        start = period_start(self.month()["day"], day)
        return sum(sum(self.totals(d)) for d in list(self.data["days"])
                   if start <= d <= day)

    def carry(self, day=None):
        """Bytes to add to the counted ones to match the operator."""
        item = self.data.get("carry")
        if (not item or not self.month()["mb"] or item["start"]
                != period_start(self.month()["day"], day or today())):
            return 0
        return item["bytes"]

    def month_used(self, day=None):
        return max(self.month_recorded(day) + self.carry(day), 0)

    def set_remaining(self, left, day=None):
        """left: bytes the operator says are left of this billing month;
        None removes the correction."""
        day = day or today()
        self._forget(MONTH)
        if left is None:
            self.data.pop("carry", None)
            return
        self.data["carry"] = {
            "bytes": int(self.month_quota(day) * 1024 * 1024 - left
                         - self.month_recorded(day)),
            "start": period_start(self.month()["day"], day)}

    def keep_operator_figure(self, recorded_before):
        """Call after records of this billing month were added or removed:
        what the operator said is left must not move because of that.

        recorded_before: month_recorded() before the change.
        """
        item = self.data.get("carry")
        if item and item["start"] == period_start(self.month()["day"]):
            item["bytes"] -= self.month_recorded() - recorded_before

    def set_month_limit(self, mb, start_day):
        self._forget(MONTH)
        self.data["month_limit"] = {"mb": mb, "day": start_day}

    def package(self, day=None):
        """MB bought on top of the limit for the billing month of the day."""
        extra = self.data.get("extra")
        start = period_start(self.month()["day"], day or today())
        return extra["mb"] if extra and extra["start"] == start else 0

    def month_quota(self, day=None):
        """MB available this billing month: the limit and the package."""
        mb = self.month()["mb"]
        return mb + self.package(day) if mb else 0

    def add_package(self, mb, day=None):
        """More traffic for this billing month only; 0 removes the package."""
        start = period_start(self.month()["day"], day or today())
        total = min(self.package(day) + mb, MAX_LIMIT_MB) if mb > 0 else 0
        self._forget(MONTH)  # the new volume may be reported again
        if total:
            self.data["extra"] = {"mb": total, "start": start}
        else:
            self.data.pop("extra", None)

    def month_exceeded(self, day=None):
        """The monthly limit in MB if newly crossed this period, else None."""
        day = day or today()
        rule = self.month()
        start = period_start(rule["day"], day)
        mb = self.month_quota(day)
        if (not mb or self.month_used(day) < mb * 1024 * 1024
                or self.data["alerted"].get(MONTH) == start):
            return None
        self.data["alerted"][MONTH] = start
        return mb

    def near_limits(self, day=None):
        """[(key, mb)] newly past the early warning share of a limit but
        not yet over it.

        key is a program name, TOTAL or MONTH.
        """
        day = day or today()
        checks = [(name, sum(self.usage(day).get(name, (0, 0))), rule["mb"], day)
                  for name, rule in self.data["limits"].items()]
        checks.append((TOTAL, sum(self.totals(day)),
                       self.data.get("total_limit", 0), day))
        if self.month()["mb"]:
            checks.append((MONTH, self.month_used(day), self.month_quota(day),
                           period_start(self.month()["day"], day)))
        warned = self.data.setdefault("warned", {})
        result = []
        for key, used, mb, stamp in checks:
            limit = mb * 1024 * 1024
            if (mb and used >= warn_share(self.data) * limit
                    and warned.get(key) != stamp):
                warned[key] = stamp
                if used < limit:
                    result.append((key, mb))
        return result

    def forecast(self, day=None, share=1.0):
        """Expected use of the billing month at the pace seen so far.

        share: how much of the day has passed. Without it the first minutes
        of a day would count as a whole quiet day.

        {"total": bytes at the end of the period, "runs_out": date on which
        the monthly limit will be reached or None}, or None if there is not
        enough data yet.
        """
        day = day or today()
        rule = self.month()
        start = period_start(rule["day"], day)
        seen = [d for d in self.data["days"] if start <= d <= day]
        if not seen:
            return None
        now = datetime.date.fromisoformat(day)
        # From the first day with data: days before the installation would
        # make the pace look slower than it is.
        days = (now - datetime.date.fromisoformat(min(seen))).days + 1
        if days < FORECAST_DAYS:
            return None
        used = self.month_used(day)
        # The correction by the operator is no daily habit of this computer.
        pace = self.month_recorded(day) / (days - 1 + share)
        # No period is longer than 31 days, so 32 days on is in the next one.
        following = period_start(
            rule["day"],
            (datetime.date.fromisoformat(start)
             + datetime.timedelta(days=32)).isoformat())
        left = (datetime.date.fromisoformat(following) - now).days - 1
        total = int(used + pace * (left + 1 - share))
        runs_out = None
        limit = self.month_quota(day) * 1024 * 1024
        if limit and pace and used < limit <= total:
            wait = math.ceil((limit - used) / pace)
            runs_out = (now + datetime.timedelta(days=wait)).isoformat()
        return {"total": total, "runs_out": runs_out}

    def add_speed_test(self, when, mbit, server):
        tests = self.data.setdefault("speed_tests", [])
        tests.append([int(when), round(mbit, 1), server])
        del tests[:-KEEP_SPEED_TESTS]

    def add_upload_test(self, when, mbit, server):
        tests = self.data.setdefault("upload_tests", [])
        tests.append([int(when), round(mbit, 1), server])
        del tests[:-KEEP_SPEED_TESTS]

    def add_outage(self, start, end):
        outages = self.data.setdefault("outages", [])
        outages.append([int(start), int(max(start, end))])
        del outages[:-KEEP_OUTAGES]

    def prune_paths(self):
        """Forget paths of programs that nothing refers to any more."""
        used = (set(self.data["blocked"]) | set(self.data["limits"])
                | set(self.data.get("allow", {}))
                | set(self.data.get("auto_rules", {}))
                | set(self.data.get("schedules", {})) | self._priority_name()
                | set(self.data.get("notes", {}))
                | set(self.data.get("hidden", {}))
                | set(self.data.get("pinned", {}))
                | set(self.data.get("watched_apps", {}))
                | set(self.data.get("upload_caps", {}))
                | set(self.data.get("later", {}))
                | set(self.data.get("game_custom", {})))
        for apps in self.data["days"].values():
            used.update(apps)
        paths = self.data.get("paths", {})
        for name in set(paths) - used:
            del paths[name]

    def export_csv(self, path):
        """Write the stored history; the BOM lets Excel detect UTF-8."""
        with open(path, "w", encoding="utf-8-sig", errors="replace",
                  newline="") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["date", "program", "received_bytes", "sent_bytes"])
            for day, apps in sorted(self.data["days"].items()):
                for name, (sent, received) in sorted(apps.items()):
                    if name.startswith(("=", "+", "-", "@")):
                        name = "'" + name  # no spreadsheet formulas
                    writer.writerow([day, name, received, sent])

    def save(self):
        days = self.data["days"]
        for old in sorted(days)[:-KEEP_DAYS]:
            del days[old]
        hours = self.data.get("hours", {})
        for old in set(hours) - set(days):
            del hours[old]
        networks = self.data.get("net_usage", {})
        for old in sorted(networks)[:-KEEP_DAYS]:
            del networks[old]
        archive = self.data.get("archive", {})
        for old in sorted(archive)[:-KEEP_MONTHS]:
            del archive[old]
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            # ASCII output: NTFS allows names that UTF-8 cannot encode.
            json.dump(self.data, f)
            # On disk before the rename, or a power cut can leave an empty file.
            f.flush()
            os.fsync(f.fileno())
        _retrying(lambda: os.replace(self.path + ".tmp", self.path))
        self._back_up()


def score(series, sent):
    """Lower is better. series: successful round trips in ms, per target.

    Jitter is measured inside each target's series: different servers have
    different distances, which is not instability. A flat list is one series.
    """
    if series and not isinstance(series[0], (list, tuple)):
        series = [series]
    times = [t for one in series for t in one]
    if not times:
        return None
    avg = sum(times) / len(times)
    steps = [abs(a - b) for one in series for a, b in zip(one, one[1:])]
    jitter = sum(steps) / max(len(steps), 1)
    loss = 100 * (sent - len(times)) / sent
    return {"avg": avg, "jitter": jitter, "loss": loss,
            "score": avg + 2 * jitter + 20 * loss}


def best_route(results, current):
    """Pick a new adapter only if it beats the current one by 15% or more.

    results: {index: score dict or None}; current: index in use now.
    """
    alive = {k: v["score"] for k, v in results.items() if v}
    if not alive:
        return None
    best = min(alive, key=alive.get)
    if best == current:
        return None
    if current in alive and alive[best] > alive[current] * 0.85:
        return None
    return best


def find_mtu(fits, low=1200, high=1472):
    """Binary search the largest unfragmented ICMP payload; returns MTU."""
    if not fits(low):
        return None
    while low < high:
        middle = (low + high + 1) // 2
        if fits(middle):
            low = middle
        else:
            high = middle - 1
    return low + 28


def link_report(adapter, card, wifi, pings):
    """Lines about one connection to a router.

    wifi: details from wlan.wifi() or None; pings: ms or None per attempt.
    """
    def mbit(bits):
        return f"{bits / 1_000_000:.0f} Мбит/с" if bits else "неизвестно"

    name = adapter["name"]
    lines = [f"{name} ({card['card']})" if card.get("card") else name]
    rx = card.get("rx") or (wifi or {}).get("rx")
    tx = card.get("tx") or (wifi or {}).get("tx")
    lines.append(f"  скорость соединения: приём {mbit(rx)}, передача {mbit(tx)}")
    if wifi:
        parts = [f"сеть «{wifi['ssid']}»", wifi["standard"], wifi["band"],
                 wifi["channel"] and f"канал {wifi['channel']}"]
        lines.append("  " + ", ".join(p for p in parts if p))
        signal = f"  сигнал {wifi['quality']}%"
        if wifi["rssi"] is not None:
            signal += f" ({wifi['rssi']} дБм)"
        if wifi["security"]:
            signal += f", защита: {wifi['security']}"
        lines.append(signal)
        if wifi["quality"] < 50:
            lines.append("  Сигнал слабый: подойдите ближе к роутеру.")
    times = [t for t in pings if t is not None]
    if times:
        lost = 100 * (len(pings) - len(times)) / len(pings)
        lines.append(f"  пинг роутера {adapter['gateway']}: "
                     f"{sum(times) / len(times):.0f} мс, потери {lost:.0f}%")
    else:
        lines.append(f"  роутер {adapter['gateway']} не отвечает на ping")
    return lines
