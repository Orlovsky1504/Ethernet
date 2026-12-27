"""Platform independent logic added in 1.27: which program uses up the plan,
who sends the most, working days against weekends, a converter of speeds and
the steadiness of the connection."""
import datetime
import re

import core
import insight
import tariff

# ----- who uses up the plan --------------------------------------------------

TOP = 12


def eaters_lines(store, day=None, share=1.0):
    """Programs of the billing month and what each will reach by its end at
    the present pace. share: how much of today has passed."""
    day = day or core.today()
    start = core.period_start(store.month()["day"], day)
    apps = {}
    for date in store.data["days"]:
        if start <= date <= day:
            for name, pair in store.usage(date).items():
                apps[name] = apps.get(name, 0) + sum(pair)
    total = sum(apps.values())
    if not total:
        return ["За этот расчётный период трафика ещё не записано."]
    forecast = store.forecast(day, share)
    quota = store.month_quota(day) * 1024 * 1024
    lines = [f"Расчётный период с {start[8:]}.{start[5:7]}: "
             f"{core.human(total)}"]
    if quota:
        lines.append(f"Это {100 * total / quota:.0f}% лимита "
                     f"{core.human(quota)}.")
    if forecast:
        lines.append(f"К концу периода выйдет около "
                     f"{core.human(forecast['total'])}.")
        if forecast["runs_out"]:
            date = forecast["runs_out"]
            lines.append(f"⚠ Лимит кончится около {date[8:]}.{date[5:7]}.")
    else:
        lines.append("Для прогноза пока мало дней.")
    lines.append("")
    price = store.data.get("price")
    for name, size in sorted(apps.items(), key=lambda i: (-i[1], i[0]))[:TOP]:
        line = f"{100 * size / total:3.0f}%  {core.human(size):>10}"
        if forecast:
            line += f"  → {core.human(forecast['total'] * size / total):>10}"
        if price:
            line += f"  {tariff.cost(size, price):>10}"
        lines.append(f"{line}  {name}")
    if len(apps) > TOP:
        rest = sum(sorted(apps.values(), reverse=True)[TOP:])
        lines.append(f"Остальные ({len(apps) - TOP}): {core.human(rest)}")
    if forecast:
        lines += ["", "Стрелка — прогноз на весь период при нынешней доле "
                  "программы."]
    return lines


# ----- who sends the most ----------------------------------------------------

SENT_SHOWN = 10 * 1024 * 1024  # less than this is ordinary chatter
UPLOAD_DAYS = 7


def upload_lines(store, day=None):
    sums = insight.period_usage(store, "week", day)
    sent_all = sum(v[0] for v in sums.values())
    rows = sorted(((n, s, r) for n, (s, r) in sums.items() if s >= SENT_SHOWN),
                  key=lambda row: (-row[1], row[0]))[:TOP]
    lines = [f"Отдано за {UPLOAD_DAYS} дней: {core.human(sent_all)}"]
    if not rows:
        return lines + [f"Никто не отдал больше {core.human(SENT_SHOWN)}."]
    lines.append("")
    for name, sent, received in rows:
        mark = "⚠" if sent > received else " "
        lines.append(f"{mark} {core.human(sent):>10} отдано, "
                     f"{core.human(received):>10} скачано  {name}")
    lines += ["", "⚠ — программа отдаёт больше, чем получает. Для облака, "
              "торрента, трансляции и видеозвонка это обычно; незнакомую "
              "программу стоит проверить."]
    return lines


# ----- working days and weekends ---------------------------------------------

def weekend_lines(store, day=None):
    """Finished days with records only: today would pull the average down."""
    day = day or core.today()
    groups = ([], [])  # working days, weekends
    for date in sorted(store.data["days"]):
        if date < day:
            weekend = datetime.date.fromisoformat(date).weekday() >= 5
            groups[weekend].append(date)
    if not all(groups):
        return ["Нужны хотя бы один полный будний день и один выходной с "
                "учётом."]

    def averages(dates):
        sums = {}
        for date in dates:
            for name, pair in store.usage(date).items():
                sums[name] = sums.get(name, 0) + sum(pair)
        return {n: v // len(dates) for n, v in sums.items()}

    work, rest = averages(groups[0]), averages(groups[1])
    a, b = sum(work.values()), sum(rest.values())
    lines = [f"Будний день в среднем: {core.human(a)} (дней: {len(groups[0])})",
             f"Выходной в среднем: {core.human(b)} (дней: {len(groups[1])})"]
    if a:
        lines.append(f"Выходные к будням: {round(100 * (b - a) / a):+d}%")
    changed = sorted(set(work) | set(rest), key=lambda n: (
        -abs(rest.get(n, 0) - work.get(n, 0)), n))[:8]
    if changed:
        lines += ["", "Где разница больше всего (будни → выходной):"]
        lines += [f"  {core.human(work.get(n, 0)):>10} → "
                  f"{core.human(rest.get(n, 0)):>10}  {n}" for n in changed]
    return lines


# ----- a converter of speeds --------------------------------------------------

FACTORS = {"к": 1, "k": 1, "м": 2, "m": 2, "": 2, "г": 3, "g": 3}
SIZES = (1, 10, 50)  # GB
SPEED = re.compile(r"(\d+(?:[.,]\d+)?)\s*(?:([кмгkmg]?)(бит|bit|б|b)(?:/с|/s|ps)?)?")


def parse_speed(text):
    """Bytes a second from "100", "100 Мбит/с" or "12,5 МБ/с", else None.
    A bare number is Mbit/s, as providers count."""
    match = SPEED.fullmatch((text or "").strip().lower())
    if not match:
        return None
    number, prefix, unit = match.groups()
    value = float(number.replace(",", "."))
    if not 0 < value <= 10 ** 7:
        return None
    if unit in (None, "бит", "bit"):  # decimal bits
        return value * 1000 ** FACTORS[prefix or ""] / 8
    if unit and not prefix:
        return None  # bare bytes a second: surely a slip
    return value * 1024 ** FACTORS[prefix]  # bytes as Windows shows them


def _time(seconds):
    seconds = int(seconds + 0.5)
    if seconds < 60:
        return f"{max(seconds, 1)} с"
    if seconds < 3600:
        return f"{seconds // 60} мин {seconds % 60} с"
    if seconds < 86400:
        return f"{seconds // 3600} ч {seconds % 3600 // 60} мин"
    return f"{seconds // 86400} дн {seconds % 86400 // 3600} ч"


def speed_lines(speed):
    mbit = speed * 8 / 1_000_000
    lines = [f"{mbit:.3g} Мбит/с" if mbit < 1000 else f"{mbit:.0f} Мбит/с",
             f"  = {core.human(speed)}/с в проводнике и браузере",
             f"  за минуту {core.human(speed * 60)}, за час "
             f"{core.human(speed * 3600)}", ""]
    lines += [f"{size} ГБ скачается за {_time(size * 1024 ** 3 / speed)}"
              for size in SIZES]
    return lines + ["", "Мбит/с — так пишут в тарифах; МБ/с — в 8 с лишним раз "
                    "меньше по числу."]


# ----- the steadiness of the connection --------------------------------------

SAMPLES = 60
LOSS = 2.0      # percent; more is noticeable in calls and games
JITTER_ROUTER, JITTER_INTERNET = 20, 30  # ms


def stability_lines(router, internet):
    """router, internet: ms or None for every attempt."""
    def row(title, found):
        if not found:
            return f"{title}: не отвечает"
        return (f"{title}: потери {found['loss']:.0f}%, в среднем "
                f"{found['avg']:.0f} мс, худший {found['max']:.0f} мс, "
                f"скачки {found['jitter']:.0f} мс")

    near, far = insight.ping_stats(router), insight.ping_stats(internet)
    lines = [f"Замеров: {len(internet)}", row("Роутер  ", near),
             row("Интернет", far), ""]
    if not far:
        if near:
            lines.append("Роутер отвечает, а интернет — нет: перезагрузите "
                         "роутер или звоните провайдеру.")
        else:
            lines.append("Не отвечает никто: проверьте кабель или Wi-Fi.")
    elif near and near["loss"] > LOSS:
        lines.append("⚠ Пакеты теряются уже по дороге до роутера: слабый "
                     "Wi-Fi, помехи или кабель. Подойдите ближе к роутеру или "
                     "подключитесь проводом и повторите.")
    elif far["loss"] > LOSS:
        lines.append("⚠ До роутера всё доходит, а дальше теряется: вероятно, "
                     "дело у провайдера. Повторите, когда никто ничего не "
                     "качает." if near else "⚠ Есть потери; где именно — не "
                     "понять, роутер на ping не отвечает.")
    elif near and near["jitter"] > JITTER_ROUTER:
        lines.append("⚠ Потерь нет, но задержка до роутера скачет: так бывает "
                     "на занятом или слабом Wi-Fi.")
    elif far["jitter"] > JITTER_INTERNET:
        lines.append("⚠ Потерь нет, но задержка скачет: возможно, канал сейчас "
                     "кем-то занят.")
    else:
        lines.append("✓ Связь ровная: потерь и заметных скачков нет.")
    return lines
