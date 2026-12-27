"""Platform independent logic added in 1.26: a calculator of subnets, the
check of a downloaded file, two days side by side, days kept within the limit,
the proxy and the hosts file, and facts for the support of a provider."""
import ipaddress
import os
import re
import time
import urllib.parse

import core
import outlook

# ----- a subnet ---------------------------------------------------------------


def parse_subnet(text):
    """An interface from "192.168.1.10/24", "10.0.0.1 255.255.0.0" or
    "fe80::1/64", else None."""
    plain = (text or "").strip()
    if "/" not in plain:
        plain = "/".join(plain.split())
    plain = "".join(plain.split())
    if plain.count("/") != 1:
        return None
    try:
        return ipaddress.ip_interface(plain)
    except ValueError:
        return None


def subnet_lines(found):
    net = found.network
    lines = [f"Адрес: {found.ip}", f"Сеть: {net.with_prefixlen}"]
    if net.version == 4:
        lines.append(f"Маска: {net.netmask}")
        # /31 links two hosts and /32 is one host: no broadcast to take away.
        if net.prefixlen >= 31:
            first, last = net[0], net[-1]
            count = net.num_addresses
        else:
            first, last = net[1], net[-2]
            count = net.num_addresses - 2
            lines.append(f"Широковещательный: {net.broadcast_address}")
        lines += [f"Узлы: {first} – {last}",
                  f"Всего узлов: {count:,}".replace(",", " ")]
    else:
        lines += [f"Первый: {net[0]}", f"Последний: {net[-1]}",
                  f"Адресов: 2^{128 - net.prefixlen}"]
    address = found.ip
    if address.is_loopback:
        kind = "этот же компьютер (loopback)"
    elif address.is_link_local:
        kind = ("только в пределах провода (link-local): обычно адрес не "
                "получен от роутера")
    elif net.version == 4 and address in ipaddress.ip_network("100.64.0.0/10"):
        kind = "за NAT провайдера (CGNAT): входящие соединения не пройдут"
    elif address.is_multicast:
        kind = "групповой (multicast)"
    elif address.is_private:
        kind = "частный, из интернета не виден"
    else:
        kind = "публичный"
    lines.append(f"Вид адреса: {kind}")
    return lines


# ----- a downloaded file ------------------------------------------------------

HASH = re.compile(r"(?<![0-9a-fA-F])[0-9a-fA-F]{64}(?![0-9a-fA-F])")


def expected_hashes(text):
    """Every SHA-256 found in a copied text, e.g. a whole SHA256SUMS.txt."""
    return [h.lower() for h in HASH.findall((text or "")[:100_000])]


def hash_lines(name, sha256, copied):
    lines = [f"Файл: {name}", f"SHA-256: {sha256}", ""]
    wanted = expected_hashes(copied)
    if not wanted:
        lines.append("Сравнить не с чем: скопируйте контрольную сумму с сайта "
                     "программы и повторите проверку.")
    elif sha256.lower() in wanted:
        lines.append("✓ Совпадает с суммой из буфера обмена.")
    else:
        lines.append("✗ НЕ совпадает с суммой из буфера обмена. Проверьте, "
                     "что скопирована сумма именно этого файла; если да — не "
                     "запускайте его и скачайте заново.")
    return lines


# ----- two days side by side --------------------------------------------------

SHOWN = 12


def parse_two_days(text, day=None):
    """(earlier, later) ISO dates from "вчера сегодня" or "01.07 и 05.07",
    else None."""
    words = [w for w in re.split(r"[\s,;]+", (text or "").lower())
             if w and w != "и"]
    if len(words) != 2:
        return None
    dates = []
    for word in words:
        # A bare number is a count of days for parse_period, not a date.
        if not ("." in word or word in ("сегодня", "вчера")):
            return None
        found = outlook.parse_period(word, day)
        if not found or found[0] != found[1]:
            return None
        dates.append(found[0])
    return tuple(sorted(dates)) if dates[0] != dates[1] else None


def _short(date):
    return f"{date[8:]}.{date[5:7]}"


def compare_lines(store, first, second):
    a, b = store.usage(first), store.usage(second)
    if not a and not b:
        return ["За эти дни трафика не записано."]
    old = sum(sum(v) for v in a.values())
    new = sum(sum(v) for v in b.values())

    def change(before, after):
        sign = "+" if after >= before else "−"
        return sign + core.human(abs(after - before))

    lines = [f"{_short(first)}: {core.human(old)}",
             f"{_short(second)}: {core.human(new)}",
             f"Разница: {change(old, new)}"
             + (f" ({round(100 * (new - old) / old):+d}%)" if old else "")]
    rows = [(name, sum(a.get(name, (0, 0))), sum(b.get(name, (0, 0))))
            for name in set(a) | set(b)]
    rows = sorted((r for r in rows if r[1] != r[2]),
                  key=lambda r: (-abs(r[2] - r[1]), r[0]))
    if rows:
        lines += ["", f"Что изменилось сильнее всего ({_short(first)} → "
                  f"{_short(second)}):"]
        lines += [f"  {change(x, y):>11}  {name}  "
                  f"({core.human(x)} → {core.human(y)})"
                  for name, x, y in rows[:SHOWN]]
    return lines


# ----- days within the limit --------------------------------------------------

def streak_lines(store, day=None):
    """Finished days with records against the daily limit, or without one
    against the average day."""
    day = day or core.today()
    dates = sorted(d for d in store.data["days"] if d < day)
    if not dates:
        return ["Пока нет ни одного полного дня с учётом."]
    sizes = [sum(store.totals(d)) for d in dates]
    mb = store.data.get("total_limit")
    if mb:
        line, what = mb * 1024 * 1024, f"дневной лимит {core.limit_size(mb)}"
    else:
        line = sum(sizes) // len(sizes)
        what = (f"средний день ({core.human(line)}); свой порог задаётся "
                "дневным лимитом")
    good = [size <= line for size in sizes]
    best = run = 0
    for ok in good:
        run = run + 1 if ok else 0
        best = max(best, run)
    lines = [f"Сравнение: {what}.",
             f"Дней подряд в пределах: {run}",
             f"Лучшая серия: {best}",
             f"Всего в пределах: {sum(good)} из {len(good)}"]
    today = sum(store.totals(day))
    if mb:
        lines.append(f"Сегодня осталось: {core.human(line - today)}"
                     if today <= line else
                     f"Сегодня лимит превышен на {core.human(today - line)}.")
    lines += ["", "Последние дни:"]
    lines += [f"  {'✓' if ok else '✗'}  {_short(d)}  {core.human(size):>10}"
              for d, size, ok in list(zip(dates, sizes, good))[-14:][::-1]]
    lines.append("Учитываются только дни, когда TrafficGuard работал.")
    return lines


# ----- the proxy --------------------------------------------------------------

def proxy_address(text):
    """(host, port) from "host:8080" or "http://user:pw@host:8080", else
    None."""
    text = (text or "").strip()
    try:
        parts = urllib.parse.urlsplit(text if "://" in text else "//" + text)
        host, port = parts.hostname, parts.port
    except ValueError:
        return None
    if not host:
        return None
    if port is None:
        port = 443 if parts.scheme == "https" else 80
    return host, port


def proxy_lines(proxies, script, alive):
    """proxies: {scheme: address}; script: address of an automatic setup or
    ""; alive: callable(host, port) -> bool. Passwords are never shown."""
    proxies = {k: v for k, v in proxies.items() if k != "no"}
    if not proxies and not script:
        return ["✓ Прокси в Windows не задан: программы выходят напрямую."]
    lines, checked = [], {}
    for scheme, value in sorted(proxies.items()):
        found = proxy_address(value)
        if not found:
            lines.append(f"• {scheme}: адрес не разобран")
            continue
        if found not in checked:
            checked[found] = alive(*found)
        lines.append(f"{'✓' if checked[found] else '✗'} {scheme}: прокси "
                     f"{core.printable(found[0])}:{found[1]} "
                     + ("отвечает" if checked[found] else "НЕ отвечает"))
    if script:
        host = (proxy_address(script) or ("?",))[0]
        lines.append(f"• Включён сценарий автонастройки с сервера "
                     f"{core.printable(host)}.")
    if not all(checked.values()):
        lines.append("Неработающий прокси — частая причина «нет интернета» "
                     "в браузере. Отключить: Параметры → Сеть и Интернет → "
                     "Прокси. Такое остаётся после VPN и некоторых программ.")
    else:
        lines.append("Если вы прокси не настраивали, проверьте, какая "
                     "программа его поставила.")
    return lines


# ----- the hosts file ---------------------------------------------------------

LOCAL_NAMES = {"localhost", "localhost.localdomain", "ip6-localhost",
               "ip6-loopback", "broadcasthost", "host.docker.internal",
               "gateway.docker.internal", "kubernetes.docker.internal"}
HOSTS_SHOWN = 40


def hosts_path():
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                        "System32", "drivers", "etc", "hosts")


def read_hosts(path=None):
    """The text of the file; "" if there is none, which Windows allows."""
    try:
        with open(path or hosts_path(), "rb") as f:
            raw = f.read(2 * 1024 * 1024)
    except FileNotFoundError:
        return ""
    # Some editors save it as UTF-16.
    wide = raw.startswith((b"\xff\xfe", b"\xfe\xff"))
    return raw.decode("utf-16" if wide else "utf-8-sig", "replace")


def hosts_entries(text):
    """(blocked names, [(name, address)] of redirected ones)."""
    blocked, redirected = [], []
    for line in text.splitlines():
        parts = line.split("#", 1)[0].split()
        if len(parts) < 2:
            continue
        try:
            address = ipaddress.ip_address(parts[0].split("%")[0])
        except ValueError:
            continue
        for name in parts[1:]:
            name = core.printable(name.lower())
            if name in LOCAL_NAMES:
                continue
            if address.is_loopback or address.is_unspecified:
                blocked.append(name)
            else:
                redirected.append((name, str(address)))
    return blocked, redirected


def hosts_lines(text):
    blocked, redirected = hosts_entries(text)
    if not blocked and not redirected:
        return ["✓ В файле hosts нет своих записей: сайты не подменяются."]
    lines = []
    for title, rows in (
            (f"Перенаправлены на другой адрес: {len(redirected)}",
             [f"{name} → {address}" for name, address in redirected]),
            (f"Закрыты (ведут в никуда): {len(blocked)}", blocked)):
        if rows:
            lines.append(title)
            lines += [f"  {row}" for row in rows[:HOSTS_SHOWN]]
            if len(rows) > HOSTS_SHOWN:
                lines.append(f"  … и ещё {len(rows) - HOSTS_SHOWN}")
    lines += ["", "Если сайт не открывается, поищите его здесь. TrafficGuard "
              "этот файл только читает."]
    return lines


# ----- facts for the support of a provider ------------------------------------

def support_lines(data, system, adapters, wifi, firewall_off, proxy, now=None):
    """What a support line usually asks. adapters, wifi, firewall_off and
    proxy are None when Windows did not answer. No passwords, network names or
    addresses of the internet side."""
    now = time.time() if now is None else now

    def stamp(when, form="%d.%m %H:%M"):
        try:
            return time.strftime(form, time.localtime(when))
        except (OverflowError, OSError, ValueError):
            return "?"

    lines = [f"TrafficGuard {core.VERSION}", f"Система: {system}",
             "Составлено: " + stamp(now, "%d.%m.%Y %H:%M"), ""]
    if adapters is None:
        lines.append("Подключения: узнать не удалось")
    elif not adapters:
        lines.append("Подключения с интернетом не найдены")
    else:
        for a in sorted(adapters, key=lambda a: a["total"]):
            lines.append(f"Подключение: {core.printable(a['name'])}, MTU "
                         f"{a['mtu']}, роутер {a['gateway']}")
    for info in (wifi or {}).values():
        parts = [info.get("standard"), info.get("band"),
                 info.get("channel") and f"канал {info['channel']}",
                 f"сигнал {info['quality']}%"]
        lines.append("Wi-Fi: " + ", ".join(str(p) for p in parts if p))
    if firewall_off is not None:
        lines.append("Брандмауэр: выключен (" + ", ".join(firewall_off) + ")"
                     if firewall_off else "Брандмауэр: включён")
    if proxy is not None:
        lines.append("Прокси: " + ("задан" if proxy else "не задан"))
    since = now - 7 * 24 * 60 * 60
    outages = [(a, b) for a, b in data.get("outages", []) if b >= since]
    lines.append("")
    if outages:
        lines.append(f"Обрывы за 7 дней: {len(outages)}")
        lines += [f"  {stamp(a)} — {max(round((b - a) / 60), 1)} мин"
                  for a, b in outages[-10:]]
    else:
        lines.append("Обрывы за 7 дней: не записаны"
                     + ("" if data.get("watch")
                        else " (слежение за связью выключено)"))
    for key, title in (("speed_tests", "Замеры загрузки"),
                       ("upload_tests", "Замеры отдачи")):
        tests = data.get(key, [])[-5:]
        if tests:
            lines += ["", title + ":"]
            lines += [f"  {stamp(when)} — {mbit:.1f} Мбит/с ({server})"
                      for when, mbit, server in tests]
    return lines
