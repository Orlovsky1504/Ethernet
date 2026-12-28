"""End-to-end checks on real Windows. Run as administrator.

It adds and removes a firewall rule and changes the update sharing policy
(then restores it), so it is meant for CI or a test machine.
"""
import ctypes as C
import datetime
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import tkinter as tk
import urllib.request

import advice
import assist
import bonus
import bonus_ui
import core
import guard
import kit
import main
import outlook
import places
import speed
import toolbox
import tray
import voyage
import winnet
import wlan
from etw import TrafficMonitor


sys.stdout.reconfigure(encoding="utf-8")  # the report has Cyrillic text


def step(text):
    print("ok:", text, flush=True)


def check(condition, text):
    if not condition:
        sys.exit("FAILED: " + text)
    step(text)


check(os.path.exists(winnet.system_exe("netsh.exe")), "system tools are found")
check(os.path.exists(os.path.join(os.path.dirname(os.path.normpath(
    winnet.system_exe())), "explorer.exe")), "explorer is found")
netsh_state = winnet.run([winnet.system_exe("netsh.exe"), "advfirewall", "show",
                          "allprofiles", "state"]).stdout.decode("ascii", "replace")
check(len(winnet.firewall_off()) == netsh_state.split().count("OFF"),
      f"firewall state matches netsh ({winnet.firewall_off()})")
check(winnet.process_path(os.getpid()), "process path")
info = winnet.file_info(winnet.process_path(os.getpid()))
check(info.get("CompanyName") and info.get("FileDescription"),
      f"properties of a program file ({info})")

found = winnet.adapters()
check(found, "adapter with a gateway")
check(found[0]["name"] in winnet.interfaces(), "interface list")
by_route = winnet.adapters(winnet.ADAPTERS_BY_ROUTE)
check(any(a["ip"] == found[0]["ip"] and a["gateway"] == found[0]["gateway"]
          for a in by_route), f"the same from the routing table ({by_route})")
check(winnet.ping(found[0]["ip"], found[0]["ip"]) is not None, "ICMP ping")

cards = winnet.links()
check(found[0]["index"] in cards and cards[found[0]["index"]]["rx"] > 0,
      "link speed of the adapter")
check(isinstance(wlan.wifi(), dict), "WLAN API (the runner has no Wi-Fi)")
check(isinstance(wlan.profiles(), list), "saved Wi-Fi networks")
check(isinstance(wlan.networks(wait=1), list), "scan of the Wi-Fi networks")
try:  # outside servers: report, but do not fail the build because of them
    result = speed.measure(seconds=4, warmup=1)
    step(f"speed test {result['mbit']:.0f} Mbit/s, {result['server']}")
except OSError:
    print("warning: no speed test server answered", flush=True)

with socket.create_server(("127.0.0.1", 0)) as server, \
        socket.create_connection(server.getsockname()) as client:
    port = str(server.getsockname()[1])
    check(any(c[0] == "TCP" and c[2].endswith(":" + port) and c[4] == os.getpid()
              for c in winnet.connections()), "netstat connections of a program")

try:  # a server edition may lack the key: then the theme is simply kept
    step(f"theme of Windows: light={winnet.apps_use_light()}")
except OSError as error:
    step(f"theme of Windows is not set here ({error})")
check(isinstance(winnet.idle_seconds(), float), "time without input")
ports = guard.scan_ports(found[0]["gateway"])
check(set(ports) <= set(guard.ROUTER_PORTS),
      f"service ports of the gateway {ports}")

monitor = TrafficMonitor()
monitor.start()
try:
    urllib.request.urlopen("https://github.com", timeout=30).read()
    time.sleep(4)
    counts = monitor.drain()
    sent, received = counts.get(os.getpid(), (0, 0))
    check(sent > 0 and received > 10_000, f"ETW counted {sent}/{received} bytes")
    # The game mode finds the server of a game in the addresses of UDP events.
    monitor.watch_pids = frozenset((os.getpid(),))
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as client:
        for _ in range(20):
            client.sendto(b"x" * 1000, ("8.8.8.8", 9))
    time.sleep(4)
    remote = monitor.drain_remote()
    check(remote.get("8.8.8.8", 0) >= 10_000,
          f"ETW gives the address of a UDP server ({remote})")
finally:
    monitor.stop()

with tempfile.TemporaryDirectory() as folder:
    victim = os.path.join(folder, "tg end test.exe")
    shutil.copy(winnet.system_exe("ping.exe"), victim)
    running = subprocess.Popen([victim, "-n", "60", "127.0.0.1"],
                               stdout=subprocess.DEVNULL)
    try:
        time.sleep(1)
        check(running.poll() is None, "the program to end is running")
        winnet.end_program("tg end test.exe")
        running.wait(timeout=20)
        step("taskkill ends a program")
    finally:
        running.kill()
        running.wait()

with tempfile.TemporaryDirectory() as folder:
    program = os.path.join(folder, "tg smoke test.exe")
    shutil.copy(winnet.system_exe("where.exe"), program)
    root = tk.Tk()
    app = main.App(root, data_path=os.path.join(folder, "state.json"))
    try:
        app.paths["tg smoke test.exe"] = [program]
        error = app.block("tg smoke test.exe")  # the temp path is a short 8.3 one
        check(error is None, f"block ({error})")
        check(winnet.is_blocked(program), "firewall rule exists")
        check(app.unblock("tg smoke test.exe") is None, "unblock")
        check(not winnet.is_blocked(program), "firewall rule removed")
        winnet.unblock(program)
        step("unblock without a rule is not an error")

        end = time.monotonic() + 4
        while time.monotonic() < end:
            root.update()
            time.sleep(0.05)
        check(app.monitor.alive(), "monitor runs inside the window")
        app.monitor._stop_session()  # as another tool could do
        end = time.monotonic() + 10
        while app.monitor.alive() and time.monotonic() < end:
            time.sleep(0.05)
        check(not app.monitor.alive(), "monitor stopped from outside")
        app.monitor_tried = float("-inf")
        app.check_monitor()
        check(app.monitor.alive(), "monitor restarts by itself")
        errors = []
        root.report_callback_exception = lambda *e: errors.append(e[1])
        for page in ("history", "route", "traffic"):
            app.show_page(page)
            root.update()
        app.toggle_theme()
        root.update()
        check(not errors, f"all pages and both themes ({errors})")
        app.log_event("smoke")
        app.show_journal()
        app.show_weekdays()
        app.show_signal()
        app.show_week_hours()
        root.update()
        app.show_ping()
        end = time.monotonic() + 4
        while time.monotonic() < end:
            root.update()
            time.sleep(0.05)
        check(len(app.ping_times) > 0, "ping monitor receives results")
        app.ping_window.destroy()
        app.journal_window.destroy()
        app.week_window.destroy()
        root.update()
        check(app.ping_stop is None and not errors,
              f"journal, weekdays and ping monitor ({errors})")
        app.show_calendar()
        app.show_kinds()
        app.set_filter("background")
        app.set_filter("all")
        app.show_online()
        end = time.monotonic() + 15
        while time.monotonic() < end:
            root.update()
            time.sleep(0.05)
            found = app.online_text.get("1.0", "end").strip()
            if found != "Читаю…":
                break
        check(found != "Читаю…" and "Не удалось" not in found,
              "list of programs that are online")
        for window in (app.calendar_window, app.kinds_window,
                       app.online_window):
            window.destroy()
        root.update()
        check(not errors, f"calendar, kinds, filter and online ({errors})")
        app.show_budget()
        root.update()
        app.copy_table()
        check(app.budget_window.winfo_exists() and not errors,
              f"billing period window and copy of the table ({errors})")
        app.budget_window.destroy()
        app.show_mini()
        root.update()
        check(app.mini and root.state() == "withdrawn", "mini window")
        app.hide_mini()
        root.update()
        check(app.mini is None and root.state() == "normal", "main window is back")

        root.iconify()
        root.update()
        app.alert("test", "warning while minimized")
        root.update()
        check(root.state() == "iconic" and app.notice.winfo_viewable(),
              "warning is visible while the window is minimized")
        app.notice.destroy()
        root.deiconify()
        root.update()

        app.check_link()
        end = time.monotonic() + 90
        while app.busy and time.monotonic() < end:
            root.update()
            time.sleep(0.05)
        check(any("пинг роутера" in line or "не отвечает" in line
                  for line in app.log_lines),
              f"router report ({app.log_lines})")

        for action, expected in ((app.show_open_ports, "порт"),
                                 (app.check_all, "Итог:")):
            app.log_lines.clear()
            action()
            end = time.monotonic() + 120
            while app.busy and time.monotonic() < end:
                root.update()
                time.sleep(0.05)
            check(any(expected in line for line in app.log_lines)
                  and not any("Ошибка" in line for line in app.log_lines),
                  f"{action.__name__} ({app.log_lines})")

        name = "tg smoke test.exe"
        app.selected = lambda: name
        app.pause_selected(60)
        check(winnet.is_blocked(program), "pause blocks")
        moved = os.path.join(folder, "tg smoke moved.exe")
        shutil.copy(program, moved)
        app.paths[name].append(moved)
        app.cover_new_paths()
        check(winnet.is_blocked(moved), "pause also covers a new path")
        app.store.data["pause"][name] = 0
        app.check_pauses()
        check(not winnet.is_blocked(program) and not winnet.is_blocked(moved),
              "pause ends by itself")
        check(not errors, f"no errors in the window ({errors})")
        # 1.17: the upload cap, devices of the network, profiles.
        def qos_settled():
            """Until Windows has the rules that are wanted right now."""
            end = time.monotonic() + 180
            while time.monotonic() < end:
                app.priority_step()
                if app.qos_thread:
                    app.qos_thread.join(90)
                while not app.jobs.empty():
                    app.jobs.get()()
                wanted = app.wanted_qos(app.store.data.get("priority"),
                                        app.priority_active())
                if app.qos_applied == wanted:
                    return

        qos_settled()
        app.set_cap(name, 100)
        qos_settled()
        check(name in winnet.qos_names(),
              f"upload cap in Windows ({winnet.qos_names()})")
        app.set_cap(name, 0)
        qos_settled()
        check(winnet.qos_names() == [], "upload cap removed")
        own = winnet.adapters()[0]["ip"]
        gateway = winnet.adapters()[0]["gateway"]
        winnet.ping(own, gateway)
        table = winnet.arp(own)
        rows = toolbox.parse_arp(table)
        check(rows, f"devices of the local network ({table[:600]!r})")
        check(app.save_profile("smoke") is None
              and app.apply_profile("smoke") == [], "profile saved and applied")
        app.show_devices()
        end = time.monotonic() + 60
        while app.busy and time.monotonic() < end:
            root.update()
            time.sleep(0.05)
        check(not app.busy and not errors,
              f"window of devices ({app.devices_label.cget('text')})")
        app.devices_window.destroy()

        app.set_priority(name, True)
        app.speed = {name: 100_000}
        app.priority_step()
        qos_settled()
        app.refresh()
        root.update()
        check(app.priority_active() and name in winnet.qos_names(),
              f"priority rules in Windows ({winnet.qos_names()})")
        check("steam.exe" in winnet.qos_names(), "background upload is limited")
        app.clear_priority()
        app.qos_thread.join(90)
        check(winnet.qos_names() == [], "priority rules removed")

        # Automatic sharing of the channel on the real firewall and QoS.
        check(winnet.idle_seconds() >= 0, "idle time")
        front = winnet.foreground_name()
        step(f"front window: {front}")
        limit_before = winnet.get_update_limit()
        app.user_state = lambda: (None, 0.0)
        app.mark_auto(name, "bg")
        app.set_auto(True)
        app.budget.measured(1_000_000)
        app.updates_at = float("-inf")
        app.flows = {name: (1_000, 8_000_000)}
        app.auto_step(1.0)
        check(winnet.is_blocked(program), "auto mode pauses a heavy download")
        kb = winnet.get_update_limit()
        check(kb and kb > 0, f"Windows Update is limited to {kb} KB/s")
        if app.qos_thread:  # an earlier change may still be running
            app.qos_thread.join(90)
        app.priority_step()
        app.qos_thread.join(90)
        root.update()
        check(name in winnet.qos_names(), "auto upload limit in Windows")
        app.set_auto(False)
        app.qos_thread.join(90)
        root.update()
        check(not winnet.is_blocked(program), "auto mode releases the program")
        check(winnet.get_update_limit() == limit_before,
              "Windows Update limit restored")
        check(winnet.qos_names() == [], "auto upload limit removed")
        check(not errors, f"no errors in the window ({errors})")
        # Access for a while, the meter and the compact view of 1.13.
        check(app.block(name) is None, "block before the access for a while")
        check(app.allow_for(name, 15) is None, "access for a while")
        check(not winnet.is_blocked(program), "the program is open meanwhile")
        app.store.data["allow"][name] = 0
        app.check_allowed()
        check(winnet.is_blocked(program), "it is blocked again by itself")
        check(app.unblock(name) is None, "unblock afterwards")
        app.show_meter()
        app.flows = {name: (1_000, 2_000)}
        app.comfort_step(1.0)
        root.update()
        check("Всего" in app.meter_label.cget("text"), "traffic meter")
        app.meter_window.destroy()
        app.toggle_compact()
        app.toggle_on_top()
        root.update()
        check(not app.speed_chart.winfo_manager()
              and root.attributes("-topmost"), "compact view, stays on top")
        app.toggle_on_top()
        app.toggle_compact()
        root.update()
        check(not errors, f"new tools of the window ({errors})")
        # A program added from its file, as the dialog of Tk gives the path.
        other = os.path.join(folder, "tg smoke added.exe")
        shutil.copy(program, other)
        added, error = app.add_program(other.replace("\\", "/"))
        check(added == "tg smoke added.exe" and not error, "program added")
        check(app.block(added) is None and winnet.is_blocked(
            app.paths[added][-1]), "it is blocked before it went online")
        app.show_rules()
        root.update()
        check(added in app.rules_tree.get_children(), "list of all rules")
        check(app.drop_rules(added) is None and not winnet.is_blocked(
            os.path.normpath(other)), "all its rules are removed")
        app.rules_window.destroy()
        app.show_records()
        app.toggle_lan()
        check(app.monitor.skip_lan, "local network left out")
        # Before update(): a resize event fits the real window again.
        app.fit_layout(400)
        check(app.summary_line.winfo_manager()
              and not app.cards_row.winfo_manager(), "small layout")
        root.update()
        app.toggle_lan()
        app.fit_layout(800)
        root.update()
        check(not errors, f"tools of 1.15 ({errors})")
        # 1.19: the route, waking over the network, a pause that begins later.
        hop = winnet.trace_hop("127.0.0.1", "127.0.0.1", 4)
        check(hop[0] == "127.0.0.1" and hop[2], f"one step of a route ({hop})")
        own = winnet.adapters()[0]["ip"]
        # 1.28: read-only checks. What they find depends on the network.
        state = advice.portal_state()
        check(state in advice.PORTAL_TEXT, f"sign-in page check ({state})")
        hops = [winnet.trace_hop(own, "1.1.1.1", ttl)[0] for ttl in (1, 2)]
        check(advice.nat_lines(own, hops), f"address translation ({hops})")
        try:
            offset, server = advice.clock_offset()
            check(abs(offset) < 3600, f"clock against {server} ({offset:.1f} s)")
        except OSError as error:  # UDP 123 may be closed here
            print("skipped: clock check:", error)
        check(assist.wake("00-11-22-33-44-55", [own]) > 0, "wake packet sent")
        app.pause_later(name, 10)
        check(name in app.store.data["later"], "pause planned")
        app.store.data["later"][name] = time.time() - 1
        app.later_step()
        check(winnet.is_blocked(program), "the planned pause begins")
        check(app.unblock(name) is None, "unblock after the planned pause")
        app.set_milestone(100)
        app.milestone_step()
        app.weekly_step()
        app.show_page("route")
        root.update()
        check(not errors, f"tools of 1.19 ({errors})")
        app.set_tariff("100")
        for show in (app.show_months, app.show_growth, app.show_speed_graph,
                     app.show_provider_report):
            show()
            root.update()
        app.show_online()
        app.load_online(True)
        until = time.monotonic() + 20
        while time.monotonic() < until and "Читаю" in app.online_text.get(
                "1.0", "end"):
            root.update()
            time.sleep(0.1)
        check("Читаю" not in app.online_text.get("1.0", "end"),
              "names of servers")
        app.online_window.destroy()
        check(not errors, f"tools of 1.16 ({errors})")
        # Focus of 1.18 on the real firewall.
        game = os.path.join(folder, "steam.exe")
        shutil.copy(program, game)
        check(app.add_program(game)[1] is None, "background program added")
        app.start_focus(25)
        check(winnet.is_blocked(app.paths["steam.exe"][-1]) and app.quiet_now(),
              "focus pauses the background")
        app.stop_focus()
        check(not winnet.is_blocked(os.path.normpath(game))
              and not app.quiet_now(), "focus lifts its pauses")
        check(app.current_network() is None, "no Wi-Fi network on the runner")
        app.set_view("session")
        app.set_view("today")
        check(app.set_payment("15 test") and app.set_sites("example.com")
              and not errors, f"tools of 1.18 ({errors})")
        # 1.20: the search, the watch for devices on a real network, the pace.
        app.show_palette()
        root.update()
        app.palette_query.set("мини-окно")
        check(app.palette_list.size() == 1, "search among the functions")
        app.palette_window.destroy()
        gateway, rows = app.scan_network()
        check(rows, f"devices for the watch ({gateway})")
        app.store.data["device_watch"] = True
        app.device_watch_done((gateway, rows))
        app.toggle_unusual()
        app.unusual_step()
        app.show_page("history")
        root.update()
        check(not errors, f"tools of 1.20 ({errors})")
        # 1.34: what needs a real window manager.
        app.set_zoom(130)
        root.update()
        app.set_zoom(100)
        root.update()
        check(not errors, f"the size of the interface ({errors})")

        def wait_for(condition):
            end = time.monotonic() + 10
            while not condition() and time.monotonic() < end:
                root.update()
                time.sleep(0.05)
            return condition()

        app.store.data["mini_on_minimize"] = True
        root.iconify()
        check(wait_for(lambda: app.mini is not None),
              "a minimized window becomes the mini one")
        open(app.show_request_path(), "w").close()  # as a second start does
        check(wait_for(lambda: app.mini is None and root.state() != "iconic"
                       and root.state() != "withdrawn"),
              "a second start brings the window back")
        app.store.data["mini_on_minimize"] = False
        check(not errors, f"tools of 1.34 ({errors})")
        with socket.socket() as server:
            server.bind(("127.0.0.1", 0))
            server.listen()
            port = server.getsockname()[1]
            app.busy = False
            app.log_lines.clear()
            app.find_port(port)
            deadline = time.monotonic() + 60
            while app.busy and time.monotonic() < deadline:
                root.update()
                time.sleep(0.05)
        check(any(f"PID {os.getpid()}" in line for line in app.log_lines),
              f"the owner of a port is found ({app.log_lines})")
        app.log_lines.clear()
        app.network_info()
        deadline = time.monotonic() + 90
        while app.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(0.05)
        check(any("роутер" in line for line in app.log_lines),
              f"facts about the connection ({app.log_lines})")
        check(not errors, f"tools of 1.21 ({errors})")
        app.log_lines.clear()
        app.check_safety()
        deadline = time.monotonic() + 90
        while app.busy and time.monotonic() < deadline:
            root.update()
            time.sleep(0.05)
        check(any(line.startswith("Итог:") for line in app.log_lines)
              and any("Брандмауэр" in line for line in app.log_lines),
              f"check of the protection ({app.log_lines})")
        app.show_period(*outlook.parse_period("7"))
        app.show_away()
        app.show_guest("tg smoke")
        root.update()
        for window in (app.period_window, app.away_window, app.guest_window):
            window.destroy()
        root.update()
        check(winnet.idle_seconds() >= 0 and not errors,
              f"tools of 1.25 ({errors})")
        # 1.26: what the new tools read from a real Windows.
        for start, mark in ((app.check_proxy, "прокси"),
                            (app.support_info, "Сведения готовы")):
            app.busy = False
            app.log_lines.clear()
            app.kit_windows = {}
            start()
            deadline = time.monotonic() + 90
            while app.busy and time.monotonic() < deadline:
                root.update()
                time.sleep(0.05)
            check(any(mark.lower() in line.lower() for line in app.log_lines),
                  f"tools of 1.26 ({app.log_lines})")
        report = app.kit_windows["Для техподдержки"]
        report.destroy()
        check(kit.hosts_lines(kit.read_hosts()), "hosts file is read")
        check(not errors, f"tools of 1.26 ({errors})")
        # 1.27: the stability test measures a real Windows.
        router, internet = bonus_ui.measure_stability(3, 0.2)
        check(len(router) == 3 and len(internet) == 3,
              f"stability test ({router}, {internet})")
        check(bonus.stability_lines(router, internet), "verdict of it")
        app.show_eaters()
        app.show_uploaders()
        app.show_weekend()
        app.show_qr("https://github.com/Orlovsky1504/Ethernet")
        root.update()
        check(not errors, f"tools of 1.27 ({errors})")
        app.store.export_csv(os.path.join(folder, "history.csv"))
        step("CSV export")
        # 1.29: history back from the file, a file for a phone, suggestions.
        days, bad = voyage.read_history(os.path.join(folder, "history.csv"))
        check(not bad and voyage.merge_history(app.store, days) == 0,
              "history read back from CSV")
        address = voyage.local_address()
        check(address, f"address in the local network ({address})")
        share = voyage.FileShare(os.path.join(folder, "history.csv"), address)
        try:
            direct = urllib.request.build_opener(
                urllib.request.ProxyHandler({}))
            with direct.open(share.url, timeout=20) as reply:
                check(reply.read().startswith(b"\xef\xbb\xbfdate;"),
                      "a file is served to the network")
        finally:
            share.stop()
        # Without anything to offer a message box would wait for a click.
        app.store.data["days"].update({
            (datetime.date.today() - datetime.timedelta(days=back)).isoformat():
            {"tg smoke.exe": [0, 500 * 1024 * 1024]} for back in (1, 2, 3)})
        app.show_suggested_limits()
        check(app.suggest_window.winfo_exists(), "limits are suggested")
        app.suggest_window.destroy()
        app.show_page("route")
        app.show_route_group("Дом и сеть")
        root.update()
        check(voyage.connect_ms("127.0.0.1", 1, 0.5) is None
              and not errors, f"tools of 1.29 ({errors})")
    finally:
        app.close()

if not winnet.autostart_enabled():  # never touch a real installation
    with tempfile.TemporaryDirectory() as folder:
        source = os.path.join(folder, "source.exe")
        shutil.copy(winnet.system_exe("where.exe"), source)
        try:
            winnet.enable_autostart(source)
            check(winnet.autostart_enabled(), "autostart task created")
            check(os.path.exists(os.path.join(winnet.install_dir(),
                                              "TrafficGuard.exe")),
                  "copy in Program Files")
        finally:
            winnet.disable_autostart()
            shutil.rmtree(winnet.install_dir(), ignore_errors=True)
        check(not winnet.autostart_enabled(), "autostart task removed")

# The game mode from start to end, with the real firewall and registry.
with tempfile.TemporaryDirectory() as folder:
    cloud = os.path.join(folder, "onedrive.exe")
    shutil.copy(winnet.system_exe("where.exe"), cloud)
    limit = winnet.get_update_limit()
    root = tk.Tk()
    app = main.App(root, data_path=os.path.join(folder, "state.json"))
    app.alert = lambda title, text: None
    try:
        app.paths["onedrive.exe"] = [cloud]
        app.show_page("games")
        app.start_game("cs2.exe", manual=True)
        check(winnet.is_blocked(cloud), "the game mode closes a cloud")
        end = time.monotonic() + 8
        while time.monotonic() < end:
            root.update()
            time.sleep(0.05)
        check(app.game_stats.count > 0, f"ping of the game mode "
              f"({app.game_stats.session()})")
        check(app.overlay and app.overlay.winfo_viewable(), "the overlay shows")
        check(app.end_game() == [], "the game mode ends")
        check(not winnet.is_blocked(cloud), "the cloud is open again")
        check(winnet.get_update_limit() == limit,
              "the limit of Windows Update is restored")
    finally:
        app.shutdown_game()
        app.unblock("onedrive.exe")
        app.stop_tick()
        app.end_priority()
        app.monitor.stop()
        root.destroy()

# Traffic by network and the metered network, added in 1.32.
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    cloud = os.path.join(folder, "onedrive.exe")
    shutil.copy(winnet.system_exe("where.exe"), cloud)
    root = tk.Tk()
    app = main.App(root, data_path=os.path.join(folder, "state.json"))
    app.alert = lambda title, text: None
    try:
        app.paths["onedrive.exe"] = [cloud]
        network = app.probe_network()
        check(network, f"the network is named ({network})")
        app.net_name, app.net_next = network, float("inf")
        app.set_metered(network, True)
        check(winnet.is_blocked(cloud), "a metered network closes a cloud")
        app.set_metered(network, False)
        check(not winnet.is_blocked(cloud), "the cloud is open again")
        app.store.add("onedrive.exe", 1000, 2000, hour=12)
        app.places_step()
        app.show_networks()
        app.show_all_time()
        app.text_window("day", places.day_lines(app.store.data, core.today()))
        root.update()
    finally:
        app.unblock("onedrive.exe")
        app.stop_tick()
        app.end_priority()
        app.monitor.stop()
        root.destroy()

# The tools for a laptop away from home, added in 1.33.
check(winnet.on_battery() in (True, False), "the power source is told")
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    cloud = os.path.join(folder, "onedrive.exe")
    shutil.copy(winnet.system_exe("where.exe"), cloud)
    root = tk.Tk()
    app = main.App(root, data_path=os.path.join(folder, "state.json"))
    app.alert = lambda title, text: None
    try:
        app.paths["onedrive.exe"] = [cloud]
        network, wifi, gateway = app.look_at_network()
        check(network and gateway, f"the router is known ({gateway})")
        app.net_name, app.net_next = network, float("inf")
        app.on_battery = lambda: True
        app.store.data["battery_saver"] = True
        app.metered_step()
        check(winnet.is_blocked(cloud), "on battery a cloud is closed")
        app.on_battery = lambda: False
        app.metered_step()
        check(not winnet.is_blocked(cloud), "with the charger it is open")
        app.set_metered(network, True)
        app.places_step()
        app.show_networks()
        app.show_mini()
        app.set_mini_alpha(60)
        root.update()
        check(abs(float(app.mini.attributes("-alpha")) - 0.6) < 0.01,
              "the mini window is see-through")
        app.hide_mini()
        app.show_mini()
        root.update()
        check(abs(float(app.mini.attributes("-alpha")) - 0.6) < 0.01,
              "a new mini window keeps the chosen opacity")
        check(app.build_mini_menu().index("end") >= 4,
              "the menu of the mini window")
        app.hide_mini()
        app.show_catalog()
        app.show_night()
        app.show_unusual_days()
        root.update()
        check(app.catalog_tree.winfo_exists(), "the windows of 1.35")
        app.show_period_programs()
        app.show_speed_trend()
        app.set_week_limit(1)
        app.toggle_title_speed()
        root.update()
        check(root.title().startswith(f"TrafficGuard {core.VERSION} — "),
              "the speed is in the title")
        app.toggle_title_speed()
        app.set_week_limit(0)
        app.set_period_limit("onedrive.exe", 5)
        app.show_limits()
        app.show_against_usual()
        app.show_previous_period()
        app.show_page("games")
        root.update()
        check(app.limits_body.winfo_children(), "the windows of 1.37")
        app.set_period_limit("onedrive.exe", 0)
        app.toggle_favorite("Обзор: всё важное на одном экране")
        app.update_tray()
        app.show_overview()
        app.show_palette()
        root.update()
        check(app.overview_field.winfo_exists()
              and app.palette_list.get(0).startswith("★ "),
              "the overview and the favorites of 1.39")
        app.palette_window.destroy()
        app.set_category_limit(core.CLOUD, 1, False)
        check(any(r[0] == "category" for r in app.limit_rows()),
              "the limit of a category")
        app.set_category_limit(core.CLOUD, 0, False)
        app.toggle_favorite("Обзор: всё важное на одном экране")
        app.set_metered(network, False)
        app.flows = {"onedrive.exe": (1024, 4096)}
        app.pulse_step()
        app.show_pulse()
        root.update()
        check(app.pulse_table.exists("onedrive.exe"), "the last hour of 1.40")
        app.show_habits()
        app.show_provider()
        for name in ("onedrive.exe", "tg smoke second.exe"):
            app.store.add(name, 1024, 1024)
        app.show_compare()
        root.update()
        check(app.habits_window.winfo_exists()
              and app.isp_window.winfo_exists(), "the windows of 1.41")
        check(os.path.exists(winnet.system_exe("resmon.exe"))
              and os.path.exists(winnet.system_exe("taskmgr.exe")),
              "the tools of Windows offered by 1.41")
        app.set_hour_limit(1)
        app.set_speed_alert(20)
        app.show_active()
        app.save_note(core.today(), "smoke")
        app.show_notes()
        app.show_quiet_hours_report()
        app.show_provider_report()
        app.show_provider()
        root.update()
        check(app.active_found and app.notes_tree.exists(core.today()),
              "the windows of 1.42")
        check(app.isp_window.winfo_exists()
              and app.provider_window.winfo_exists(),
              "the report and the details of the provider side by side")
        app.set_hour_limit(0)
        app.set_speed_alert(0)
        # A long line under a figure froze the window at sizes like this.
        app.cards["month"].hint.config(
            text="12141% из 1000.0 МБ\nпрогноз 129.2 ГБ\nлимит исчерпан")
        app.show_page("traffic")
        for width in range(1040, 1200, 10):
            root.geometry(f"{width}x700")
            root.update()
        check(True, "no endless layout of the cards")
    finally:
        app.unblock("onedrive.exe")
        app.stop_tick()
        app.end_priority()
        app.monitor.stop()
        root.destroy()

# The icon by the clock and the hotkeys, on a real Windows.
check(C.sizeof(tray.NOTIFYICONDATAW) == 976, "size of NOTIFYICONDATAW")
icon = tray.TrayIcon(lambda: [])
try:
    step(f"tray window created, icon accepted: {icon.added}")
    icon.update("TrafficGuard smoke", "warn")
    step(f"notification accepted: {icon.notify('Smoke', 'test', True)}")
    failed = icon.set_hotkeys(True)
    step(f"hotkeys registered, taken by others: {failed}")
    # What Windows would send: a click on the icon and a hotkey.
    icon._user.PostMessageW(icon._window, tray.WM_CALL, 0, tray.WM_LBUTTONUP)
    icon._user.PostMessageW(icon._window, tray.WM_HOTKEY, 2, 0)
    check(icon.events.get(timeout=5) == "open", "a click on the icon arrives")
    check(icon.events.get(timeout=5) == "mini", "a hotkey arrives")
finally:
    icon.stop()
check(not icon.added and icon._window is None, "the icon is removed")

# QoS and the registry value of the priority mode, on a real Windows.
try:
    winnet.set_qos((("tg smoke game.exe", "priority"),
                    ("tg o'smoke.exe", "throttle")))
    names = winnet.qos_names()
    check(names == ["tg o'smoke.exe", "tg smoke game.exe"],
          f"QoS policies created ({names})")
    winnet.set_qos((("tg smoke game.exe", "priority"),))
    check(winnet.qos_names() == ["tg smoke game.exe"],
          "QoS policies are replaced")
finally:
    winnet.set_qos(())
check(winnet.qos_names() == [], "QoS policies removed")

nla = winnet.get_nla()
try:
    winnet.set_nla("1")
    check(winnet.get_nla() == "1", "packet marking enabled")
finally:
    winnet.set_nla(nla)
check(winnet.get_nla() == nla, "packet marking setting restored")

before = winnet.get_p2p_policy()
try:
    winnet.set_p2p_policy(0)
    check(winnet.get_p2p_policy() == 0, "update sharing disabled")
finally:
    winnet.set_p2p_policy(before)
check(winnet.get_p2p_policy() == before, "update sharing restored")
root = tk.Tk()
folder = tempfile.mkdtemp()
app = main.App(root, data_path=os.path.join(folder, "s.json"))
app.set_transfer_size(1)
app.flows = {"a.exe": (0, 5 * 1024 * 1024)}
app.transfer_step(1.0)
app.end_transfers()
check(len(app.store.data["transfers"]) == 1, "a transfer is written down")
for title, action in app.transfer_functions():
    if "канал" not in title:  # that one answers with a message box
        action()
        root.update()
check(True, "the windows of 1.43")
app.store.add("a.exe", 3 * 1024 * 1024, 1)
app.show_weeks()
app.sort_table(app.weeks_tree, "total")
app.show_transfers()
app.sort_table(app.transfers_tree, "size")
app.transfers_query.set("a.exe")
app.show_transfer_summary()
app.show_rules()
app.show_pulse()
app.set_upload_day(1)
app.upload_day_step()
check(app.store.data["upload_day_told"] == core.today(),
      "the daily limit of the upload is reported")
app.show_mini()
app.move_mini("rb")
root.update()
app.hide_mini()
root.update()
app.close()
shutil.rmtree(folder, ignore_errors=True)
check(True, "the windows of 1.44")

# 1.47: the request to stay awake and closing a program.
winnet.keep_awake(True)
winnet.keep_awake(False)
check(True, "sleep is put off and allowed again")
folder = tempfile.mkdtemp()
copy = os.path.join(folder, "tg-end-test.exe")
shutil.copyfile(winnet.system_exe("PING.EXE"), copy)
running = subprocess.Popen([copy, "-n", "60", "127.0.0.1"],
                           stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL)
time.sleep(1)
check(running.poll() is None, "the program to be closed is running")
ended = winnet.end_program([copy])
check(ended == (1, 0), f"the program is closed ({ended})")
check(running.wait(timeout=10) == 1, "and it has exited")
shutil.rmtree(folder, ignore_errors=True)

print("all Windows checks passed, version", core.VERSION)
