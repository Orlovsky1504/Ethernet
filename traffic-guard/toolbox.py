"""Platform independent logic added in 1.17: upload caps, profiles of
settings, quiet hours, availability of services, delay under load, devices of
the local network and what the rest of a limit is enough for."""
import re
import threading
import time

import core
import tools

MIN_CAP, MAX_CAP = 8, 10_000_000  # KB/s of one program
PROFILE_NAME = 40
PROFILE_LIMIT = 20
# What a profile remembers: rules and modes, not notes or the tariff.
PROFILE_RULES = ("limits", "total_limit", "schedules", "schedule_days",
                 "auto_rules", "upload_caps")
PROFILE_MODES = ("saver", "quiet", "auto_limit", "auto_day_limit")

SERVICES = (
    ("Яндекс", "ya.ru"), ("Google", "google.com"),
    ("YouTube", "www.youtube.com"), ("ВКонтакте", "vk.com"),
    ("Telegram", "web.telegram.org"), ("Discord", "discord.com"),
    ("Steam", "store.steampowered.com"), ("GitHub", "github.com"),
    ("Cloudflare", "cloudflare.com"), ("Microsoft", "www.microsoft.com"),
)

# Typical use in MB an hour; real figures depend on the service and settings.
ACTIVITIES = (
    ("Игра по сети", 100), ("Музыка", 150), ("Видео 480p", 700),
    ("Видеозвонок", 1200), ("Видео 720p", 1500), ("Видео 1080p", 3000),
    ("Видео 4K", 7000),
)


# ----- upload caps ----------------------------------------------------------

def parse_cap(text):
    """KB/s from "500", "2 МБ" or "300 КБ/с"; 0 removes, None if unclear."""
    compact = "".join((text or "").split()).lower().replace(",", ".")
    match = re.fullmatch(r"(\d+(?:\.\d+)?)(кб|мб|kb|mb|к|м|k|m)?(/с|/s)?",
                         compact)
    if not match:
        return None
    value = float(match[1]) * (1024 if (match[2] or "")[:1] in ("м", "m") else 1)
    if value == 0:
        return 0
    return round(value) if MIN_CAP <= value <= MAX_CAP else None


def cap_bits(kb):
    return kb * 1024 * 8


def merge_caps(wanted, caps):
    """QoS policies with the user's caps added: one policy for a program.

    The priority program keeps its mark; a stricter limit of an automatic mode
    stays stricter.
    """
    if not caps:
        return wanted
    result = dict(wanted)
    for name, kb in sorted(caps.items()):
        if name in core.PROTECTED or name == core.UNKNOWN:
            continue
        kind, bits = result.get(name), cap_bits(kb)
        if kind == "priority":
            continue
        if kind == "throttle":
            bits = min(bits, 1_000_000)
        elif kind is not None:
            bits = min(bits, int(kind))
        result[name] = bits
    return tuple(result.items())


# ----- profiles --------------------------------------------------------------

def make_profile(data):
    """The current rules and modes as a profile."""
    profile = {"limits": {n: dict(r) for n, r in data["limits"].items()}}
    for key in PROFILE_RULES[1:]:
        if data.get(key):
            value = data[key]
            profile[key] = ({n: list(v) if isinstance(v, list) else v
                             for n, v in value.items()}
                            if isinstance(value, dict) else value)
    for key in PROFILE_MODES:
        profile[key] = bool(data.get(key))
    return profile


def with_profile(data, profile):
    """Settings for App.apply_settings(): everything that a profile does not
    cover stays as it is now."""
    settings = {k: data[k] for k in tools.BACKUP_KEYS if k in data}
    for key in PROFILE_RULES:
        settings.pop(key, None)
        if key in profile:
            settings[key] = profile[key]
    settings["upload_caps"] = dict(profile.get("upload_caps", {}))
    for key in ("saver", "quiet"):
        settings[key] = profile.get(key, False)
    # A profile with a daily limit of its own must not be overwritten a second
    # later by the limit that follows the tariff.
    if "total_limit" in profile or "auto_day_limit" in profile:
        settings["auto_day_limit"] = profile.get("auto_day_limit", False)
    return settings


# ----- availability of services ----------------------------------------------

def check_services(latency, services=SERVICES):
    """[(title, ms or None)], all asked at once.

    latency: auto.latency, a TCP connection to port 443.
    """
    found = [None] * len(services)

    def ask(index, host):
        try:
            found[index] = latency(((host, 443),), 3)
        except (OSError, ValueError, OverflowError):
            pass

    workers = [threading.Thread(target=ask, args=(i, host), daemon=True)
               for i, (_, host) in enumerate(services)]
    for worker in workers:
        worker.start()
    end = time.monotonic() + 15
    for worker in workers:
        worker.join(max(end - time.monotonic(), 0))
    return [(title, ms) for (title, _), ms in zip(services, found)]


def service_lines(results):
    lines = [f"  {title}: " + ("не отвечает" if ms is None else f"{ms:.0f} мс")
             for title, ms in results]
    silent = [title for title, ms in results if ms is None]
    if not silent:
        lines.append("Все сервисы отвечают.")
    elif len(silent) == len(results):
        lines.append("Не отвечает никто: похоже, нет интернета. Попробуйте "
                     "«Почему нет интернета?».")
    else:
        lines.append("Не отвечают: " + ", ".join(silent) + ". Интернет есть — "
                     "дело в самом сервисе или в доступе к нему.")
    return lines


# ----- delay under load --------------------------------------------------------

def median(values):
    good = sorted(v for v in values if v is not None)
    if not good:
        return None
    middle = len(good) // 2
    return good[middle] if len(good) % 2 else (good[middle - 1] + good[middle]) / 2


def under_load(latency, measure, pause=0.4, idle_checks=6):
    """(idle ms, ms during a download, result of the speed test).

    A router with too large queues makes games and calls lag while something
    is downloading, although the idle ping looks fine.
    """
    idle = []
    for _ in range(idle_checks):
        idle.append(latency())
        time.sleep(pause)
    stop, loaded = threading.Event(), []

    def watch():
        stop.wait(2)  # the download has to fill the channel first
        while not stop.is_set():
            loaded.append(latency())
            stop.wait(pause)

    worker = threading.Thread(target=watch, daemon=True)
    worker.start()
    try:
        result = measure()
    finally:
        stop.set()
        worker.join(10)
    return median(idle), median(loaded), result


def load_verdict(idle, loaded):
    if idle is None or loaded is None:
        return "Задержку измерить не удалось."
    added = max(loaded - idle, 0)
    text = (f"Задержка в покое {idle:.0f} мс, при загрузке {loaded:.0f} мс "
            f"(+{added:.0f} мс). ")
    if added < 30:
        return text + "Отлично: загрузки не мешают играм и звонкам."
    if added < 100:
        return text + "Нормально: в быстрых играх загрузки будут заметны."
    return text + ("Плохо: пока что-то качается, будут лаги. Помогает «★ Отдать "
                   "приоритет», авто-распределение или QoS (SQM) на роутере.")


# ----- devices of the local network ----------------------------------------

ARP_LINE = re.compile(
    r"^\s*(\d{1,3}(?:\.\d{1,3}){3})\s+([0-9a-fA-F]{2}(?:-[0-9a-fA-F]{2}){5})\s")
MAC = re.compile(r"[0-9a-f]{2}(?:-[0-9a-f]{2}){5}")


def parse_arp(text, prefix=""):
    """[(address, mac)] of real devices from "arp -a", by address.

    Only data lines are read, the headings are translated by Windows. Group
    and broadcast addresses are left out. prefix: "192.168.1." keeps one
    network only.
    """
    found = {}
    for line in text.splitlines():
        match = ARP_LINE.match(line)
        if not match:
            continue
        address, mac = match[1], match[2].lower()
        if (int(mac[:2], 16) & 1 or mac == "00-00-00-00-00-00"
                or not address.startswith(prefix)):
            continue
        found[address] = mac
    return sorted(found.items(),
                  key=lambda item: tuple(map(int, item[0].split("."))))


def without_echoes(rows, gateway):
    """Some routers and virtual networks answer for addresses that are not
    there: those carry the MAC of the router itself and are left out."""
    router = dict(rows).get(gateway)
    return [(address, mac) for address, mac in rows
            if mac != router or address == gateway]


def neighbours(address):
    """The other addresses of the same /24 network."""
    prefix = address.rsplit(".", 1)[0] + "."
    return [prefix + str(i) for i in range(1, 255) if prefix + str(i) != address]


def sweep(addresses, probe, workers=64):
    """Ask every address once, so that Windows learns who is there."""
    queue, lock = list(addresses), threading.Lock()

    def work():
        while True:
            with lock:
                if not queue:
                    return
                address = queue.pop()
            try:
                probe(address)
            except OSError:
                pass

    threads = [threading.Thread(target=work, daemon=True)
               for _ in range(workers)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)


# ----- the rest of a limit -----------------------------------------------------

def lasts_for(size):
    """Lines: how long each activity fits into this many bytes."""
    lines = []
    for title, mb in ACTIVITIES:
        minutes = int(size / (mb * 1024 * 1024) * 60)
        if minutes >= 48 * 60:
            text = f"{minutes // (24 * 60)} сут. непрерывно"
        elif minutes >= 60:
            text = f"{minutes // 60} ч {minutes % 60} мин"
        else:
            text = f"{minutes} мин"
        lines.append(f"{title} (≈{mb} МБ/ч): {text}")
    return lines
