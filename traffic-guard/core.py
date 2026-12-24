"""Platform independent logic: statistics, limits, hints, route scoring."""
import csv
import datetime
import json
import os

VERSION = "1.0.0"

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
        except FileNotFoundError:
            pass
        except ValueError:
            # Keep the damaged file: it may list programs that are blocked.
            self.damaged_copy = f"{path}.damaged-{today()}"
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


def score(times, sent):
    """Lower is better. times: successful round trips in ms."""
    if not times:
        return None
    avg = sum(times) / len(times)
    jitter = (sum(abs(a - b) for a, b in zip(times, times[1:])) /
              max(len(times) - 1, 1))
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
