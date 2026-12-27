"""Platform independent logic added in 1.39: favourite functions, the daily
limit of a category of programs and the overview of everything that matters."""
import datetime
import time

import core
import helpers
import insight
import overview

CATEGORIES = (core.CLOUD, core.GAMES, core.TORRENT, core.UPDATER)
TOP = 5
MB = 1024 * 1024


# ----- favourite functions ---------------------------------------------------

def key_of(title):
    """The same key whether the function is switched on or off."""
    return helpers.plain_title(title)[:helpers.TITLE_LENGTH]


def toggle_favorite(favorites, title):
    """(new list, True if added, False if removed, None if the list is full)."""
    key = key_of(title)
    if key in favorites:
        return [t for t in favorites if t != key], False
    if len(favorites) >= core.MAX_FAVORITES:
        return list(favorites), None
    return [*favorites, key], True


def favorites_first(titles, found, favorites):
    """The found indexes with the favourites on top, in the order they were
    chosen; the rest keep their order."""
    rank = {title: place for place, title in enumerate(favorites)}
    return sorted(found, key=lambda i: rank.get(key_of(titles[i]), len(rank)))


# ----- the daily limit of a category ------------------------------------------

def category_used(store, category, day=None):
    """Bytes all programs of the category have used during the day."""
    return sum(sum(pair) for name, pair in store.usage(day).items()
               if overview.kind(name) == category)


def category_notices(store, day=None):
    """[(category, 100 or 80, limit in MB)] newly reached today; 80 stands for
    the early warning. Remembers it in data["category_warned"]."""
    day = day or core.today()
    data, found = store.data, []
    for category, rule in data.get("category_limits", {}).items():
        used, limit = category_used(store, category, day), rule["mb"] * MB
        level = (100 if used >= limit
                 else 80 if used >= core.warn_share(data) * limit else 0)
        told = data.get("category_warned", {}).get(category)
        if not level or (told and told[0] == day and told[1] >= level):
            continue
        data.setdefault("category_warned", {})[category] = [day, level]
        found.append((category, level, rule["mb"]))
    return found


# ----- the overview ------------------------------------------------------------

def _dotted_time(when):
    return time.strftime("%d.%m %H:%M", time.localtime(when))


def overview_lines(store, limits, now=None):
    """Everything that matters on one screen.

    limits: the rows of compass.all_limits(), the fullest first.
    """
    now = time.time() if now is None else now
    date = datetime.date.fromtimestamp(now)
    day = date.isoformat()
    data = store.data
    sent, received = store.totals(day)
    yesterday = sum(store.totals(
        (date - datetime.timedelta(days=1)).isoformat()))
    week = sum(s + r for _, s, r in store.history(7, day))
    lines = [
        f"Сегодня: {core.human(sent + received)} (скачано "
        f"{core.human(received)}, отдано {core.human(sent)})",
        f"Вчера: {core.human(yesterday)}   ·   за 7 дней: {core.human(week)}"]
    used, quota = store.month_used(day), store.month_quota(day) * MB
    if quota:
        lines += ["", f"Тариф: {core.human(used)} из {core.human(quota)} "
                  f"({100 * used / quota:.0f}%), осталось "
                  f"{core.human(max(quota - used, 0))}."]
        allowed = insight.daily_allowance(store, day)
        if allowed:
            lines.append(f"Чтобы хватило: до {core.human(allowed)} в день.")
    else:
        lines += ["", f"За расчётный период: {core.human(used)} "
                  "(тариф не задан)."]
    close = [r for r in limits if r[3] >= core.warn_share(data) * r[4]]
    lines.append("")
    if close:
        lines.append("Требуют внимания:")
        lines += [f"  {title}: {100 * spent / limit:.0f}%"
                  for _, _, title, spent, limit in close]
    elif limits:
        lines.append(f"Все лимиты в норме (задано: {len(limits)}).")
    else:
        lines.append("Лимиты не заданы.")
    top = sorted(((n, sum(p)) for n, p in store.usage(day).items() if sum(p)),
                 key=lambda item: (-item[1], item[0]))[:TOP]
    if top:
        lines += ["", "Больше всех сегодня:"]
        lines += [f"{core.human(size):>10}  {name}" for name, size in top]
    paused = len(data.get("pause", {}))
    lines += ["", f"Без сети сейчас: {len(data.get('blocked', {}))} "
              f"(на паузе: {paused}). Расписаний: "
              f"{len(data.get('schedules', {}))}."]
    tests = data.get("speed_tests", [])
    lines.append(
        f"Последний замер скорости: {tests[-1][1]:g} Мбит/с "
        f"({_dotted_time(tests[-1][0])})." if tests
        else "Скорость ещё не замеряли.")
    since = now - 7 * 86400
    outages = [(a, b) for a, b in data.get("outages", []) if b >= since]
    if outages:
        minutes = sum(b - a for a, b in outages) // 60
        lines.append(f"Обрывов за 7 дней: {len(outages)}, без связи около "
                     f"{max(minutes, 1)} мин.")
    else:
        lines.append("Обрывов за 7 дней не записано." if data.get("watch")
                     else "За связью не следим (вкладка «Подключение»).")
    return lines
