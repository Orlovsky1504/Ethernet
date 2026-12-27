"""Platform independent logic added in 1.31: a warning about a slow connection,
traffic while nobody is at the computer and the service ports of the router.
"""
import collections
import socket
import threading
import time

import core

# ----- a slow connection ------------------------------------------------------

LAG_DEFAULT = 150        # ms
LAG_MIN, LAG_MAX = 20, 2000
LAG_WINDOW = 4           # checks looked at
LAG_BAD = 3              # so many of them slow or lost: the connection is bad


class LagWatch:
    """Turns single delays into "it became bad" and "it is good again"."""

    def __init__(self):
        self.recent = collections.deque(maxlen=LAG_WINDOW)  # True: slow
        self.bad = False

    def reset(self):
        self.recent.clear()
        self.bad = False

    def feed(self, ms, limit):
        """ms: None if nothing answered. Returns "bad", "good" or None."""
        self.recent.append(ms is None or ms > limit)
        if not self.bad and sum(self.recent) >= LAG_BAD:
            self.bad = True
            return "bad"
        # All of the window: one good answer between bad ones is no recovery.
        if (self.bad and len(self.recent) == LAG_WINDOW
                and not any(self.recent)):
            self.bad = False
            return "good"
        return None


# ----- traffic while nobody is there ------------------------------------------

AWAY_AFTER = 10 * 60     # seconds without a key or the mouse
AWAY_DEFAULT = 200       # MB


class Away:
    """Counts the traffic of one absence; reports it once."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.programs = {}
        self.reported = False

    def feed(self, idle, flows, limit):
        """idle: seconds without input; flows: {name: (sent, received)};
        limit: bytes. (bytes, largest program) once per absence, else None."""
        if idle < AWAY_AFTER:
            self.reset()
            return None
        for name, (sent, received) in flows.items():
            self.programs[name] = self.programs.get(name, 0) + sent + received
        total = sum(self.programs.values())
        if self.reported or not total or total < limit:
            return None
        self.reported = True
        return total, max(self.programs, key=self.programs.get)


# ----- service ports of the router --------------------------------------------

# port: (what it is, is it a reason to worry)
ROUTER_PORTS = {
    21: ("FTP: передача файлов без шифрования", True),
    22: ("SSH: удалённое управление", False),
    23: ("Telnet: управление без шифрования", True),
    80: ("веб-страница настроек", False),
    443: ("веб-страница настроек (HTTPS)", False),
    445: ("общий доступ к файлам (USB-диск в роутере)", False),
    5555: ("отладка Android (ADB): обычно признак заражения", True),
    7547: ("удалённое управление провайдером (TR-069)", False),
    8080: ("вторая веб-страница настроек", False),
}


def port_open(host, port, timeout=1.5):
    try:
        with socket.create_connection((host, port), timeout):
            return True
    except (OSError, UnicodeError):
        return False


def scan_ports(host, probe=port_open, ports=ROUTER_PORTS):
    """The ports of the list that accept a connection; all are tried at once."""
    found = set()

    def work(port):
        if probe(host, port):
            found.add(port)

    workers = [threading.Thread(target=work, args=(p,), daemon=True)
               for p in ports]
    for worker in workers:
        worker.start()
    deadline = time.monotonic() + 10
    for worker in workers:
        worker.join(max(deadline - time.monotonic(), 0))
    return sorted(found.copy())


def router_lines(gateway, found):
    lines = [f"Роутер {core.printable(gateway)}: проверено портов "
             f"{len(ROUTER_PORTS)}, открыто {len(found)}."]
    for port in found:
        title, risky = ROUTER_PORTS[port]
        lines.append(f"  {'⚠' if risky else '•'} {port:>5}  {title}")
    if any(ROUTER_PORTS[port][1] for port in found):
        lines.append("Отмеченное ⚠ лучше выключить в настройках роутера, "
                     "сменить пароль администратора и обновить прошивку.")
    else:
        lines.append("Опасных служб из списка в домашней сети не видно.")
    lines.append("Проверка идёт из вашей сети: что видно из интернета, она не "
                 "показывает.")
    return lines
