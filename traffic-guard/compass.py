"""Platform independent logic added in 1.37: every limit at once, limits of a
program for the billing period, the report of the period that ended, today
against the usual day of a program and the quiet for a while."""
import datetime

import core
import tariff

WARN_SHARE = core.WARN_SHARE
QUIET_LONGEST = 24 * 3600   # a longer one can only be a damaged file
MORNING = 8                 # o'clock, "quiet until the morning"
USUAL_DAYS = 14             # days before today that make up "usual"
USUAL_LEAST = 3             # fewer active days of a program say nothing
NOTABLE = 20 * 1024 ** 2    # smaller differences are not worth a line
TOP = 10
MB = 1024 * 1024


def _date(text):
    return datetime.date.fromisoformat(text)


def _dotted(date):
    return f"{date[8:]}.{date[5:7]}"


# ----- the limit of a program for the billing period --------------------------

def period_used(store, name, day=None):
    """Bytes of one program since the billing period began."""
    day = day or core.today()
    start = core.period_start(store.month()["day"], day)
    return sum(sum(apps.get(name, (0, 0)))
               for date, apps in store.data["days"].items()
               if start <= date <= day)


def app_notices(store, day=None):
    """[(program, 100 or 80, limit in MB)] newly reached in this billing
    period. Remembers what was said in data["app_period_warned"]."""
    day = day or core.today()
    data, found = store.data, []
    limits = data.get("app_period_limits")
    if not limits:
        return found
    start = core.period_start(store.month()["day"], day)
    for name, mb in sorted(limits.items()):
        used, limit = period_used(store, name, day), mb * MB
        level = (100 if used >= limit
                 else 80 if used >= WARN_SHARE * limit else 0)
        if not level:
            continue
        told = data.setdefault("app_period_warned", {}).get(name)
        if told and told[0] == start and told[1] >= level:
            continue
        data["app_period_warned"][name] = [start, level]
        found.append((name, level, mb))
    return found


# ----- every limit at once ----------------------------------------------------

def all_limits(store, week_used, day=None):
    """[(kind, program or "", title, bytes used, bytes allowed)] of every limit
    that is set; the fullest first."""
    day = day or core.today()
    data, found = store.data, []

    def add(kind, name, title, used, mb):
        if mb:
            found.append((kind, name, title, used, mb * MB))

    add("day", "", "Все программы за день", sum(store.totals(day)),
        data.get("total_limit", 0))
    add("week", "", "Все программы за неделю", week_used,
        data.get("week_limit", 0))
    add("month", "", "Тариф за расчётный период", store.month_used(day),
        store.month_quota(day))
    for name, rule in data["limits"].items():
        add("app_day", name, f"{name} за день",
            sum(store.usage(day).get(name, (0, 0))), rule["mb"])
    for name, mb in data.get("app_period_limits", {}).items():
        add("app_period", name, f"{name} за расчётный период",
            period_used(store, name, day), mb)
    budget = data.get("budget")
    if budget:
        add("budget", "", "Разовый бюджет", budget["used"], budget["mb"])
    return sorted(found, key=lambda r: (-r[3] / r[4], r[2]))


def limit_text(used, limit):
    share = round(100 * used / limit)
    if used >= limit:
        rest = f"превышен на {core.human(used - limit)}"
    else:
        rest = f"осталось {core.human(limit - used)}"
    return f"{core.human(used)} из {core.human(limit)} · {share}% · {rest}"


# ----- the billing period that ended ------------------------------------------

def previous_period(store, day=None):
    """{"start", "end", "sent", "received", "top", "days", "complete", "mb"}
    of the billing period before the current one; None if nothing of it is
    stored."""
    day = day or core.today()
    start_day = store.month()["day"]
    end = (_date(core.period_start(start_day, day))
           - datetime.timedelta(days=1)).isoformat()
    start = core.period_start(start_day, end)
    sent = received = days = 0
    apps = {}
    for date, found in store.data["days"].items():
        if not start <= date <= end or not found:
            continue
        days += 1
        for name, pair in found.items():
            sent += pair[0]
            received += pair[1]
            apps[name] = apps.get(name, 0) + sum(pair)
    if not sent + received:
        return None
    top = sorted(apps.items(), key=lambda item: (-item[1], item[0]))[:TOP]
    return {"start": start, "end": end, "sent": sent, "received": received,
            "top": top, "days": days, "mb": store.month()["mb"],
            # Recording began later: the sum is smaller than what was used.
            "complete": min(store.data["days"]) <= start}


def previous_lines(store, day=None):
    found = previous_period(store, day)
    if not found:
        return ["За прошлый расчётный период ничего не записано."]
    total = found["sent"] + found["received"]
    price = store.data.get("price")
    lines = [f"Период с {_dotted(found['start'])} по {_dotted(found['end'])}",
             "",
             f"Всего: {core.human(total)} (скачано "
             f"{core.human(found['received'])}, отдано "
             f"{core.human(found['sent'])}).",
             f"Дней с трафиком: {found['days']}, в среднем "
             f"{core.human(total // found['days'])} в такой день."]
    if price:
        lines.append(f"По цене гигабайта: {tariff.cost(total, price)}.")
    if found["mb"]:
        # The limit of now: the one of then is not stored.
        lines.append(f"Это {100 * total / (found['mb'] * MB):.0f}% "
                     "нынешнего месячного лимита.")
    if not found["complete"]:
        lines.append("Период записан не полностью: учёт начался позже.")
    lines += ["", "Больше всех:"]
    lines += [f"{core.human(size):>10}  {name}" for name, size in found["top"]]
    return lines


def period_changed(store, day=None):
    """True once, when a new billing period has begun since the last look.
    Remembers the period in data["period_seen"]."""
    day = day or core.today()
    start = core.period_start(store.month()["day"], day)
    data = store.data
    seen = data.get("period_seen")
    if seen == [store.month()["day"], start]:
        return False
    data["period_seen"] = [store.month()["day"], start]
    # A first look, or another first day chosen by the user, is no news.
    return bool(seen) and seen[0] == store.month()["day"] and seen[1] < start


# ----- today against the usual day of a program -------------------------------

def against_usual(store, day=None):
    """[(program, bytes today, usual bytes or None)] of the programs that are
    active today, the ones furthest above their usual day first. "Usual" is
    the average of the days it was active among the last USUAL_DAYS."""
    day = day or core.today()
    first = (_date(day) - datetime.timedelta(days=USUAL_DAYS)).isoformat()
    past = {}
    for date, apps in store.data["days"].items():
        if first <= date < day:
            for name, pair in apps.items():
                if sum(pair):
                    past.setdefault(name, []).append(sum(pair))
    rows = []
    for name, pair in store.usage(day).items():
        now = sum(pair)
        if not now:
            continue
        before = past.get(name, [])
        usual = (sum(before) // len(before)
                 if len(before) >= USUAL_LEAST else None)
        rows.append((name, now, usual))
    return sorted(rows, key=lambda r: (
        r[2] is None, -(r[1] - (r[2] or 0)), r[0]))


def usual_lines(store, day=None):
    rows = against_usual(store, day)
    if not rows:
        return ["Сегодня трафика ещё не было."]
    lines = [f"Сегодня против обычного дня программы (среднее по дням, когда "
             f"она работала, за {USUAL_DAYS} дней).",
             "День ещё идёт: меньше обычного — это нормально.", ""]
    above = [r for r in rows if r[2] is not None and r[1] - r[2] >= NOTABLE]
    if above:
        lines.append("Уже больше обычного:")
        lines += [f"{core.human(now):>10}  вместо {core.human(usual):>10}  "
                  f"{name}" for name, now, usual in above]
    else:
        lines.append("Никто не вышел заметно за свой обычный день.")
    others = [r for r in rows if r not in above]
    if others:
        lines += ["", "Остальные:"]
        for name, now, usual in others:
            usual_text = ("мало данных" if usual is None
                          else f"обычно {core.human(usual)}")
            lines.append(f"{core.human(now):>10}  {name}  ({usual_text})")
    return lines


# ----- quiet for a while -------------------------------------------------------

def quiet_left(data, now):
    """Seconds of the quiet that remain, 0 if there is none."""
    left = data.get("quiet_until", 0) - now
    return left if 0 < left <= QUIET_LONGEST else 0


def until_morning(moment):
    """The next MORNING o'clock after the moment."""
    target = moment.replace(hour=MORNING, minute=0, second=0, microsecond=0)
    if target <= moment:
        target += datetime.timedelta(days=1)
    return target
