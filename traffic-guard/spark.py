"""Logic of the tools added in 1.46: no window, no Windows calls."""
import datetime
import math
import secrets
import string

import core

# Without characters that are easy to mix up when typed from a paper.
LETTERS = "abcdefghijkmnpqrstuvwxyz"
CAPITALS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
DIGITS = "23456789"
SIGNS = "-_+=!%?"
LENGTHS = (8, 63)  # what WPA2 accepts for a password
SAMPLES = 120  # seconds shown by the live graph
# The most common ones; any of them is found at once, however long it is.
COMMON = frozenset((
    "password", "12345678", "123456789", "1234567890", "qwerty123",
    "qwertyuiop", "11111111", "00000000", "1q2w3e4r", "1qaz2wsx",
    "password1", "iloveyou", "admin123", "superman", "internet",
    "87654321", "123123123", "qazwsxedc", "йцукенгш", "пароль123"))


def password(length=16, signs=True):
    """A random password with every kind of character in it."""
    length = min(max(length, LENGTHS[0]), LENGTHS[1])
    groups = [LETTERS, CAPITALS, DIGITS] + ([SIGNS] if signs else [])
    alphabet = "".join(groups)
    while True:  # drawn anew as a whole, so no position is predictable
        result = "".join(secrets.choice(alphabet) for _ in range(length))
        if all(set(result) & set(group) for group in groups):
            return result


def strength(text):
    """(bits, verdict, [advice]) of a password; a rough estimate."""
    if not text:
        return 0, "пусто", ["Введите пароль."]
    pool = sum(size for found, size in (
        (any(c in string.ascii_lowercase for c in text), 26),
        (any(c in string.ascii_uppercase for c in text), 26),
        (any(c in string.digits for c in text), 10),
        (any(c in string.punctuation or c == " " for c in text), 33),
        (any(not c.isascii() for c in text), 66)) if found)
    # Repeated characters add much less than new ones.
    useful = min(len(text), 2 * len(set(text)))
    bits = int(useful * math.log2(max(pool, 2)))
    advice = []
    if len(text) < 12:
        advice.append("Сделайте длиннее: хотя бы 12 знаков.")
    if text.isdigit():
        advice.append("Одни цифры подбираются быстрее всего.")
    if len(set(text)) <= len(text) // 2:
        advice.append("Много одинаковых знаков.")
    if text.lower() in COMMON:
        return 0, "очень слабый", ["Это один из самых частых паролей."]
    verdict = ("очень слабый" if bits < 36 else "слабый" if bits < 50
               else "средний" if bits < 70 else "надёжный")
    return bits, verdict, advice


def new_programs(paths, known, days, today):
    """Names that are on the network for the first time.

    A program with traffic on an earlier day is not new, even if its path
    had to be forgotten meanwhile (an update moves it to a new folder).
    """
    fresh = set(paths) - known
    if fresh:
        for day, apps in days.items():
            if day < today:
                fresh -= apps.keys()
    return sorted(fresh - core.PROTECTED - {core.UNKNOWN})


def last_week(day):
    """(Monday, Sunday) of the last full calendar week before the day."""
    now = datetime.date.fromisoformat(day)
    monday = now - datetime.timedelta(days=now.weekday() + 7)
    return monday.isoformat(), (monday + datetime.timedelta(days=6)).isoformat()


def merge_history(data, backup):
    """Bring back traffic that the copy has and the data has lost.

    For every day and program the larger figures win, so nothing counted
    since the copy was made gets smaller. Rules are not touched.
    Returns (bytes brought back, days changed).
    """
    added, changed, months = 0, set(), {}
    # Days older than can be kept are in the totals of the months already, and
    # the next save would drop them again.
    keep = set(sorted(set(data["days"]) | set(backup.get("days", {})))
               [-core.KEEP_DAYS:])
    for day, apps in backup.get("days", {}).items():
        if day not in keep:
            continue
        for name, (sent, received) in apps.items():
            old = data["days"].get(day, {}).get(name, [0, 0])
            new = [max(old[0], sent), max(old[1], received)]
            if new == old:
                continue
            data["days"].setdefault(day, {})[name] = new
            month = months.setdefault(day[:7], [0, 0])
            for side in (0, 1):
                month[side] += new[side] - old[side]
                added += new[side] - old[side]
            changed.add(day)
    for day, hours in backup.get("hours", {}).items():
        if day not in keep:
            continue
        old = data.setdefault("hours", {}).get(day, [0] * 24)
        data["hours"][day] = [max(a, b) for a, b in zip(old, hours)]
    # Months live longer than days: take what the copy knows, and add the
    # days that have just come back.
    stored = backup.get("archive", {})
    archive = data.get("archive")
    if archive is not None:
        for month in set(stored) | set(months):
            now = archive.get(month, [0, 0])
            more = months.get(month, [0, 0])
            copy = stored.get(month, [0, 0])
            archive[month] = [max(now[side] + more[side], copy[side])
                              for side in (0, 1)]
    return added, len(changed)


def peak(found, name, rate, moment):
    """Keep the fastest second of each program: {name: (bytes/s, time)}."""
    if rate > found.get(name, (0, 0))[0]:
        found[name] = (rate, moment)


def peak_rows(found):
    """[(name, bytes/s, time)], the fastest first."""
    return sorted(((n, r, t) for n, (r, t) in found.items()),
                  key=lambda row: (-row[1], row[0]))

