"""Platform independent logic added in 1.19: waking a computer over the
network, the route to a server, the check of a site, traffic milestones, the
summary of a week and a pause that begins later."""
import datetime
import ipaddress
import re
import socket
import ssl
import time

import core
import insight

WOL_PORT = 9
MAX_HOPS = 30
SILENT_HOPS = 5          # so many in a row without an answer end the route
LATER_TIMES = (10, 30, 60)   # minutes until the pause begins
LATER_PAUSE = 60             # minutes it lasts
MILESTONE_MIN = 10           # MB
CERT_SOON = 14               # days


# ----- wake on LAN ------------------------------------------------------------

def parse_mac(text):
    """"aa-bb-cc-dd-ee-ff" from the usual spellings, else None."""
    compact = re.sub(r"[\s:.\-]", "", text or "").lower()
    if not re.fullmatch(r"[0-9a-f]{12}", compact):
        return None
    # A group address or zeros name no network card.
    if int(compact[:2], 16) & 1 or compact == "0" * 12:
        return None
    return "-".join(compact[i:i + 2] for i in range(0, 12, 2))


def find_device(text, names):
    """MAC of what was typed: an address or the name of a device."""
    mac = parse_mac(text)
    if mac:
        return mac
    wanted = " ".join((text or "").split()).casefold()
    found = [mac for mac, name in names.items() if name.casefold() == wanted]
    return found[0] if wanted and len(found) == 1 else None


def magic_packet(mac):
    return b"\xff" * 6 + bytes.fromhex(mac.replace("-", "")) * 16


def wake(mac, sources=()):
    """Send the packet from every address given; returns how many got out."""
    packet, sent = magic_packet(mac), 0
    for source in list(sources) or [""]:
        targets = ["255.255.255.255"]
        if source:
            targets.append(source.rsplit(".", 1)[0] + ".255")
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.bind((source, 0))
                for target in targets:
                    try:
                        sock.sendto(packet, (target, WOL_PORT))
                        sent += 1
                    except OSError:
                        pass
        except OSError:
            pass
    return sent


def web_address(address):
    """The page of a device, only for a plain IPv4 address of a home network."""
    try:
        found = ipaddress.IPv4Address(address)
    except ValueError:
        return None
    return f"http://{found}" if found.is_private else None


# ----- route to a server ------------------------------------------------------

def trace(hop, max_hops=MAX_HOPS):
    """[(number, address or None, ms or None)] and True if the end answered.

    hop(ttl) -> (address or None, ms or None, reached).
    """
    found, silent = [], 0
    for ttl in range(1, max_hops + 1):
        address, ms, reached = hop(ttl)
        found.append((ttl, address, ms))
        if reached:
            return found, True
        silent = 0 if address else silent + 1
        if silent >= SILENT_HOPS:
            break
    return found, False


def trace_lines(hops, reached):
    lines = [f"  {number:>2}. " + (f"{address}  {ms:.0f} мс" if address
                                  else "не отвечает")
             for number, address, ms in hops]
    if reached:
        lines.append(f"Сервер достигнут за {len(hops)} шагов.")
    else:
        lines.append("Дальше узлы не отвечают. Многие сети не отвечают на "
                     "такие запросы — это ещё не обрыв.")
    return lines


# ----- check of a site -----------------------------------------------------

def parse_site(text):
    """(host, port, secure) from an address or a link, else None."""
    plain = (text or "").strip().lower().startswith("http://")
    host, port = insight.split_address(text)
    if not host or any(c.isspace() or ord(c) < 32 for c in host):
        return None
    try:
        host = host.encode("idna").decode("ascii")
    except UnicodeError:
        if ":" not in host:  # IPv6 needs no encoding
            return None
    return host, port or (80 if plain else 443), not plain


def probe_site(host, port, secure, timeout=8, context=None):
    """Times and answer of one request; "error" says where it stopped."""
    result = {"host": host, "port": port, "secure": secure}
    stage = "имя не найдено"
    try:
        started = time.monotonic()
        family, kind, proto, _, address = socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM)[0]
        result["dns_ms"] = (time.monotonic() - started) * 1000
        result["ip"] = address[0]
        stage = "сервер не принимает соединение"
        with socket.socket(family, kind, proto) as raw:
            raw.settimeout(timeout)
            started = time.monotonic()
            raw.connect(address)
            result["connect_ms"] = (time.monotonic() - started) * 1000
            sock = raw
            if secure:
                stage = "не удалось установить защищённое соединение"
                context = context or ssl.create_default_context()
                started = time.monotonic()
                sock = context.wrap_socket(raw, server_hostname=host)
                result["tls_ms"] = (time.monotonic() - started) * 1000
                ends = (sock.getpeercert() or {}).get("notAfter")
                if ends:
                    result["days"] = int(
                        (ssl.cert_time_to_seconds(ends) - time.time())
                        // 86400)
            with sock:
                stage = "сервер не ответил на запрос"
                name = f"[{host}]" if ":" in host else host
                started = time.monotonic()
                sock.sendall((f"HEAD / HTTP/1.1\r\nHost: {name}\r\n"
                              f"User-Agent: TrafficGuard/{core.VERSION}\r\n"
                              "Connection: close\r\n\r\n").encode("ascii"))
                reply = b""
                while b"\n" not in reply and len(reply) < 4096:
                    piece = sock.recv(1024)
                    if not piece:
                        break
                    reply += piece
                result["answer_ms"] = (time.monotonic() - started) * 1000
                first = reply.split(b"\n")[0].decode("ascii", "replace").split()
                if (len(first) < 2 or not first[0].startswith("HTTP/")
                        or not first[1].isdigit()):
                    raise OSError("not HTTP")
                result["status"] = int(first[1][:3])
    except ssl.SSLCertVerificationError as error:
        result["error"] = ("сертификату нельзя доверять: "
                           f"{error.verify_message}")
    except (OSError, UnicodeError, ValueError, OverflowError):
        result["error"] = stage
    return result


def site_lines(result):
    title = f"{result['host']}:{result['port']}"
    if "ip" in result:
        title += f" ({result['ip']})"
    times = [f"{label} {result[key]:.0f} мс" for key, label in (
        ("dns_ms", "имя"), ("connect_ms", "соединение"),
        ("tls_ms", "шифрование"), ("answer_ms", "ответ")) if key in result]
    lines = [title + (": " + ", ".join(times) if times else "")]
    if "status" in result:
        code = result["status"]
        meaning = ("работает" if code < 300 else
                   "переадресует" if code < 400 else
                   "отвечает, но отклоняет запрос" if code < 500 else
                   "ошибка на стороне сайта")
        lines.append(f"  HTTP {code}: {meaning}.")
    if "days" in result:
        days = result["days"]
        lines.append(f"  Сертификат действует ещё {days} дн."
                     + (" Скоро истечёт!" if days < CERT_SOON else ""))
    if "error" in result:
        lines.append(f"  Проблема: {result['error']}.")
    return lines


# ----- milestones of the day ------------------------------------------------

def milestone(used, step_mb, done, day):
    """(MB newly passed or None, [day, steps passed]).

    done: the stored pair of an earlier call, or None.
    """
    passed = used // (step_mb * 1024 * 1024)
    before = done[1] if done and done[0] == day else 0
    news = passed * step_mb if passed > before else None
    return news, [day, max(passed, before)]


# ----- summary of the last week ---------------------------------------------

def monday(day=None):
    now = datetime.date.fromisoformat(day or core.today())
    return (now - datetime.timedelta(days=now.weekday())).isoformat()


def week_summary(store, day=None):
    """Lines about the last calendar week, Monday to Sunday; None if nothing
    was recorded in it."""
    start = datetime.date.fromisoformat(monday(day))

    def week(back):
        dates = [(start - datetime.timedelta(days=back * 7 - i)).isoformat()
                 for i in range(7)]
        apps = {}
        for date in dates:
            for name, pair in store.usage(date).items():
                apps[name] = apps.get(name, 0) + sum(pair)
        return dates, apps

    dates, apps = week(1)
    total = sum(apps.values())
    if not total:
        return None

    def short(date):
        return f"{date[8:]}.{date[5:7]}"

    lines = [f"Неделя {short(dates[0])}–{short(dates[-1])}: "
             f"{core.human(total)}"]
    earlier, apps_before = week(2)
    before = sum(apps_before.values())
    # A week begun before the first record would look far too small.
    if before and min(store.data["days"]) <= earlier[0]:
        lines.append(f"К позапрошлой неделе: "
                     f"{round(100 * (total - before) / before):+d}%")
    best = max(dates, key=lambda d: sum(store.totals(d)))
    lines.append(f"Самый большой день: {short(best)} — "
                 f"{core.human(sum(store.totals(best)))}")
    top = sorted(apps.items(), key=lambda item: (-item[1], item[0]))[:3]
    lines.append("Больше всех: " + ", ".join(
        f"{name} ({core.human(size)})" for name, size in top))
    return "\n".join(lines)


# ----- a pause that begins later --------------------------------------------

def later_minutes(when, now):
    return max(int(when - now + 59) // 60, 0)
