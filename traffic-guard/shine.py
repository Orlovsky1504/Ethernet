"""Platform independent logic added in 1.42: the limit of an hour, a warning
about a long high speed, the quiet hours of the network, notes to days, a
claim to the provider for outages and the size of a download by its link."""
import calendar
import datetime
import urllib.error
import urllib.parse
import urllib.request

import core

MB = 1024 * 1024

HOUR_REARM = 0.8          # below this share of the limit it may warn again
SPEED_FOR = 60            # seconds above the threshold before a warning
SPEED_QUIET = 600         # no second warning for so long
SPEED_GAP = 5             # a longer step means the PC slept
MAX_SPEED_MBIT = 100_000
QUIET_DAYS = 14           # days the quiet hours are taken from
QUIET_LEAST = 3           # fewer say too little
QUIET_WINDOW = 3          # hours in a row
MAX_NOTES = 200
MAX_FEE = 10 ** 7


# ----- the limit of the last hour ---------------------------------------------

class HourWatch:
    """Warns once when the last 60 minutes pass the limit, and again only
    after they have fallen well below it."""

    def __init__(self):
        self.told = False

    def feed(self, used, limit):
        """used, limit: bytes. True if a warning is due now."""
        if not limit or used < HOUR_REARM * limit:
            self.told = False
            return False
        if used < limit or self.told:
            return False
        self.told = True
        return True


# ----- a long high speed ------------------------------------------------------

class SpeedWatch:
    """True once the speed has stayed above the threshold for a minute."""

    def __init__(self):
        self.held = 0.0      # seconds above the threshold
        self.bytes = 0
        self.quiet = 0.0     # seconds until the next warning is allowed

    def feed(self, size, elapsed, mbit):
        """size: bytes of the last step; mbit: the threshold, 0 is off.
        Returns the average Mbit/s of that minute, or None."""
        self.quiet = max(self.quiet - elapsed, 0)
        if (not mbit or elapsed > SPEED_GAP
                or size / elapsed < mbit * 125_000):
            self.held, self.bytes = 0.0, 0
            return None
        self.held += elapsed
        self.bytes += size
        if self.held < SPEED_FOR or self.quiet:
            return None
        average = self.bytes / self.held / 125_000
        self.held, self.bytes, self.quiet = 0.0, 0, SPEED_QUIET
        return average


# ----- when to download something large ---------------------------------------

def hour_averages(store, day=None):
    """(days counted, [average bytes of each hour of a day]); today is not
    over and does not count."""
    day = day or core.today()
    hours = store.data.get("hours", {})
    rows = [hours[d] for d in sorted(hours)
            if d < day and any(hours[d])][-QUIET_DAYS:]
    if not rows:
        return 0, [0] * 24
    return len(rows), [sum(r[h] for r in rows) // len(rows)
                       for h in range(24)]


def windows(averages, size=QUIET_WINDOW):
    """(the quietest, the busiest) stretch of hours as (first hour, bytes);
    a stretch may go over midnight."""
    sums = [(start, sum(averages[(start + i) % 24] for i in range(size)))
            for start in range(24)]
    return (min(sums, key=lambda s: (s[1], s[0])),
            max(sums, key=lambda s: (s[1], -s[0])))


def span(start, size=QUIET_WINDOW):
    return f"{start:02d}:00–{(start + size) % 24:02d}:00"


def quiet_lines(store, day=None):
    count, averages = hour_averages(store, day)
    if count < QUIET_LEAST:
        return [f"Нужно хотя бы {QUIET_LEAST} полных дня с учётом по часам, "
                f"пока есть {count}."]
    (calm, calm_size), (busy, busy_size) = windows(averages)
    lines = [f"По последним дням с учётом: {count}.", "",
             f"Свободнее всего: {span(calm)} (в среднем "
             f"{core.human(calm_size)}).",
             f"Занятее всего: {span(busy)} (в среднем "
             f"{core.human(busy_size)}).", "",
             "Большие загрузки и обновления лучше ставить на свободные часы. "
             "Компьютер в это время должен быть включён: часы, когда он "
             "выключен, тоже выглядят свободными.", "", "Расход по часам:"]
    peak = max(averages) or 1
    lines += [f"{hour:02d}:00  {'█' * round(20 * size / peak):<20}  "
              f"{core.human(size)}" for hour, size in enumerate(averages)]
    return lines


# ----- notes to days ----------------------------------------------------------

def parse_day(text, day=None):
    """"2026-05-01" from "", "сегодня", "вчера", "1.05", "01.05.2026" or the
    ISO form; a date without a year is the latest one not in the future.
    None if not understood or in the future."""
    today = datetime.date.fromisoformat(day or core.today())
    text = (text or "").strip().lower()
    if text in ("", "сегодня"):
        return today.isoformat()
    if text == "вчера":
        return (today - datetime.timedelta(days=1)).isoformat()
    try:
        if "-" in text:
            found = datetime.date.fromisoformat(text)
        else:
            parts = [int(p) for p in text.split(".")]
            if len(parts) == 2:
                # Back to a year that has the date: 29.02 comes every fourth.
                for year in range(today.year, today.year - 9, -1):
                    try:
                        found = datetime.date(year, parts[1], parts[0])
                    except ValueError:
                        continue
                    if found <= today:
                        break
                else:
                    return None
            elif len(parts) == 3:
                year = parts[2] + 2000 if parts[2] < 100 else parts[2]
                found = datetime.date(year, parts[1], parts[0])
            else:
                return None
    except (ValueError, OverflowError):
        return None
    return found.isoformat() if found <= today else None


def set_note(data, date, text):
    """An empty text removes. Only the latest dates are kept."""
    notes = data.setdefault("day_notes", {})
    text = " ".join((text or "").split())[:core.NOTE_LENGTH]
    if text:
        notes[date] = text
        for old in sorted(notes)[:-MAX_NOTES]:
            del notes[old]
    else:
        notes.pop(date, None)
    if not notes:
        del data["day_notes"]


def note_rows(store):
    """[(date, bytes or None if the day is no longer stored, note)], newest
    first."""
    return [(date, sum(store.totals(date)) if date in store.data["days"]
             else None, text)
            for date, text in sorted(store.data.get("day_notes", {}).items(),
                                     reverse=True)]


# ----- a claim for outages ----------------------------------------------------

def month_bounds(back=0, day=None):
    """(first day, first day of the next month) of this calendar month
    (back=0) or an earlier one."""
    date = datetime.date.fromisoformat(day or core.today()).replace(day=1)
    for _ in range(back):
        date = (date - datetime.timedelta(days=1)).replace(day=1)
    length = calendar.monthrange(date.year, date.month)[1]
    return date, date + datetime.timedelta(days=length)


def month_outages(outages, first, after):
    """[(start, end)] in unix time, cut to the month."""
    low, high = (datetime.datetime.combine(d, datetime.time()).timestamp()
                 for d in (first, after))
    return [(max(a, low), min(b, high)) for a, b in outages
            if min(b, high) > max(a, low)]


def _length(seconds):
    minutes = max(round(seconds / 60), 1)
    return (f"{minutes // 60} ч {minutes % 60} мин" if minutes >= 60
            else f"{minutes} мин")


def claim_lines(data, fee, back=0, day=None):
    """A draft of a request to recalculate the fee. None without outages."""
    first, after = month_bounds(back, day)
    found = month_outages(data.get("outages", []), first, after)
    if not found:
        return None
    lost = sum(b - a for a, b in found)
    period = (after - first).days * 86400
    info = data.get("provider", {})
    lines = [f"Провайдеру: {info.get('name', '____________')}",
             f"Договор (лицевой счёт): {info.get('contract', '____________')}",
             "От: ____________", "",
             "Заявление о перерасчёте абонентской платы", "",
             f"За период {first:%d.%m.%Y} – "
             f"{after - datetime.timedelta(days=1):%d.%m.%Y} зафиксированы "
             f"перерывы в доступе к интернету: {len(found)}, общей "
             f"длительностью {_length(lost)}."]
    if fee:
        amount = f"{fee * lost / period:.2f}".replace(".", ",")
        total = f"{fee:.2f}".removesuffix(".00").replace(".", ",")
        lines.append(f"Прошу пересчитать плату за это время: около {amount} ₽ "
                     f"из {total} ₽ за месяц (пропорционально времени без "
                     "связи).")
    else:
        lines.append("Прошу пересчитать абонентскую плату за это время.")
    lines += ["", "Перерывы:"]
    for start, end in found:
        stamp = datetime.datetime.fromtimestamp(start)
        lines.append(f"  {stamp:%d.%m %H:%M}  —  {_length(end - start)}")
    lines += ["", "Дата: ____________    Подпись: ____________"]
    return lines


# ----- the size of a download by its link -------------------------------------

def check_link_text(text):
    """A web address as pasted, ready to request, else None."""
    text = (text or "").strip()
    if not text or any(c.isspace() for c in text):
        return None
    if "://" not in text:
        text = "https://" + text
    try:
        parts = urllib.parse.urlsplit(text)
        parts.port  # raises for a port that is no number
        host = parts.hostname
        if parts.scheme.lower() not in ("http", "https") or not host:
            return None
        host.encode("idna")
    except (ValueError, UnicodeError):
        return None
    # Only ASCII can be sent: a Russian name of a server becomes punycode.
    netloc = parts.netloc
    if not netloc.isascii():
        netloc = netloc.lower().replace(host, host.encode("idna").decode())
    safe = "/?#[]@!$&'()*+,;=:%~"
    try:  # half of a surrogate pair, pasted from a broken page
        return urllib.parse.urlunsplit((
            parts.scheme, netloc, urllib.parse.quote(parts.path, safe=safe),
            urllib.parse.quote(parts.query, safe=safe), ""))
    except UnicodeError:
        return None


class _SameMethod(urllib.request.HTTPRedirectHandler):
    """urllib turns a redirected HEAD into a GET of the whole file, which is
    exactly what must not be downloaded."""

    def redirect_request(self, request, fp, code, message, headers, url):
        following = super().redirect_request(
            request, fp, code, message, headers, url)
        if following is not None:
            method = request.get_method()
            following.get_method = lambda: method
        return following


def link_size(url, opener=urllib.request.build_opener(_SameMethod).open):
    """(bytes of what the link leads to, is it a web page). At most one byte
    of it is asked for. ValueError if the server does not tell."""
    agent = {"User-Agent": f"TrafficGuard/{core.VERSION}",
             "Accept-Encoding": "identity"}
    for headers, method in ((agent, "HEAD"),
                            ({**agent, "Range": "bytes=0-0"}, "GET")):
        request = urllib.request.Request(url, headers=headers, method=method)
        try:
            with opener(request, timeout=10) as reply:
                if method == "GET" and reply.status == 206:
                    total = reply.headers.get(
                        "Content-Range", "").rpartition("/")[2]
                else:
                    total = reply.headers.get("Content-Length", "")
                kind = reply.headers.get("Content-Type", "")
        except urllib.error.HTTPError as error:
            if method == "HEAD":
                continue  # some servers refuse HEAD
            raise ValueError(f"сервер ответил {error.code}") from None
        total = total.strip()
        if total.isascii() and total.isdigit() and int(total) > 0:
            return int(total), kind.startswith("text/html")
    raise ValueError("сервер не сообщает размер файла")
