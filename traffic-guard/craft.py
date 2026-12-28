"""Platform independent logic added in 1.41: programs that use the network
almost every day, two programs side by side, a weekly goal of saving and the
details of the internet provider."""
import datetime

import core

HABIT_DAYS = 30               # looked at for the habits, today not included
HABIT_ACTIVE = 1024 * 1024    # less than this a day is no use of the network
HABIT_MIN_DAYS = 3            # fewer recorded days say nothing about habits
GOAL_LOW, GOAL_HIGH = 5, 90   # per cent less than the week before
PROVIDER = (("name", "Провайдер"), ("phone", "Телефон поддержки"),
            ("contract", "Договор или лицевой счёт"), ("note", "Заметка"))


def habits(store, day=None):
    """(recorded days, [(name, active days, bytes)]) of the programs that were
    active on at least half of the recorded days, the hungriest first."""
    today = datetime.date.fromisoformat(day or core.today())
    dates = [(today - datetime.timedelta(days=i)).isoformat()
             for i in range(1, HABIT_DAYS + 1)]
    dates = [d for d in dates if store.data["days"].get(d)]
    if len(dates) < HABIT_MIN_DAYS:
        return len(dates), []
    found = {}
    for date in dates:
        for name, (sent, received) in store.usage(date).items():
            if name != core.UNKNOWN and sent + received >= HABIT_ACTIVE:
                item = found.setdefault(name, [0, 0])
                item[0] += 1
                item[1] += sent + received
    rows = [(name, days, total) for name, (days, total) in found.items()
            if 2 * days >= len(dates)]
    return len(dates), sorted(rows, key=lambda row: (-row[2], row[0]))


def compare(store, first, second, days, day=None):
    """[(date, bytes of the first, bytes of the second)], the newest first;
    days without any record are left out."""
    today = datetime.date.fromisoformat(day or core.today())
    rows = []
    for back in range(days):
        date = (today - datetime.timedelta(days=back)).isoformat()
        apps = store.data["days"].get(date)
        if apps:
            rows.append((date, sum(apps.get(first, (0, 0))),
                         sum(apps.get(second, (0, 0)))))
    return rows


def week(store, day=None):
    """The weekly goal: {"monday", "used", "before", "target", "percent",
    "left", "days_left"}. None without a goal; "target" is None while the
    week before was not recorded from its start."""
    goal = store.data.get("goal")
    if not goal:
        return None
    today = datetime.date.fromisoformat(day or core.today())
    monday = today - datetime.timedelta(days=today.weekday())
    before_monday = monday - datetime.timedelta(days=7)

    def total(start, count):
        return sum(sum(store.totals(
            (start + datetime.timedelta(days=i)).isoformat()))
            for i in range(count))

    used = total(monday, today.weekday() + 1)
    before = total(before_monday, 7)
    days = store.data["days"]
    # Recording that began in the middle of that week makes too hard a goal.
    complete = bool(days) and min(days) <= before_monday.isoformat()
    target = before * (100 - goal) // 100 if complete and before else None
    return {"monday": monday.isoformat(), "used": used, "before": before,
            "percent": goal, "target": target,
            "left": None if target is None else max(target - used, 0),
            "days_left": 7 - today.weekday()}


def goal_line(found):
    """One sentence about the goal, for the overview and the window."""
    if found["target"] is None:
        return ("Цель недели начнёт считаться, когда будет записана "
                "предыдущая неделя целиком.")
    size, target = core.human(found["used"]), core.human(found["target"])
    if found["used"] > found["target"]:
        return (f"Цель недели превышена: {size} из {target} (на "
                f"{core.human(found['used'] - found['target'])} больше).")
    return (f"Цель недели: {size} из {target}, можно ещё "
            f"{core.human(found['left'] / found['days_left'])} в день.")


def goal_notice(store, day=None):
    """The level newly reached this week (the early warning share or 100),
    else None. Remembered in data["goal_told"]."""
    found = week(store, day)
    if not found or not found["target"]:
        return None
    percent = core.warn_percent(store.data)
    if found["used"] > found["target"]:
        level = 100
    elif found["used"] * 100 >= found["target"] * percent:
        level = percent
    else:
        return None
    told = store.data.get("goal_told")
    if told and told[0] == found["monday"] and told[1] >= level:
        return None
    store.data["goal_told"] = [found["monday"], level]
    return level


def provider_lines(data):
    """The filled details of the provider, ready to read or to copy."""
    info = data.get("provider", {})
    return [f"{title}: {info[key]}" for key, title in PROVIDER if info.get(key)]
