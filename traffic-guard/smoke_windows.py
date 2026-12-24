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
import winnet
from etw import TrafficMonitor


def step(text):
    print("ok:", text, flush=True)


def check(condition, text):
    if not condition:
        sys.exit("FAILED: " + text)
    step(text)


check(os.path.exists(winnet.system_exe("netsh.exe")), "system tools are found")
check(winnet.process_path(os.getpid()), "process path")

found = winnet.adapters()
check(found, "adapter with a gateway")
check(found[0]["name"] in winnet.interfaces(), "interface list")
check(winnet.ping(found[0]["ip"], found[0]["ip"]) is not None, "ICMP ping")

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
        import ctypes, subprocess
        long_buf = ctypes.create_unicode_buffer(1000)
        ctypes.windll.kernel32.GetLongPathNameW(program, long_buf, 1000)
        for label, path in (("as is", program), ("long", long_buf.value),
                            ("no spaces", winnet.system_exe("where.exe"))):
            args = [winnet.system_exe("netsh.exe"), "advfirewall", "firewall", "add",
                    "rule", "name=tg_diag", "dir=out", "action=block", f"program={path}"]
            r = subprocess.run(args, capture_output=True)
            print("DIAG", label, repr(path), r.returncode, r.stdout.decode("cp866", "replace").split())
        winnet.netsh("delete", "rule", "name=tg_diag")
        error = app.block("tg smoke test.exe")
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
        app.store.export_csv(os.path.join(folder, "history.csv"))
        step("CSV export")
    finally:
        app.close()

before = winnet.get_p2p_policy()
try:
    winnet.set_p2p_policy(0)
    check(winnet.get_p2p_policy() == 0, "update sharing disabled")
finally:
    winnet.set_p2p_policy(before)
check(winnet.get_p2p_policy() == before, "update sharing restored")
print("all Windows checks passed, version", core.VERSION)
