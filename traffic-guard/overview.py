"""Platform independent logic added in 1.11: kinds of programs, the calendar of
traffic, the table filter, who is connected now and the digest of yesterday."""
import datetime
import threading
import time

import core

SYSTEM = "Службы Windows"
OTHER = "Остальные программы"
CALENDAR_LEVELS = 4

FILTERS = (("all", "Все программы"), ("background", "Фоновые"),
           ("blocked", "Заблокированные"), ("limited", "С лимитом"),
           ("noted", "С пометкой"))


def kind(name):
    """The group a program belongs to in the view by kinds."""
    if name in ("svchost.exe", "system"):
        return SYSTEM
    found = core.HINTS.get(name)
    if found in (core.CLOUD, core.GAMES, core.TORRENT, core.UPDATER):
        return found
    return OTHER


def kind_totals(store, days, day=None):
    """[(kind, bytes)] of the last days, the largest first."""
    sums = {}
    for date, _, _ in store.history(days, day):
        for name, (sent, received) in store.usage(date).items():
            group = kind(name)
            sums[group] = sums.get(group, 0) + sent + received
    return sorted(((k, v) for k, v in sums.items() if v),
                  key=lambda item: (-item[1], item[0]))


def matches(data, key, name):
    """Does the program pass the filter of the table?"""
    if key == "background":
        mark = data.get("auto_rules", {}).get(name)
        return mark == "bg" or (mark != "keep" and name in core.BACKGROUND)
    if key == "blocked":
        return name in data["blocked"]
    if key == "limited":
        return name in data["limits"]
    if key == "noted":
        return name in data.get("notes", {})
    return True


def calendar(store, day=None):
    """Weeks (lists of 7 items, Monday first) over the stored history.

    An item is (date, bytes, level) or None for a day outside of the history.
    Level: 0 for no traffic, else 1 to CALENDAR_LEVELS by the share of the
    largest day.
    """
    last = datetime.date.fromisoformat(day or core.today())
    first = last - datetime.timedelta(days=core.KEEP_DAYS - 1)
    sizes = {}
    for offset in range(core.KEEP_DAYS):
        date = first + datetime.timedelta(days=offset)
        sizes[date] = sum(store.totals(date.isoformat()))
    peak = max(sizes.values())
    start = first - datetime.timedelta(days=first.weekday())
    weeks = []
    while start <= last:
        week = []
        for offset in range(7):
            date = start + datetime.timedelta(days=offset)
            if date not in sizes:
                week.append(None)
                continue
            size = sizes[date]
            # Rounded up: any traffic at all is visible.
            level = -(-size * CALENDAR_LEVELS // peak) if size else 0
            week.append((date.isoformat(), size, level))
        weeks.append(week)
        start += datetime.timedelta(days=7)
    return weeks


def _host(address):
    """The address without its port."""
    return address.rsplit(":", 1)[0].strip("[]")


def _is_local(host):
    return host.startswith(("127.", "::ffff:127.")) or host == "::1"


def online_programs(connections, name_of):
    """[(program, connections, remote addresses, open ports)], busiest first.

    connections: as from winnet.connections(). name_of: pid -> program name.
    Connections of the computer with itself are left out.
    """
    found, names = {}, {}
    for protocol, local, remote, state, pid in connections:
        talking = (protocol == "TCP" and state != "LISTENING"
                   and not remote.endswith(":0"))
        if talking and (_is_local(_host(remote)) or pid == 0):
            continue  # PID 0 holds what is left of closed connections
        if pid not in names:
            names[pid] = name_of(pid)
        item = found.setdefault(names[pid], [0, set(), set()])
        if talking:
            item[0] += 1
            item[1].add(_host(remote))
        else:
            item[2].add((protocol, local.rsplit(":", 1)[-1]))
    rows = [(name, count, sorted(hosts), len(ports))
            for name, (count, hosts, ports) in found.items()]
    return sorted(rows, key=lambda r: (-r[1], -r[3], r[0]))


def online_lines(rows, names=None):
    """names: {address: name of the server} where one is known."""
    names = names or {}
    lines = []
    for name, count, hosts, ports in rows:
        lines.append(f"{name}: соединений {count}, адресов {len(hosts)}, "
                     f"открытых портов {ports}")
        if hosts:
            more = f" … ещё {len(hosts) - 4}" if len(hosts) > 4 else ""
            shown = [f"{names[h]} [{h}]" if h in names else h
                     for h in hosts[:4]]
            lines.append("    " + ", ".join(shown) + more)
    return lines


def server_names(hosts, lookup, timeout=6.0, limit=60):
    """{address: name} for those that answer in time.

    lookup: address -> name, may raise OSError or take long.
    """
    found = {}

    def ask(host):
        try:
            name = lookup(host)
        except (OSError, UnicodeError):
            return
        if name and name != host:
            found[host] = name

    workers = [threading.Thread(target=ask, args=(h,), daemon=True)
               for h in sorted(set(hosts))[:limit]]
    for worker in workers:
        worker.start()
    end = time.monotonic() + timeout
    for worker in workers:
        worker.join(max(end - time.monotonic(), 0))
    return dict(found)


def digest(store, day=None):
    """A few lines about yesterday, or None if nothing was recorded."""
    now = datetime.date.fromisoformat(day or core.today())
    yesterday = (now - datetime.timedelta(days=1)).isoformat()
    sent, received = store.totals(yesterday)
    if not sent + received:
        return None
    top = sorted(store.usage(yesterday).items(),
                 key=lambda item: (-sum(item[1]), item[0]))[:3]
    return (f"Всего {core.human(sent + received)}: скачано "
            f"{core.human(received)}, отдано {core.human(sent)}.\nБольше всех: "
            + ", ".join(f"{n} ({core.human(sum(v))})" for n, v in top) + ".")


def forget_program(data, name):
    """Remove the recorded traffic of one program from every day."""
    archive = data.get("archive", {})
    for date, apps in data["days"].items():
        pair = apps.pop(name, None)
        month = archive.get(date[:7])
        if pair and month:  # older months keep it: their days are gone
            month[0] = max(month[0] - pair[0], 0)
            month[1] = max(month[1] - pair[1], 0)
    if data.get("mark"):  # or its snapshot would hide what comes later
        data["mark"]["seen"].pop(name, None)
    # The count starts from zero, so the limit must be able to act again.
    data.get("alerted", {}).pop(name, None)
    data.get("warned", {}).pop(name, None)
    data.get("app_period_warned", {}).pop(name, None)
    data.get("category_warned", {}).pop(core.HINTS.get(name), None)
    for key in ("milestone_done", "week_warned", "goal_told", "upload_day_told"):
        data.pop(key, None)
    if "transfers" in data:
        data["transfers"] = [r for r in data["transfers"] if r[2] != name]
    for found in (data.get("peaks", {}).get(span, {})
                  for span in ("today", "ever")):
        for kind in [k for k, r in found.items() if r[2] == name]:
            del found[kind]


def clear_history(data):
    """Remove all recorded traffic; rules and settings stay."""
    data["days"] = {}
    for key in ("hours", "warned", "norm_day", "archive", "milestone_done",
                "unusual_done", "game_sessions", "net_usage",
                "metered_warned", "metered_month_warned", "carry", "mark",
                "week_warned", "app_period_warned",
                "category_warned", "goal_told", "upload_day_told", "transfers", "peaks"):
        data.pop(key, None)
    data["alerted"] = {}
