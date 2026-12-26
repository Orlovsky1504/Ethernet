"""Platform independent logic added in 1.23: sharing the Wi-Fi network, one
program alone in the network, programs that are new, how steady the
connection was, and the answer to "why is the internet slow now"."""
import datetime
import ntpath
import time
import xml.etree.ElementTree as ElementTree

import core

SOLO_TIMES = (30, 60, 120)  # minutes
NEW_DAYS = 7                # a program first seen so recently is new
RELIABILITY_DAYS = 30
# Folders from which installed programs are not normally run.
ODD_PLACES = (("\\appdata\\local\\temp\\", "из временной папки"),
              ("\\windows\\temp\\", "из временной папки"),
              ("\\downloads\\", "из «Загрузок»"),
              ("\\users\\public\\", "из общей папки"),
              ("\\$recycle.bin\\", "из корзины"))


# ----- the Wi-Fi network ----------------------------------------------------

def parse_profile(xml):
    """{"ssid", "password", "security"} of a profile of Windows, else None.

    password is "" for an open network and None if Windows did not show it.
    """
    try:
        root = ElementTree.fromstring(xml.lstrip("\ufeff"))
    except (ElementTree.ParseError, ValueError):
        return None

    def find(*path):
        nodes = [root]
        for tag in path:  # the namespace differs between versions
            nodes = [child for node in nodes for child in node
                     if child.tag.rsplit("}", 1)[-1] == tag]
        return nodes[0] if nodes else None

    def text(*path):
        node = find(*path)
        return "" if node is None else node.text or ""

    ssid = text("SSIDConfig", "SSID", "name")
    if not ssid:
        try:
            ssid = bytes.fromhex(
                text("SSIDConfig", "SSID", "hex")).decode("utf-8", "replace")
        except ValueError:
            ssid = ""
    if not ssid:
        return None
    security = ("MSM", "security")
    auth = text(*security, "authEncryption", "authentication")
    encryption = text(*security, "authEncryption", "encryption")
    key = text(*security, "sharedKey", "keyMaterial")
    protected = text(*security, "sharedKey", "protected") == "true"
    if auth in ("open", "OWE") and encryption != "WEP":
        kind, password = "nopass", ""
    elif encryption == "WEP":
        kind, password = "WEP", None if protected or not key else key
    elif auth in ("WPAPSK", "WPA2PSK", "WPA3SAE"):
        kind, password = "WPA", None if protected or not key else key
    else:  # a company network: a login, not a password
        kind, password = "EAP", None
    found = {"ssid": ssid, "password": password, "security": kind}
    if text("SSIDConfig", "nonBroadcast") == "true":
        found["hidden"] = True  # a phone has to be told to look for it
    return found


def saved_networks(profiles, current=None):
    """The networks of the profiles without repeats, the current one first."""
    found = {}
    for xml in profiles:
        network = parse_profile(xml)
        if network and (network["ssid"] not in found
                        or found[network["ssid"]]["password"] is None):
            found[network["ssid"]] = network
    return sorted(found.values(),
                  key=lambda n: (n["ssid"] != current, n["ssid"].casefold()))


def wifi_qr_text(network):
    """The text that phone cameras understand, or None if the network cannot
    be joined by it."""
    kind, password = network["security"], network["password"]
    if kind == "EAP" or password is None:
        return None

    def escape(value):
        for mark in '\\;,:"':  # the backslash first
            value = value.replace(mark, "\\" + mark)
        return value

    secret = f"P:{escape(password)};" if kind != "nopass" else ""
    hidden = "H:true;" if network.get("hidden") else ""
    return f"WIFI:T:{kind};S:{escape(network['ssid'])};{secret}{hidden};"


# ----- one program alone ----------------------------------------------------

def solo_targets(store, paths_of, chosen, speeds, own="", day=None):
    """Programs to pause so that only the chosen one is online.

    Only what used the network today or does now: nothing is closed that does
    not take anything. Parts of Windows are left alone.
    """
    found = []
    for name in set(store.usage(day)) | set(speeds):
        if name in (chosen, own, core.UNKNOWN) or name in core.PROTECTED:
            continue
        paths = paths_of(name)
        if not paths or any(part_of_windows(p) for p in paths):
            continue
        found.append(name)
    return sorted(found)


def part_of_windows(path):
    lower = ntpath.normcase(path)
    return ntpath.splitdrive(lower)[1].startswith("\\windows\\") \
        and "\\windows\\temp\\" not in lower


# ----- new programs ---------------------------------------------------------

def newcomers(store, day=None, days=NEW_DAYS):
    """[(program, first day, bytes in all)] first seen in the last days,
    the newest first. Programs of the very first recorded day are not new:
    that is when the counting began."""
    day = day or core.today()
    recorded = sorted(d for d in store.data["days"] if d <= day)
    if len(recorded) < 2:
        return []
    since = (datetime.date.fromisoformat(day)
             - datetime.timedelta(days=days - 1)).isoformat()
    first, sizes = {}, {}
    for date in recorded:
        for name, pair in store.data["days"][date].items():
            first.setdefault(name, date)
            sizes[name] = sizes.get(name, 0) + sum(pair)
    found = [(name, date, sizes[name]) for name, date in first.items()
             if date >= since and date != recorded[0] and name != core.UNKNOWN]
    return sorted(found, key=lambda item: (item[1], item[2]), reverse=True)


def odd_place(path):
    """Why the folder of a program is unusual, or "" if it is not."""
    lower = ntpath.normcase(path)
    return next((why for part, why in ODD_PLACES if part in lower), "")


def newcomer_lines(found, paths_of, publisher_of):
    """publisher_of: path -> the company the file names, or ""."""
    if not found:
        return [f"За последние {NEW_DAYS} дней новых программ в сети не было "
                "(или история ещё слишком короткая)."]
    lines = [f"Впервые вышли в сеть за {NEW_DAYS} дней: {len(found)}", ""]
    for name, date, size in found:
        lines.append(f"{name} — с {date[8:]}.{date[5:7]}, всего "
                     f"{core.human(size)}")
        paths = paths_of(name)
        if not paths:
            lines.append("    файла на месте уже нет")
            continue
        path = paths[-1]
        publisher = publisher_of(path)
        warnings = [w for w in (odd_place(path),
                                "" if publisher
                                else "издатель не указан") if w]
        lines.append(f"    {core.printable(path)}")
        lines.append("    ⚠ Присмотритесь: " + ", ".join(warnings)
                     if warnings else f"    издатель: {publisher}")
    lines += ["", "Это не антивирус: пометка значит лишь, что стоит проверить "
              "файл (правая кнопка в таблице → «Проверить файл…»)."]
    return lines


# ----- how steady the connection was ----------------------------------------

def reliability_lines(outages, watching, now=None, days=RELIABILITY_DAYS):
    """outages: [[start, end]] as unix times."""
    now = time.time() if now is None else now
    recent = [(start, end) for start, end in outages
              if end >= now - days * 86400]
    lines = [] if watching else [
        "Слежение сейчас выключено: включите «Следить за связью», иначе новые "
        "обрывы не записываются."]
    if not recent:
        return lines + [f"За {days} дней обрывов не записано."]
    lengths = [end - start for start, end in recent]
    lines.append(f"За {days} дней обрывов: {len(recent)}, без связи всего "
                 f"{span(sum(lengths))}.")
    lines.append(f"Самый долгий: {span(max(lengths))}, в среднем "
                 f"{span(sum(lengths) // len(lengths))}.")
    by_day, by_hour = {}, [0] * 24
    for start, end in recent:
        moment = datetime.datetime.fromtimestamp(start)
        item = by_day.setdefault(moment.date(), [0, 0])
        item[0] += 1
        item[1] += end - start
        by_hour[moment.hour] += 1
    worst = max(range(24), key=by_hour.__getitem__)
    if by_hour[worst] > 1:
        lines.append(f"Чаще всего связь пропадает с {worst:02d}:00 до "
                     f"{(worst + 1) % 24:02d}:00 ({by_hour[worst]} раз).")
    lines.append("")
    lines.append("По дням:")
    for date, (count, seconds) in sorted(by_day.items(), reverse=True):
        lines.append(f"  {date:%d.%m}  обрывов {count}, без связи "
                     f"{span(seconds)}")
    return lines


def span(seconds):
    seconds = int(seconds)
    if seconds >= 3600:
        return f"{seconds // 3600} ч {seconds % 3600 // 60} мин"
    if seconds >= 60:
        return f"{seconds // 60} мин {seconds % 60} с"
    return f"{seconds} с"


# ----- why is it slow now ---------------------------------------------------

BUSY_PROGRAM = 100 * 1024  # bytes a second that are felt


def slow_lines(speeds, router, internet):
    """speeds: {program: bytes a second}; router, internet: ms or None per
    ping. A verdict: the programs of this PC, the home network or outside."""
    busy = sorted(((n, s) for n, s in speeds.items() if s >= BUSY_PROGRAM and n != core.UNKNOWN),
                  key=lambda item: (-item[1], item[0]))[:3]

    def summary(title, times):
        good = [t for t in times if t is not None]
        if not good:
            return f"{title}: на ping не отвечает", None, None
        average = sum(good) / len(good)
        loss = 100 * (len(times) - len(good)) / len(times)
        return (f"{title}: {average:.0f} мс, потери {loss:.0f}%", average,
                loss)

    router_line, router_ms, router_loss = summary("Роутер", router)
    net_line, net_ms, net_loss = summary("Интернет", internet)
    lines = ["Сейчас качают или отдают: " + (", ".join(
        f"{n} ({core.human(s)}/с)" for n, s in busy) if busy else "никто"),
        router_line, net_line]
    if router_ms is not None and (router_ms > 30 or router_loss > 10):
        verdict = ("Слабое место — связь с роутером: подойдите ближе, "
                   "перейдите на 5 ГГц или подключите кабель.")
    elif busy:
        verdict = (f"Канал занимает этот компьютер, больше всех {busy[0][0]}. "
                   "Поставьте его на паузу или включите «Только эта программа» "
                   "для нужной.")
    elif net_ms is None:
        verdict = ("Интернет на ping не отвечает: проверьте кнопкой «Почему "
                   "нет интернета?».")
    elif net_ms > 150 or net_loss > 3:
        verdict = ("Задержка или потери за роутером: возможно, качают другие "
                   "устройства сети или дело у провайдера.")
    else:
        verdict = ("С этой стороны всё в порядке: вероятно, медленен сам сайт "
                   "или сервер.")
    return lines + ["→ " + verdict]
