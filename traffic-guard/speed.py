"""Download speed test over several parallel connections."""
import threading
import time
import urllib.request

import core

# Tried in this order: some providers slow down or block one or another.
SERVERS = (
    ("Selectel", "https://speedtest.selectel.ru/100MB"),
    ("Cloudflare", "https://speed.cloudflare.com/__down?bytes=25000000"),
    ("OVH", "https://proof.ovh.net/files/100Mb.dat"),
)
THREADS = 8
SECONDS = 10
WARMUP = 2            # connections are still speeding up; not measured
MAX_BYTES = 1536 * 1024 * 1024  # never spend more than this on one test
RETRIES = 3           # failures in a row before a connection gives up


def _download(url, stop, add):
    failures = 0
    headers = {"User-Agent": f"TrafficGuard/{core.VERSION}",
               "Cache-Control": "no-cache"}
    while not stop.is_set() and failures < RETRIES:
        try:
            # A new object each time: urllib changes it when there is a proxy.
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=5) as reply:
                while not stop.is_set():
                    chunk = reply.read1(65536)
                    if not chunk:
                        break
                    failures = 0
                    add(len(chunk))
        except Exception:  # any network or protocol error: try again
            failures += 1
            stop.wait(0.2)


def _run(url, threads, seconds, warmup, max_bytes):
    """(bytes per second or None, bytes downloaded) from one server."""
    stop, lock = threading.Event(), threading.Lock()
    total = [0, 0.0]  # bytes, time of the last one

    def add(count):
        with lock:
            total[0] += count
            total[1] = time.monotonic()
            if total[0] >= max_bytes:
                stop.set()

    start = time.monotonic()
    workers = [threading.Thread(target=_download, args=(url, stop, add),
                                daemon=True) for _ in range(threads)]
    for worker in workers:
        worker.start()
    mark = None  # (time, bytes) at the end of the warm-up
    while not stop.is_set() and any(w.is_alive() for w in workers):
        time.sleep(0.05)
        now = time.monotonic()
        if mark is None and now - start >= warmup:
            with lock:
                mark = now, total[0]
            if not mark[1]:
                break  # nothing at all arrived: try the next server
        if now - start >= seconds:
            break
    stop.set()
    with lock:
        received, last = total
    if not received:
        return None, 0
    # Up to the last byte: idle time after the connections ended is not speed.
    if mark and last - mark[0] >= 0.5:
        return (received - mark[1]) / (last - mark[0]), received
    return received / max(last - start, 0.001), received


def measure(servers=SERVERS, threads=THREADS, seconds=SECONDS, warmup=WARMUP,
            max_bytes=MAX_BYTES):
    """{"server", "mbit", "bytes"} from the first server that answers."""
    for name, url in servers:
        rate, received = _run(url, threads, seconds, warmup, max_bytes)
        # Less than this is an error page, not a measurement.
        if rate is not None and received >= 256 * 1024:
            return {"server": name, "mbit": rate * 8 / 1_000_000,
                    "bytes": received}
    raise OSError("Ни один сервер теста скорости не ответил. Проверьте подключение.")
