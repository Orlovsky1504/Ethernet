"""Platform independent logic added in 1.21: who holds a port, facts about
the connection, a longer pause, speed tests as a table, the daily speed test
and the recently used functions."""
import re
import time

import core

MAX_PAUSE = 24 * 60 * 60  # seconds from now, the same as a typed pause
EXTEND_TIMES = (15, 60)   # minutes
KEEP_RECENT = 5
TITLE_LENGTH = 200
SLOW_SHARE = 0.5          # of the tariff: a daily test below it is reported


# ----- who holds a port -----------------------------------------------------

def parse_port(text):
    """1..65535 from "8080", ":8080" or "порт 8080", else None."""
    digits = (text or "").strip().lower()
    digits = digits.removeprefix("порт").strip().lstrip(":")
    if not (digits.isascii() and digits.isdigit() and len(digits) <= 5):
        return None
    return int(digits) if 0 < int(digits) < 65536 else None


def port_owners(connections, port, name_of):
    """[(program, pid, protocol, listens, connections)] of a local port.

    connections: as from winnet.connections().
    """
    found = {}
    for protocol, local, other, state, pid in connections:
        if local.rsplit(":", 1)[-1] != str(port):
            continue
        item = found.setdefault((pid, protocol), [False, 0])
        # A listener has no peer; its state word may be translated.
        if protocol == "UDP" or state == "LISTENING" or other.endswith(":0"):
            item[0] = True
        else:
            item[1] += 1
    return sorted((name_of(pid), pid, protocol, listens, count)
                  for (pid, protocol), (listens, count) in found.items())


def port_lines(port, owners):
    if not owners:
        return [f"Порт {port} на этом компьютере свободен."]
    lines = [f"Порт {port} на этом компьютере:"]
    for name, pid, protocol, listens, count in owners:
        what = ["открыт для входящих"] if listens else []
        if count:
            what.append(f"соединений: {count}")
        lines.append(f"  {name} (PID {pid}), {protocol}: {', '.join(what)}")
    return lines


# ----- facts about the connection -------------------------------------------

def network_lines(adapters, cards):
    """Lines about every connection; the one with the lowest cost is first.

    adapters, cards: as from winnet.adapters() and winnet.links().
    """
    if not adapters:
        return ["Подключений с интернетом не найдено."]
    lines = []
    for number, a in enumerate(sorted(adapters, key=lambda a: a["total"])):
        card = cards.get(a["index"], {})
        title = a["name"] + (f" ({card['card']})" if card.get("card") else "")
        lines.append(title + (" — основное" if not number else ""))
        lines.append(f"  адрес {a['ip']}, роутер {a['gateway']}, MTU {a['mtu']}")
        if card.get("rx"):
            lines.append(f"  скорость соединения {card['rx'] / 1e6:.0f} Мбит/с")
    return lines


# ----- a longer pause -------------------------------------------------------

def extended(until, minutes, now=None):
    """The new end of a pause, never more than a day ahead and never earlier
    than it was."""
    now = int(time.time() if now is None else now)
    later = max(until, now) + minutes * 60
    return max(until, min(later, now + MAX_PAUSE))


# ----- speed tests -----------------------------------------------------------

def speed_csv(data):
    """All kept speed tests as a table, oldest first; "" without any."""
    rows = [(when, direction, mbit, server)
            for key, direction in (("speed_tests", "download"),
                                   ("upload_tests", "upload"))
            for when, mbit, server in data.get(key, [])]
    if not rows:
        return ""
    lines = ["date;time;direction;mbit;server"]
    for when, direction, mbit, server in sorted(rows):
        clean = server.replace(";", " ")
        if clean.startswith(("=", "+", "-", "@")):
            clean = "'" + clean  # no spreadsheet formulas
        stamp = time.strftime("%Y-%m-%d;%H:%M", time.localtime(when))
        lines.append(f"{stamp};{direction};{mbit:.1f};{clean}")
    return "\n".join(lines) + "\n"


def slow_notice(mbit, tariff):
    """A warning about a measured speed far below the tariff, or None."""
    if not tariff or mbit >= tariff * SLOW_SHARE:
        return None
    return (f"Замер показал {mbit:.1f} Мбит/с — это меньше половины тарифа "
            f"({tariff:g} Мбит/с). Подробности: «Отчёт для провайдера».")


# ----- recently used functions -----------------------------------------------

# Parts of a title that show the current value: a favourite must outlive it.
VARYING = re.compile(
    r"(?<=Порог большой загрузки): [^…]*(?=…)| \(тихо до \d\d:\d\d\)")


def plain_title(title):
    """The same title whether the function is switched on or off, and
    whatever value it shows at the moment."""
    return VARYING.sub("", title.removeprefix("✓ "))


def remember(recent, title):
    """The list of recent titles with this one in front."""
    title = plain_title(title)[:TITLE_LENGTH]
    return [title] + [t for t in recent if t != title][:KEEP_RECENT - 1]


def recent_first(titles, found, recent):
    """The found indexes with the recently used functions on top."""
    rank = {title: place for place, title in enumerate(recent)}
    return sorted(found, key=lambda i: rank.get(plain_title(titles[i]),
                                                core.KEEP_EVENTS))
