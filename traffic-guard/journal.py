"""Platform independent logic added in 1.10: the event journal, the watch for a
finished download, traffic by day of the week and the check of a program file."""
import datetime
import hashlib

import core

BUSY = 100 * 1024      # bytes a second: something is being downloaded
QUIET = 20 * 1024      # below this the download no longer goes on
BUSY_FOR = 5           # seconds of traffic before it counts as a download
QUIET_FOR = 30         # seconds of silence before it counts as finished
SLEPT = 60             # a longer step means the PC slept: nothing is known
WEEKDAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")


def add_event(data, when, text):
    """Append [unix time, one line of text]; only the newest are kept."""
    events = data.setdefault("events", [])
    events.append([int(when), " ".join(text.split())[:core.EVENT_LENGTH]])
    del events[:-core.KEEP_EVENTS]


def event_lines(events):
    """Readable lines, the newest first."""
    return [datetime.datetime.fromtimestamp(when).strftime("%d.%m %H:%M") + "  "
            + text for when, text in reversed(events)]


class DownloadWatch:
    """Tells when a program that was downloading has become quiet."""

    def __init__(self):
        self.busy = 0.0      # seconds of download seen so far
        self.quiet = 0.0     # seconds of silence after it
        self.total = 0       # bytes received since the watch began

    @property
    def started(self):
        return self.busy >= BUSY_FOR

    def feed(self, received, elapsed):
        """Bytes received during the last step. True once: it has finished."""
        if elapsed > SLEPT:
            self.quiet = 0.0
            return False
        self.total += received
        speed = received / elapsed
        if speed >= BUSY:
            self.busy += elapsed
        elif not self.started:
            self.busy = 0.0      # short bursts are not a download
        if not self.started or speed >= QUIET:
            self.quiet = 0.0
            return False
        self.quiet += elapsed
        return self.quiet >= QUIET_FOR


def weekday_averages(store, day=None):
    """[(weekday, average bytes, days counted)] from Monday to Sunday.

    Only finished days with a record count: today is not over yet, and a day
    without a record says nothing about the traffic of that day.
    """
    day = day or core.today()
    sums, counts = [0] * 7, [0] * 7
    for date in store.data["days"]:
        if date < day:
            number = datetime.date.fromisoformat(date).weekday()
            sums[number] += sum(store.totals(date))
            counts[number] += 1
    return [(name, sums[i] // counts[i] if counts[i] else 0, counts[i])
            for i, name in enumerate(WEEKDAYS)]


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        for piece in iter(lambda: f.read(1 << 20), b""):
            digest.update(piece)
    return digest.hexdigest()


def virustotal_url(sha256):
    """The report of a file by its hash; the file itself is not sent."""
    return "https://www.virustotal.com/gui/file/" + sha256
