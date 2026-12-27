"""Platform independent logic added in 1.29: delay to regions of the world,
how much traffic a trip needs, limits suggested from the history, history
read back from CSV and one file handed to a phone over the home network."""
import csv
import datetime
import http.server
import ipaddress
import math
import os
import secrets
import shutil
import socket
import threading
import time
import urllib.parse

import core

# ----- delay to regions ------------------------------------------------------

REGIONS = (
    ("Европа: Франкфурт", "eu-central-1"),
    ("Европа: Стокгольм", "eu-north-1"),
    ("Европа: Лондон", "eu-west-2"),
    ("Ближний Восток: ОАЭ", "me-central-1"),
    ("Индия: Мумбаи", "ap-south-1"),
    ("Азия: Сингапур", "ap-southeast-1"),
    ("Азия: Гонконг", "ap-east-1"),
    ("Япония: Токио", "ap-northeast-1"),
    ("США: восток", "us-east-1"),
    ("США: запад", "us-west-2"),
    ("Южная Америка: Сан-Паулу", "sa-east-1"),
    ("Австралия: Сидней", "ap-southeast-2"),
)
REGION_HOST = "dynamodb.{}.amazonaws.com"
TRIES = 3


def connect_ms(host, port=443, timeout=2):
    """Milliseconds to open a TCP connection, or None. The name lookup is
    not part of the delay."""
    try:
        family, kind, proto, _, address = socket.getaddrinfo(
            host, port, type=socket.SOCK_STREAM)[0]
        with socket.socket(family, kind, proto) as sock:
            sock.settimeout(timeout)
            start = time.monotonic()
            sock.connect(address)
            return (time.monotonic() - start) * 1000
    except (OSError, UnicodeError):
        return None


def region_delays(probe=connect_ms, regions=REGIONS, tries=TRIES):
    """[(title, best ms or None)] in the order of the list; all at once."""
    found = [None] * len(regions)

    def work(index, code):
        times = []
        for _ in range(tries):
            ms = probe(REGION_HOST.format(code))
            if ms is None:
                break  # it does not answer: no point in waiting again
            times.append(ms)
        found[index] = min(times, default=None)

    workers = [threading.Thread(target=work, args=(i, code), daemon=True)
               for i, (_, code) in enumerate(regions)]
    for worker in workers:
        worker.start()
    deadline = time.monotonic() + 20
    for worker in workers:
        worker.join(max(deadline - time.monotonic(), 0))
    return [(title, ms) for (title, _), ms in zip(regions, found)]


def region_lines(results):
    good = sorted((r for r in results if r[1] is not None), key=lambda r: r[1])
    if not good:
        return ["Ни один регион не ответил. Проверьте подключение."]

    def mark(ms):
        if ms < 60:
            return "отлично для игр"
        if ms < 100:
            return "хорошо"
        if ms < 180:
            return "заметная задержка"
        return "для быстрых игр не годится"

    lines = [f"Ближе всего: {good[0][0]} — {good[0][1]:.0f} мс", ""]
    lines += [f"{ms:5.0f} мс  {title} — {mark(ms)}" for title, ms in good]
    lines += [f"    —     {title} — не ответил"
              for title, ms in results if ms is None]
    lines += ["", "Это время соединения с дата-центрами Amazon в регионе. "
              "У сервера конкретной игры оно может отличаться; с VPN или "
              "прокси измеряется путь через них."]
    return lines


# ----- traffic for a trip ----------------------------------------------------

# (title, MB an hour): typical figures
USES = (
    ("Карты и мессенджеры", 30),
    ("Музыка", 100),
    ("Соцсети", 300),
    ("Видеозвонки", 900),
    ("Видео 480p", 700),
    ("Видео 1080p", 3000),
    ("Онлайн-игры", 80),
)
RESERVE = 1.2
MAX_TRIP_DAYS = 366


def parse_hours(text):
    """Hours a day from "1 2 0 0,5", in the order of USES; else None.
    Uses that are left out at the end are zero."""
    parts = (text or "").replace(";", " ").split()
    if not parts or len(parts) > len(USES):
        return None
    try:
        hours = [float(p.replace(",", ".")) for p in parts]
    except ValueError:
        return None
    if not all(0 <= h <= 24 for h in hours) or not 0 < sum(hours) <= 24:
        return None
    return hours + [0.0] * (len(USES) - len(hours))


def trip_lines(days, hours):
    lines = [f"Дней в поездке: {days}", ""]
    total = 0
    for (title, rate), spent in zip(USES, hours):
        if spent:
            size = rate * spent * days * 1024 * 1024
            total += size
            lines.append(f"  {title}: {spent:g} ч в день — {core.human(size)}")
    gigabytes = math.ceil(total * RESERVE / 1024 ** 3)
    lines += ["", f"Всего около {core.human(total)}.",
              f"С запасом 20% берите пакет от {gigabytes} ГБ.",
              "Обновления программ и облака сюда не входят: в поездке "
              "включите экономный режим."]
    return lines


# ----- limits from the history -----------------------------------------------

SUGGEST_DAYS = 14
SUGGEST_MIN_DAYS = 3
SUGGEST_MIN_MB = 100
SUGGEST_TOP = 8


def _round_mb(mb):
    step = 50 if mb < 1000 else 100 if mb < 5000 else 500
    return int(math.ceil(mb / step) * step)


def suggest_limits(store, day=None):
    """[(program, MB, usual bytes a day)] for programs without a limit.

    The limit is one and a half of the usual active day (the median), so an
    ordinary day passes and an unusual one is noticed. Today is not counted:
    it is not over.
    """
    now = datetime.date.fromisoformat(day or core.today())
    sizes = {}
    for back in range(1, SUGGEST_DAYS + 1):
        date = (now - datetime.timedelta(days=back)).isoformat()
        for name, pair in store.usage(date).items():
            if sum(pair):
                sizes.setdefault(name, []).append(sum(pair))
    found = []
    for name, values in sizes.items():
        if (len(values) < SUGGEST_MIN_DAYS or name == core.UNKNOWN
                or name in core.PROTECTED or name in store.data["limits"]):
            continue
        usual = sorted(values)[len(values) // 2]
        mb = usual / (1024 * 1024)
        if mb >= SUGGEST_MIN_MB:
            found.append((name, min(_round_mb(mb * 1.5), core.MAX_LIMIT_MB),
                          usual))
    found.sort(key=lambda item: (-item[2], item[0]))
    return found[:SUGGEST_TOP]


# ----- history from CSV ------------------------------------------------------

MAX_CSV = 20 * 1024 * 1024  # 62 days of hundreds of programs are far less
HEADINGS = ["date", "program", "received_bytes", "sent_bytes"]


def read_history(path, day=None):
    """({date: {program: [sent, received]}}, number of bad rows) of a file
    written by "Export CSV". ValueError if it is not such a file."""
    if os.path.getsize(path) > MAX_CSV:
        raise ValueError("Файл слишком большой для выгрузки TrafficGuard.")
    day = day or core.today()
    days, bad = {}, 0
    try:
        with open(path, encoding="utf-8-sig", newline="") as f:
            rows = csv.reader(f, delimiter=";")
            if next(rows, None) != HEADINGS:
                raise ValueError("Это не выгрузка истории TrafficGuard (CSV).")
            for row in rows:
                try:
                    date, name, received, sent = row
                    pair = [int(sent), int(received)]
                    if (not core._is_date(date) or date > day
                            or not all(0 <= n < 2 ** 60 for n in pair)):
                        raise ValueError
                except ValueError:
                    bad += 1
                    continue
                if name[:1] == "'" and name[1:2] in ("=", "+", "-", "@"):
                    name = name[1:]  # added by the export against formulas
                name = core.printable(name) or core.NAMELESS
                days.setdefault(date, {})[name] = pair
    except (UnicodeDecodeError, csv.Error):
        raise ValueError("Файл не читается как CSV в UTF-8.") from None
    return days, bad


def merge_history(store, days):
    """Add what is missing; returns the number of records added or raised.

    A record that exists is raised to the larger figures, never added up, so
    that loading one file twice changes nothing.
    """
    archive = store.data.get("archive")
    if archive is None:
        archive = store.data["archive"] = core.month_sums(store.data["days"])
    # Older days than can be kept would be dropped by the next save.
    keep = set(sorted(set(store.data["days"]) | set(days))[-core.KEEP_DAYS:])
    added = 0
    recorded = store.month_recorded()
    for date, apps in days.items():
        if date not in keep:
            continue
        target = store.data["days"].setdefault(date, {})
        for name, pair in apps.items():
            old = target.get(name, [0, 0])
            new = [max(old[0], pair[0]), max(old[1], pair[1])]
            if new != old:
                month = archive.setdefault(date[:7], [0, 0])
                month[0] += new[0] - old[0]
                month[1] += new[1] - old[1]
                target[name] = new
                added += 1
    # The figure of the operator already holds the traffic of these days.
    if store.carry():
        store.data["carry"]["bytes"] -= store.month_recorded() - recorded
    return added


# ----- one file to a phone ---------------------------------------------------

SHARE_SECONDS = 10 * 60


def home_address(address):
    """True for an IPv4 address of a home or office network."""
    try:
        found = ipaddress.IPv4Address(address)
    except ValueError:
        return False
    return (found.is_private and not found.is_loopback
            and not found.is_link_local and not found.is_unspecified)


def local_address():
    """The address of this PC in its network, or None. Nothing is sent: a
    UDP "connect" only chooses the route."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 9))
            address = sock.getsockname()[0]
    except OSError:
        return None
    return address if home_address(address) else None


class FileShare:
    """Serves exactly one file under a random address until stopped or until
    the time is up. Only the given address of this PC listens."""

    def __init__(self, path, address, seconds=SHARE_SECONDS):
        size = os.path.getsize(path)
        name = os.path.basename(path)
        token = "/" + secrets.token_urlsafe(12)
        self.downloads = 0
        share = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = 30  # a silent client must not stay for ever

            def log_message(self, *args):
                pass  # a windowed program has no console

            def do_GET(self):
                if not secrets.compare_digest(
                        self.path.encode("utf-8", "replace"), token.encode()):
                    self.send_error(404)
                    return
                try:
                    with open(path, "rb") as f:
                        self.send_response(200)
                        self.send_header("Content-Type",
                                         "application/octet-stream")
                        self.send_header("Content-Length", str(size))
                        self.send_header(
                            "Content-Disposition",
                            "attachment; filename*=UTF-8''"
                            + urllib.parse.quote(name, safe="",
                                                 errors="replace"))
                        self.end_headers()
                        shutil.copyfileobj(f, self.wfile, 256 * 1024)
                    share.downloads += 1
                except OSError:
                    pass  # the phone went away or the file is gone

        self.server = http.server.ThreadingHTTPServer((address, 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://{address}:{self.server.server_address[1]}{token}"
        self._lock = threading.Lock()
        self.open = True
        threading.Thread(target=self.server.serve_forever, args=(0.1,),
                         daemon=True).start()
        self._timer = threading.Timer(seconds, self.stop)
        self._timer.daemon = True
        self._timer.start()

    def stop(self):
        with self._lock:
            if not self.open:
                return
            self.open = False
        self._timer.cancel()
        self.server.shutdown()
        self.server.server_close()
