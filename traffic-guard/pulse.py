"""Platform independent logic added in 1.40: the traffic of the last hour,
minute by minute, and the size from which a download counts as large.

The minutes live in memory only: after a restart the hour starts empty.
"""
import collections

import core

KEPT = 60                  # minutes remembered
DOWNLOAD_MB = 1024         # a large download, unless the user chose a size
PERIODS = ((5, "5 минут"), (15, "15 минут"), (KEPT, "Час"))


class Recent:
    """{program: [sent, received]} of each of the last KEPT minutes."""

    def __init__(self):
        self.minutes = collections.deque()  # (minute number, {name: [s, r]})
        self.since = None  # when the watching began

    def add(self, flows, now):
        """flows: {name: (sent, received)}; now: seconds of any clock that
        does not jump."""
        if self.since is None:
            self.since = now - 1  # the first count covers a second
        minute = int(now // 60)
        while self.minutes and not 0 <= minute - self.minutes[0][0] < KEPT:
            self.minutes.popleft()
        if not any(sent or received for sent, received in flows.values()):
            return
        if not self.minutes or self.minutes[-1][0] != minute:
            self.minutes.append((minute, {}))
        found = self.minutes[-1][1]
        for name, (sent, received) in flows.items():
            if sent or received:
                item = found.setdefault(name, [0, 0])
                item[0] += sent
                item[1] += received

    def seconds(self, count, now):
        """How much of the last minutes was really watched: shortly after the
        start an average over the whole period would be far too small."""
        watched = count * 60 if self.since is None else now - self.since
        return max(min(watched, count * 60), 1)

    def forget(self, name=None):
        """Drop one program, or everything: its statistics were removed."""
        for _, apps in self.minutes:
            if name is None:
                apps.clear()
            else:
                apps.pop(name, None)
        while self.minutes and not any(apps for _, apps in self.minutes):
            self.minutes.popleft()

    def _last(self, count, now):
        newest = int(now // 60)
        return [(minute, apps) for minute, apps in self.minutes
                if 0 <= newest - minute < count]

    def rows(self, count, now):
        """[(name, sent, received)] of the last minutes, the largest first."""
        sums = {}
        for _, apps in self._last(count, now):
            for name, (sent, received) in apps.items():
                item = sums.setdefault(name, [0, 0])
                item[0] += sent
                item[1] += received
        return sorted(((n, s, r) for n, (s, r) in sums.items()),
                      key=lambda row: (-(row[1] + row[2]), row[0]))

    def series(self, count, now, name=None):
        """Bytes of each of the last minutes, oldest first; of one program or
        of all of them."""
        result = [0] * count
        newest = int(now // 60)
        for minute, apps in self._last(count, now):
            pairs = apps.values() if name is None else [apps.get(name, (0, 0))]
            result[count - 1 - (newest - minute)] = sum(map(sum, pairs))
        return result


def lines(rows, title):
    """The table as text, for the clipboard."""
    total = sum(sent + received for _, sent, received in rows)
    result = [f"Трафик за {title}: {core.human(total)}", ""]
    result += [f"{core.human(sent + received):>10}  {name}  (скачано "
               f"{core.human(received)}, отдано {core.human(sent)})"
               for name, sent, received in rows]
    return result


def hour_line(recent, now):
    """One line for the overview, or None if the hour was silent."""
    rows = recent.rows(KEPT, now)
    if not rows:
        return None
    total = sum(sent + received for _, sent, received in rows)
    name, sent, received = rows[0]
    return (f"За последний час: {core.human(total)}, больше всех {name} "
            f"({core.human(sent + received)}).")
