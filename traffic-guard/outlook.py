"""Platform independent logic added in 1.25: a report for any dates, traffic
while nobody is at the computer, a check of the protection and a password for
a guest network."""
import datetime
import re
import secrets

import core
import tariff

# ----- traffic of chosen dates -----------------------------------------------

TOP = 10
DATE = r"(\d{1,2})\.(\d{1,2})(?:\.(\d{4}))?"


def parse_period(text, day=None):
    """(first, last) as ISO dates from "сегодня", "вчера", "7" (last days),
    "01.07" or "01.07-15.07" (a year may follow), else None."""
    now = datetime.date.fromisoformat(day or core.today())
    plain = " ".join((text or "").lower().split())
    if plain in ("сегодня", "вчера"):
        found = now - datetime.timedelta(days=plain == "вчера")
        return found.isoformat(), found.isoformat()
    if re.fullmatch(r"\d{1,3}", plain):
        count = int(plain)
        if not 1 <= count <= core.KEEP_DAYS:
            return None
        return ((now - datetime.timedelta(days=count - 1)).isoformat(),
                now.isoformat())
    match = re.fullmatch(rf"{DATE}(?: ?[-–—] ?{DATE})?", plain)
    if not match:
        return None
    d1, m1, y1, d2, m2, y2 = match.groups()
    try:
        first = datetime.date(int(y1 or y2 or now.year), int(m1), int(d1))
        if not (y1 or y2) and first > now:
            first = first.replace(year=first.year - 1)
        if d2 is None:
            last = first
        else:
            last = datetime.date(int(y2 or first.year), int(m2), int(d2))
            if last < first and not y2:
                last = last.replace(year=last.year + 1)
            elif last < first and not y1:  # "20.12-05.01.2026"
                first = first.replace(year=first.year - 1)
    except ValueError:
        return None
    if last < first:
        return None
    return first.isoformat(), last.isoformat()


def _recorded(store, first, last):
    return sorted(d for d in store.data["days"] if first <= d <= last)


def _short(date):
    return f"{date[8:]}.{date[5:7]}.{date[:4]}"


def period_lines(store, first, last, day=None):
    day = day or core.today()
    dates = _recorded(store, first, last)
    title = (_short(first) if first == last
             else f"{_short(first)} – {_short(last)}")
    apps = {}
    for date in dates:
        for name, (sent, received) in store.usage(date).items():
            item = apps.setdefault(name, [0, 0])
            item[0] += sent
            item[1] += received
    sent = sum(a[0] for a in apps.values())
    received = sum(a[1] for a in apps.values())
    total = sent + received
    if not total:
        return [f"За {title} трафика не записано.",
                f"История хранится {core.KEEP_DAYS} дня и только пока "
                "TrafficGuard запущен."]
    lines = [f"Период: {title}",
             f"Всего: {core.human(total)} (скачано {core.human(received)}, "
             f"отдано {core.human(sent)})",
             f"Дней с записями: {len(dates)}, в среднем "
             f"{core.human(total // len(dates))} в день"]
    price = tariff.cost(total, store.data.get("price"))
    if price:
        lines.append(f"Стоимость ≈ {price}")
    change = period_change(store, first, last, day)
    if change is not None:
        lines.append(f"К такому же периоду перед этим: {change:+d}%")
    if last >= day:
        lines.append("Сегодняшний день ещё не кончился.")
    top = sorted(apps.items(), key=lambda item: (-sum(item[1]), item[0]))
    lines += ["", "Больше всего:"]
    lines += [f"  {100 * sum(v) / total:3.0f}%  {core.human(sum(v)):>10}  "
              f"{name}" for name, v in top[:TOP]]
    if len(top) > TOP:
        rest = sum(sum(v) for _, v in top[TOP:])
        lines.append(f"  остальные ({len(top) - TOP}): {core.human(rest)}")
    return lines


def period_change(store, first, last, day=None):
    """Percent against the same number of days just before, or None if the
    records do not reach that far back or the period is not over."""
    day = day or core.today()
    start, end = map(datetime.date.fromisoformat, (first, last))
    before_end = start - datetime.timedelta(days=1)
    before_start = before_end - (end - start)
    recorded = store.data["days"]
    if (last >= day or not recorded
            or min(recorded) > before_start.isoformat()):
        return None

    def size(a, b):
        return sum(sum(store.totals(d)) for d in _recorded(store, a, b))

    old = size(before_start.isoformat(), before_end.isoformat())
    return round(100 * (size(first, last) - old) / old) if old else None


def period_csv(store, first, last):
    """"" without any traffic in these dates."""
    rows = []
    for date in _recorded(store, first, last):
        for name, (sent, received) in sorted(store.usage(date).items()):
            clean = name.replace(";", " ")
            if clean.startswith(("=", "+", "-", "@")):
                clean = "'" + clean  # no spreadsheet formulas
            rows.append(f"{date};{clean};{received};{sent}")
    if not rows:
        return ""
    return "\n".join(["date;program;received_bytes;sent_bytes", *rows]) + "\n"


# ----- while nobody is at the computer ----------------------------------------

AWAY_AFTER = 300  # seconds without a key or the mouse


class Away:
    """Traffic counted while the user does not touch the computer."""

    def __init__(self):
        self.seconds = 0.0
        self.programs = {}  # name -> [sent, received]

    def feed(self, flows, elapsed):
        self.seconds += elapsed
        for name, (sent, received) in flows.items():
            item = self.programs.setdefault(name, [0, 0])
            item[0] += sent
            item[1] += received


def away_lines(away):
    if not away.seconds:
        return ["С запуска программы вы не отходили дольше "
                f"{AWAY_AFTER // 60} минут.",
                "Оставьте компьютер и загляните сюда, когда вернётесь."]
    minutes = int(away.seconds // 60)
    total = sum(sum(v) for v in away.programs.values())
    lines = [f"Без клавиатуры и мыши с запуска: {minutes // 60} ч "
             f"{minutes % 60} мин",
             f"За это время передано: {core.human(total)}"]
    top = sorted((i for i in away.programs.items() if sum(i[1])),
                 key=lambda item: (-sum(item[1]), item[0]))[:TOP]
    if top:
        lines += ["", "Кто пользовался сетью без вас:"]
        lines += [f"  {name} — скачано {core.human(v[1])}, отдано "
                  f"{core.human(v[0])}" for name, v in top]
    lines += ["", f"Отсчёт начинается после {AWAY_AFTER // 60} минут без "
              "нажатий (так считается и просмотр фильма)."]
    return lines


# ----- protection -------------------------------------------------------------

WEAK = ("без пароля", "WEP", "WPA")  # as wlan.SECURITY names them


def safety_lines(firewall_off, current, saved, ports, risky):
    """Every argument but risky is None when Windows did not answer.

    firewall_off: names of the profiles; current: details of the Wi-Fi as from
    wlan.wifi(), {} without Wi-Fi; saved: home.saved_networks(); ports:
    care.open_ports(); risky: {port: why}.
    """
    lines, problems, unknown = [], 0, 0

    def add(good, text):
        nonlocal problems
        problems += not good
        lines.append(("✓ " if good else "✗ ") + text)

    def skipped(what):
        nonlocal unknown
        unknown += 1
        lines.append(f"• {what}: проверить не удалось")

    if firewall_off is None:
        skipped("Брандмауэр")
    else:
        add(not firewall_off, "Брандмауэр Windows включён" if not firewall_off
            else "Брандмауэр выключен: " + ", ".join(firewall_off))
    if current is None:
        skipped("Текущая сеть Wi-Fi")
    else:
        for info in current.values():
            weak = info["security"] in WEAK
            name = core.printable(info["ssid"])
            add(not weak, f"Сеть «{name}»: защита "
                f"{info['security'] or 'неизвестна'}"
                + (" — слабая, не вводите здесь пароли и данные карт"
                   if weak else ""))
    if saved is None:
        skipped("Сохранённые сети Wi-Fi")
    else:
        weak = [core.printable(n["ssid"]) for n in saved
                if n["security"] in ("nopass", "WEP")]
        add(not weak, "Среди сохранённых сетей нет открытых" if not weak
            else f"Сохранены сети без надёжной защиты ({len(weak)}): "
            + ", ".join(weak[:8]) + (" …" if len(weak) > 8 else "")
            + ". Ненужные лучше «забыть» в параметрах Windows.")
    if ports is None:
        skipped("Открытые порты")
    else:
        found = [(port, name) for port, name in ports if port in risky]
        add(not found, "Заметных открытых портов нет" if not found
            else "Открыты для сети: " + "; ".join(
                f"{port} ({risky[port]}, {name})" for port, name in found))
    if problems:
        lines.append(f"Итог: замечаний — {problems}.")
    elif unknown:
        lines.append("Итог: в проверенном замечаний нет.")
    else:
        lines.append("Итог: всё в порядке.")
    return lines


# ----- a guest network --------------------------------------------------------

# Without look-alikes such as 0 and O, 1 and l: a guest may type it by hand.
ALPHABETS = ("abcdefghijkmnpqrstuvwxyz", "ABCDEFGHJKLMNPQRSTUVWXYZ",
             "23456789")
PASSWORD_LENGTH = 14


def new_password(length=PASSWORD_LENGTH):
    """A random password with letters of both cases and digits."""
    letters = "".join(ALPHABETS)
    while True:
        word = "".join(secrets.choice(letters) for _ in range(length))
        if all(set(word) & set(group) for group in ALPHABETS):
            return word


def network_name(text):
    """A name a router accepts (1..32 bytes), else None."""
    name = (text or "").strip()
    try:
        return name if 0 < len(name.encode("utf-8")) <= 32 else None
    except UnicodeEncodeError:
        return None
