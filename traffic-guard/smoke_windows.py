"""End-to-end checks on real Windows. Run as administrator.

It adds and removes a firewall rule and changes the update sharing policy
(then restores it), so it is meant for CI or a test machine.
"""
import os
import shutil
import sys
import tempfile
import time
import tkinter as tk
import urllib.request

import core
import main
import speed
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

found = winnet.adapters()
check(found, "adapter with a gateway")
check(found[0]["name"] in winnet.interfaces(), "interface list")
check(winnet.ping(found[0]["ip"], found[0]["ip"]) is not None, "ICMP ping")

cards = winnet.links()
check(found[0]["index"] in cards and cards[found[0]["index"]]["rx"] > 0,
      "link speed of the adapter")
check(isinstance(wlan.wifi(), dict), "WLAN API (the runner has no Wi-Fi)")
try:  # outside servers: report, but do not fail the build because of them
    result = speed.measure(seconds=4, warmup=1)
    step(f"speed test {result['mbit']:.0f} Mbit/s, {result['server']}")
except OSError:
    print("warning: no speed test server answered", flush=True)

monitor = TrafficMonitor()
monitor.start()
try:
    urllib.request.urlopen("https://github.com", timeout=30).read()
    time.sleep(4)
    counts = monitor.drain()
    sent, received = counts.get(os.getpid(), (0, 0))
    check(sent > 0 and received > 10_000, f"ETW counted {sent}/{received} bytes")
finally:
    monitor.stop()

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
        app.set_priority(name, True)
        app.speed = {name: 100_000}
        app.priority_step()
        app.qos_thread.join(90)
        root.update()
        app.refresh()
        root.update()
        check(app.priority_active() and name in " ".join(
            winnet.qos_names()).lower() or "smoke test.exe" in " ".join(
            winnet.qos_names()), f"priority rules in Windows ({winnet.qos_names()})")
        check("steam.exe" in winnet.qos_names(), "background upload is limited")
        app.clear_priority()
        app.qos_thread.join(90)
        check(winnet.qos_names() == [], "priority rules removed")
        app.store.export_csv(os.path.join(folder, "history.csv"))
        step("CSV export")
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

# QoS and the registry value of the priority mode, on a real Windows.
try:
    winnet.set_qos((("tg smoke game.exe", "priority"),
                    ("tg o'smoke.exe", "throttle")))
    names = winnet.qos_names()
    check("o'smoke.exe" in " ".join(names) and "game.exe" in " ".join(names),
          f"QoS policies created ({names})")
    winnet.set_qos((("tg smoke game.exe", "priority"),))
    check("o'smoke.exe" not in " ".join(winnet.qos_names()),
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
print("all Windows checks passed, version", core.VERSION)
