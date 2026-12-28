"""Platform independent logic of the game mode: which programs are games, what
the delay says about the connection, what to pause and the history of the
sessions."""
import collections
import csv
import time

import core

GAMES = {
    "cs2.exe": "Counter-Strike 2",
    "csgo.exe": "CS:GO",
    "dota2.exe": "Dota 2",
    "valorant-win64-shipping.exe": "VALORANT",
    "league of legends.exe": "League of Legends",
    "fortniteclient-win64-shipping.exe": "Fortnite",
    "r5apex.exe": "Apex Legends",
    "r5apex_dx12.exe": "Apex Legends",
    "overwatch.exe": "Overwatch 2",
    "tslgame.exe": "PUBG",
    "rainbowsix.exe": "Rainbow Six Siege",
    "rainbowsix_dx11.exe": "Rainbow Six Siege",
    "escapefromtarkov.exe": "Escape from Tarkov",
    "rocketleague.exe": "Rocket League",
    "gta5.exe": "GTA V",
    "gta5_enhanced.exe": "GTA V",
    "rdr2.exe": "Red Dead Redemption 2",
    "cod.exe": "Call of Duty",
    "bf2042.exe": "Battlefield 2042",
    "destiny2.exe": "Destiny 2",
    "warframe.x64.exe": "Warframe",
    "worldoftanks.exe": "Мир танков / World of Tanks",
    "tanki.exe": "Мир танков",
    "worldofwarships64.exe": "World of Warships",
    "aces.exe": "War Thunder",
    "enlisted.exe": "Enlisted",
    "wow.exe": "World of Warcraft",
    "wowclassic.exe": "World of Warcraft Classic",
    "hearthstone.exe": "Hearthstone",
    "deadbydaylight-win64-shipping.exe": "Dead by Daylight",
    "rustclient.exe": "Rust",
    "arkascended.exe": "ARK: Survival Ascended",
    "eldenring.exe": "Elden Ring",
    "genshinimpact.exe": "Genshin Impact",
    "starrail.exe": "Honkai: Star Rail",
    "zenlesszonezero.exe": "Zenless Zone Zero",
    "marvel-win64-shipping.exe": "Marvel Rivals",
    "project8.exe": "Deadlock",
    "deadlock.exe": "Deadlock",
    "thefinals.exe": "THE FINALS",
    "discovery.exe": "THE FINALS",
    "paladins.exe": "Paladins",
    "robloxplayerbeta.exe": "Roblox",
    "minecraft.windows.exe": "Minecraft",
    "osu!.exe": "osu!",
    "fc25.exe": "EA SPORTS FC 25",
    "fc26.exe": "EA SPORTS FC 26",
    "stalcraft.exe": "STALCRAFT",
    "crossfire.exe": "CrossFire",
    "lostark.exe": "Lost Ark",
    "pathofexile_x64.exe": "Path of Exile",
    "pathofexilesteam.exe": "Path of Exile",
    "helldivers2.exe": "Helldivers 2",
    "cyberpunk2077.exe": "Cyberpunk 2077",
}

# The launcher a game needs while it runs; it is never closed for that game.
LAUNCHER_OF = {
    **dict.fromkeys(("cs2.exe", "csgo.exe", "dota2.exe", "project8.exe",
                     "deadlock.exe"), ("steam.exe",)),
    "valorant-win64-shipping.exe": ("riotclientservices.exe",),
    "league of legends.exe": ("riotclientservices.exe",),
    "fortniteclient-win64-shipping.exe": ("epicgameslauncher.exe",),
    **dict.fromkeys(("overwatch.exe", "wow.exe", "wowclassic.exe",
                     "hearthstone.exe", "cod.exe"),
                    ("battle.net.exe", "steam.exe")),
}

# Voice chat is part of the game: never paused and never slowed.
VOICE = frozenset((
    "discord.exe", "discordptb.exe", "discordcanary.exe", "ts3client_win64.exe",
    "teamspeak.exe", "mumble.exe", "skype.exe", "telegram.exe"))

# (key, text of the switch, on by default)
OPTIONS = (
    ("auto", "Включать сам при запуске игры", False),
    ("pause_background", "Пауза облакам, торрентам и обновляторам", True),
    ("pause_launchers", "Пауза чужим игровым лаунчерам (их загрузкам)", False),
    ("qos", "Приоритет игре и лимит отдачи фону", True),
    ("updates", "Придержать загрузку обновлений Windows", True),
    ("quiet", "Без всплывающих уведомлений и фоновых проверок", True),
    ("overlay", "Оверлей с пингом поверх игры", True),
    ("lag_log", "Записывать лаги в журнал и искать виновника", True),
)
BREAK_MAX = 600          # minutes between reminders to take a break
DAY_MAX = 24 * 60        # minutes of playing a day
KEEP_SESSIONS = 100
MIN_SESSION = 60         # seconds; shorter is a start that did not happen
IDLE = 180               # seconds without the game in front and without traffic
HOLD = 4 * 3600          # length of the pauses; renewed while the game runs
RENEW = 600
UPDATES_BYTES = 64 * 1024
NIGHT = [9 * 60, 60]     # launchers closed 09:00-01:00, open at night

WINDOW = 120             # samples of the live picture
BASE = 30                # samples the usual delay is taken from
CULPRIT = 50 * 1024      # bytes a second that can disturb a game


def settings(data):
    """Every switch with its value."""
    stored = data.get("game_opts", {})
    result = {key: stored.get(key, default) for key, _, default in OPTIONS}
    result["break_min"] = stored.get("break_min", 0)
    result["day_min"] = stored.get("day_min", 0)
    return result


def is_game(name, data):
    if not name or name in data.get("game_excluded", {}):
        return False
    return name in GAMES or name in data.get("game_custom", {})


def title(name, data):
    if not name:
        return "игра не определена"
    return data.get("game_custom", {}).get(name) or GAMES.get(name) or name


def pause_targets(data, game, opts):
    """Programs the game mode closes, before the checks of the window."""
    names = set()
    marks = data.get("auto_rules", {})
    if opts["pause_background"]:
        names |= core.CLOSABLE | {n for n, m in marks.items() if m == "bg"}
    # Which launcher an unknown game needs is not known: none is closed then.
    if opts["pause_launchers"] and game in LAUNCHER_OF:
        names |= ({n for n, kind in core.HINTS.items() if kind == core.GAMES}
                  - set(LAUNCHER_OF[game]))
    names -= {n for n, m in marks.items() if m == "keep"}
    names -= VOICE | core.PROTECTED | set(data.get("game_custom", {}))
    names -= set(GAMES) | {game, (data.get("priority") or {}).get("name")}
    return sorted(n for n in names if n)


def qos(wanted, game, opts):
    """The QoS policies with those of the game added."""
    if not opts["qos"] or not game:
        return wanted
    policies = dict(wanted)
    for name in sorted(core.BACKGROUND - VOICE - {game}):
        # A limit the user or the automatic mode has set stays.
        if policies.get(name, "priority") == "priority":
            policies[name] = "throttle"
    for name in VOICE & set(policies):
        if policies[name] == "throttle":
            del policies[name]
    if policies.get(game, "throttle") == "throttle":
        policies[game] = "priority"
    return tuple(policies.items())


# ----- the delay --------------------------------------------------------
def median(values):
    ordered = sorted(values)
    return ordered[len(ordered) // 2] if ordered else None


class PingStats:
    """Delay, jitter and loss: of the last samples and of the whole session."""

    def __init__(self):
        self.recent = collections.deque(maxlen=WINDOW)  # ms or None
        self.count = self.lost = self.spikes = 0
        self.total = self.jitter_total = 0.0
        self.jitter_count = 0
        self.previous = None

    def add(self, ms):
        """True if this sample is a lag spike."""
        usual = median([m for m in list(self.recent)[-BASE:] if m is not None])
        enough = sum(m is not None for m in self.recent) >= 10
        # usual is None after half a minute without a single answer.
        spike = enough and (ms is None or (
            usual is not None and ms > usual + max(50.0, usual * 0.8)))
        self.recent.append(ms)
        self.count += 1
        self.spikes += spike
        if ms is None:
            self.lost += 1
        else:
            self.total += ms
            if self.previous is not None:
                self.jitter_total += abs(ms - self.previous)
                self.jitter_count += 1
        self.previous = ms
        return spike

    def session(self):
        """(average ms or None, jitter ms, loss %) since the start."""
        answered = self.count - self.lost
        return (self.total / answered if answered else None,
                self.jitter_total / self.jitter_count
                if self.jitter_count else 0.0,
                100.0 * self.lost / self.count if self.count else 0.0)

    def live(self):
        """The same of the last half a minute."""
        last = list(self.recent)[-BASE:]
        good = [m for m in last if m is not None]
        steps = [abs(b - a) for a, b in zip(last, last[1:])
                 if a is not None and b is not None]
        return (sum(good) / len(good) if good else None,
                sum(steps) / len(steps) if steps else 0.0,
                100.0 * (len(last) - len(good)) / len(last) if last else 0.0)


GRADES = "ABCDF"
VERDICTS = {
    "A": "отлично для любых игр", "B": "хорошо", "C": "играть можно",
    "D": "будут заметные задержки", "F": "для сетевых игр не годится"}


def grade(ping, jitter, loss):
    """"A".."F": the worst of the three figures; "F" without an answer."""
    if ping is None:
        return "F"

    def step(value, limits):
        return next((i for i, limit in enumerate(limits) if value <= limit), 4)

    return GRADES[max(step(ping, (40, 70, 110, 170)),
                      step(jitter, (5, 15, 30, 50)),
                      step(loss, (0.5, 1, 2.5, 5)))]


def culprit(speeds, skip):
    """The program that uses the network most besides the game, or ""."""
    found = [(speed, name) for name, speed in speeds.items()
             if name not in skip and name != core.UNKNOWN and speed >= CULPRIT]
    return max(found)[1] if found else ""


def lag_reason(culprits):
    """One sentence about {program or "": spikes}."""
    total = sum(culprits.values())
    if not total:
        return "Скачков пинга не замечено."
    name, count = max(culprits.items(), key=lambda item: (item[1], item[0]))
    if name and count * 3 >= total:
        return (f"Чаще всего в момент лага сеть занимала {name} "
                f"({count} из {total}). Поставьте ей паузу или лимит отдачи.")
    return ("В моменты лагов этот компьютер почти ничего лишнего не качал: "
            "причина, вероятно, в Wi-Fi, у провайдера, на сервере или в "
            "других устройствах дома.")


# ----- sessions ---------------------------------------------------------
def _number(value, high):
    return type(value) in (int, float) and 0 <= value <= high


def valid_session(item):
    return (isinstance(item, dict)
            and _number(item.get("start"), 2 ** 33)
            and _number(item.get("seconds"), 10 ** 7)
            and isinstance(item.get("game"), str)
            and (item.get("ping") is None or _number(item["ping"], 10 ** 6))
            and all(_number(item.get(k), 10 ** 6) for k in ("jitter", "spikes"))
            and _number(item.get("loss"), 100)
            and all(_number(item.get(k), 2 ** 63) for k in ("bytes", "other"))
            and isinstance(item.get("culprits"), dict)
            and all(isinstance(n, str) and _number(c, 10 ** 7)
                    for n, c in item["culprits"].items()))


def session_record(start, seconds, game, stats, own, other, culprits):
    ping, jitter, loss = stats.session()
    return {"start": int(start), "seconds": int(seconds), "game": game or "",
            "ping": None if ping is None else round(ping, 1),
            "jitter": round(jitter, 1), "loss": round(loss, 2),
            "spikes": stats.spikes, "bytes": own, "other": other,
            "culprits": dict(culprits)}


def add_session(data, record):
    if record["seconds"] >= MIN_SESSION:
        sessions = data.setdefault("game_sessions", [])
        sessions.append(record)
        del sessions[:-KEEP_SESSIONS]


def length(seconds):
    minutes = int(seconds) // 60
    return (f"{minutes // 60} ч {minutes % 60} мин" if minutes >= 60
            else f"{minutes} мин")


def played_since(sessions, start):
    """Seconds played since a unix time."""
    return sum(max(s["start"] + s["seconds"] - max(s["start"], start), 0)
               for s in sessions)


def figures(record):
    if record["ping"] is None:
        return "пинг не измерен"
    return (f"пинг {record['ping']:.0f} мс, джиттер {record['jitter']:.0f} мс, "
            f"потери {record['loss']:.1f}%, оценка "
            f"{grade(record['ping'], record['jitter'], record['loss'])}")


def session_lines(record, data, before=()):
    """The report of one session; before: earlier sessions of the data."""
    name = record["game"]
    lines = [f"{title(name, data)} — {length(record['seconds'])}",
             figures(record).capitalize(),
             f"Скачков пинга: {record['spikes']}",
             f"Трафик игры: {core.human(record['bytes'])}, остальных программ: "
             f"{core.human(record['other'])}"]
    if record["seconds"] >= 600 and record["bytes"]:
        lines.append("Час этой игры расходует около "
                     f"{core.human(record['bytes'] * 3600 / record['seconds'])}")
    lines.append(lag_reason(record["culprits"]))
    pings = [s["ping"] for s in before
             if s["game"] == name and s["ping"] is not None][-10:]
    if pings and record["ping"] is not None:
        usual = median(pings)
        change = record["ping"] - usual
        if abs(change) >= 10:
            lines.append(f"Пинг на {abs(change):.0f} мс "
                         f"{'хуже' if change > 0 else 'лучше'} обычного для "
                         f"этой игры ({usual:.0f} мс).")
    return lines


def history_lines(data):
    sessions = data.get("game_sessions", [])
    if not sessions:
        return ["Игровых сессий пока нет. Включите игровой режим и играйте."]
    totals = {}
    for item in sessions:
        total = totals.setdefault(item["game"], [0, 0, 0])
        total[0] += item["seconds"]
        total[1] += item["bytes"]
        total[2] += 1
    lines = ["ПО ИГРАМ"]
    for name, (seconds, size, count) in sorted(
            totals.items(), key=lambda item: -item[1][0]):
        lines.append(f"  {title(name, data)}: {length(seconds)}, сессий "
                     f"{count}, трафик {core.human(size)}")
    lines += ["", "ПОСЛЕДНИЕ СЕССИИ"]
    for item in reversed(sessions[-30:]):
        stamp = time.strftime("%d.%m %H:%M", time.localtime(item["start"]))
        lines.append(f"  {stamp}  {title(item['game'], data)}, "
                     f"{length(item['seconds'])}: {figures(item)}")
    return lines


def export_csv(data, path):
    def safe(text):  # a name must not become a formula of a spreadsheet
        return "'" + text if text[:1] in ("=", "+", "-", "@") else text

    with open(path, "w", encoding="utf-8-sig", errors="replace",
              newline="") as f:
        out = csv.writer(f, delimiter=";")
        out.writerow(["start", "minutes", "game", "ping_ms", "jitter_ms",
                      "loss_percent", "spikes", "game_bytes", "other_bytes"])
        for s in data.get("game_sessions", []):
            out.writerow([
                time.strftime("%Y-%m-%d %H:%M", time.localtime(s["start"])),
                s["seconds"] // 60, safe(s["game"]),
                "" if s["ping"] is None else s["ping"], s["jitter"],
                s["loss"], s["spikes"], s["bytes"], s["other"]])


def readiness_lines(samples, wifi, busy, firewall_off):
    """The check before a game. samples: ms or None; wifi: {guid: details};
    busy: [(program, bytes a second)]."""
    stats = PingStats()
    for ms in samples:
        stats.add(ms)
    ping, jitter, loss = stats.session()
    mark = grade(ping, jitter, loss)
    lines = [f"Оценка связи: {mark} — {VERDICTS[mark]}", ""]
    if ping is None:
        lines.append("Интернет не отвечает. Проверьте подключение.")
    else:
        lines.append(f"Пинг {ping:.0f} мс, джиттер {jitter:.0f} мс, "
                     f"потери {loss:.0f}%")
    advice = []
    for item in (wifi or {}).values():
        lines.append(f"Wi-Fi: {item['ssid']}, {item.get('band') or '?'}, "
                     f"сигнал {item['quality']}%")
        advice.append("Для игр кабель надёжнее Wi-Fi.")
        if str(item.get("band", "")).startswith(("2,4", "2.4")):
            advice.append("Перейдите на сеть 5 ГГц: 2,4 ГГц забита соседями.")
        if item["quality"] < 60:
            advice.append("Слабый сигнал: сядьте ближе к роутеру.")
    if busy:
        lines.append("Сейчас сеть занимают: " + ", ".join(
            f"{name} ({core.human(speed)}/с)" for name, speed in busy[:5]))
        advice.append("Включите игровой режим или «Освободить канал».")
    else:
        lines.append("Программы этого компьютера сеть почти не занимают.")
    if firewall_off:
        advice.append("Брандмауэр выключен: паузы игрового режима не сработают.")
    if loss > 1 or jitter > 15:
        advice.append("Потери и скачки без загрузки: перезагрузите роутер, "
                      "проверьте «Пинг под нагрузкой» и другие устройства.")
    if ping is not None and ping > 100:
        advice.append("Большой пинг: выключите VPN и посмотрите «Пинг по "
                      "регионам», чтобы выбрать ближний сервер.")
    if advice:
        lines += ["", "Что сделать:"] + ["• " + text for text in advice]
    return lines
