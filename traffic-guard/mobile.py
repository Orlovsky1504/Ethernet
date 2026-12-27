"""Platform independent logic added in 1.33, mostly for a laptop away from
home: a weak Wi-Fi signal, an open network, the traffic of one network over
the billing period and the table of all networks."""
import datetime

import core
import places

SIGNAL_LOW = 35     # per cent: radar.signal_verdict() calls less "bad"
SIGNAL_GOOD = 45    # above this the next fall is news again
SIGNAL_CHECKS = 2   # weak looks in a row, or one dip would count
SIGNAL_QUIET = 1800  # seconds between two warnings

OPEN = "без пароля"  # as wlan.SECURITY names it


TOLD_KEPT = 50      # networks remembered as already suggested
# The addresses an iPhone and Android give themselves when sharing: Android
# before 11 used the first, a phone on USB the second.
PHONE_GATEWAYS = ("172.20.10.1", "192.168.42.129", "192.168.43.1")


def is_phone(gateway):
    return gateway in PHONE_GATEWAYS


class SignalWatch:
    """Turns single looks at the signal into one warning."""

    def __init__(self):
        self.weak = 0
        self.told = False
        self.last = float("-inf")

    def feed(self, quality, now):
        """quality: 0..100 or None without Wi-Fi. True: time to warn."""
        if quality is None or quality >= SIGNAL_GOOD:
            self.weak, self.told = 0, False
            return False
        if quality >= SIGNAL_LOW:
            self.weak = 0
            return False
        self.weak += 1
        if (self.told or self.weak < SIGNAL_CHECKS
                or now - self.last < SIGNAL_QUIET):
            return False
        self.told, self.last = True, now
        return True


def period_used(data, network, start, day=None):
    """Bytes of one network from the start of the billing period."""
    day = day or core.today()
    return sum(places.used(data, network, date)
               for date in list(data.get("net_usage", {}))
               if start <= date <= day)


def networks_csv(data):
    """All recorded days of all networks, or "" without any."""
    rows = []
    for date, found in sorted(data.get("net_usage", {}).items()):
        datetime.date.fromisoformat(date)  # the keys are cleaned on loading
        for name, (sent, received) in sorted(found.items()):
            name = " ".join(name.split())
            if name.startswith(("=", "+", "-", "@")):
                name = "'" + name  # no spreadsheet formulas
            if ";" in name or '"' in name:
                name = '"' + name.replace('"', '""') + '"'
            rows.append(f"{date};{name};{received};{sent}")
    if not rows:
        return ""
    return "\n".join(["date;network;received_bytes;sent_bytes", *rows]) + "\n"
