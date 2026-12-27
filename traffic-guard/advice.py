"""Advice from what is already known, and a few read-only checks (1.28).

Nothing here changes a setting of Windows, of the router or of DNS.
"""
import datetime
import http.client
import ipaddress
import os
import socket
import struct
import time

import core
import tariff

# ----- is the line fast enough ------------------------------------------------
# (what, Mbit/s down, Mbit/s up, the longest ping in ms or None)
NEEDS = (
    ("Видео HD (720p)", 5, 0, None),
    ("Видео Full HD (1080p)", 8, 0, None),
    ("Видео 4K", 25, 0, None),
    ("Видеозвонок вдвоём", 3, 3, 150),
    ("Групповой видеозвонок", 4, 4, 150),
    ("Онлайн-игры", 3, 1, 60),
    ("Облачный гейминг 1080p", 25, 1, 40),
    ("Своя трансляция 1080p", 3, 8, 150),
)
STREAM_4K = 25


def enough_lines(down, up, ping):
    """down, up: Mbit/s of the last tests; ping: ms. None: not measured."""
    known = [f"загрузка {down:.1f} Мбит/с"]
    known.append(f"отдача {up:.1f} Мбит/с" if up is not None
                 else "отдача не измерялась")
    known.append(f"пинг {ping:.0f} мс" if ping is not None
                 else "пинг не измерен")
    lines = ["По замерам: " + ", ".join(known) + ".", ""]
    for what, need_down, need_up, longest in NEEDS:
        short, unknown = [], []
        if down < need_down:
            short.append(f"загрузка от {need_down} Мбит/с")
        if need_up:
            if up is None:
                unknown.append("отдачу")
            elif up < need_up:
                short.append(f"отдача от {need_up} Мбит/с")
        if longest:
            if ping is None:
                unknown.append("пинг")
            elif ping > longest:
                short.append(f"пинг до {longest} мс")
        if short:
            lines.append(f"✗ {what}: нужно {', '.join(short)}")
        elif unknown:
            lines.append(f"? {what}: чтобы ответить, измерьте "
                         + " и ".join(unknown))
        else:
            lines.append(f"✓ {what}")
    streams = int(down // STREAM_4K)
    if streams > 1:
        lines += ["", f"Одновременно хватит примерно на {streams} "
                      "потока видео 4K."
                  if streams % 10 in (2, 3, 4) and streams % 100 not in (12, 13, 14)
                  else f"Одновременно хватит примерно на {streams} "
                       "потоков видео 4K."]
    if up is None:
        lines += ["", "Отдачу измерит «Тест отдачи» на вкладке «Скорость»."]
    return lines


# ----- when the internet is worse ----------------------------------------------
PARTS = (("Ночь 00–06", 0), ("Утро 06–12", 6), ("День 12–18", 12),
         ("Вечер 18–24", 18))


def day_part(when):
    return time.localtime(when).tm_hour // 6


def times_lines(tests, outages):
    """tests: [time, Mbit/s, server]; outages: [start, end]."""
    if not tests and not outages:
        return ["Пока не из чего считать.",
                "Сделайте замеры скорости в разное время суток (или включите "
                "«Замер скорости раз в день») и «Следить за связью»."]
    speeds = [[] for _ in PARTS]
    for when, mbit, _ in tests:
        speeds[day_part(when)].append(mbit)
    broken = [[] for _ in PARTS]
    for start, end in outages:
        broken[day_part(start)].append(end - start)
    lines = []
    for (title, _), measured, lost in zip(PARTS, speeds, broken):
        speed = (f"в среднем {sum(measured) / len(measured):.1f} Мбит/с "
                 f"(замеров: {len(measured)})" if measured else "замеров нет")
        cut = (f"обрывов: {len(lost)}, {max(round(sum(lost) / 60), 1)} мин"
               if lost else "обрывов нет")
        lines.append(f"{title}: {speed}; {cut}")
    # Two measurements at least: one slow test proves nothing.
    average = {i: sum(m) / len(m) for i, m in enumerate(speeds) if len(m) >= 2}
    lines.append("")
    if len(average) < 2:
        lines.append("Чтобы сравнить время суток, нужно хотя бы по два замера "
                     "в двух разных промежутках.")
    else:
        slow = min(average, key=average.get)
        fast = max(average, key=average.get)
        if average[slow] < 0.8 * average[fast]:
            lines.append(
                f"Медленнее всего — {PARTS[slow][0].lower()}: на "
                f"{100 - 100 * average[slow] / average[fast]:.0f}% ниже, чем "
                f"{PARTS[fast][0].lower()}. Большие загрузки лучше оставлять "
                "на быстрое время.")
        else:
            lines.append("Скорость в разное время суток отличается мало.")
    return lines


# ----- where to save traffic ----------------------------------------------------
TIPS = {
    core.CLOUD: "приостановите синхронизацию или ограничьте её в настройках "
                "самого клиента",
    core.GAMES: "отключите фоновые обновления в лаунчере или задайте ему "
                "расписание на ночь",
    core.TORRENT: "ограничьте раздачу в клиенте или закрывайте его после "
                  "загрузки",
    core.UPDATER: "задайте расписание: обновления подождут",
}
WORTH = 50 * 1024 * 1024  # less in a week is not worth any action
SAVE_DAYS = 7


def savings_lines(store, day=None):
    last = datetime.date.fromisoformat(day or core.today())
    apps, days = {}, 0
    for back in range(SAVE_DAYS):
        used = store.data["days"].get(
            (last - datetime.timedelta(days=back)).isoformat())
        if not used:
            continue
        days += 1
        for name, (sent, received) in used.items():
            before = apps.get(name, (0, 0))
            apps[name] = before[0] + sent, before[1] + received
    total = sum(sum(v) for v in apps.values())
    if not total:
        return ["За последнюю неделю трафика не записано."]
    background = sorted(
        ((sum(v), n) for n, v in apps.items()
         if n in core.BACKGROUND and sum(v) >= WORTH), reverse=True)
    share = sum(size for size, _ in background)
    price = store.data.get("price")

    def money(size):
        """What the bytes of the recorded days cost in 30 days like them."""
        text = tariff.cost(size * 30 / days, price)
        return f" (≈ {text} в месяц)" if text else ""

    lines = [f"За {SAVE_DAYS} дней (дней с данными: {days}): "
             f"{core.human(total)}.",
             f"Из них известные фоновые программы: {core.human(share)}, "
             f"{100 * share / total:.0f}%{money(share)}.", ""]
    if not background:
        lines.append("Заметных фоновых загрузок нет — экономить на них нечего.")
    for size, name in background:
        kind = core.HINTS[name]
        done = " — уже заблокирована" if name in store.data["blocked"] else ""
        lines.append(f"• {name}: {core.human(size)}{money(size)}{done}")
        if not done:
            lines.append(f"    {kind} — {TIPS.get(kind, 'задайте лимит')}.")
    system = sum(apps.get("svchost.exe", (0, 0)))
    if system >= WORTH:
        lines += ["", f"• Службы Windows: {core.human(system)}. Блокировать их "
                      "нельзя; в Параметрах Windows можно отметить подключение "
                      "как лимитное."]
    return lines


# ----- a network that asks to sign in --------------------------------------------
PORTAL_HOST = "www.msftconnecttest.com"  # what Windows itself asks
PORTAL_PATH = "/connecttest.txt"
PORTAL_PAGE = f"http://{PORTAL_HOST}/redirect"
PORTAL_ANSWER = b"Microsoft Connect Test"


def portal_state(host=PORTAL_HOST, port=80, timeout=8):
    """"open", "portal" (something else answers) or "offline".

    Plain HTTP on purpose: a sign-in page can only step in there.
    """
    connection = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        connection.request("GET", PORTAL_PATH,
                           headers={"User-Agent": "TrafficGuard"})
        reply = connection.getresponse()
        body = reply.read(200)
        status = reply.status
    except (OSError, http.client.HTTPException):
        return "offline"
    finally:
        connection.close()
    if status == 200 and body.strip() == PORTAL_ANSWER:
        return "open"
    if status >= 500:
        return "offline"  # the test server or a proxy is in trouble
    return "portal"


PORTAL_TEXT = {
    "open": "Интернет открыт без страницы входа.",
    "portal": "Вместо проверочной страницы отвечает что-то другое: сеть, "
              "вероятно, просит войти (гостиница, кафе, поезд) или провайдер "
              "показывает своё объявление, например о неоплате.",
    "offline": "Проверочный сервер не отвечает: интернета нет или он закрыт "
               "брандмауэром. Нажмите «Почему нет интернета?».",
}


# ----- the clock of the computer --------------------------------------------
NTP_HOSTS = ("time.windows.com", "pool.ntp.org", "time.google.com")
NTP_EPOCH = 2208988800  # seconds from 1900 to 1970


def _ntp_time(data):
    seconds, fraction = struct.unpack("!II", data)
    return seconds - NTP_EPOCH + fraction / 2 ** 32


def clock_offset(hosts=NTP_HOSTS, port=123, timeout=3):
    """(seconds to add to this clock, server); OSError if nobody answers.

    Only asks: the clock is not set.
    """
    for host in hosts:
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as link:
                link.settimeout(timeout)
                link.connect((host, port))  # others cannot answer for it
                mark = os.urandom(8)  # comes back: the answer is to us
                sent = time.time()
                link.send(b"\x23" + bytes(39) + mark)
                reply = link.recv(512)
                got = time.time()
        except OSError:
            continue
        if (len(reply) < 48 or reply[0] & 7 != 4 or not 1 <= reply[1] <= 15
                or reply[24:32] != mark or reply[40:48] == bytes(8)):
            continue
        arrived, left = _ntp_time(reply[32:40]), _ntp_time(reply[40:48])
        return ((arrived - sent) + (left - got)) / 2, host
    raise OSError("серверы времени не ответили (порт UDP 123 может быть закрыт)")


def clock_lines(offset, server):
    size = abs(offset)
    if size < 2:
        verdict = "Часы идут точно."
    else:
        way = "отстают" if offset > 0 else "спешат"
        amount = (f"{size:.0f} с" if size < 120 else
                  f"{size / 60:.0f} мин" if size < 7200 else
                  f"{size / 3600:.0f} ч")
        verdict = f"Часы компьютера {way} на {amount}."
    lines = [f"  {verdict} Сверено с {server}."]
    if size >= 60:
        lines.append("  Из-за этого сайты могут ругаться на сертификаты. "
                     "Параметры → Время и язык → Дата и время → "
                     "«Синхронизировать».")
    return lines


# ----- address translation between the PC and the internet -------------------
HOME_NETWORKS = tuple(map(ipaddress.ip_network, (
    "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
CARRIER = ipaddress.ip_network("100.64.0.0/10")


def _kind(address):
    ip = ipaddress.ip_address(address)
    if ip in CARRIER:
        return "carrier"
    return "private" if any(ip in n for n in HOME_NETWORKS) else "public"


def nat_lines(own, hops):
    """own: the address of the adapter; hops: the first steps of the route,
    None where a step did not answer."""
    if _kind(own) == "public":
        return ["  У компьютера прямо на адаптере внешний адрес: NAT нет.",
                "  Убедитесь, что брандмауэр Windows включён."]
    known = [(i, h, _kind(h)) for i, h in enumerate(hops, 1) if h]
    lines = [f"  шаг {i}: {h} — " + {
        "private": "частный адрес", "carrier": "адрес CGNAT провайдера",
        "public": "внешний адрес"}[k] for i, h, k in known]
    # The first step is the own router.
    beyond = [k for i, _, k in known if i > 1]
    if "carrier" in beyond or _kind(own) == "carrier":
        lines.append("  Провайдер использует CGNAT: «белого» адреса нет, "
                     "проброс портов снаружи не заработает.")
    elif beyond and beyond[0] == "private":
        lines.append("  Похоже на двойной NAT (второй роутер или NAT "
                     "провайдера): проброс портов на своём роутере может не "
                     "помочь. Некоторые провайдеры используют частные адреса "
                     "внутри сети и без NAT — сравните внешний адрес в роутере "
                     "с кнопкой «Мой IP».")
    elif beyond:
        lines.append("  Второго NAT по маршруту не видно: вероятно, "
                     "преобразует адрес только ваш роутер.")
    else:
        lines.append("  Узлы после роутера не отвечают — определить нельзя.")
    return lines


IPV6_TARGETS = (("2606:4700:4700::1111", 443), ("2001:4860:4860::8888", 443))


def ipv6_works(targets=IPV6_TARGETS, timeout=2):
    for target in targets:
        try:
            with socket.create_connection(target, timeout):
                return True
        except OSError:
            pass
    return False
