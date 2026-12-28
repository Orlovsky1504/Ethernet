"""Platform independent logic added in 1.20: unusual use by one program, today
against the usual day at this hour, the length of a pause as typed and the
search among all functions."""
import datetime
import re

import core

UNUSUAL_MIN = 300 * 1024 * 1024  # less is not worth a warning
UNUSUAL_TIMES = 3                # so many times the usual day
USUAL_DAYS = 14                  # days the usual is taken from
ENOUGH_DAYS = 3                  # fewer say too little


def unusual(store, day=None):
    """[(program, bytes today, bytes of its usual day)], the largest first.

    The usual day is the average over the last recorded days; a day without
    the program counts as nothing for it.
    """
    day = day or core.today()
    earlier = sorted(d for d in store.data["days"] if d < day)[-USUAL_DAYS:]
    if len(earlier) < ENOUGH_DAYS:
        return []
    found = []
    for name, pair in store.usage(day).items():
        size = sum(pair)
        if size < UNUSUAL_MIN or name == core.UNKNOWN:
            continue
        usual = sum(sum(store.usage(d).get(name, (0, 0)))
                    for d in earlier) // len(earlier)
        if size >= UNUSUAL_TIMES * usual:
            found.append((name, size, usual))
    return sorted(found, key=lambda item: (-item[1], item[0]))


def usual_by_now(store, now=None):
    """(bytes today, bytes usually used by this time of day) or None."""
    now = now or datetime.datetime.now()
    day, hour = now.date().isoformat(), now.hour
    hours = store.data.get("hours", {})
    rows = [hours[d] for d in sorted(hours) if d < day and any(hours[d])]
    rows = rows[-USUAL_DAYS:]
    if len(rows) < ENOUGH_DAYS:
        return None
    share = now.minute / 60  # of the current hour
    usual = sum(sum(r[:hour]) + r[hour] * share for r in rows) / len(rows)
    return sum(hours.get(day, [0] * 24)[:hour + 1]), int(usual)


def pace_text(found):
    """A line about usual_by_now(), or "" without enough data."""
    if not found or not found[1]:
        return ""
    today, usual = found
    change = round(100 * (today - usual) / usual)
    return (f"Сегодня к этому часу {core.human(today)}, обычно "
            f"{core.human(usual)} ({change:+d}%)")


def parse_pause(text, now=None):
    """Whole minutes of a pause from "45", "2 ч", "1ч 30м" or "18:30" (until
    that time, tomorrow if it has passed), else None. At most a day."""
    now = now or datetime.datetime.now()
    plain = " ".join((text or "").lower().split())
    clock = re.fullmatch(r"(?:до )?(\d{1,2}):(\d\d)", plain)
    if clock:
        hour, minute = int(clock[1]), int(clock[2])
        if hour > 23 or minute > 59:
            return None
        end = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if end <= now:
            end += datetime.timedelta(days=1)
        # Timestamps, not clock faces: a change of the clocks may lie between.
        return max(int(-(-(end.timestamp() - now.timestamp()) // 60)), 1)
    match = re.fullmatch(
        r"(?:(\d{1,2}) ?(?:ч|час|часа|часов|h))? ?"
        r"(?:(\d{1,4}) ?(?:м|мин|минут|минуты|m)?)?", plain)
    if not match or not (match[1] or match[2]):
        return None
    minutes = int(match[1] or 0) * 60 + int(match[2] or 0)
    return minutes if 1 <= minutes <= 24 * 60 else None


_EN = "`qwertyuiop[]asdfghjkl;'zxcvbnm,."
_RU = "ёйцукенгшщзхъфывапролджэячсмитьбю"
LAYOUTS = (str.maketrans(_EN, _RU), str.maketrans(_RU, _EN))


def _plain(text):
    return text.casefold().replace("ё", "е")


def search(titles, query):
    """Indexes of the titles that contain every word of the query.

    "е" also finds "ё". A query that finds nothing is read once more as typed
    with the other keyboard layout: "kbvbn" is "лимит".
    """
    query = (query or "").lower()
    plain = [_plain(title) for title in titles]
    for text in (query, *(query.translate(table) for table in LAYOUTS)):
        words = _plain(text).split()
        found = [i for i, title in enumerate(plain)
                 if all(word in title for word in words)]
        if found:
            return found
    return []
