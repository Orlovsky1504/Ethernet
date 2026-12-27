"""Platform independent logic added in 1.22: a one-off traffic budget, ports
open to the network, the check of everything at once, the data plan that would
be enough, the expected total of today and the history of one program."""
import datetime

import core
import insight
import smart

# ----- a one-off budget -------------------------------------------------------

def new_budget(mb):
    return {"mb": mb, "used": 0, "warned": False}


def budget_left(budget):
    return max(budget["mb"] * 1024 * 1024 - budget["used"], 0)


def feed_budget(budget, size, share=core.WARN_SHARE):
    """Count the bytes. Returns "warn" once at the early warning share,
    "done" at 100%, else None."""
    budget["used"] += size
    limit = budget["mb"] * 1024 * 1024
    if budget["used"] >= limit:
        return "done"
    if budget["used"] >= share * limit and not budget["warned"]:
        budget["warned"] = True
        return "warn"
    return None


def budget_line(budget):
    return (f"Разовый бюджет {budget['mb']} МБ: израсходовано "
            f"{core.human(budget['used'])}, осталось "
            f"{core.human(budget_left(budget))}.")


# ----- ports open to the network ----------------------------------------------

RISKY = {
    21: "FTP: пароли передаются открыто",
    23: "Telnet: пароли передаются открыто",
    22: "SSH: удалённое управление",
    139: "общий доступ к файлам",
    445: "общий доступ к файлам",
    1433: "база данных SQL Server",
    3306: "база данных MySQL",
    3389: "удалённый рабочий стол",
    5432: "база данных PostgreSQL",
    5900: "удалённое управление VNC",
}


def open_ports(connections, name_of):
    """[(port, program)] of TCP ports that accept connections from outside this
    computer. connections: as from winnet.connections()."""
    found = set()
    for protocol, local, other, state, pid in connections:
        if protocol != "TCP" or not (state == "LISTENING"
                                     or other.endswith(":0")):
            continue
        host, _, port = local.rpartition(":")
        host = host.strip("[]")
        if host.startswith(("127.", "::ffff:127.")) or host == "::1":
            continue  # only programs of this computer can reach it
        if port.isdigit():
            found.add((int(port), name_of(pid)))
    return sorted(found)


def port_report(ports):
    if not ports:
        return ["Открытых для сети TCP-портов не найдено."]
    lines = [f"TCP-порты, открытые для сети: {len(ports)}"]
    # The noteworthy ones first.
    for port, name in sorted(ports, key=lambda p: (p[0] not in RISKY, p)):
        note = f"  ⚠ {RISKY[port]}" if port in RISKY else ""
        lines.append(f"  {port:>5}  {name}{note}")
    lines.append("Пустит ли соединение снаружи, решают брандмауэр и роутер. "
                 "Ненужную программу можно заблокировать в таблице.")
    return lines


# ----- everything at once -----------------------------------------------------

def health_lines(adapter, router, internet, online, names_ms, services):
    """adapter: a name or None; router, internet: ms or None per attempt;
    online: does a TCP connection work; names_ms: time of a name lookup or
    None; services: [(title, ms or None)]."""
    if not adapter:
        return ["✗ Нет подключения к сети: проверьте кабель или Wi-Fi.",
                "Итог: 1 проблема."]
    lines, problems = [f"✓ Подключение: {adapter}"], 0

    def add(good, text):
        nonlocal problems
        problems += not good
        lines.append(("✓ " if good else "✗ ") + text)

    for title, times in (("Роутер", router), ("Интернет", internet)):
        found = insight.ping_stats(times)
        if found:
            # A router is next door: it has to be much faster than a server.
            limit = 30 if title == "Роутер" else 150
            add(found["loss"] <= 3 and found["avg"] <= limit,
                f"{title}: {found['avg']:.0f} мс, джиттер "
                f"{found['jitter']:.0f} мс, потери {found['loss']:.0f}%")
        elif title == "Интернет" and not online:
            add(False, "Интернет не отвечает")
        else:  # many routers and networks drop pings on purpose
            lines.append(f"• {title}: на ping не отвечает")
    add(names_ms is not None,
        "Имена сайтов не находятся" if names_ms is None
        else f"Поиск имён: {names_ms:.0f} мс")
    silent = [title for title, ms in services if ms is None]
    add(not silent, f"Сервисы: отвечают {len(services) - len(silent)} из "
        f"{len(services)}" + (f" (нет: {', '.join(silent)})" if silent else ""))
    lines.append("Итог: всё в порядке." if not problems
                 else f"Итог: замечаний — {problems}.")
    return lines


# ----- which data plan is enough ----------------------------------------------

PLANS = (5, 10, 15, 20, 30, 50, 75, 100, 150, 200, 300, 500, 750, 1000)  # GB
PLAN_MARGIN = 1.2
PLAN_DAYS = 7     # fewer finished days say too little
PLAN_WINDOW = 30


def plan_lines(store, day=None):
    day = day or core.today()
    dates = sorted(d for d in store.data["days"] if d < day)[-PLAN_WINDOW:]
    if len(dates) < PLAN_DAYS:
        return [f"Для расчёта нужно хотя бы {PLAN_DAYS} полных дней с учётом, "
                f"пока есть {len(dates)}."]
    month = sum(sum(store.totals(d)) for d in dates) * 30 // len(dates)
    wanted = month * PLAN_MARGIN / 1024 ** 3
    plan = next((p for p in PLANS if p >= wanted), None)
    return [f"По {len(dates)} дням выходит около {core.human(month)} за 30 дней.",
            f"С запасом 20% хватит пакета {plan} ГБ." if plan else
            "С запасом 20% это больше 1000 ГБ: нужен безлимитный тариф.",
            "Считается трафик этого компьютера, пока TrafficGuard запущен."]


# ----- the expected total of today --------------------------------------------

def day_end(store, now=None):
    """Bytes today is likely to reach, or None without enough data."""
    now = now or datetime.datetime.now()
    found = smart.usual_by_now(store, now)
    if not found:
        return None
    day, hour = now.date().isoformat(), now.hour
    hours = store.data.get("hours", {})
    rows = [hours[d] for d in sorted(hours)
            if d < day and any(hours[d])][-smart.USUAL_DAYS:]
    rest = 1 - now.minute / 60
    ahead = sum(r[hour] * rest + sum(r[hour + 1:]) for r in rows) / len(rows)
    return found[0] + int(ahead)


# ----- the history of one program ---------------------------------------------

def app_csv(store, name, day=None):
    """Days with traffic of one program as a table, "" without any."""
    rows = [f"{date};{received};{sent}" for date, sent, received
            in store.app_history(name, core.KEEP_DAYS, day) if sent or received]
    if not rows:
        return ""
    return "\n".join(["date;received_bytes;sent_bytes", *rows]) + "\n"
