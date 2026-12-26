"""Platform independent logic added in 1.18: focus time, a reminder of the
payment for the internet, profiles by Wi-Fi network, devices seen for the
first time and the user's own sites in the check of services."""
import calendar
import datetime
import re

import core
import insight

FOCUS_TIMES = (25, 50, 90)  # minutes
REMIND_AHEAD = 2            # days before the payment
MAX_SITES = 10
MAX_DEVICES = 500           # phones change their MAC: old ones are forgotten


# ----- reminder of the payment ----------------------------------------------

def parse_payment(text):
    """{"day", "text"} from "15" or "15 500 ₽ МТС", else None."""
    match = re.fullmatch(r"\s*(\d{1,2})(?:\s+(.*?))?\s*", text or "", re.S)
    if not match or not 1 <= int(match[1]) <= 31:
        return None
    note = " ".join((match[2] or "").split())[:core.NOTE_LENGTH]
    return {"day": int(match[1]), "text": note}


def next_payment(day_of_month, day=None):
    """The date of the next payment, today included.

    A day that a month does not have (31 in April) means its last day.
    """
    now = datetime.date.fromisoformat(day or core.today())

    def inside(year, month):
        last = calendar.monthrange(year, month)[1]
        return datetime.date(year, month, min(day_of_month, last))

    found = inside(now.year, now.month)
    if found < now:
        following = now.replace(day=1) + datetime.timedelta(days=32)
        found = inside(following.year, following.month)
    return found


def payment_notice(rule, day=None):
    """The text of the reminder, or None while the payment is far."""
    now = datetime.date.fromisoformat(day or core.today())
    due = next_payment(rule["day"], now.isoformat())
    left = (due - now).days
    if left > REMIND_AHEAD:
        return None
    when = ("Сегодня", "Завтра", "Через 2 дня")[left]
    note = f": {rule['text']}" if rule["text"] else ""
    return f"{when} ({due:%d.%m}) пора оплатить интернет{note}."


# ----- own sites ------------------------------------------------------------

def parse_sites(text):
    """Server names from "a.ru, https://b.com/x"; None if one is unclear."""
    found = []
    for part in re.split(r"[,;\s]+", text or ""):
        if not part:
            continue
        host = insight.split_address(part)[0].lower()
        if not is_site(host):
            return None
        if host not in found:
            found.append(host)
    return found if len(found) <= MAX_SITES else None


def is_site(host):
    """A name such as "example.com" or an IPv4 address."""
    return (isinstance(host, str) and 3 < len(host) <= 253 and "." in host
            and all(label and len(label) <= 63
                    and all(c.isalnum() or c in "-_" for c in label)
                    for label in host.split(".")))


# ----- devices seen for the first time ---------------------------------------

def note_devices(seen, macs, day=None):
    """Add unknown MACs to seen {mac: date} and return it.

    "" for those of the very first search: they are not news.
    """
    stamp = (day or core.today()) if seen else ""
    for mac in macs:
        seen.setdefault(mac, stamp)
    for mac in sorted(seen, key=seen.get)[:-MAX_DEVICES]:
        del seen[mac]
    return seen


def seen_text(stamp, day=None):
    if not stamp:
        return "—"
    if stamp == (day or core.today()):
        return "сегодня · новое"
    return f"{stamp[8:]}.{stamp[5:7]}"


# ----- focus ----------------------------------------------------------------

def focus_left(focus, now):
    """Whole minutes of the focus that are left, 0 if it is over."""
    return max(int(focus["until"] - now + 59) // 60, 0) if focus else 0
