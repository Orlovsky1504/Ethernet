"""Watching the connection: is the internet reachable, and since when not."""
import socket

# Public servers by address, so that no name lookup is involved.
TARGETS = (("1.1.1.1", 443), ("8.8.8.8", 443), ("77.88.8.8", 443))
INTERVAL = 5      # seconds between checks
FAILURES = 2      # failed checks in a row that make an outage
GAP = 60          # a longer silence means the PC slept: nothing is known


def online(targets=TARGETS, timeout=2):
    """True if any of the servers accepts a TCP connection."""
    for target in targets:
        try:
            with socket.create_connection(target, timeout):
                return True
        except OSError:
            pass
    return False


class Outages:
    """Turns single check results into outages."""

    def __init__(self):
        self.failures = 0
        self.since = None  # first failed check of the current series
        self.last = None

    @property
    def down(self):
        return self.failures >= FAILURES

    def feed(self, ok, now):
        """None, ("down", start) or ("up", start, end)."""
        finished = None
        if self.last is not None and now - self.last > GAP:
            finished = self.close(self.last)
        self.last = now
        if ok:
            return self.close(now) or finished
        if self.since is None:
            self.since = now
        self.failures += 1
        if self.failures == FAILURES:
            return ("down", self.since)
        return finished

    def close(self, now):
        """End the series; ("up", start, end) if it was an outage."""
        if self.last is not None and now - self.last > GAP:
            now = self.last  # the PC slept: that time is not an outage
        result = ("up", self.since, now) if self.down else None
        self.failures, self.since = 0, None
        return result
