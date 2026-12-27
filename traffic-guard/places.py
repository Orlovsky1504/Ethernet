"""Platform independent logic added in 1.32: traffic by network, metered
networks, the summary of one day and of the whole recorded time."""
import datetime
import re
import time

import core

NAME_LENGTH = 100        # of a network
UNKNOWN_NET = "сеть не определена"
PROBE_EVERY = 30         # seconds between two looks at the network
FIRST_PROBE = 5          # not at once: the start has enough to do
HOLD = 2 * 3600          # a pause of a metered network, renewed while it lasts
RENEW = 10 * 60
TOP = 10


# ----- which network ---------------------------------------------------------

def main_adapter(adapters, links):
    """The adapter that carries the internet traffic."""
    # A VPN takes over the route, but the traffic still goes through the
    # network below it: a phone stays a metered network with a VPN on.
    real = [a for a in adapters if not is_vpn(a, links)]
    return min(real or adapters, key=lambda a: a["total"])


def wifi_of(adapters, links, wifi):
    """Details of the Wi-Fi the internet goes through, or None."""
    if not adapters:
        return None
    guid = (links.get(main_adapter(adapters, links)["index"]) or {}).get("guid")
    for key, info in (wifi or {}).items():
        if guid and key.strip("{}").lower() == guid:
            return info
    return None


def network_name(adapters, links, wifi):
    """The network the internet goes through: the Wi-Fi name, or the name of
    the adapter for a cable or a phone on USB; None without a connection.

    adapters: winnet.adapters(); links: winnet.links(); wifi: wlan.wifi().
    """
    if not adapters:
        return None
    info = wifi_of(adapters, links, wifi)
    if info and info.get("ssid"):
        return clean_name(info["ssid"])
    return clean_name(main_adapter(adapters, links)["name"])


# Words in the names of the virtual cards of VPN programs. Not "virtual": the
# switch of Hyper-V is one, and the real connection goes through it.
VPN_CARDS = re.compile(
    r"\b(vpn|tap-windows|wintun|wireguard|openvpn|tun|tailscale|zerotier)\b",
    re.IGNORECASE)


def is_vpn(adapter, links):
    card = (links.get(adapter["index"]) or {}).get("card", "")
    return bool(VPN_CARDS.search(f"{card} {adapter['name']}"))


def clean_name(text):
    return core.printable(str(text))[:NAME_LENGTH] or core.NAMELESS


# ----- traffic by network ----------------------------------------------------

def record(data, network, sent, received, day=None):
    if not sent and not received:
        return
    today = data.setdefault("net_usage", {}).setdefault(day or core.today(), {})
    item = today.setdefault(network or UNKNOWN_NET, [0, 0])
    item[0] += sent
    item[1] += received


def used(data, network, day=None):
    """Bytes of one network on one day."""
    found = data.get("net_usage", {}).get(day or core.today(), {})
    return sum(found.get(network, (0, 0)))


def totals(data, days, day=None):
    """{network: bytes} of the last calendar days, today included."""
    last = datetime.date.fromisoformat(day or core.today())
    sums = {}
    for back in range(days):
        date = (last - datetime.timedelta(days=back)).isoformat()
        for name, pair in data.get("net_usage", {}).get(date, {}).items():
            sums[name] = sums.get(name, 0) + sum(pair)
    return sums


def known_networks(data, current=None, day=None):
    """Names for the window: the current one first, then by traffic."""
    month = totals(data, 30, day)
    names = set(month) | set(data.get("metered", {}))
    names.discard(UNKNOWN_NET)
    if current:
        names.add(current)
    return sorted(names, key=lambda n: (n != current, -month.get(n, 0), n))


# ----- one day ---------------------------------------------------------------

def parse_day(text, day=None):
    """ "2026-07-05", "05.07", "5.7.2026", "вчера" or "сегодня" as an ISO date
    that is not in the future; else None."""
    now = datetime.date.fromisoformat(day or core.today())
    plain = (text or "").strip().lower()
    if plain in ("сегодня", "вчера"):
        return (now - datetime.timedelta(days=plain == "вчера")).isoformat()
    match = re.fullmatch(r"(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?", plain)
    try:
        if match:
            number, month = int(match[1]), int(match[2])
            if match[3]:
                found = datetime.date(int(match[3]), month, number)
            else:  # "31.12" asked in January, "29.02" a year after it
                try:
                    found = datetime.date(now.year, month, number)
                except ValueError:
                    found = None
                if found is None or found > now:
                    found = datetime.date(now.year - 1, month, number)
        else:
            found = datetime.date.fromisoformat(plain)
    except ValueError:
        return None
    return found.isoformat() if found <= now else None


def _dotted(date):
    return f"{date[8:]}.{date[5:7]}.{date[:4]}"


def _local(stamp):
    """(ISO date, "12:34") of a unix time, or (None, "") if impossible."""
    try:
        when = time.localtime(stamp)
    except (OverflowError, OSError, ValueError):
        return None, ""
    return time.strftime("%Y-%m-%d", when), time.strftime("%H:%M", when)


def day_lines(data, date):
    """Everything that was recorded about one day."""
    apps = data.get("days", {}).get(date, {})
    lines = [f"Что было {_dotted(date)}", ""]
    if apps:
        sent = sum(pair[0] for pair in apps.values())
        received = sum(pair[1] for pair in apps.values())
        lines += [f"Трафик: {core.human(sent + received)} (скачано "
                  f"{core.human(received)}, отдано {core.human(sent)})"]
    else:
        lines.append("Трафик за этот день не записан.")
    hours = data.get("hours", {}).get(date)
    if hours and any(hours):
        peak = max(range(24), key=hours.__getitem__)
        lines.append(f"Самый нагруженный час: {peak:02d}:00 — "
                     f"{core.human(hours[peak])}")
    top = sorted(((sum(pair), name) for name, pair in apps.items()
                  if sum(pair)), key=lambda item: (-item[0], item[1]))
    if top:
        lines += ["", "Программы:"]
        lines += [f"  {core.human(size):>10}  {name}" for size, name in top[:TOP]]
        if len(top) > TOP:
            rest = sum(size for size, _ in top[TOP:])
            lines.append(f"  {core.human(rest):>10}  ещё {len(top) - TOP}")
    networks = data.get("net_usage", {}).get(date, {})
    if networks:
        lines += ["", "Сети:"]
        lines += [f"  {core.human(sum(pair)):>10}  {name}" for name, pair in
                  sorted(networks.items(), key=lambda item: -sum(item[1]))]
    outages = [(a, b) for a, b in data.get("outages", [])
               if _local(a)[0] == date]
    if outages:
        lines += ["", "Обрывы интернета:"]
        lines += [f"  {_local(a)[1]} — {max(round((b - a) / 60), 1)} мин"
                  for a, b in outages]
    for key, title in (("speed_tests", "Замеры загрузки"),
                       ("upload_tests", "Замеры отдачи")):
        tests = [(_local(when)[1], mbit) for when, mbit, _ in data.get(key, [])
                 if _local(when)[0] == date]
        if tests:
            lines += ["", f"{title}:"]
            lines += [f"  {clock} — {mbit:g} Мбит/с" for clock, mbit in tests]
    events = [(_local(when)[1], text) for when, text in data.get("events", [])
              if _local(when)[0] == date]
    if events:
        lines += ["", "События:"]
        lines += [f"  {clock}  {text}" for clock, text in events]
    return lines


# ----- the whole recorded time ------------------------------------------------

def all_time_lines(data, price=None, day=None):
    """Totals of the calendar months, which outlive the days."""
    archive = data.get("archive") or core.month_sums(data.get("days", {}))
    months = {m: sum(pair) for m, pair in archive.items() if sum(pair)}
    if not months:
        return ["Пока ничего не записано."]
    total = sum(months.values())
    sent = sum(pair[0] for pair in archive.values())
    first, best = min(months), max(months, key=months.get)

    def name(month):
        return f"{month[5:]}.{month[:4]}"

    lines = [f"Учёт с {name(first)}, месяцев с трафиком: {len(months)}.", "",
             f"Всего: {core.human(total)}",
             f"  скачано {core.human(total - sent)}, отдано {core.human(sent)}",
             f"В среднем за месяц: {core.human(total // len(months))}",
             f"Самый большой месяц: {name(best)} — {core.human(months[best])}"]
    if price:
        money = f"{total / 1024 ** 3 * price:,.0f}".replace(",", " ")
        lines.append(f"По цене гигабайта это {money} ₽")
    hours = f"{total / (3 * 1024 ** 3):,.0f}".replace(",", " ")
    games = f"{total / (50 * 1024 ** 3):,.1f}".replace(",", " ")
    lines += ["", "Это примерно:",
              f"  {hours} ч видео 1080p",
              f"  {games} больших игр по 50 ГБ"]
    this = (day or core.today())[:4]
    years = {}
    for month, size in months.items():
        years[month[:4]] = years.get(month[:4], 0) + size
    lines += ["", "По годам:"]
    lines += [f"  {year}{' (идёт)' if year == this else ''} — "
              f"{core.human(years[year])}" for year in sorted(years)]
    return lines
