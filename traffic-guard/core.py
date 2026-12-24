"""Platform independent logic: statistics, limits, hints, route scoring."""
import csv
import datetime
import json
import os

VERSION = "1.1.0"
MAX_MTU = 1500  # the largest value find_mtu() can measure
TOTAL = "*total*"  # key of the overall limit in "alerted"; no file has "*"

PROTECTED = {
    "system", "svchost.exe", "lsass.exe", "services.exe", "wininit.exe",
    "winlogon.exe", "csrss.exe", "smss.exe", "explorer.exe",
}

HINTS = {
    "onedrive.exe": "Облачная синхронизация",
    "dropbox.exe": "Облачная синхронизация",
    "googledrivefs.exe": "Облачная синхронизация",
    "yandexdisk2.exe": "Облачная синхронизация",
    "steam.exe": "Игры: обновления в фоне",
    "epicgameslauncher.exe": "Игры: обновления в фоне",
    "battle.net.exe": "Игры: обновления в фоне",
    "qbittorrent.exe": "Торрент: раздаёт другим",
    "utorrent.exe": "Торрент: раздаёт другим",
    "googleupdate.exe": "Служба обновления",
    "updater.exe": "Служба обновления",
    "microsoftedgeupdate.exe": "Служба обновления",
    "adobearm.exe": "Служба обновления",
    "ccxprocess.exe": "Фоновый процесс Adobe",
    "phoneexperiencehost.exe": "Связь с телефоном",
    "widgets.exe": "Виджеты Windows",
    "svchost.exe": "Службы Windows (обновления и др.)",
}


def human(n):
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if n < 1024 or unit == "ГБ":
            return f"{n:.0f} {unit}" if unit == "Б" else f"{n:.1f} {unit}"
        n /= 1024


def today():
    return datetime.date.today().isoformat()


class Store:
    """Daily totals, limits and blocked programs kept in one JSON file."""

    def __init__(self, path):
        self.path = path
        self.data = {"days": {}, "limits": {}, "blocked": {}, "alerted": {}}
        self.damaged_copy = None
        try:
            with open(path, encoding="utf-8") as f:
                loaded = json.load(f)
            if not isinstance(loaded, dict) or any(
                    not isinstance(loaded.get(k, {}), dict) for k in self.data):
                raise ValueError("unexpected state layout")
            self.data.update(loaded)
            # Optional sections: a wrong type here used to break every tick.
            for key in ("paths", "auto_blocked", "metrics", "mtu"):
                if not isinstance(self.data.get(key, {}), dict):
                    del self.data[key]
            if any(not isinstance(r, dict) or not isinstance(r.get("mb"), int)
                   for r in self.data["limits"].values()):
                self.data["limits"] = {}
                raise ValueError("unexpected limit layout")
        except FileNotFoundError:
            pass
        except ValueError:
            # Keep the damaged file: it may list programs that are blocked.
            self.data = {"days": {}, "limits": {}, "blocked": {}, "alerted": {}}
            stamp, number = f"{path}.damaged-{today()}", 1
            self.damaged_copy = stamp
            while os.path.exists(self.damaged_copy):  # keep earlier copies
                number += 1
                self.damaged_copy = f"{stamp}-{number}"
            os.replace(path, self.damaged_copy)

    def add(self, name, sent, received, day=None):
        apps = self.data["days"].setdefault(day or today(), {})
        item = apps.setdefault(name, [0, 0])
        item[0] += sent
        item[1] += received

    def usage(self, day=None):
        return self.data["days"].get(day or today(), {})

    def names(self, day=None):
        """Apps to list: active today, blocked, or having a limit."""
        return (set(self.usage(day)) | set(self.data["blocked"])
                | set(self.data["limits"]))

    def limit_reached(self, name, day=None):
        rule = self.data["limits"].get(name)
        total = sum(self.usage(day).get(name, [0, 0]))
        return bool(rule) and total >= rule["mb"] * 1024 * 1024

    def exceeded(self, day=None):
        """Apps that newly crossed their daily limit.

        Reported once a day, also across restarts, so that a program the user
        has unblocked by hand is not blocked again.
        """
        day = day or today()
        result = []
        for name, rule in self.data["limits"].items():
            if self.limit_reached(name, day) and self.data["alerted"].get(name) != day:
                self.data["alerted"][name] = day
                result.append((name, rule))
        return result

    def set_limit(self, name, mb, auto_block):
        self.data["alerted"].pop(name, None)
        if mb > 0:
            self.data["limits"][name] = {"mb": mb, "block": auto_block}
        else:
            self.data["limits"].pop(name, None)

    def totals(self, day=None):
        """(sent, received) of all programs for one day."""
        apps = self.usage(day).values()
        return sum(a[0] for a in apps), sum(a[1] for a in apps)

    def history(self, count=30, day=None):
        """[(date, sent, received)] for the last calendar days, oldest first."""
        last = datetime.date.fromisoformat(day or today())
        dates = [(last - datetime.timedelta(days=i)).isoformat()
                 for i in range(count - 1, -1, -1)]
        return [(d, *self.totals(d)) for d in dates]

    def top_apps(self, count=30, limit=10, day=None):
        """[(name, bytes)] with the most traffic over the last days."""
        sums = {}
        for date, _, _ in self.history(count, day):
            for name, (sent, received) in self.usage(date).items():
                sums[name] = sums.get(name, 0) + sent + received
        return sorted(sums.items(), key=lambda item: (-item[1], item[0]))[:limit]

    def set_total_limit(self, mb):
        self.data["alerted"].pop(TOTAL, None)
        if mb > 0:
            self.data["total_limit"] = mb
        else:
            self.data.pop("total_limit", None)

    def total_exceeded(self, day=None):
        """The overall limit in MB if it was newly crossed today, else None."""
        day = day or today()
        mb = self.data.get("total_limit")
        if (not mb or sum(self.totals(day)) < mb * 1024 * 1024
                or self.data["alerted"].get(TOTAL) == day):
            return None
        self.data["alerted"][TOTAL] = day
        return mb

    def export_csv(self, path):
        """Write the stored history; the BOM lets Excel detect UTF-8."""
        with open(path, "w", encoding="utf-8-sig", newline="") as f:
            writer = csv.writer(f, delimiter=";")
            writer.writerow(["date", "program", "received_bytes", "sent_bytes"])
            for day, apps in sorted(self.data["days"].items()):
                for name, (sent, received) in sorted(apps.items()):
                    if name.startswith(("=", "+", "-", "@")):
                        name = "'" + name  # no spreadsheet formulas
                    writer.writerow([day, name, received, sent])

    def save(self):
        days = self.data["days"]
        for old in sorted(days)[:-30]:
            del days[old]
        os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        with open(self.path + ".tmp", "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False)
        os.replace(self.path + ".tmp", self.path)


def score(series, sent):
    """Lower is better. series: successful round trips in ms, per target.

    Jitter is measured inside each target's series: different servers have
    different distances, which is not instability. A flat list is one series.
    """
    if series and not isinstance(series[0], (list, tuple)):
        series = [series]
    times = [t for one in series for t in one]
    if not times:
        return None
    avg = sum(times) / len(times)
    steps = [abs(a - b) for one in series for a, b in zip(one, one[1:])]
    jitter = sum(steps) / max(len(steps), 1)
    loss = 100 * (sent - len(times)) / sent
    return {"avg": avg, "jitter": jitter, "loss": loss,
            "score": avg + 2 * jitter + 20 * loss}


def best_route(results, current):
    """Pick a new adapter only if it beats the current one by 15% or more.

    results: {index: score dict or None}; current: index in use now.
    """
    alive = {k: v["score"] for k, v in results.items() if v}
    if not alive:
        return None
    best = min(alive, key=alive.get)
    if best == current:
        return None
    if current in alive and alive[best] > alive[current] * 0.85:
        return None
    return best


def find_mtu(fits, low=1200, high=1472):
    """Binary search the largest unfragmented ICMP payload; returns MTU."""
    if not fits(low):
        return None
    while low < high:
        middle = (low + high + 1) // 2
        if fits(middle):
            low = middle
        else:
            high = middle - 1
    return low + 28
