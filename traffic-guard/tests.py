import ctypes as C
import datetime
import hashlib
import http.client
import http.server
import inspect
import io
import json
import os
import re
import queue
import socket
import struct
import subprocess
import sys
import tempfile
import shutil
import spark_ui
import wave
import wave_ui
import spark
import threading
import time
import tkinter as tk
import types
import unittest
from unittest import mock

import advice
import auto
import beacon
import beacon_ui
import care
import insight
import analysis
import assist
import bonus
import bonus_ui
import atlas
import atlas_ui
import compass
import craft
import core
import more
import overview
import shine
import shine_ui
import tools
import transfer
import transfer_ui
import layout
import guard
import outlook
import pulse
import shine
import helpers
import home
import qr
import radar
import daily
import dashboard
import journal
import kit
import kit_ui
import more
import overview
import mobile
import places
import plus
import tariff
import toolkit
import polish
import smart
import etw
import finishing
import game
import main
import meter
import order
import order_ui
import speed
import stars
import toolbox
import tools
import tray
import update
import watch
import winnet
import vista
import voyage
import wlan


class Tests(unittest.TestCase):
    def test_windows_structure_sizes_x64(self):
        for struct_type, size in ((etw.EVENT_TRACE_PROPERTIES, 120),
                                  (etw.EVENT_HEADER, 80),
                                  (etw.EVENT_RECORD, 112),
                                  (etw.EVENT_TRACE, 88),
                                  (etw.TRACE_LOGFILE_HEADER, 280),
                                  (etw.EVENT_TRACE_LOGFILEW, 448)):
            self.assertEqual(C.sizeof(struct_type), size, struct_type.__name__)

    def test_parse_event(self):
        data = struct.pack("<II", 42, 1000) + bytes([8, 8, 8, 8, 192, 168, 0, 2])
        self.assertEqual(etw.parse_event(10, data), (42, 1000, 0))
        self.assertEqual(etw.parse_event(43, data), (42, 0, 1000))
        self.assertIsNone(etw.parse_event(12, data))
        local = struct.pack("<II", 42, 5) + bytes([127, 0, 0, 1] * 2)
        self.assertIsNone(etw.parse_event(10, local))

    def test_store_and_limits(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            store = core.Store(path)
            store.set_limit("a.exe", 1, True)
            store.add("a.exe", 600_000, 600_000)
            self.assertEqual(len(store.exceeded()), 1)
            self.assertEqual(store.exceeded(), [])
            store.save()
            self.assertEqual(core.Store(path).usage()["a.exe"], [600_000, 600_000])

    def test_routes(self):
        good, bad = core.score([10, 11], 2), core.score([50], 2)
        self.assertEqual(core.best_route({1: bad, 2: good}, 1), 2)
        self.assertIsNone(core.best_route({1: good, 2: bad}, 1))
        self.assertIsNone(core.best_route({1: None}, 1))

    def test_mtu(self):
        self.assertEqual(core.find_mtu(lambda s: s <= 1464), 1492)
        self.assertEqual(core.find_mtu(lambda s: True), 1500)
        self.assertIsNone(core.find_mtu(lambda s: False))

    def test_alert_survives_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            store = core.Store(path)
            store.set_limit("a.exe", 1, True)
            store.add("a.exe", 2_000_000, 0)
            self.assertEqual(len(store.exceeded()), 1)
            store.save()
            self.assertEqual(core.Store(path).exceeded(), [])

    def test_limited_app_stays_listed(self):
        with tempfile.TemporaryDirectory() as folder:
            store = core.Store(os.path.join(folder, "s.json"))
            store.set_limit("idle.exe", 5, False)
            self.assertIn("idle.exe", store.names())

    def test_damaged_state_is_kept(self):
        for text in ("{broken", "[]", '{"days": []}'):
            with tempfile.TemporaryDirectory() as folder:
                path = os.path.join(folder, "s.json")
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                store = core.Store(path)
                with open(store.damaged_copy, encoding="utf-8") as f:
                    self.assertEqual(f.read(), text)

    def test_export_csv(self):
        with tempfile.TemporaryDirectory() as folder:
            store = core.Store(os.path.join(folder, "s.json"))
            store.add("=cmd.exe", 1, 2, day="2026-01-01")
            out = os.path.join(folder, "o.csv")
            store.export_csv(out)
            with open(out, encoding="utf-8-sig") as f:
                self.assertEqual(f.read().splitlines()[1], "2026-01-01;'=cmd.exe;2;1")

    def test_mapped_loopback_ignored(self):
        address = bytes(10) + b"\xff\xff\x7f\x00\x00\x01"
        data = struct.pack("<II", 1, 5) + address * 2
        self.assertIsNone(etw.parse_event(26, data))

    def test_history_and_top_apps(self):
        with tempfile.TemporaryDirectory() as folder:
            store = core.Store(os.path.join(folder, "s.json"))
            store.add("a.exe", 1, 2, day="2026-03-01")
            store.add("b.exe", 10, 20, day="2026-02-28")
            store.add("old.exe", 99, 99, day="2026-01-01")
            self.assertEqual(store.history(3, day="2026-03-01"), [
                ("2026-02-27", 0, 0), ("2026-02-28", 10, 20),
                ("2026-03-01", 1, 2)])
            self.assertEqual(store.top_apps(7, day="2026-03-01"),
                             [("b.exe", 30), ("a.exe", 3)])

    def test_total_limit_reported_once(self):
        with tempfile.TemporaryDirectory() as folder:
            store = core.Store(os.path.join(folder, "s.json"))
            store.set_total_limit(1)
            self.assertIsNone(store.total_exceeded())
            store.add("a.exe", 2_000_000, 0)
            self.assertEqual(store.total_exceeded(), 1)
            self.assertIsNone(store.total_exceeded())
            store.set_total_limit(0)
            self.assertIsNone(store.total_exceeded())

    def test_jitter_ignores_distance_between_servers(self):
        stable = core.score([[10, 10], [40, 40], [25, 25]], 6)
        self.assertEqual(stable["jitter"], 0)
        self.assertEqual(stable["avg"], 25)
        self.assertIsNone(core.score([[], []], 4))

    def test_second_damaged_copy_keeps_the_first(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            copies = []
            for text in ("{first", '{"limits": {"a.exe": 5}}'):
                with open(path, "w", encoding="utf-8") as f:
                    f.write(text)
                copies.append(core.Store(path).damaged_copy)
            self.assertNotEqual(*copies)
            with open(copies[0], encoding="utf-8") as f:
                self.assertEqual(f.read(), "{first")

    def test_bad_values_are_dropped_and_good_ones_kept(self):
        state = {
            "days": {"2026-01-01": {"a.exe": [1, 2], "b.exe": "x", "c.exe": [1]},
                     "2026-01-02": [], "junk": {}},
            "blocked": {"a.exe": ["C:/a.exe", 5], "b.exe": 7, "c.exe": "C:/c.exe"},
            "limits": {"a.exe": {"mb": 5}, "b.exe": {"mb": "5"}},
            "alerted": {"a.exe": 1}, "paths": {"a.exe": "C:/a.exe", "b.exe": 3},
            "auto_blocked": {"a.exe": None}, "metrics": {"eth": "1"},
            "mtu": {"eth": []}, "total_limit": "100", "theme": ["dark"],
            "p2p_before": "0"}
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            with open(path, "w", encoding="utf-8") as f:
                json.dump(state, f)
            store = core.Store(path)
            self.assertIsNotNone(store.damaged_copy)
            self.assertEqual(store.data["days"], {"2026-01-01": {"a.exe": [1, 2]}})
            self.assertEqual(store.data["blocked"],
                             {"a.exe": ["C:/a.exe"], "c.exe": ["C:/c.exe"]})
            self.assertEqual(store.data["limits"],
                             {"a.exe": {"mb": 5, "block": False}})
            for key in ("total_limit", "theme", "p2p_before"):
                self.assertNotIn(key, store.data)
            store.history()
            store.top_apps()
            self.assertIsNone(store.total_exceeded())
            store.save()
            self.assertIsNone(core.Store(path).damaged_copy)

    def test_good_state_is_not_reported_as_damaged(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            store = core.Store(path)
            store.add("a.exe", 1, 2)
            store.set_limit("a.exe", 5, True)
            store.set_total_limit(9)
            store.data.update(theme="light", p2p_before=None,
                              blocked={"a.exe": ["C:/a.exe"]},
                              auto_blocked={"a.exe": core.today()},
                              metrics={"eth": None}, mtu={"eth": 1500})
            store.save()
            loaded = core.Store(path)
            self.assertIsNone(loaded.damaged_copy)
            self.assertEqual(loaded.data, store.data)

    def test_save_syncs_before_rename(self):
        with tempfile.TemporaryDirectory() as folder:
            calls = []
            with mock.patch("os.fsync", lambda _: calls.append("sync")), \
                    mock.patch("os.replace", lambda *_: calls.append("rename")):
                core.Store(os.path.join(folder, "s.json")).save()
            self.assertEqual(calls, ["sync", "rename"])

    def test_billing_period(self):
        for start, day, expected in (
                (1, "2026-03-15", "2026-03-01"), (20, "2026-03-15", "2026-02-20"),
                (20, "2026-03-20", "2026-03-20"), (31, "2026-04-30", "2026-04-30"),
                (31, "2026-03-05", "2026-02-28"), (10, "2026-01-05", "2025-12-10")):
            self.assertEqual(core.period_start(start, day), expected, (start, day))

    def test_month_limit_once_per_period(self):
        with tempfile.TemporaryDirectory() as folder:
            store = core.Store(os.path.join(folder, "s.json"))
            store.set_month_limit(2, 10)
            store.add("a.exe", 1_500_000, 0, day="2026-03-09")  # previous period
            store.add("a.exe", 1_500_000, 0, day="2026-03-10")
            self.assertEqual(store.month_used("2026-03-12"), 1_500_000)
            self.assertIsNone(store.month_exceeded("2026-03-12"))
            store.add("a.exe", 1_000_000, 0, day="2026-03-12")
            self.assertEqual(store.month_exceeded("2026-03-12"), 2)
            self.assertIsNone(store.month_exceeded("2026-03-13"))
            store.add("a.exe", 3_000_000, 0, day="2026-04-10")
            self.assertEqual(store.month_exceeded("2026-04-10"), 2)

    def test_warning_at_80_percent_once(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            store = core.Store(path)
            store.set_limit("a.exe", 10, False)
            store.set_total_limit(10)
            store.set_month_limit(10, 1)
            store.add("a.exe", 9 * 1024 * 1024, 0)
            self.assertEqual(store.near_limits(), [
                ("a.exe", 10), (core.TOTAL, 10), (core.MONTH, 10)])
            self.assertEqual(store.near_limits(), [])
            store.save()
            loaded = core.Store(path)
            self.assertIsNone(loaded.damaged_copy)
            self.assertEqual(loaded.near_limits(), [])
            loaded.set_total_limit(11)
            self.assertEqual(loaded.near_limits(), [(core.TOTAL, 11)])

    def test_new_settings_survive_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "s.json")
            store = core.Store(path)
            store.set_month_limit(0, 25)
            store.data.update(pause={"a.exe": 123}, autostart=True)
            store.save()
            loaded = core.Store(path)
            self.assertIsNone(loaded.damaged_copy)
            self.assertEqual(loaded.data, store.data)

    def test_keeps_a_whole_billing_month(self):
        with tempfile.TemporaryDirectory() as folder:
            store = core.Store(os.path.join(folder, "s.json"))
            for i in range(70):
                day = datetime.date(2026, 1, 1) + datetime.timedelta(days=i)
                store.add("a.exe", 1, 0, day=day.isoformat())
            store.save()
            self.assertEqual(len(store.data["days"]), core.KEEP_DAYS)

    def test_human_never_shows_1024(self):
        self.assertEqual(core.human(1024 * 1024 - 1), "1.0 МБ")
        self.assertEqual(core.human(1023), "1023 Б")

    def test_powershell_quoting(self):
        self.assertEqual(winnet.quoted("C:/O'Brien\u2019s"),
                         "'C:/O''Brien\u2019\u2019s'")


class AppTests(unittest.TestCase):
    """Window logic without a window: only the state and the firewall."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.app = main.App.__new__(main.App)
        self.app.store = core.Store(os.path.join(folder.name, "s.json"))
        self.app.paths = self.app.store.data.setdefault("paths", {})
        self.app.pids, self.app.retry_unblock, self.app.saved = {}, 0.0, 0.0
        self.app.retry_pause, self.app.retry_block, self.app.mini = {}, {}, None
        self.app.firewall_off, self.app.watching = [], None
        self.app.refresh = mock.Mock()
        self.app.selected = lambda: "a.exe"
        self.app.root = mock.Mock()
        self.app.alert = mock.Mock()
        self.program = os.path.join(folder.name, "a.exe")
        open(self.program, "w").close()
        self.app.paths["a.exe"] = [self.program]

    def saved_state(self):
        return core.Store(self.app.store.path).data

    def test_path_is_on_disk_before_the_rule(self):
        def block(path):
            self.assertEqual(self.saved_state()["blocked"], {"a.exe": [path]})

        with mock.patch.object(main.winnet, "block", block):
            self.assertIsNone(self.app.block("a.exe"))

    def test_rule_left_by_failed_rollback_stays_listed(self):
        for remains, expected in ((True, {"a.exe": [self.program]}), (False, {})):
            with mock.patch.object(main.winnet, "block", side_effect=OSError("no")), \
                    mock.patch.object(main.winnet, "is_blocked", return_value=remains):
                self.assertEqual(self.app.block("a.exe"), "no")
            self.assertEqual(self.saved_state()["blocked"], expected)

    def test_no_rule_if_it_cannot_be_recorded(self):
        with mock.patch.object(self.app.store, "save", side_effect=OSError("full")), \
                mock.patch.object(main.winnet, "is_blocked", return_value=False), \
                mock.patch.object(main.winnet, "block") as block:
            self.assertEqual(self.app.block("a.exe"), "full")
        block.assert_not_called()
        self.assertEqual(self.app.store.data["blocked"], {})

    def test_retry_keeps_the_block_of_todays_limit(self):
        data = self.app.store.data
        data["blocked"] = {"a.exe": [self.program]}
        data["auto_blocked"] = {"a.exe": "2000-01-01"}
        self.app.store.set_limit("a.exe", 1, True)
        self.app.store.add("a.exe", 2_000_000, 0)
        with mock.patch.object(main.winnet, "unblock", side_effect=OSError("busy")), \
                mock.patch.object(main.winnet, "is_blocked", return_value=True):
            self.app.check_limits()
        self.assertEqual(data["auto_blocked"], {"a.exe": core.today()})
        self.app.retry_unblock = 0.0
        with mock.patch.object(main.winnet, "unblock") as unblock:
            self.app.check_limits()
        unblock.assert_not_called()
        self.assertIn("a.exe", data["blocked"])

    def test_last_used_path_is_last(self):
        paths = {1: "/one/b.exe", 2: "/two/b.exe"}
        with mock.patch.object(main.winnet, "process_path", paths.get):
            for pid in (1, 2, 1):  # the last call is answered from the cache
                self.app.name_of(pid)
        self.assertEqual(self.app.paths["b.exe"], ["/two/b.exe", "/one/b.exe"])

    def pause(self, minutes=60):
        with mock.patch.object(main.winnet, "block"):
            self.app.pause_selected(minutes)

    def test_pause_ends_by_itself(self):
        self.pause()
        with mock.patch.object(main.winnet, "unblock") as unblock:
            self.app.check_pauses()
            unblock.assert_not_called()
            self.app.store.data["pause"]["a.exe"] = 0
            self.app.check_pauses()
        unblock.assert_called_once_with(self.program)
        self.assertEqual(self.app.store.data["blocked"], {})
        self.assertEqual(self.app.store.data["pause"], {})

    def test_failed_end_of_pause_is_retried(self):
        self.pause()
        self.app.store.data["pause"]["a.exe"] = 0
        with mock.patch.object(main.winnet, "unblock", side_effect=OSError("busy")):
            self.app.check_pauses()
        self.assertIn("a.exe", self.saved_state()["pause"])
        self.app.retry_pause.clear()
        with mock.patch.object(main.winnet, "unblock"):
            self.app.check_pauses()
        self.assertEqual(self.saved_state()["blocked"], {})

    def test_pause_does_not_open_a_program_over_its_limit(self):
        self.pause()
        self.app.store.set_limit("a.exe", 1, True)
        self.app.store.add("a.exe", 2_000_000, 0)
        with mock.patch.object(main.winnet, "block"), \
                mock.patch.object(main.winnet, "is_blocked", return_value=True):
            self.app.check_limits()
        self.assertEqual(self.app.store.data["pause"], {})
        self.assertIn("a.exe", self.app.store.data["auto_blocked"])

    def test_warn_only_limit_leaves_the_pause_temporary(self):
        self.pause()
        self.app.store.set_limit("a.exe", 1, False)
        self.app.store.add("a.exe", 2_000_000, 0)
        self.app.check_limits()
        self.assertIn("a.exe", self.app.store.data["pause"])

    def test_failed_limit_block_is_retried(self):
        self.app.store.set_limit("a.exe", 1, True)
        self.app.store.add("a.exe", 2_000_000, 0)
        with mock.patch.object(main.winnet, "block", side_effect=OSError("no")), \
                mock.patch.object(main.winnet, "is_blocked", return_value=False):
            self.app.check_limits()
        self.assertEqual(self.app.store.data["blocked"], {})
        self.app.retry_block["a.exe"] = 0
        with mock.patch.object(main.winnet, "block") as block:
            self.app.check_limits()
        block.assert_called_once_with(self.program)
        self.assertEqual(self.app.store.data["auto_blocked"], {"a.exe": core.today()})
        self.assertEqual(self.app.retry_block, {})

    def test_update_policy_is_recorded_before_the_change(self):
        def change(_):
            self.assertIsNone(self.saved_state()["p2p_before"])
            raise OSError("denied")

        with mock.patch.object(main.messagebox, "askyesno", return_value=True), \
                mock.patch.object(main.messagebox, "showerror"), \
                mock.patch.object(main.winnet, "get_p2p_policy", return_value=None), \
                mock.patch.object(main.winnet, "set_p2p_policy", change):
            self.app.p2p()
        self.assertNotIn("p2p_before", self.app.store.data)

    def add_program(self, name):
        path = os.path.join(os.path.dirname(self.program), name)
        open(path, "w").close()
        self.app.paths[name] = [path]
        return path

    def test_free_channel_pauses_only_known_background_programs(self):
        steam = self.add_program("steam.exe")
        self.add_program("chrome.exe")
        self.add_program("dropbox.exe")
        self.app.store.data["blocked"]["dropbox.exe"] = ["x"]  # by hand
        with mock.patch.object(main.messagebox, "askyesno", return_value=True), \
                mock.patch.object(main.winnet, "block") as block:
            self.app.free_channel()
        block.assert_called_once_with(steam)
        self.assertEqual(list(self.app.store.data["pause"]), ["steam.exe"])
        self.assertAlmostEqual(self.app.store.data["pause"]["steam.exe"],
                               time.time() + 3600, delta=5)

    def test_free_channel_can_be_cancelled(self):
        self.add_program("steam.exe")
        with mock.patch.object(main.messagebox, "askyesno", return_value=False), \
                mock.patch.object(main.winnet, "block") as block:
            self.app.free_channel()
        block.assert_not_called()

    def test_lift_pauses_keeps_other_blocks(self):
        self.pause()
        self.app.store.data["blocked"]["b.exe"] = ["b"]
        with mock.patch.object(main.winnet, "unblock"):
            self.app.lift_pauses()
        self.assertEqual(self.app.store.data["pause"], {})
        self.assertEqual(self.app.store.data["blocked"], {"b.exe": ["b"]})

    def test_pause_during_a_block_retry_does_not_open_access(self):
        self.app.store.set_limit("a.exe", 1, True)
        self.app.store.add("a.exe", 2_000_000, 0)
        self.app.store.data["alerted"]["a.exe"] = core.today()
        self.app.retry_block["a.exe"] = 0
        self.pause()
        self.app.check_limits()
        self.assertEqual(self.app.store.data["pause"], {})
        self.assertEqual(self.app.store.data["auto_blocked"], {"a.exe": core.today()})
        self.assertIn("a.exe", self.app.store.data["blocked"])

    def test_last_second_is_saved_on_exit(self):
        counted = {}
        monitor = self.app.monitor = mock.Mock()
        # ETW hands over its buffers while the session is being stopped.
        monitor.stop.side_effect = lambda: counted.update({1: [10, 20]})
        monitor.drain.side_effect = lambda: dict(counted)
        self.app.after_id = None
        with mock.patch.object(main.winnet, "process_path",
                               return_value="/x/b.exe"):
            self.app.close()
        self.assertEqual(self.saved_state()["days"][core.today()]["b.exe"], [10, 20])
        self.app.root.destroy.assert_called_once()


class NewToolsTests(unittest.TestCase):
    def test_timeout_is_an_ordinary_error(self):
        with mock.patch("subprocess.run",
                        side_effect=subprocess.TimeoutExpired("x", 60)):
            self.assertRaises(OSError, winnet.run, ["x"])

    def test_wlan_structure_sizes(self):
        for kind, size in ((wlan.Connection, 604), (wlan.Interface, 532),
                           (wlan.BssEntry, 360)):
            self.assertEqual(C.sizeof(kind), size, kind.__name__)
        self.assertEqual(wlan.InterfaceList.first.offset, 8)
        self.assertEqual(wlan.BssList.first.offset, 8)

    def test_wifi_details(self):
        connection = wlan.Connection()
        a = connection.association
        a.ssid.length, a.phy, a.quality = 4, 10, 40
        a.ssid.raw[:4] = b"Home"
        a.rx_kbit = a.tx_kbit = 866_700
        connection.security.enabled, connection.security.auth = 1, 7
        info = wlan.describe(connection, 36, -70, 5_180_000)
        self.assertEqual((info["ssid"], info["band"], info["security"]),
                         ("Home", "5 ГГц", "WPA2"))
        text = "\n".join(core.link_report(
            {"name": "Wi-Fi", "gateway": "192.168.0.1"}, {}, info, [2, None]))
        for part in ("867 Мбит/с", "сеть «Home», Wi-Fi 6", "канал 36",
                     "-70 дБм", "Сигнал слабый", "2 мс, потери 50%"):
            self.assertIn(part, text)

    def test_band(self):
        self.assertEqual(wlan.band(2_437_000), "2,4 ГГц")
        self.assertEqual(wlan.band(6_115_000), "6 ГГц")
        self.assertIsNone(wlan.band(None, 5))  # 2.4 and 6 GHz both have it

    def fake_wlanapi(self, status=0):
        guid = bytes(range(16))
        connection = wlan.Connection()
        a = connection.association
        a.ssid.length, a.phy, a.quality = 1, 8, 90
        a.ssid.raw[0] = ord("N")
        a.bssid[:] = [1, 2, 3, 4, 5, 6]
        interfaces = C.create_string_buffer(8 + C.sizeof(wlan.Interface))
        C.c_uint32.from_buffer(interfaces).value = 1
        item = wlan.Interface.from_buffer(interfaces, 8)
        item.guid[:], item.state = guid, wlan.CONNECTED
        networks = C.create_string_buffer(8 + 2 * C.sizeof(wlan.BssEntry))
        C.c_uint32.from_buffer(networks, 4).value = 2
        other = wlan.BssEntry.from_buffer(networks, 8)
        other.frequency_khz = 2_412_000
        ours = wlan.BssEntry.from_buffer(networks, 8 + C.sizeof(wlan.BssEntry))
        ours.bssid[:], ours.frequency_khz = list(a.bssid), 6_115_000
        answers = {wlan.CURRENT_CONNECTION: bytes(connection),
                   wlan.CHANNEL_NUMBER: bytes(C.c_uint32(33)),
                   wlan.RSSI: bytes(C.c_int32(-48))}
        keep = []

        def give(target, buffer):
            keep.append(buffer)
            target._obj.value = C.addressof(buffer)
            return 0

        def query(handle, guid, opcode, reserved, size, data, kind):
            if status:
                return status
            size._obj.value = len(answers[opcode])
            return give(data, C.create_string_buffer(answers[opcode],
                                                     len(answers[opcode])))

        functions = {
            "WlanOpenHandle": lambda *args: 0,
            "WlanCloseHandle": lambda *args: 0,
            "WlanFreeMemory": lambda *args: None,
            "WlanEnumInterfaces": lambda h, r, data: give(data, interfaces),
            "WlanQueryInterface": query,
            "WlanGetNetworkBssList": lambda *args: give(args[-1], networks)}
        return mock.patch.object(
            wlan.C, "WinDLL", create=True,
            return_value=types.SimpleNamespace(**functions))

    def test_wifi_reads_the_windows_answers(self):
        with self.fake_wlanapi():
            found = wlan.wifi()
        info = found["03020100-0504-0706-0809-0a0b0c0d0e0f"]
        self.assertEqual(
            (info["ssid"], info["band"], info["channel"], info["rssi"]),
            ("N", "6 ГГц", 33, -48))

    def test_wifi_without_location_access(self):
        with self.fake_wlanapi(wlan.ACCESS_DENIED):
            self.assertRaises(PermissionError, wlan.wifi)

    def serve(self, body, status=200):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except OSError:
                    pass

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        return f"http://127.0.0.1:{server.server_port}/file"

    def test_speed_falls_back_to_the_next_server(self):
        bad, good = self.serve(b"no", 403), self.serve(bytes(1024 * 1024))
        with mock.patch.dict(os.environ, {"no_proxy": "*"}):
            result = speed.measure((("bad", bad), ("good", good)),
                                   seconds=1.5, warmup=0.3)
            self.assertEqual(result["server"], "good")
            self.assertGreater(result["mbit"], 0)
            self.assertRaises(OSError, speed.measure, (("bad", bad),),
                              seconds=1, warmup=0.3)

    def test_speed_respects_the_traffic_cap(self):
        url = self.serve(bytes(1024 * 1024))
        with mock.patch.dict(os.environ, {"no_proxy": "*"}):
            result = speed.measure((("s", url),), seconds=5,
                                   max_bytes=4 * 1024 * 1024)
        self.assertLess(result["bytes"], 6 * 1024 * 1024)



class ForecastTests(unittest.TestCase):
    def store(self, days, limit=0, start=1):
        store = core.Store(os.path.join(tempfile.mkdtemp(), "s.json"))
        store.set_month_limit(limit, start)
        for day in days:
            store.add("a.exe", 0, 1024 * 1024, day=day)
        return store

    def test_needs_some_days(self):
        self.assertIsNone(self.store([]).forecast("2026-04-05"))
        self.assertIsNone(self.store(["2026-04-04"]).forecast("2026-04-05"))

    def test_pace_is_counted_from_the_first_day_with_data(self):
        days = ["2026-04-11", "2026-04-12", "2026-04-13", "2026-04-14"]
        found = self.store(days).forecast("2026-04-14")
        # 1 MB a day, 16 days left in April after the 14th
        self.assertEqual(found, {"total": 20 * 1024 * 1024, "runs_out": None})

    def test_day_on_which_the_limit_runs_out(self):
        days = ["2026-04-01", "2026-04-02", "2026-04-03"]
        self.assertEqual(self.store(days, 10).forecast("2026-04-03")["runs_out"],
                         "2026-04-10")
        self.assertIsNone(self.store(days, 31).forecast("2026-04-03")["runs_out"])
        self.assertIsNone(self.store(days, 2).forecast("2026-04-03")["runs_out"])

    def test_period_that_starts_on_the_31st(self):
        days = ["2026-02-28", "2026-03-01", "2026-03-02"]
        found = self.store(days, start=31).forecast("2026-03-02")
        # the period runs from 28 February to 30 March
        self.assertEqual(found["total"], 31 * 1024 * 1024)


class WatchTests(unittest.TestCase):
    def test_one_failure_is_not_an_outage(self):
        outages = watch.Outages()
        self.assertIsNone(outages.feed(False, 0))
        self.assertIsNone(outages.feed(True, 5))

    def test_outage_has_start_and_end(self):
        outages = watch.Outages()
        self.assertIsNone(outages.feed(False, 10))
        self.assertEqual(outages.feed(False, 15), ("down", 10))
        self.assertIsNone(outages.feed(False, 20))
        self.assertEqual(outages.feed(True, 25), ("up", 10, 25))

    def test_sleep_is_not_counted(self):
        outages = watch.Outages()
        outages.feed(False, 10)
        outages.feed(False, 15)
        self.assertEqual(outages.feed(True, 9000), ("up", 10, 15))

    def test_online_needs_only_one_server(self):
        server = socket.socket()
        server.bind(("127.0.0.1", 0))
        server.listen()
        good = server.getsockname()
        closed = socket.socket()
        closed.bind(("127.0.0.1", 0))
        bad = closed.getsockname()
        closed.close()
        try:
            self.assertTrue(watch.online((bad, good), 1))
            self.assertFalse(watch.online((bad,), 1))
        finally:
            server.close()


class UpdateTests(unittest.TestCase):
    def answer(self, value):
        return mock.patch("urllib.request.urlopen",
                          return_value=io.BytesIO(json.dumps(value).encode()))

    def test_only_a_newer_release_is_reported(self):
        for tag, found in (("v1.10.0", "1.10.0"), ("v1.4.0", None), ("v1.3.9", None)):
            with self.answer({"tag_name": tag, "html_url": "file:///evil"}):
                result = update.newer("1.4.0")
            self.assertEqual(result and result[0], found)
            if found:
                self.assertTrue(result[1].startswith("https://github.com/"))

    def test_unexpected_answers_are_errors(self):
        for value in ([], {}, {"tag_name": "latest"}, {"tag_name": "v1.2.3&calc"}):
            with self.answer(value):
                self.assertRaises(ValueError, update.newer, "1.4.0")


class Version14Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.state = os.path.join(folder.name, "state.json")
        self.program = os.path.join(folder.name, "a.exe")
        open(self.program, "w").close()
        self.app = self.open()

    def open(self):
        root = tk.Tk()
        root.withdraw()
        with mock.patch.object(main.TrafficMonitor, "start"):
            app = main.App(root, data_path=self.state)
        app.paths["a.exe"] = [self.program]
        self.addCleanup(self.destroy, app)
        return app

    def destroy(self, app):
        app.stop_watch()
        try:
            app.root.after_cancel(app.after_id)
            app.root.update_idletasks()  # or a later test reports them
            app.root.destroy()
        except tk.TclError:
            pass

    def over_limit(self):
        self.app.store.set_limit("a.exe", 1, True)
        self.app.store.add("a.exe", 2_000_000, 0)
        with mock.patch.object(main.winnet, "block", side_effect=OSError("no")), \
                mock.patch.object(main.winnet, "is_blocked", return_value=False):
            self.app.check_limits()

    def test_failed_limit_block_is_retried_after_a_restart(self):
        self.over_limit()
        self.app.save()
        with mock.patch.object(main.winnet, "block") as block:
            again = self.open()  # the first tick retries
        block.assert_called_once_with(self.program)
        self.assertIn("a.exe", again.store.data["auto_blocked"])
        self.assertEqual(again.store.data["retry"], {})

    def test_manual_block_cancels_the_retry(self):
        self.over_limit()
        with mock.patch.object(main.messagebox, "askyesno", return_value=True), \
                mock.patch.object(main.winnet, "block"), \
                mock.patch.object(self.app, "selected", return_value="a.exe"):
            self.app.block_selected()
        self.assertEqual((self.app.retry_block, self.app.store.data["retry"]), ({}, {}))

    def test_pause_covers_a_new_path(self):
        with mock.patch.object(main.winnet, "block"):
            self.app.start_pause("a.exe", 60)
        moved = os.path.join(self.folder, "new.exe")
        open(moved, "w").close()
        self.app.paths["a.exe"].append(moved)
        with mock.patch.object(main.winnet, "block") as block, \
                mock.patch.object(main.winnet, "is_blocked", return_value=True):
            self.app.cover_new_paths()
        block.assert_called_once_with(moved)
        self.assertIn("a.exe", self.app.store.data["pause"])

    def test_permanent_block_is_left_to_the_user(self):
        self.app.store.data["blocked"]["a.exe"] = ["/old/a.exe"]
        with mock.patch.object(main.winnet, "block") as block:
            self.app.cover_new_paths()
        block.assert_not_called()

    def test_stopped_monitor_is_restarted_once_a_minute(self):
        monitor = self.app.monitor = mock.Mock()
        monitor.alive.return_value = False
        self.app.monitor_tried = float("-inf")
        self.app.check_monitor()
        self.app.check_monitor()
        monitor.start.assert_called_once()

    def test_outage_in_progress_is_saved_when_watching_stops(self):
        with mock.patch.object(main.watch, "online", return_value=False):
            self.app.toggle_watch()
        stop = self.app.watching
        now = time.time()
        self.app.watch_result(stop, False, now - 30)
        self.app.watch_result(stop, False, now - 25)
        self.app.toggle_watch()
        self.app.watch_result(stop, False, now)  # late answer
        outages = core.Store(self.state).data["outages"]
        self.assertEqual(len(outages), 1)
        self.assertAlmostEqual(outages[0][1] - outages[0][0], 30, delta=2)
        self.app.show_outages()
        self.assertIn("Обрывов: 1", "\n".join(self.app.log_lines))

    def test_speed_tests_are_kept(self):
        for mbit in range(25):
            self.app.speed_done({"mbit": mbit, "server": "x", "bytes": 1})
        tests = core.Store(self.state).data["speed_tests"]
        self.assertEqual((len(tests), tests[-1][1]), (core.KEEP_SPEED_TESTS, 24))
        self.app.show_speed_tests()

    def test_damaged_new_sections_are_cleaned(self):
        with open(self.state, "w", encoding="utf-8") as f:
            json.dump({"speed_tests": [[1, 2.5, "s"], [1, "x", "s"], 5],
                       "outages": [[5, 9], [9, 5], "x"], "watch": "yes",
                       "retry": {"a.exe": 1}}, f)
        store = core.Store(self.state)
        self.assertEqual(store.data["speed_tests"], [[1, 2.5, "s"]])
        self.assertEqual(store.data["outages"], [[5, 9]])
        self.assertNotIn("watch", store.data)
        self.assertEqual(store.data["retry"], {})

    def test_unused_paths_are_forgotten(self):
        store = self.app.store
        store.data["paths"] = {"gone.exe": ["g"], "kept.exe": ["k"]}
        store.add("kept.exe", 1, 1)
        store.prune_paths()
        self.assertEqual(list(store.data["paths"]), ["kept.exe"])

    def test_removing_the_month_limit_asks_one_question(self):
        with mock.patch("handy.simpledialog.askstring",
                        return_value="0") as ask:
            self.app.month_limit()
        ask.assert_called_once()

class Version15Tests(Version14Tests):
    """Network priority and the bugs fixed in 1.5.0."""

    # The parent tests run once in their own class.
    test_failed_limit_block_is_retried_after_a_restart = None
    test_manual_block_cancels_the_retry = None
    test_pause_covers_a_new_path = None
    test_permanent_block_is_left_to_the_user = None
    test_stopped_monitor_is_restarted_once_a_minute = None
    test_outage_in_progress_is_saved_when_watching_stops = None
    test_speed_tests_are_kept = None
    test_damaged_new_sections_are_cleaned = None
    test_unused_paths_are_forgotten = None
    test_removing_the_month_limit_asks_one_question = None

    def setUp(self):
        super().setUp()
        self.blocked = set()
        self.qos = []
        for name, fake in (
                ("block", self.blocked.add), ("unblock", self.blocked.discard),
                ("is_blocked", lambda p: p in self.blocked),
                ("set_qos", self.qos.append)):
            patch = mock.patch.object(main.winnet, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        self.other = {}
        for name in ("onedrive.exe", "steam.exe", "game.exe"):
            self.other[name] = os.path.join(self.folder, name)
            open(self.other[name], "w").close()
            self.app.paths[name] = [self.other[name]]

    def step(self, speed=100_000):
        if self.app.qos_thread:
            self.app.qos_thread.join(5)
        while not self.app.jobs.empty():
            self.app.jobs.get()()
        self.app.speed = {"game.exe": speed}
        self.app.priority_step()
        if self.app.qos_thread:
            self.app.qos_thread.join(5)

    def idle(self):
        self.app.priority_seen = float("-inf")
        self.step(0)

    def held(self):
        return set(self.app.store.data.get("priority_blocked", {}))

    def test_acts_only_while_the_program_uses_the_network(self):
        self.app.set_priority("game.exe", True)
        self.assertEqual(self.blocked, set())
        self.assertEqual(self.qos[-1], (("game.exe", "priority"),))
        self.step()
        self.assertEqual(self.held(), {"onedrive.exe"})  # never a launcher
        self.assertIn(("steam.exe", "throttle"), self.qos[-1])
        self.idle()
        self.assertEqual((self.blocked, self.held()), (set(), set()))
        self.assertEqual(self.qos[-1], (("game.exe", "priority"),))

    def test_soft_mode_blocks_nothing(self):
        self.app.set_priority("game.exe", False)
        self.step()
        self.assertEqual(self.blocked, set())
        self.assertIn(("onedrive.exe", "throttle"), self.qos[-1])

    def test_removing_the_priority_removes_everything(self):
        self.app.set_priority("game.exe", True)
        self.step()
        self.app.clear_priority()
        self.step()
        self.assertEqual((self.blocked, self.qos[-1]), (set(), ()))

    def test_users_own_block_is_never_lifted(self):
        self.app.block("onedrive.exe")
        self.app.set_priority("game.exe", True)
        self.step()
        self.idle()
        self.assertIn("onedrive.exe", self.app.store.data["blocked"])

    def test_manual_unblock_wins(self):
        self.app.set_priority("game.exe", True)
        self.step()
        self.app.selected = lambda: "onedrive.exe"
        self.app.unblock_selected()
        self.step()
        self.assertEqual(self.blocked, set())

    def test_limit_takes_over_the_priority_block(self):
        self.app.set_priority("game.exe", True)
        self.step()
        self.app.store.set_limit("onedrive.exe", 1, True)
        self.app.store.add("onedrive.exe", 2_000_000, 0)
        self.app.check_limits()
        self.idle()
        self.assertIn("onedrive.exe", self.app.store.data["blocked"])
        self.assertIn("onedrive.exe", self.app.store.data["auto_blocked"])

    def test_pause_takes_over_the_priority_block(self):
        self.app.set_priority("game.exe", True)
        self.step()
        self.app.selected = lambda: "onedrive.exe"
        self.app.pause_selected(60)
        self.idle()
        self.assertIn("onedrive.exe", self.app.store.data["blocked"])
        self.assertIn("onedrive.exe", self.app.store.data["pause"])

    def test_leftover_of_a_crash_is_released(self):
        self.app.set_priority("game.exe", True)
        self.step()
        self.app.save()
        again = self.open()
        self.assertEqual(again.store.data["blocked"], {})

    def test_exit_leaves_nothing_but_keeps_the_choice(self):
        self.app.set_priority("game.exe", True)
        self.step()
        with mock.patch.object(self.app.monitor, "stop"):
            self.app.close()
        self.assertEqual((self.blocked, self.qos[-1]), (set(), ()))
        state = core.Store(self.state)
        self.assertIsNone(state.damaged_copy)
        self.assertEqual(state.data["priority"],
                         {"name": "game.exe", "hard": True})

    def test_qos_failure_is_reported_once_and_retried(self):
        self.app.alert = mock.Mock()
        with mock.patch.object(main.winnet, "set_qos",
                               side_effect=OSError("no module")):
            self.app.set_priority("game.exe", False)
            self.step(0)
            self.app.qos_retry = 0
            self.step(0)
            self.step(0)
        self.assertEqual(self.app.alert.call_count, 1)

    def test_qos_script_quotes_names(self):
        script = winnet.qos_script((("o'game.exe", "priority"),
                                    ("b.exe", "throttle")))
        self.assertIn("'o''game.exe' -DSCPAction 46", script)
        self.assertIn("'b.exe' -ThrottleRateActionBitsPerSecond 1000000", script)

    def test_unreachable_firewall_is_not_reported_as_unblocked(self):
        mock.patch.stopall()
        failed = types.SimpleNamespace(returncode=1)
        with mock.patch.object(winnet, "netsh", return_value=failed), \
                mock.patch.object(winnet, "run", return_value=failed), \
                mock.patch.object(winnet, "system_exe", return_value="netsh"):
            self.assertRaises(OSError, winnet.unblock, "C:/a.exe")

    def test_state_with_a_bom_is_read(self):
        with open(self.state, "w", encoding="utf-8-sig") as f:
            json.dump({"blocked": {"a.exe": ["C:/a.exe"]}}, f)
        store = core.Store(self.state)
        self.assertIsNone(store.damaged_copy)
        self.assertIn("a.exe", store.data["blocked"])

    def test_name_that_utf8_cannot_encode_is_saved(self):
        store = core.Store(self.state)
        store.add("a\udc80.exe", 1, 1)
        store.save()
        self.assertIn("a\udc80.exe", core.Store(self.state).usage())
        store.export_csv(os.path.join(self.folder, "h.csv"))

    def test_reused_pid_does_not_inherit_an_old_name(self):
        self.app.pids = {7: ("old.exe", 0.0, None)}
        with mock.patch.object(main.winnet, "process_path", return_value=None), \
                mock.patch("time.monotonic", return_value=1000.0):
            self.assertNotEqual(self.app.name_of(7), "old.exe")
        self.app.pids = {7: ("old.exe", 990.0, None)}
        with mock.patch.object(main.winnet, "process_path", return_value=None), \
                mock.patch("time.monotonic", return_value=1001.0):
            self.assertEqual(self.app.name_of(7), "old.exe")


class AutoLimitTests(Version15Tests):
    """Automatic sharing of the channel."""

    # The priority tests run once in their own class.
    for _name in [n for n in vars(Version15Tests) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def setUp(self):
        super().setUp()
        self.limit_value = None
        self.front = None
        for name, fake in (
                ("get_update_limit", lambda: self.limit_value),
                ("set_update_limit", lambda v: setattr(self, "limit_value", v)),
                ("foreground_name", lambda: self.front),
                ("idle_seconds", lambda: 0.0)):
            patch = mock.patch.object(main.winnet, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        patch = mock.patch.object(main.AutoLimit, "start_latency")
        patch.start()
        self.addCleanup(patch.stop)

    def run_step(self, **down):
        self.app.flows = {f"{n}.exe": (0, v) for n, v in down.items()}
        self.app.auto_step(1.0)

    def held(self):
        return set(self.app.store.data.get("auto_held", {}))

    def test_heavy_background_download_is_paused_then_released(self):
        self.app.set_auto(True)
        self.run_step(onedrive=5_000_000)
        self.assertEqual(self.held(), {"onedrive.exe"})
        self.assertIn(self.other["onedrive.exe"], self.blocked)
        self.app.auto_until["onedrive.exe"] = 0
        self.run_step()
        self.assertEqual(self.held(), set())
        self.assertEqual(self.blocked, set())

    def test_light_traffic_and_other_programs_are_left_alone(self):
        self.app.set_auto(True)
        for _ in range(20):
            self.run_step(onedrive=2_000, game=900_000)
        self.assertEqual(self.blocked, set())

    def test_program_in_front_is_not_touched_and_is_released(self):
        self.app.set_auto(True)
        self.front = "onedrive.exe"
        self.run_step(onedrive=5_000_000)
        self.assertEqual(self.blocked, set())
        self.front = None
        self.run_step(onedrive=5_000_000)
        self.assertTrue(self.blocked)
        self.front = "onedrive.exe"
        self.run_step()
        self.assertEqual(self.blocked, set())

    def test_user_marks(self):
        self.app.set_auto(True)
        self.app.mark_auto("onedrive.exe", "keep")
        self.app.mark_auto("game.exe", "bg")
        self.run_step(onedrive=5_000_000, game=5_000_000)
        self.assertEqual(self.held(), {"game.exe"})

    def test_switching_off_releases_everything(self):
        self.limit_value = 77
        self.app.set_auto(True)
        self.run_step(onedrive=5_000_000)
        self.assertNotEqual(self.limit_value, 77)
        self.app.set_auto(False)
        self.assertEqual(self.blocked, set())
        self.assertEqual(self.limit_value, 77)
        self.assertNotIn("do_before", self.app.store.data)

    def test_block_left_by_a_crash_is_lifted(self):
        self.app.set_auto(True)
        self.run_step(onedrive=5_000_000)
        self.app.save()
        again = self.open()
        again.auto_step(1.0)
        self.assertEqual(again.store.data["blocked"], {})
        self.assertIsNone(core.Store(self.state).damaged_copy)

    def test_manual_unblock_wins(self):
        self.app.set_auto(True)
        self.run_step(onedrive=5_000_000)
        self.app.selected = lambda: "onedrive.exe"
        self.app.unblock_selected()
        self.run_step(onedrive=5_000_000)
        self.assertEqual(self.blocked, set())

    def test_manual_block_takes_over(self):
        self.app.set_auto(True)
        self.run_step(onedrive=5_000_000)
        self.app.selected = lambda: "onedrive.exe"
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            self.app.block_selected()
        self.app.set_auto(False)
        self.assertIn(self.other["onedrive.exe"], self.blocked)

    def test_upload_limit_follows_the_channel(self):
        self.app.set_auto(True)
        self.app.budget.measured(250_000)  # 2 Mbit/s
        self.app.auto_rate_at = float("-inf")
        self.run_step(onedrive=1_000)
        wanted = self.app.wanted_qos(None, False)
        self.assertEqual(wanted, (("onedrive.exe", 64_000),))
        self.assertIn("-ThrottleRateActionBitsPerSecond 64000",
                      winnet.qos_script(wanted))

    def test_priority_limit_is_smaller_on_a_narrow_channel(self):
        rule = {"name": "game.exe", "hard": False}
        self.app.store.add_speed_test(time.time(), 8, "x")
        kinds = dict(self.app.wanted_qos(rule, True))
        self.assertEqual(kinds["game.exe"], "priority")
        self.assertEqual(kinds["onedrive.exe"], 128_000)

    def test_free_channel_spares_the_priority_program(self):
        self.app.store.data["priority"] = {"name": "onedrive.exe", "hard": False}
        self.assertNotIn("onedrive.exe", self.app.background_apps())

    def test_unblock_all_cancels_pending_retries(self):
        self.app.store.data["blocked"] = {"steam.exe": [self.other["steam.exe"]]}
        self.app.queue_retry("a.exe")
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            self.app.unblock_all()
        self.assertEqual(self.app.retry_block, {})


class ChannelTests(unittest.TestCase):
    def test_background_gets_little_on_a_mobile_link(self):
        budget = auto.Budget(1_000_000)
        self.assertEqual(budget.limits(True)[0], 100_000)
        self.assertEqual(budget.limits(False)[0], 500_000)

    def test_growing_delay_cuts_the_share_and_recovers(self):
        budget = auto.Budget(1_000_000)
        for second in range(5):
            budget.delay(50, second)
        for second in range(20, 24):
            budget.delay(900, second)
        self.assertTrue(budget.congested())
        self.assertEqual(budget.factor, 0.5)
        for second in range(30, 60):
            budget.delay(50, second)
        self.assertEqual(budget.factor, 1.0)

    def test_estimate_grows_with_real_traffic(self):
        budget = auto.Budget(100_000)
        for _ in range(3):
            budget.traffic(3_000_000, 10)
        self.assertEqual(budget.down, 3_000_000)

    def test_rate_steps(self):
        self.assertEqual(auto.rate_step(1), 64_000)
        self.assertEqual(auto.rate_step(900_000), 512_000)

    def test_surrogate_in_a_path_does_not_break_rules(self):
        self.assertTrue(winnet.rule_name("C:\\a\udcff.exe").startswith("TrafficGuard_"))

    def test_sleep_is_not_counted_as_an_outage(self):
        outages = watch.Outages()
        outages.feed(False, 100)
        outages.feed(False, 105)
        self.assertEqual(outages.close(10_000), ("up", 100, 105))


class Version17Tests(Version14Tests):
    """Schedules, extra tools and the bugs fixed in 1.7.0."""

    # The parent tests run once, in their own class.
    locals().update(dict.fromkeys(
        (n for n in vars(Version14Tests) if n.startswith("test_")), None))

    def setUp(self):
        super().setUp()
        self.rules = set()
        for name, fake in (("block", self.rules.add),
                           ("unblock", self.rules.discard),
                           ("is_blocked", self.rules.__contains__)):
            patch = mock.patch.object(main.winnet, name, side_effect=fake)
            patch.start()
            self.addCleanup(patch.stop)

    def around_now(self):
        now = datetime.datetime.now()
        minute = now.hour * 60 + now.minute
        return [(minute - 60) % 1440, (minute + 60) % 1440]

    def test_time_ranges(self):
        self.assertEqual(tools.parse_range("23:00-07:00"), [1380, 420])
        self.assertEqual(tools.parse_range(" 9.30 – 10.00 "), [570, 600])
        for bad in ("", "25:00-07:00", "10:00-10:00", "10-11", "a"):
            self.assertIsNone(tools.parse_range(bad), bad)

    def test_window_over_midnight(self):
        at = datetime.datetime(2026, 5, 2, 3, 0)
        start, end = tools.schedule_window([1380, 420], at)
        self.assertEqual((start.day, end.day, end.hour), (1, 2, 7))
        self.assertIsNone(tools.schedule_window([1380, 420], at.replace(hour=7)))

    def test_schedule_pauses_once_per_window(self):
        self.assertIsNone(self.app.set_schedule("a.exe", self.around_now()))
        self.assertIn(self.program, self.rules)
        self.assertIsNotNone(self.app.scheduled_until("a.exe"))
        self.app.skip_schedule(["a.exe"])
        self.app.unblock("a.exe")
        self.app.schedule_step()
        self.assertEqual(self.rules, set())

    def test_removing_a_schedule_opens_only_its_own_pause(self):
        self.app.set_schedule("a.exe", self.around_now())
        self.app.set_schedule("a.exe", None)
        self.assertEqual(self.rules, set())
        self.app.block("a.exe")  # by the user, for good
        self.app.set_schedule("a.exe", self.around_now())
        self.app.set_schedule("a.exe", None)
        self.assertIn(self.program, self.rules)

    def test_schedule_survives_restart(self):
        self.app.set_schedule("a.exe", [60, 120])
        store = core.Store(self.state)
        self.assertEqual(store.data["schedules"], {"a.exe": [60, 120]})
        self.assertIsNone(store.damaged_copy)
        self.assertIn("a.exe", store.names())

    def test_no_automatic_block_for_unknown_processes(self):
        self.app.store.set_limit(core.UNKNOWN, 1, True)  # made by 1.6.0
        self.app.store.add(core.UNKNOWN, 2_000_000, 0)
        self.app.check_limits()
        self.assertEqual(self.app.retry_block, {})

    def test_a_locked_file_is_tried_again(self):
        real, calls = os.replace, []

        def locked_once(*args):
            calls.append(args)
            if len(calls) == 1:
                raise PermissionError("in use")
            real(*args)

        with mock.patch.object(core.os, "replace", locked_once):
            self.app.store.save()
        # The daily copy is renamed too; only the data file matters here.
        self.assertEqual(
            len([c for c in calls if c[1] == self.app.store.path]), 2)

    def test_failed_save_is_shown(self):
        with mock.patch.object(self.app.store, "save", side_effect=OSError):
            self.app.save()
            self.app.refresh_cards()
        self.assertIn("не сохраняются", self.app.status.cget("text"))
        self.app.save()
        self.assertFalse(self.app.save_failed)

    def test_netstat(self):
        text = ("Активные подключения\n  Имя  Локальный адрес\n"
                "  TCP    192.168.0.2:5000   1.1.1.1:443   ESTABLISHED   42\n"
                "  TCP    [::]:80            [::]:0        LISTENING     4\n"
                "  UDP    0.0.0.0:53         *:*                         7\n")
        found = tools.parse_netstat(text)
        self.assertEqual([c[4] for c in found], [42, 4, 7])
        lines = tools.connection_lines(found)
        self.assertEqual(lines[0], "TCP  1.1.1.1:443  ESTABLISHED")
        self.assertIn("UDP  открытый порт 53", lines)

    def test_report_escapes_names(self):
        self.app.store.add("<b>.exe", 10, 10)
        page = tools.report_html(self.app.store, 7)
        self.assertIn("&lt;b&gt;.exe", page)
        self.assertNotIn("<b>.exe", page)

    def test_settings_backup_round_trip(self):
        self.app.store.set_limit("a.exe", 5, True)
        self.app.set_schedule("a.exe", [60, 120])
        self.app.store.set_total_limit(100)
        text = tools.backup_text(self.app.store.data)
        self.app.apply_settings({})
        self.assertEqual(self.app.store.data["limits"], {})
        self.assertNotIn("total_limit", self.app.store.data)
        self.assertEqual(self.app.apply_settings(tools.read_backup(text)), [])
        self.assertEqual(self.app.store.data["limits"]["a.exe"],
                         {"mb": 5, "block": True})
        self.assertEqual(self.app.store.data["schedules"], {"a.exe": [60, 120]})
        self.assertEqual(self.app.store.data["total_limit"], 100)

    def test_foreign_settings_file(self):
        for text in ("[]", "{}", "nonsense"):
            with self.assertRaises(ValueError):
                tools.read_backup(text)
        unsafe = tools.read_backup(json.dumps({
            "trafficguard_backup": 1,
            "limits": {"svchost.exe": {"mb": 1, "block": True}},
            "schedules": {"svchost.exe": [1, 2], "a.exe": [5, 5000]}}))
        self.app.apply_settings(unsafe)
        self.assertFalse(self.app.store.data["limits"]["svchost.exe"]["block"])
        self.assertEqual(self.app.store.data.get("schedules", {}), {})

    def test_new_program_is_reported_once_and_only_if_asked(self):
        self.app.alert = mock.Mock()
        self.app.notify_step()  # a.exe appeared, the notice is off
        self.app.alert.assert_not_called()
        self.app.toggle_notify()
        self.app.paths["new.exe"] = [self.program]
        self.app.notify_step()
        self.app.notify_step()
        self.app.alert.assert_called_once()

    def test_diagnosis(self):
        self.assertIn("работает", tools.diagnosis(True, True, True, True))
        self.assertIn("DNS", tools.diagnosis(True, True, True, False))
        self.assertIn("кабель", tools.diagnosis(False, False, False, False))
        self.assertIn("провайдера", tools.diagnosis(True, True, False, False))

    def test_details_window(self):
        self.app.store.add("a.exe", 5, 5)
        self.app.refresh()
        self.app.tree.selection_set("a.exe")
        with mock.patch.object(main.winnet, "connections", return_value=[],
                               create=True):
            self.app.show_details()
            self.assertTrue(self.app.details.winfo_exists())
            self.app.close_details()
        self.assertIsNone(self.app.details)


class Version18Tests(unittest.TestCase):
    setUp = Version14Tests.setUp
    open = Version14Tests.open
    destroy = Version14Tests.destroy

    def test_periods(self):
        self.assertEqual(insight.period_dates("yesterday", day="2026-03-01"),
                         ["2026-02-28"])
        self.assertEqual(len(insight.period_dates("week", day="2026-03-01")), 7)
        dates = insight.period_dates("billing", 25, "2026-03-01")
        self.assertEqual((dates[0], dates[-1]), ("2026-02-25", "2026-03-01"))

    def test_table_shows_the_chosen_period(self):
        yesterday = insight.period_dates("yesterday")[0]
        self.app.store.add("old.exe", 10, 20, day=yesterday)
        self.app.store.add("a.exe", 1, 1)
        self.app.refresh()
        self.assertNotIn("old.exe", self.app.tree.get_children())
        self.app.set_view("week")
        self.assertIn("old.exe", self.app.tree.get_children())
        self.assertIn("7 дней", self.app.traffic_title.cget("text"))
        self.app.active_only.set(True)
        self.app.speed = {"a.exe": 5000}
        self.app.refresh()
        self.assertEqual(self.app.tree.get_children(), ("a.exe",))

    def test_daily_allowance_counts_from_the_morning(self):
        store = self.app.store
        store.set_month_limit(3100, 1)
        store.add("a.exe", 0, 100 * 1024 * 1024, day="2026-03-10")
        store.add("a.exe", 0, 5 * 1024 * 1024, day="2026-03-11")
        self.assertEqual(insight.days_left(1, "2026-03-11"), 21)
        self.assertEqual(insight.daily_allowance(store, "2026-03-11"),
                         3000 * 1024 * 1024 // 21)
        store.set_month_limit(1, 1)
        self.assertEqual(insight.daily_allowance(store, "2026-03-11"), 0)
        store.set_month_limit(0, 1)
        self.assertIsNone(insight.daily_allowance(store, "2026-03-11"))

    def test_hours_are_stored_cleaned_and_pruned(self):
        store = self.app.store
        store.add("a.exe", 3, 4, hour=23)
        store.add("a.exe", 1, 1, day="2000-01-01", hour=0)
        self.assertEqual(store.data["hours"][core.today()][23], 7)
        del store.data["days"]["2000-01-01"]
        store.save()
        self.assertEqual(list(core.Store(self.state).data["hours"]),
                         [core.today()])
        bad = {"2026-01-01": [1] * 23, "x": [0] * 24, "2026-01-02": [0] * 24}
        self.assertEqual(list(core.clean_state({"hours": bad})["hours"]),
                         ["2026-01-02"])

    def test_history_day_can_be_picked_and_released(self):
        self.app.store.add("a.exe", 5, 5, hour=1)
        self.app.show_page("history")
        self.app.pick_day(core.today())
        self.assertIn("Программы за", self.app.top_chart.title)
        self.assertEqual(self.app.hours_chart.data[1], 10)
        self.app.pick_day(core.today())
        self.assertIsNone(self.app.picked_day)

    def test_stats_skip_days_before_the_first_record(self):
        rows = [("d1", 0, 0), ("d2", 1, 3), ("d3", 0, 0)]
        self.assertEqual(insight.stats(rows), (2, ("d2", 4)))
        self.assertIsNone(insight.stats([("d1", 0, 0)]))

    def test_ping_and_download_time(self):
        found = insight.ping_stats([10, None, 20, 20])
        self.assertEqual((found["min"], found["max"], found["loss"],
                          found["jitter"]), (10, 20, 25, 5))
        self.assertIsNone(insight.ping_stats([None]))
        self.assertIn("Плохо", insight.ping_verdict(found))
        self.assertAlmostEqual(insight.transfer_seconds(1, 8), 1073.741824)

    def test_summary(self):
        self.app.store.add("a.exe", 1024, 2048)
        text = insight.summary(self.app.store)
        self.assertIn("3.0 КБ", text)
        self.assertIn("a.exe", text)

    def test_graph_range_cycles(self):
        for points in (300, 900, 60):
            self.app.next_range()
            self.assertEqual(self.app.speed_chart.POINTS, points)

    def test_upload_tests_do_not_count_as_download_capacity(self):
        self.app.upload_done({"mbit": 5.0, "server": "x", "bytes": 1})
        self.assertNotIn("speed_tests", self.app.store.data)
        self.assertEqual(len(self.app.store.data["upload_tests"]), 1)

    def test_upload_measurement(self):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                self.send_response(200)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/"
        with mock.patch("urllib.request.getproxies", return_value={}):
            found = speed.measure_upload(("local", url), 2, 1, 8 * 1024 * 1024)
        self.assertGreater(found["mbit"], 0)
        self.assertLessEqual(found["bytes"], 8 * 1024 * 1024)

    def test_translated_listening_state_is_still_a_port(self):
        lines = tools.connection_lines(
            [("TCP", "0.0.0.0:80", "0.0.0.0:0", "ABH?REN", 4)])
        self.assertEqual(lines, ["TCP  открытый порт 80"])

    def test_nothing_is_paused_again_while_exiting(self):
        self.app.store.data["pause"] = {"a.exe": 2 ** 32}
        self.app.store.data["blocked"] = {"a.exe": [self.program]}
        pending = []

        def failed(*_):
            pending.extend(self.app.root.tk.call("after", "info"))
            self.assertNotIn(self.app.after_id, pending)

        with mock.patch.object(main.messagebox, "askyesnocancel",
                               return_value=True), \
                mock.patch.object(main.messagebox, "showerror", side_effect=failed), \
                mock.patch.object(main.winnet, "unblock",
                                  side_effect=OSError("no")), \
                mock.patch.object(self.app, "end_auto"), \
                mock.patch.object(self.app, "end_priority"), \
                mock.patch.object(self.app.monitor, "stop"), \
                mock.patch.object(self.app.root, "destroy"):
            self.app.close()


class Version19Tests(unittest.TestCase):
    """Speed units, session, upload warning, layout and the 1.9 fixes."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = os.path.join(folder.name, "state.json")
        self.program = os.path.join(folder.name, "a.exe")
        open(self.program, "w").close()
        for name in ("block", "unblock", "set_qos", "is_blocked"):
            patch = mock.patch.object(main.winnet, name)
            patch.start()
            self.addCleanup(patch.stop)
        main.winnet.is_blocked.return_value = False
        self.app = self.open()

    def open(self):
        root = tk.Tk()
        root.withdraw()
        with mock.patch.object(main.TrafficMonitor, "start"):
            app = main.App(root, data_path=self.state)
        app.paths["a.exe"] = [self.program]
        app.alert = mock.Mock()
        self.addCleanup(self.destroy, app)
        return app

    def destroy(self, app):
        try:
            app.root.after_cancel(app.after_id)
            app.root.update_idletasks()  # or a later test reports them
            app.root.destroy()
        except tk.TclError:
            pass

    def test_helpers(self):
        self.assertEqual(insight.parse_number(" 1,5 "), 1.5)
        for bad in ("", None, "a", "-1", "0", "nan", "inf"):
            self.assertIsNone(insight.parse_number(bad), bad)
        for text, expected in (
                ("https://example.com/a?b", ("example.com", None)),
                (" 1.1.1.1:443 ", ("1.1.1.1", 443)),
                ("[::1]:80", ("::1", 80)), ("::1", ("::1", None)),
                ("host:99999", ("host", None))):
            self.assertEqual(insight.split_address(text), expected, text)
        self.assertEqual(insight.parse_trace("ip=10.0.0.1\nloc=RU\n"),
                         ("10.0.0.1", "RU"))
        self.assertIsNone(insight.parse_trace("<html>"))
        self.assertEqual(insight.bit_rate(125_000), "1.0 Мбит/с")

    def test_comparison_needs_the_whole_earlier_period(self):
        store = core.Store(self.state)
        for day, size in (("2026-01-01", 100), ("2026-01-08", 150)):
            store.add("a.exe", 0, size, day)
        self.assertEqual(insight.compare(store, 7, "2026-01-14"), 50)
        self.assertIsNone(insight.compare(store, 7, "2026-01-13"))
        self.assertIsNone(insight.compare(store, core.KEEP_DAYS, "2026-01-14"))

    def test_quiet_selected_program_stays_in_the_active_table(self):
        self.app.store.add("a.exe", 1, 1)
        self.app.refresh()
        self.app.tree.selection_set("a.exe")
        self.app.active_only.set(True)
        self.app.refresh()
        self.assertEqual(self.app.tree.selection(), ("a.exe",))

    def test_running_pause_gets_a_new_end(self):
        self.app.pause_selected(15, "a.exe")
        first = self.app.store.data["pause"]["a.exe"]
        self.app.pause_selected(60, "a.exe")
        self.assertGreater(self.app.store.data["pause"]["a.exe"], first)

    def test_custom_pause_keeps_the_program_chosen_before_the_box(self):
        self.app.selected = lambda: "a.exe"

        def answer(*_, **__):
            self.app.selected = lambda: None
            return "5"

        with mock.patch("extras.simpledialog.askstring", answer):
            self.app.pause_custom()
        self.assertIn("a.exe", self.app.store.data["pause"])

    def test_exit_can_be_cancelled(self):
        self.app.pause_selected(60, "a.exe")
        with mock.patch.object(main.messagebox, "askyesnocancel",
                               return_value=None):
            self.app.close()
        self.assertTrue(self.app.root.winfo_exists())
        self.assertIn("a.exe", self.app.store.data["pause"])

    def test_heavy_upload_is_reported_once(self):
        self.app.store.data["upload_alert"] = True
        self.app.flows = {"a.exe": (150 * 1024 * 1024, 0)}
        for moment in (0, 10, 20):
            self.app.upload_step(moment)
        self.assertEqual(self.app.alert.call_count, 1)

    def test_slow_upload_is_not_reported(self):
        self.app.store.data["upload_alert"] = True
        self.app.flows = {"a.exe": (150 * 1024 * 1024, 0)}
        self.app.upload_step(0)
        self.app.upload_step(polish.UPLOAD_PERIOD + 1)
        self.app.alert.assert_not_called()

    def test_session_counter(self):
        self.app.flows = {"a.exe": (10, 20)}
        self.app.session_step(1.0)
        self.app.session_step(2.0)
        self.assertEqual((self.app.session, self.app.session_peak),
                         ([20, 40], 30))
        self.app.reset_session()
        self.assertEqual(self.app.session, [0, 0])

    def test_layout_and_units_survive_a_restart(self):
        self.app.show_page("history")
        self.app.sort = ("app", False)
        self.app.period_key = "week"
        self.app.store.data["speed_bits"] = True
        self.app.remember_ui()
        self.app.save()
        again = self.open()
        self.assertEqual((again.page, again.sort, again.period_key),
                         ("history", ("app", False), "week"))
        self.assertIn("бит/с", again.rate(10))
        self.assertIsNone(again.store.damaged_copy)

    def test_bad_layout_is_dropped(self):
        found = core.clean_state({"ui": {
            "page": [], "sort": [{}, 1], "period": {}, "history_days": [7],
            "geometry": 5, "mini": ["1", 2], "active_only": "yes"}})
        self.assertEqual(found["ui"], {})


class Version110Tests(unittest.TestCase):
    """Journal, quiet mode, notes, hidden programs, downloads, fixes."""

    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def test_state_keeps_the_new_sections_and_drops_bad_values(self):
        data = core.clean_state({
            "events": [[1, "a"], [1], "x", [2, "y" * 999]],
            "notes": {"a.exe": "my", "b.exe": "", "c.exe": 5},
            "hidden": {"a.exe": True, "b.exe": 1}, "quiet": True})
        self.assertEqual(data["events"], [[1, "a"]])
        self.assertEqual(data["notes"], {"a.exe": "my"})
        self.assertEqual(data["hidden"], {"a.exe": True})
        self.assertTrue(data["quiet"])

    def test_journal_is_short_and_newest_first(self):
        data = {}
        for i in range(core.KEEP_EVENTS + 5):
            journal.add_event(data, i, f"event\n{i}")
        self.assertEqual(len(data["events"]), core.KEEP_EVENTS)
        self.assertTrue(journal.event_lines(data["events"])[0].endswith(
            f"event {core.KEEP_EVENTS + 4}"))

    def test_quiet_mode_only_writes_the_journal(self):
        del self.app.alert
        self.app.store.data["quiet"] = True
        self.app.alert("Title", "text")
        self.assertIsNone(self.app.notice)
        self.assertEqual(core.Store(self.state).data["events"][0][1],
                         "Title: text")

    def test_finished_download(self):
        watched = journal.DownloadWatch()
        steps = [10 ** 6] * 10 + [0] * 40
        self.assertEqual(sum(watched.feed(n, 1.0) for n in steps[:39]), 0)
        self.assertTrue(watched.feed(0, 1.0))
        burst = journal.DownloadWatch()
        self.assertFalse(any(burst.feed(n, 1.0)
                             for n in [10 ** 6] * 2 + [0] * 60))

    def test_paused_program_has_not_finished(self):
        self.app.toggle_await("a.exe")
        self.app.awaited["a.exe"].busy = 10
        self.app.store.data["blocked"] = {"a.exe": [self.program]}
        with mock.patch.object(self.app.monitor, "alive", return_value=True):
            for _ in range(60):
                self.app.download_step(1.0)
        self.assertIn("a.exe", self.app.awaited)
        self.app.alert.assert_not_called()

    def test_hidden_program_returns_for_a_search_or_a_block(self):
        self.app.toggle_hidden("a.exe")
        self.assertEqual(self.app.visible({"a.exe"}, ""), set())
        self.assertEqual(self.app.visible({"a.exe"}, "a"), {"a.exe"})
        self.app.store.data["blocked"] = {"a.exe": [self.program]}
        self.assertEqual(self.app.visible({"a.exe"}, ""), {"a.exe"})

    def test_note_is_shown_and_searched(self):
        self.app.store.add("a.exe", 1, 1)
        self.app.set_note("a.exe", "  browser   at work ")
        self.app.search.set("at work")
        self.assertEqual(self.app.tree.get_children(), ("a.exe",))
        self.assertEqual(self.app.tree.set("a.exe", "note"), "✎ browser at work")

    def test_forecast_of_a_day_that_has_just_begun(self):
        store = core.Store(self.state)
        for day in ("2026-04-01", "2026-04-02"):
            store.add("a.exe", 0, 100, day)
        store.add("a.exe", 0, 0, "2026-04-03")
        self.assertEqual(store.forecast("2026-04-03", share=0)["total"], 3000)
        self.assertLess(store.forecast("2026-04-03")["total"], 3000)

    def test_average_ignores_the_unfinished_day(self):
        rows = [("d1", 0, 100), ("d2", 0, 2)]
        self.assertEqual(insight.stats(rows, unfinished="d2")[0], 100)
        self.assertEqual(insight.stats(rows[1:], unfinished="d2")[0], 2)

    def test_weekdays_and_file_hash(self):
        store = core.Store(self.state)
        for day, size in (("2026-01-05", 10), ("2026-01-12", 30),
                          ("2026-01-13", 7)):
            store.add("a.exe", 0, size, day)
        found = journal.weekday_averages(store, "2026-01-13")
        self.assertEqual(found[0], ("Пн", 20, 2))
        self.assertEqual(found[1], ("Вт", 0, 0))
        self.assertEqual(journal.file_sha256(self.program), "e3b0c44298fc1c14"
                         "9afbf4c8996fb92427ae41e4649b934ca495991b7852b855")

    def test_ipv6_port_default_can_be_read_back(self):
        self.assertEqual(insight.split_address(
            insight.join_address("::1", 443)), ("::1", 443))

    def test_ping_monitor_stops_with_its_window(self):
        with mock.patch.object(more.auto, "latency", return_value=12.0):
            self.app.show_ping()
            stop = self.app.ping_stop
            self.app.ping_window.destroy()
            self.app.root.update()
        self.assertTrue(stop.is_set())

    def test_new_windows_open_and_survive_a_theme_change(self):
        self.app.log_event("something")
        self.app.show_journal()
        self.app.show_weekdays()
        self.app.toggle_theme()
        self.assertIsNone(self.app.journal_window)
        self.app.show_journal()
        self.assertIn("something", self.app.journal_text.get("1.0", "end"))


class Version111Tests(unittest.TestCase):
    """Calendar, kinds, filter, who is online, digest, removal and fixes."""

    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def day(self, back):
        return (datetime.date.today()
                - datetime.timedelta(days=back)).isoformat()

    def test_kinds(self):
        self.app.store.add("steam.exe", 1, 2)
        self.app.store.add("svchost.exe", 5, 5)
        self.app.store.add("x.exe", 50, 50)
        self.assertEqual(overview.kind_totals(self.app.store, 7), [
            (overview.OTHER, 100), (overview.SYSTEM, 10), (core.GAMES, 3)])

    def test_calendar_covers_the_history_in_whole_weeks(self):
        store = self.app.store
        store.add("a.exe", 0, 1000, day="2026-03-10")
        store.add("a.exe", 0, 1, day="2026-03-09")
        weeks = overview.calendar(store, day="2026-03-11")
        self.assertTrue(all(len(week) == 7 for week in weeks))
        items = {item[0]: item for week in weeks for item in week if item}
        self.assertEqual(len(items), core.KEEP_DAYS)
        self.assertEqual(items["2026-03-10"][2], overview.CALENDAR_LEVELS)
        self.assertEqual(items["2026-03-09"][2], 1)  # visible however small
        self.assertEqual(items["2026-03-11"][2], 0)

    def test_who_is_online(self):
        rows = overview.online_programs([
            ("TCP", "10.0.0.2:5000", "1.2.3.4:443", "ESTABLISHED", 7),
            ("TCP", "10.0.0.2:5001", "1.2.3.4:443", "ESTABLISHED", 7),
            ("TCP", "127.0.0.1:5002", "127.0.0.1:80", "ESTABLISHED", 8),
            ("TCP", "10.0.0.2:5003", "1.2.3.4:443", "TIME_WAIT", 0),
            ("TCP", "[::]:80", "[::]:0", "LISTENING", 9),
            ("UDP", "0.0.0.0:53", "", "", 9)], {7: "a.exe", 9: "b.exe"}.get)
        self.assertEqual(rows, [("a.exe", 2, ["1.2.3.4"], 0),
                                ("b.exe", 0, [], 2)])
        self.assertIn("a.exe", overview.online_lines(rows)[0])

    def test_digest_once_a_day(self):
        self.app.store.add("a.exe", 10, 2000, day=self.day(1))
        self.app.digest_step()
        self.app.alert.assert_not_called()  # switched off
        self.app.toggle_digest()
        self.app.digest_step()
        self.app.digest_step()
        self.app.alert.assert_called_once()
        self.assertIn("a.exe", self.app.alert.call_args[0][1])
        saved = core.Store(self.state)
        self.assertIsNone(saved.damaged_copy)
        self.assertEqual(saved.data["digest_day"], core.today())

    def test_filter_of_the_table(self):
        self.app.store.add("a.exe", 1, 1)
        self.app.store.add("steam.exe", 1, 1)
        self.app.store.set_limit("idle.exe", 5, False)
        for key, expected in (("background", {"steam.exe"}),
                              ("limited", {"idle.exe"}),
                              ("blocked", set()),
                              ("all", {"a.exe", "steam.exe", "idle.exe"})):
            self.app.set_filter(key)
            self.assertEqual(set(self.app.tree.get_children()), expected, key)
        self.app.set_filter("limited")
        self.app.remember_ui()
        self.app.save()
        self.assertEqual(self.open().filter_key, "limited")

    def test_removal_of_history_keeps_the_rules(self):
        store = self.app.store
        store.add("a.exe", 1, 1, hour=3)
        store.add("b.exe", 1, 1)
        store.set_limit("a.exe", 5, False)
        with mock.patch.object(dashboard.messagebox, "askyesno",
                               return_value=True):
            self.app.forget_statistics("a.exe")
            self.assertEqual(list(store.usage()), ["b.exe"])
            self.app.clear_statistics()
        saved = core.Store(self.state)
        self.assertIsNone(saved.damaged_copy)
        self.assertEqual(saved.data["days"], {})
        self.assertIn("a.exe", saved.data["limits"])

    def test_bulk_unblocking_is_in_the_journal(self):
        self.app.store.data["blocked"] = {"a.exe": [self.program]}
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            self.app.unblock_all()
        self.assertIn("a.exe", self.app.store.data["events"][-1][1])

    def test_scheduled_pause_is_in_the_journal(self):
        now = datetime.datetime.now()
        minute = now.hour * 60 + now.minute
        self.app.set_schedule(
            "a.exe", [(minute - 5) % 1440, (minute + 30) % 1440])
        self.assertIn("расписанию", self.app.store.data["events"][-1][1])

    def test_shortcuts_with_caps_lock_and_russian_layout(self):
        self.assertEqual(dashboard.ctrl_keys("j", "o"), [
            "<Control-j>", "<Control-J>", "<Control-Cyrillic_o>",
            "<Control-Cyrillic_O>"])
        for key in dashboard.ctrl_keys("j", "o"):
            self.assertTrue(self.app.root.bind(key), key)
        self.assertIn("<Control-Key-Cyrillic_em>",
                      self.app.root.event_info("<<Paste>>"))

    def test_new_windows_and_theme(self):
        self.app.store.add("a.exe", 1, 1)
        self.app.show_calendar()
        self.app.show_kinds()
        self.app.show_kinds(7)
        self.app.open_day(self.day(20))
        self.assertEqual((self.app.history_days, self.app.picked_day),
                         (30, self.day(20)))
        self.app.refresh()
        self.app.tree.selection_set("a.exe")
        self.app.toggle_theme()
        self.assertEqual(self.app.tree.selection(), ("a.exe",))
        self.assertIsNone(self.app.calendar_window)


class Version112Tests(unittest.TestCase):
    """Billing period, packages, price, daily norm, table and fixes."""

    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    MB = 1024 * 1024

    def test_removed_statistics_let_the_limit_act_again(self):
        store = self.app.store
        store.set_limit("a.exe", 1, True)
        store.add("a.exe", 2 * self.MB, 0)
        self.assertEqual(len(store.exceeded()), 1)
        overview.forget_program(store.data, "a.exe")
        store.add("a.exe", 2 * self.MB, 0)
        self.assertEqual(len(store.exceeded()), 1)
        store.set_total_limit(1)
        self.assertEqual(store.total_exceeded(), 1)
        overview.clear_history(store.data)
        store.add("a.exe", 2 * self.MB, 0)
        self.assertEqual(store.total_exceeded(), 1)

    def test_package_widens_this_month_only(self):
        store = self.app.store
        store.set_month_limit(10, 1)
        store.add("a.exe", 0, 12 * self.MB, day="2026-03-05")
        self.assertEqual(store.month_exceeded("2026-03-05"), 10)
        store.add_package(3, "2026-03-05")
        store.add_package(2, "2026-03-05")
        self.assertEqual(store.month_quota("2026-03-31"), 15)
        self.assertEqual(store.month_quota("2026-04-01"), 10)
        self.assertIsNone(store.month_exceeded("2026-03-05"))
        self.assertEqual(insight.daily_allowance(store, "2026-03-31"),
                         3 * self.MB)
        store.save()
        self.assertEqual(core.Store(self.state).month_quota("2026-03-05"), 15)
        store.add_package(0, "2026-03-05")
        self.assertEqual(store.month_quota("2026-03-05"), 10)

    def test_period_day_by_day(self):
        store = self.app.store
        store.set_month_limit(100, 10)
        store.add("a.exe", 1, 2, day="2026-03-09")  # the month before
        store.add("a.exe", 3, 4, day="2026-03-10")
        store.add("a.exe", 5, 0, day="2026-03-12")
        found = tariff.period(store, "2026-03-12")
        self.assertEqual((found["start"], found["end"], found["left"]),
                         ("2026-03-10", "2026-04-09", 29))
        self.assertEqual(found["points"][:4], [
            ("2026-03-10", 7), ("2026-03-11", 7), ("2026-03-12", 12),
            ("2026-03-13", None)])
        self.assertEqual(len(found["points"]), 31)

    def test_price(self):
        self.assertEqual(tariff.cost(100 * 1024 ** 3, 12.5), "1 250,00 ₽")
        self.assertEqual(tariff.cost(100, None), "")
        for typed, price in (("12,5", 12.5), ("abc", 12.5), ("0", None)):
            with mock.patch.object(plus.simpledialog, "askstring",
                                   return_value=typed), \
                    mock.patch.object(plus.messagebox, "showerror"):
                self.app.ask_price()
            self.assertEqual(self.app.store.data.get("price"), price, typed)
        self.assertIsNone(core.clean_state({"price": True}).get("price"))

    def test_daily_norm_once_a_day(self):
        store = self.app.store
        store.set_month_limit(31, 1)
        store.add("a.exe", 0, 20 * self.MB)
        self.app.norm_step()
        self.app.alert.assert_not_called()  # switched off
        self.app.toggle_day_norm()
        self.app.norm_step()
        self.app.norm_step()
        self.app.alert.assert_called_once()

    def test_new_copies_of_blocked_programs(self):
        self.app.store.data["blocked"] = {"a.exe": ["old"]}
        self.app.paths["a.exe"] = [self.program]
        self.app.block = mock.Mock(return_value=None)
        self.app.cover_new_paths()
        self.app.block.assert_not_called()
        self.app.toggle_cover_all()
        self.app.cover_new_paths()
        self.app.block.assert_called_once_with("a.exe")

    def test_table_as_text(self):
        self.assertEqual(
            tariff.table_text(["a", "b"], [["=x", 'q;"'], ["1\n2", ""]], ";"),
            'a;b\n\'=x;"q;"""\n1 2;\n')
        self.app.store.add("a.exe", 1, 1)
        self.app.refresh()
        self.app.copy_table()
        self.assertIn("a.exe\t", self.app.root.clipboard_get())

    def test_facts_about_a_program(self):
        store = self.app.store
        store.add("a.exe", 0, 100, day="2026-03-01")
        store.add("a.exe", 0, 300, day="2026-03-04")
        text = tariff.program_facts(store, "a.exe", "2026-03-05")
        self.assertIn("с 01.03", text)
        self.assertIn("дней в сети: 2", text)
        self.assertIn("(04.03)", text)
        self.assertEqual(tariff.program_facts(store, "b.exe"), "")

    def test_search_in_the_journal(self):
        self.app.log_event("Пауза: Steam.exe")
        self.app.log_event("Связь пропала")
        self.app.show_journal()
        self.app.journal_query.set("steam пауза")
        shown = self.app.journal_text.get("1.0", "end")
        self.assertIn("Steam", shown)
        self.assertNotIn("Связь", shown)

    def test_import_replaces_the_month_limit_too(self):
        self.app.store.set_month_limit(500, 7)
        self.app.apply_settings({"limits": {}})
        self.assertEqual(self.app.store.month(), {"mb": 0, "day": 7})

    def test_period_window_and_theme(self):
        self.app.store.set_month_limit(100, 1)
        self.app.store.add("a.exe", 1, 1)
        self.app.show_budget()
        with mock.patch("handy.simpledialog.askstring", return_value="50"):
            self.app.buy_package()
        self.assertIn("пакет 50", self.app.budget_label.cget("text"))
        self.app.toggle_theme()
        self.assertIsNone(self.app.budget_window)
        self.app.refresh()


class Version113Tests(unittest.TestCase):
    """Meter, access for a while, actions after a download and fixes."""

    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def blocked(self):
        self.app.store.data["blocked"]["a.exe"] = [self.program]

    def firewall(self):
        return (mock.patch.object(main.winnet, "block"),
                mock.patch.object(main.winnet, "unblock"),
                mock.patch.object(main.winnet, "is_blocked",
                                  return_value=False))

    def test_access_for_a_while_is_closed_again(self):
        self.blocked()
        block, unblock, asked = self.firewall()
        with block as added, unblock, asked:
            self.assertIsNone(self.app.allow_for("a.exe", 15))
            self.assertNotIn("a.exe", self.app.store.data["blocked"])
            self.assertIn("a.exe", core.Store(self.state).data["allow"])
            self.app.check_allowed()
            added.assert_not_called()
            self.app.store.data["allow"]["a.exe"] = 0
            self.app.check_allowed()
            added.assert_called_once_with(self.program)
        self.assertIn("a.exe", self.app.store.data["blocked"])
        self.assertEqual(self.app.store.data["allow"], {})

    def test_pause_or_limit_cannot_turn_the_owed_block_into_a_short_one(self):
        for act in (lambda: self.app.start_pause("a.exe", 5), self.over):
            self.blocked()
            block, unblock, asked = self.firewall()
            with block, unblock, asked:
                self.app.allow_for("a.exe", 15)
                act()
            data = self.app.store.data
            self.assertIn("a.exe", data["blocked"])
            self.assertEqual(data["allow"], {})
            self.assertNotIn("a.exe", data.get("pause", {}))
            self.assertNotIn("a.exe", data.get("auto_blocked", {}))

    def over(self):
        self.app.store.set_limit("a.exe", 1, True)
        self.app.store.add("a.exe", 2_000_000, 0)
        self.app.check_limits()

    def test_only_a_block_of_the_user_can_be_opened_for_a_while(self):
        self.blocked()
        for key in ("pause", "auto_blocked", "auto_held", "priority_blocked"):
            self.app.store.data[key] = {"a.exe": core.today()}
            self.assertFalse(self.app.can_allow("a.exe"), key)
            self.app.store.data[key] = {}
        self.assertTrue(self.app.can_allow("a.exe"))

    def test_failed_block_after_the_access_is_retried(self):
        self.app.store.data["allow"] = {"a.exe": 0}
        with mock.patch.object(main.winnet, "block",
                               side_effect=OSError("no")), \
                mock.patch.object(main.winnet, "is_blocked",
                                  return_value=False):
            self.app.check_allowed()
        self.assertIn("a.exe", self.app.store.data["allow"])
        self.assertIn("a.exe", self.app.allow_retry)

    def test_the_new_state_survives_a_restart(self):
        data = self.app.store.data
        data.update(allow={"a.exe": 5}, compact=True, on_top=True,
                    ui={"widths": {"speed": 90}})
        self.app.store.save()
        again = core.Store(self.state)
        self.assertIsNone(again.damaged_copy)
        self.assertEqual(again.data["allow"], {"a.exe": 5})
        self.assertEqual(again.data["ui"]["widths"], {"speed": 90})
        self.assertIn("a.exe", again.names())

    def finish_download(self, action):
        self.app.await_with("a.exe", action)
        self.app.alert = mock.Mock()
        del self.app.awaited["a.exe"]
        self.app.download_finished("a.exe")

    def test_block_after_a_download(self):
        block, unblock, asked = self.firewall()
        with block as added, unblock, asked:
            self.finish_download("block")
        added.assert_called_once_with(self.program)
        self.assertIn("a.exe", self.app.store.data["blocked"])

    def test_shutdown_waits_for_the_countdown_and_can_be_cancelled(self):
        with mock.patch.object(main.winnet, "shutdown_pc") as off:
            self.finish_download("off")
            self.app.power_step()
            self.app.cancel_power()
            self.app.power_step()
            off.assert_not_called()
            self.finish_download("off")
            self.app.power_step()
            off.assert_not_called()
            self.app.power[1] = time.monotonic() - 1
            self.app.power_step()
            off.assert_called_once_with()
        self.assertIsNone(self.app.power)

    def test_a_countdown_slept_through_does_nothing(self):
        with mock.patch.object(main.winnet, "sleep_pc") as asleep:
            self.finish_download("sleep")
            self.app.power_step()
            self.app.power[1] = time.monotonic() - 3600
            self.app.power_step()
        asleep.assert_not_called()

    def test_cancelled_watch_forgets_the_action(self):
        self.app.await_with("a.exe", "off")
        self.app.toggle_await("a.exe")
        self.assertEqual(self.app.after_actions, {})

    def test_meter(self):
        found = meter.Meter()
        found.feed({"a.exe": (1024, 3 * 1024 * 1024)}, 10)
        self.assertIsNone(found.per_hour())
        found.feed({}, 50)
        found.feed({"a.exe": (10 ** 9, 0)}, 3600)  # the PC slept
        self.assertEqual(found.seconds, 60)
        self.assertEqual(found.per_hour(), (1024 + 3 * 1024 * 1024) * 60)
        found.running = False
        found.feed({"b.exe": (5, 5)}, 1)
        self.assertEqual([n for n, _ in found.top()], ["a.exe"])
        self.assertIn("a.exe", meter.report(found, 10 ** 9))

    def test_compact_view_and_hints(self):
        self.app.toggle_compact()
        self.assertFalse(self.app.speed_chart.winfo_manager())
        self.app.toggle_compact()
        self.assertTrue(self.app.speed_chart.winfo_manager())
        self.assertEqual(meter.hour_hint(23, 0), "23:00–00:00 — 0 Б")

    def test_name_lookup_is_not_part_of_the_delay(self):
        found = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.1", 443))]
        with mock.patch.object(auto.socket, "getaddrinfo",
                               return_value=found), \
                mock.patch.object(auto.socket,
                                  "create_connection") as connect:
            self.assertIsNotNone(auto.latency((("example.com", 443),)))
        connect.assert_called_once_with(("10.0.0.1", 443), 2)

    def test_number_with_no_break_spaces(self):
        self.assertEqual(insight.parse_number("1\xa0234,5"), 1234.5)


class Version114BugTests(unittest.TestCase):
    """Bugs fixed in 1.14.0."""

    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def test_a_new_wait_restarts_the_countdown(self):
        with mock.patch.object(main.winnet, "shutdown_pc") as off:
            self.app.after_actions = {}
            self.app.power = ["off", None]
            self.app.power_step()
            self.app.after_actions["b.exe"] = "off"  # one more download
            self.app.power_step()
            self.assertIsNone(self.app.power_window)
            self.app.download_finished("b.exe")
            self.app.power_step()
            self.assertGreater(self.app.power[1], time.monotonic() + 50)
        off.assert_not_called()

    def test_only_one_countdown_window(self):
        self.app.after_actions = {"a.exe": "sleep"}
        self.app.download_finished("a.exe")
        self.app.power_step()
        first = self.app.power_window
        self.app.after_actions = {"b.exe": "off"}
        self.app.download_finished("b.exe")
        self.app.power_step()
        self.assertFalse(first.winfo_exists())

    def test_free_channel_leaves_temporary_access_alone(self):
        self.app.paths["steam.exe"] = [self.program]
        self.app.store.data["allow"] = {"steam.exe": int(time.time()) + 600}
        self.assertNotIn("steam.exe", self.app.background_apps())

    def test_scheduled_program_is_listed_in_every_period(self):
        self.app.store.data["schedules"] = {"night.exe": [0, 60]}
        self.app.set_view("week")
        self.assertIn("night.exe", self.app.shown_programs()[1])


class SlowNetworkTests(unittest.TestCase):
    def test_first_byte_after_the_warm_up_is_still_measured(self):
        def late(url, stop, add):
            stop.wait(0.6)
            while not stop.is_set():
                add(64 * 1024)
                stop.wait(0.05)

        with mock.patch.object(speed, "_download", late):
            rate, received = speed._run("x", 2, 2, 0.2, 10 ** 9)
        self.assertIsNotNone(rate)
        self.assertGreater(received, 256 * 1024)


class Version114Tests(unittest.TestCase):
    """Economy mode, marks, weekdays, sizes, the daily copy and errors."""

    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def firewall(self):
        return mock.patch.object(main.winnet, "block")

    def test_economy_mode_pauses_background_programs_once(self):
        store = self.app.store
        self.app.paths["steam.exe"] = [self.program]
        store.data["saver"] = True
        store.set_total_limit(1)
        with self.firewall() as block:
            self.app.saver_step()
            block.assert_not_called()  # the limit is not used up yet
            store.add("chrome.exe", 0, 2 * 1024 * 1024)
            self.app.saver_step()
            self.assertIn("steam.exe", store.data["pause"])
            self.assertNotIn("chrome.exe", store.data["blocked"])
            with mock.patch.object(main.winnet, "unblock"):
                self.app.unblock("steam.exe")  # by hand
            self.app.saver_step()
        block.assert_called_once()
        self.assertNotIn("steam.exe", store.data["blocked"])

    def test_pinned_programs_stay_on_top(self):
        self.app.store.add("big.exe", 0, 10 ** 9)
        self.app.store.add("small.exe", 0, 1)
        self.app.toggle_mark("pinned", "small.exe")
        self.assertEqual(self.app.tree.get_children()[0], "small.exe")
        self.assertIn("Закреплена", self.app.tree.set("small.exe", "note"))
        self.app.toggle_mark("pinned", "small.exe")
        self.assertEqual(self.app.tree.get_children()[0], "big.exe")

    def test_watched_program_is_announced_after_silence(self):
        self.app.alert = mock.Mock()
        self.app.toggle_mark("watched_apps", "a.exe")
        self.app.flows = {"a.exe": (1, 1)}
        for moment in (0, 1, 500, 1200):
            self.app.online_step(moment)
        self.assertEqual(self.app.alert.call_count, 2)

    def test_ending_a_program(self):
        with mock.patch.object(main.messagebox, "askyesno",
                               return_value=True), \
                mock.patch.object(main.winnet, "end_program") as end:
            self.app.end_program("svchost.exe")
            self.app.end_program("dwm.exe")
            end.assert_not_called()
            self.app.end_program("a.exe")
        end.assert_called_once_with("a.exe")

    def test_sizes(self):
        for text, expected in (("500", 500), ("0", 0), ("2 ГБ", 2048),
                               ("1,5g", 1536), ("1 ТБ", 1024 ** 2),
                               ("300 мб", 300)):
            self.assertEqual(insight.parse_size(text, 10 ** 9), expected, text)
        for bad in ("", "гб", "-1", "nan", "inf", "1e99", "5 кг", "0,1"):
            self.assertIsNone(insight.parse_size(bad, 10 ** 9), bad)

    def test_schedule_with_weekdays(self):
        self.assertEqual(tools.parse_schedule("23:00-07:00"), ([1380, 420], []))
        self.assertEqual(tools.parse_schedule("9:00 - 18:00 пн - пт")[1],
                         [0, 1, 2, 3, 4])
        self.assertEqual(tools.parse_schedule("9:00-18:00 выходные")[1], [5, 6])
        self.assertEqual(tools.parse_schedule("9:00-18:00 вс-вт")[1], [0, 1, 6])
        self.assertIsNone(tools.parse_schedule("9:00-18:00 завтра"))
        self.assertEqual(tools.days_text([0, 1, 2, 3, 4]), "пн–пт")
        friday = datetime.datetime(2026, 1, 2, 23, 30)  # a Friday
        night = [1380, 420]
        self.assertTrue(tools.schedule_window(night, friday, [4]))
        saturday = friday + datetime.timedelta(hours=2)  # still Friday's night
        self.assertTrue(tools.schedule_window(night, saturday, [4]))
        self.assertIsNone(tools.schedule_window(night, friday, [5]))

    def test_weekdays_survive_a_restart_and_a_backup(self):
        with self.firewall():
            self.app.set_schedule("a.exe", [0, 1], [2])
        saved = core.Store(self.app.store.path)
        self.assertEqual(saved.data["schedule_days"], {"a.exe": [2]})
        self.assertIsNone(saved.damaged_copy)
        settings = tools.read_backup(tools.backup_text(saved.data))
        self.assertEqual(settings["schedule_days"], {"a.exe": [2]})

    def test_damaged_file_is_restored_from_the_daily_copy(self):
        store = self.app.store
        store.add("a.exe", 1, 2)
        store.data["blocked"]["a.exe"] = [self.program]
        if os.path.exists(store.path + ".bak"):
            os.remove(store.path + ".bak")
        store.save()
        with open(store.path, "w") as f:
            f.write("{broken")
        again = core.Store(store.path)
        self.assertTrue(again.restored)
        self.assertIsNotNone(again.damaged_copy)
        self.assertEqual(again.data["blocked"], {"a.exe": [self.program]})

    def test_errors_are_written_down(self):
        self.app.alert = mock.Mock()
        for _ in range(2):
            self.app.report_error(ValueError, ValueError("boom"), None)
        path = os.path.join(os.path.dirname(self.app.store.path), "errors.log")
        with open(path, encoding="utf-8") as f:
            self.assertIn("boom", f.read())
        self.app.alert.assert_called_once()


def packet(source, target, size=100):
    """Data of an ETW network event."""
    family = socket.AF_INET6 if ":" in source else socket.AF_INET
    return (struct.pack("<II", 7, size) + socket.inet_pton(family, target)
            + socket.inet_pton(family, source))


class Version115Tests(unittest.TestCase):
    """Small screens, all rules, records, adding a program, the local
    network, the daily update check and the fixes of 1.15."""

    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def test_local_network_can_be_left_out(self):
        for source, target in (("192.168.1.5", "192.168.1.9"),
                               ("10.0.0.2", "239.255.255.250"),
                               ("172.20.1.1", "172.31.255.1")):
            data = packet(source, target)
            self.assertIsNotNone(etw.parse_event(10, data), target)
            self.assertIsNone(etw.parse_event(10, data, True), target)
        for source, target in (("192.168.1.5", "8.8.8.8"),
                               ("192.168.1.5", "172.32.0.1"),
                               ("5.6.7.8", "192.168.1.5")):
            self.assertIsNotNone(etw.parse_event(11, packet(source, target),
                                                 True), target)
        self.assertIsNone(etw.parse_event(
            26, packet("fe80::1", "ff02::fb"), True))
        self.assertIsNone(etw.parse_event(
            26, packet("::ffff:192.168.1.2", "::ffff:10.1.1.1"), True))
        self.assertIsNotNone(etw.parse_event(
            26, packet("fe80::1", "2606:4700::1111"), True))

    def test_local_network_setting_reaches_the_monitor(self):
        self.assertFalse(self.app.monitor.skip_lan)
        self.app.toggle_lan()
        self.assertTrue(self.app.monitor.skip_lan)
        self.assertTrue(core.Store(self.state).data["skip_lan"])
        self.app.apply_settings(tools.read_backup(tools.backup_text(
            {"skip_lan": False})))
        self.assertFalse(self.app.monitor.skip_lan)

    def test_program_is_added_from_its_file(self):
        folder = os.path.dirname(self.state)
        path = os.path.join(folder, "New Game.exe")
        open(path, "w").close()
        self.assertEqual(self.app.add_program(path), ("new game.exe", None))
        self.assertEqual(self.app.paths["new game.exe"], [path])
        self.assertIn("new game.exe", self.app.store.names())
        self.assertIsNone(self.app.block("new game.exe"))
        self.app.alert.reset_mock()
        self.app.store.data["notify_new"] = True
        self.app.notify_step()
        self.assertNotIn("New", str(self.app.alert.call_args_list))
        for bad in ("svchost.exe", "note.txt", "missing.exe"):
            target = os.path.join(folder, bad)
            if bad != "missing.exe":
                open(target, "w").close()
            self.assertIsNone(self.app.add_program(target)[0], bad)

    def test_all_rules_of_a_program_are_listed_and_removed(self):
        store = self.app.store
        self.app.apply_limit("a.exe", 5, True)
        self.app.set_note("a.exe", "mine")
        self.app.toggle_mark("pinned", "a.exe")
        self.app.set_schedule("a.exe", [0, 1], [0])
        self.assertIsNone(self.app.block("a.exe"))
        rules = dict(toolkit.ruled_programs(store.data))["a.exe"]
        self.assertEqual(rules[:2], ["заблокирована",
                                     "лимит 5 МБ с блокировкой"])
        self.assertIn("пометка: mine", rules)
        self.app.show_rules()
        self.assertEqual(self.app.rules_tree.get_children(), ("a.exe",))
        self.assertIsNone(self.app.drop_rules("a.exe"))
        self.app.refresh()
        self.assertEqual(toolkit.ruled_programs(store.data), [])
        self.assertEqual(self.app.rules_tree.get_children(), ())

    def test_search_finds_a_program_that_only_has_rules(self):
        self.app.set_note("quiet.exe", "x")
        self.assertFalse(self.app.tree.exists("quiet.exe"))
        self.app.reveal("quiet.exe")
        self.app.refresh()
        self.assertEqual(self.app.tree.selection(), ("quiet.exe",))

    def test_records(self):
        store = core.Store(os.path.join(os.path.dirname(self.state), "r.json"))
        self.assertEqual(toolkit.records(store), [])
        self.assertEqual(toolkit.hour_averages(store), [0] * 24)
        store.add("a.exe", 0, 1000, day="2026-03-01", hour=5)
        store.add("b.exe", 500, 0, day="2026-03-02", hour=5)
        lines = "\n".join(toolkit.records(store, "2026-03-03"))
        self.assertIn("Самый большой день: 01.03", lines)
        self.assertIn("Больше всех отдала: b.exe", lines)
        self.assertIn("Самый тихий день: 02.03", lines)
        self.assertEqual(toolkit.hour_averages(store, "2026-03-03")[5], 750)
        self.app.show_records()

    def test_hidden_window_is_not_taken_for_a_small_one(self):
        self.app.layout_shown = None
        with mock.patch.object(self.app.root, "winfo_height", return_value=200):
            self.app.fit_layout()
        self.assertEqual(self.app.layout_shown, (True, True))

    def test_small_window_keeps_the_table(self):
        app = self.app
        app.fit_layout(433)  # 1366x768 with a scaling of 150%
        self.assertFalse(app.cards_row.winfo_manager())
        self.assertFalse(app.speed_chart.winfo_manager())
        self.assertTrue(app.summary_line.winfo_manager())
        app.fit_layout(560)
        self.assertTrue(app.cards_row.winfo_manager())
        self.assertFalse(app.speed_chart.winfo_manager())
        app.fit_layout(740)
        self.assertTrue(app.speed_chart.winfo_manager())
        self.assertFalse(app.summary_line.winfo_manager())
        slaves = app.pages["traffic"].pack_slaves()
        self.assertLess(slaves.index(app.cards_row),
                        slaves.index(app.speed_chart))
        self.assertLess(slaves.index(app.speed_chart),
                        slaves.index(app.search_bar))

    def saver_with_a_paused_program(self):
        self.app.paths["steam.exe"] = [self.program]
        self.app.store.set_total_limit(1)
        self.app.store.add("chrome.exe", 0, 2 * 1024 * 1024)
        self.app.toggle_saver()
        self.assertIn("steam.exe", self.app.store.data["pause"])

    def test_switching_economy_mode_off_ends_its_pauses(self):
        self.saver_with_a_paused_program()
        self.app.toggle_saver()
        self.assertNotIn("steam.exe", self.app.store.data["blocked"])

    def test_a_higher_limit_ends_the_pauses_of_economy_mode(self):
        self.saver_with_a_paused_program()
        self.app.store.set_total_limit(100)
        self.app.saver_step()
        self.assertNotIn("steam.exe", self.app.store.data["blocked"])

    def test_economy_mode_leaves_a_changed_pause_alone(self):
        self.saver_with_a_paused_program()
        self.app.start_pause("steam.exe", 5)
        self.app.toggle_saver()
        self.assertIn("steam.exe", self.app.store.data["pause"])

    def test_restored_data_is_on_disk_at_once(self):
        path = os.path.join(os.path.dirname(self.state), "d.json")
        store = core.Store(path)
        store.data["blocked"] = {"a.exe": [self.program]}
        store.save()
        with open(path, "w") as f:
            f.write("{broken")
        core.Store(path)  # and the program ends before its first save
        self.assertIn("a.exe", core.Store(path).data["blocked"])

    def test_daily_update_check(self):
        with mock.patch.object(toolkit.update, "newer",
                               return_value=("9.0.0", "u")) as newer:
            self.app.update_step()
            newer.assert_not_called()  # off unless switched on
            self.app.toggle_auto_update()
            self.app.update_step()
            self.app.update_step()
            for _ in range(100):
                if not self.app.jobs.empty():
                    break
                time.sleep(0.01)
            self.app.jobs.get_nowait()()
        newer.assert_called_once()
        self.app.alert.assert_called_once()

    def test_search_address_cannot_leave_its_quotes(self):
        with mock.patch.object(winnet, "system_exe", return_value="/w/s32"), \
                mock.patch.object(winnet.subprocess, "Popen") as popen:
            winnet.search_web('a" & calc.exe "')
        command = popen.call_args[0][0]
        self.assertEqual(command.count('"'), 4)
        self.assertNotIn("&", command)

    def test_summary_writes_the_price_like_the_window(self):
        self.app.store.add("a.exe", 0, 1024 ** 3)
        self.app.store.data["price"] = 1234.5
        self.assertIn(tariff.cost(1024 ** 3, 1234.5),
                      insight.summary(self.app.store))

    def test_minimized_window_is_shown_again(self):
        self.app.show_journal()
        window = self.app.journal_window
        with mock.patch.object(window, "deiconify") as shown:
            self.app.show_journal()
        shown.assert_called_once()


class Version116Tests(Version115Tests):
    """Totals by month, growth, tariff, report, categories and the fixes of
    1.16."""

    # The parent tests run once in their own class.
    for _name in [n for n in vars(Version115Tests) if n.startswith("test_")]:
        locals()[_name] = None
    del _name

    def add_exe(self, name):
        path = os.path.join(os.path.dirname(self.state), name)
        open(path, "w").close()
        self.app.paths[name] = [path]
        return path

    def firewall(self):
        rules = set()
        for name, fake in (("block", rules.add), ("unblock", rules.discard),
                           ("is_blocked", lambda p: p in rules),
                           ("set_qos", lambda p: None)):
            patch = mock.patch.object(main.winnet, name, fake)
            patch.start()
            self.addCleanup(patch.stop)
        return rules

    def open_for_a_while(self, name):
        rules = self.firewall()
        self.add_exe(name)
        self.add_exe("game.exe")
        self.assertIsNone(self.app.block(name))
        self.assertIsNone(self.app.allow_for(name, 15))
        return rules

    def test_priority_leaves_a_temporarily_allowed_program_open(self):
        rules = self.open_for_a_while("qbittorrent.exe")
        self.app.speed = {"game.exe": 10 ** 6}
        self.app.set_priority("game.exe", True)
        self.app.priority_step()
        self.assertNotIn("qbittorrent.exe", self.app.store.data["blocked"])
        self.assertEqual(rules, set())

    def test_auto_mode_leaves_a_temporarily_allowed_program_open(self):
        self.open_for_a_while("qbittorrent.exe")
        self.assertNotIn("qbittorrent.exe", self.app.auto_managed())

    def test_failure_to_block_again_is_shown(self):
        self.open_for_a_while("a.exe")
        with mock.patch.object(main.winnet, "block", side_effect=OSError("no")), \
                mock.patch("comfort.messagebox.showerror") as error:
            self.app.block_again("a.exe")
        error.assert_called_once()

    def test_watched_and_prioritised_programs_stay_listed(self):
        data = self.app.store.data
        data["watched_apps"] = {"w.exe": True}
        data["priority"] = {"name": "p.exe", "hard": False}
        for period in ("today", "week"):
            self.app.set_view(period)
            self.assertLessEqual({"w.exe", "p.exe"},
                                 set(self.app.tree.get_children()), period)

    def test_months_outlive_the_days(self):
        store = self.app.store
        first = datetime.date(2026, 1, 1)
        for offset in range(100):
            store.add("a.exe", 1, 2,
                      (first + datetime.timedelta(days=offset)).isoformat())
        store.save()
        self.assertEqual(len(store.data["days"]), core.KEEP_DAYS)
        self.assertEqual(analysis.months(core.Store(self.state).data)[0],
                         ("2026-01", 31, 62))

    def test_months_start_from_the_stored_days(self):
        data = self.app.store.data
        data.pop("archive", None)
        data["days"] = {"2026-03-01": {"a.exe": [5, 5]}}
        self.app.store.add("a.exe", 1, 1, "2026-03-02")
        self.assertEqual(data["archive"], {"2026-03": [6, 6]})

    def test_removed_statistics_leave_the_months_too(self):
        data = self.app.store.data
        self.app.store.add("a.exe", 10, 10, "2026-03-01")
        self.app.store.add("b.exe", 1, 1, "2026-03-01")
        overview.forget_program(data, "a.exe")
        self.assertEqual(analysis.months(data), [("2026-03", 1, 1)])
        overview.clear_history(data)
        self.assertEqual(analysis.months(data), [])

    def test_damaged_new_values_are_dropped(self):
        clean = core.clean_state({
            "archive": {"2026-01": [1, 2], "2026-13": [1, 2], "x": 1},
            "tariff_mbit": -5, "download_alert": "yes"})
        self.assertEqual(clean["archive"], {"2026-01": [1, 2]})
        self.assertNotIn("tariff_mbit", clean)
        self.assertNotIn("download_alert", clean)

    def test_growth_compares_two_finished_weeks(self):
        store = core.Store(self.state + ".other")
        self.assertIsNone(analysis.growth(store, "2026-03-20"))
        store.add("a.exe", 100, 0, "2026-03-08")  # the week before
        store.add("b.exe", 500, 0, "2026-03-08")
        store.add("a.exe", 900, 0, "2026-03-19")  # the last week
        store.add("a.exe", 5000, 0, "2026-03-20")  # today is not counted
        self.assertEqual(analysis.growth(store, "2026-03-20"),
                         [("a.exe", 100, 900), ("b.exe", 500, 0)])
        self.assertEqual(analysis.change_text(100, 900), "+800 Б (+800%)")
        self.assertIn("новое", analysis.change_text(0, 5))

    def test_tariff_and_provider_report(self):
        self.assertEqual(self.app.tariff_line(50), "")
        self.assertFalse(self.app.set_tariff("быстро"))
        self.assertTrue(self.app.set_tariff("100"))
        self.assertIn("50% тарифа", self.app.tariff_line(50))
        now = time.time()
        self.app.store.add_speed_test(now, 40, "x")
        self.app.store.add_outage(now - 100, now - 10)
        self.app.store.add_outage(now - 90 * 86400, now - 90 * 86400 + 5)
        text = analysis.provider_report(self.app.store.data, now=now)
        for part in ("Обрывов интернета: 1", "1 мин 30 с", "40% тарифа"):
            self.assertIn(part, text)
        self.assertTrue(self.app.set_tariff(""))
        self.assertNotIn("tariff_mbit", self.app.store.data)

    def test_new_windows_open(self):
        self.app.store.add("a.exe", 10, 10)
        self.app.set_tariff("100")
        self.app.store.add_speed_test(time.time(), 40, "x")
        for show in (self.app.show_months, self.app.show_growth,
                     self.app.show_speed_graph,
                     self.app.show_provider_report) * 2:
            show()
            self.app.root.update()

    def test_a_category_is_paused_together(self):
        self.firewall()
        for name in ("qbittorrent.exe", "utorrent.exe", "onedrive.exe"):
            self.add_exe(name)
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            self.app.pause_category(core.TORRENT)
        self.assertEqual(sorted(self.app.store.data["pause"]),
                         ["qbittorrent.exe", "utorrent.exe"])

    def test_heavy_download_is_reported_once(self):
        self.app.flows = {"a.exe": (0, 600 * 1024 ** 2)}
        self.app.big_download_step(now=0)
        self.app.toggle_download_alert()
        self.app.alert.reset_mock()
        for moment in (1, 2, 3):
            self.app.big_download_step(now=moment)
        self.app.alert.assert_called_once()

    def test_server_names_where_they_answer(self):
        def lookup(host):
            if host == "2.2.2.2":
                raise OSError("no name")
            return "one.example"

        names = overview.server_names(["1.1.1.1", "2.2.2.2"], lookup)
        self.assertEqual(names, {"1.1.1.1": "one.example"})
        lines = overview.online_lines(
            [("a.exe", 2, ["1.1.1.1", "2.2.2.2"], 0)], names)
        self.assertIn("one.example [1.1.1.1], 2.2.2.2", lines[1])


class ToolboxTests(unittest.TestCase):
    """1.17: upload caps, profiles, quiet hours, services, delay, devices."""

    def test_parse_cap(self):
        for text, kb in (("500", 500), ("2 МБ", 2048), ("1,5мб/с", 1536),
                         ("300 КБ/с", 300), ("0", 0), ("7", None), ("", None),
                         ("abc", None), ("-5", None), ("9" * 400, None)):
            self.assertEqual(toolbox.parse_cap(text), kb, text)

    def test_merge_caps_keeps_one_policy_a_program(self):
        wanted = (("game.exe", "priority"), ("steam.exe", "throttle"),
                  ("a.exe", 64_000))
        merged = dict(toolbox.merge_caps(wanted, {
            "game.exe": 100, "steam.exe": 1000, "a.exe": 100,
            "b.exe": 8, "svchost.exe": 100}))
        self.assertEqual(merged, {"game.exe": "priority",
                                  "steam.exe": 1_000_000, "a.exe": 64_000,
                                  "b.exe": 65536})
        self.assertIs(toolbox.merge_caps(wanted, {}), wanted)

    def test_cap_reaches_the_qos_script(self):
        script = winnet.qos_script(toolbox.merge_caps((), {"a.exe": 100}))
        self.assertIn("-ThrottleRateActionBitsPerSecond 819200", script)

    def test_new_settings_are_kept_and_cleaned(self):
        state = {
            "upload_caps": {"a.exe": 100, "b.exe": 1, "c.exe": True},
            "devices": {"aa-bb": "Телефон", "cc-dd": ""},
            "quiet_hours": [1380, 420],
            "profiles": {"Дом": {
                "limits": {"a.exe": {"mb": 5, "block": True}},
                "saver": False, "profiles": {"deeper": {}}}, "bad": 5}}
        clean = core.clean_state(state)
        self.assertEqual(clean["upload_caps"], {"a.exe": 100})
        self.assertEqual(clean["devices"], {"aa-bb": "Телефон"})
        self.assertEqual(clean["quiet_hours"], [1380, 420])
        self.assertEqual(clean["profiles"], {"Дом": {
            "limits": {"a.exe": {"mb": 5, "block": True}}, "saver": False}})
        self.assertNotIn("quiet_hours", core.clean_state({"quiet_hours": [1]}))

    def test_profile_replaces_rules_and_keeps_the_rest(self):
        data = {"limits": {"a.exe": {"mb": 5, "block": False}},
                "notes": {"a.exe": "x"}, "saver": True,
                "upload_caps": {"a.exe": 50}}
        settings = toolbox.with_profile(data, {"limits": {}})
        self.assertEqual(settings["limits"], {})
        self.assertEqual(settings["upload_caps"], {})
        self.assertFalse(settings["saver"])
        self.assertEqual(settings["notes"], {"a.exe": "x"})

    def test_services(self):
        def latency(targets, timeout):
            return None if targets[0][0] == "b" else 12.0

        found = toolbox.check_services(latency, (("A", "a"), ("B", "b")))
        self.assertEqual(found, [("A", 12.0), ("B", None)])
        self.assertIn("Не отвечают: B", toolbox.service_lines(found)[-1])

    def test_delay_under_load(self):
        answers = iter([20] * 6)
        idle, loaded, result = toolbox.under_load(
            lambda: next(answers, 250), lambda: time.sleep(2.2) or "r",
            pause=0.01)
        self.assertEqual((idle, loaded, result), (20, 250, "r"))
        self.assertIn("Плохо", toolbox.load_verdict(idle, loaded))
        self.assertIn("не удалось", toolbox.load_verdict(None, 5))

    def test_parse_arp(self):
        text = ("Интерфейс: 192.168.1.5 --- 0x5\r\n"
                "  192.168.1.10          AA-BB-CC-00-11-22     x\r\n"
                "  192.168.1.2           10-20-30-40-50-60     x\r\n"
                "  192.168.1.255         ff-ff-ff-ff-ff-ff     x\r\n"
                "  224.0.0.22            01-00-5e-00-00-16     x\r\n"
                "  10.0.0.1              10-20-30-40-50-61     x\r\n")
        self.assertEqual(toolbox.parse_arp(text, "192.168.1."), [
            ("192.168.1.2", "10-20-30-40-50-60"),
            ("192.168.1.10", "aa-bb-cc-00-11-22")])

    def test_addresses_answered_by_the_router_are_left_out(self):
        rows = [("10.0.0.1", "r"), ("10.0.0.2", "r"), ("10.0.0.3", "x")]
        self.assertEqual(toolbox.without_echoes(rows, "10.0.0.1"),
                         [("10.0.0.1", "r"), ("10.0.0.3", "x")])
        self.assertEqual(toolbox.without_echoes(rows, "10.0.0.9"), rows)

    def test_sweep_asks_every_neighbour(self):
        asked = []
        toolbox.sweep(toolbox.neighbours("192.168.1.5"), asked.append)
        self.assertEqual(len(set(asked)), 253)
        self.assertNotIn("192.168.1.5", asked)

    def test_lasts_for(self):
        lines = toolbox.lasts_for(3000 * 1024 * 1024)
        self.assertIn("Видео 1080p (≈3000 МБ/ч): 1 ч 0 мин", lines)


class Version117Tests(Version115Tests):
    """1.17 in the window."""

    def test_limit_block_can_be_made_permanent(self):
        app = self.app
        app.store.set_limit("a.exe", 1, True)
        app.store.add("a.exe", 2_000_000, 0)
        app.check_limits()
        app.refresh()
        app.tree.selection_set("a.exe")
        app.update_actions()
        self.assertFalse(app.actions[0].instate(["disabled"]))
        self.assertEqual(app.row("a.exe")[0]["note"], "Лимит: закрыта до завтра")
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            app.block_selected()
        self.assertNotIn("a.exe", app.store.data["auto_blocked"])
        self.assertIn("a.exe", app.store.data["blocked"])

    def test_very_wide_column_is_not_taken_for_damage(self):
        self.app.tree.column("today", width=5000)
        self.app.remember_ui()
        self.app.save()
        self.assertIsNone(core.Store(self.state).damaged_copy)

    def test_upload_cap(self):
        app = self.app
        with mock.patch.object(main.winnet, "set_qos") as set_qos:
            app.set_cap("a.exe", 100)
            app.qos_thread.join()
        set_qos.assert_called_with((("a.exe", 819200),))
        self.assertIn("отдача не выше 100 КБ/с",
                      toolkit.rules_of(app.store.data, "a.exe"))
        app.drop_rules("a.exe")
        self.assertEqual(app.store.data["upload_caps"], {})
        app.set_cap("svchost.exe", 100)
        self.assertEqual(app.store.data["upload_caps"], {})

    def test_profiles_switch_limits_and_modes(self):
        app = self.app
        app.apply_limit("a.exe", 500, False)
        self.assertIsNone(app.save_profile(" Мобильный "))
        app.apply_limit("a.exe", 0, False)
        app.store.data["quiet"] = True
        app.set_note("a.exe", "моя")
        self.assertEqual(app.apply_profile("Мобильный"), [])
        self.assertEqual(app.store.data["limits"]["a.exe"]["mb"], 500)
        self.assertFalse(app.store.data["quiet"])
        self.assertEqual(app.store.data["notes"], {"a.exe": "моя"})
        app.save()
        self.assertIsNone(core.Store(self.state).damaged_copy)
        app.delete_profile("Мобильный")
        self.assertEqual(app.store.data["profiles"], {})

    def test_quiet_hours_keep_warnings_in_the_journal(self):
        app = self.app
        self.assertFalse(app.set_quiet_hours("когда-нибудь"))
        now = datetime.datetime.now()
        start, end = (now - datetime.timedelta(hours=1),
                      now + datetime.timedelta(hours=1))
        self.assertTrue(app.set_quiet_hours(f"{start:%H:%M}-{end:%H:%M}"))
        main.App.alert(app, "T", "text")  # the set up replaces app.alert
        self.assertIsNone(app.notice)
        self.assertEqual(app.store.data["events"][-1][1], "T: text")
        self.assertTrue(app.set_quiet_hours(""))
        self.assertFalse(app.quiet_now())

    def test_devices_window(self):
        app = self.app
        with mock.patch.object(app, "find_devices"):
            app.show_devices()
        app.devices_found(("192.168.1.1", [("192.168.1.1", "aa-bb")]))
        app.set_device_name("aa-bb", "Дом")
        self.assertEqual(app.devices_tree.set("192.168.1.1", "name"),
                         "Дом (роутер)")

    def test_what_the_rest_is_enough_for(self):
        self.app.store.set_month_limit(10_000, 1)
        self.app.show_left()
        self.assertTrue(self.app.left_window.winfo_exists())


class Version118Tests(Version115Tests):
    """Focus, payment reminder, profiles by network, new devices, own sites,
    traffic since the start and the 1.18 fixes."""

    def background_program(self, app):
        path = os.path.join(os.path.dirname(self.state), "steam.exe")
        open(path, "w").close()
        app.paths["steam.exe"] = [path]

    def test_payment_dates_and_texts(self):
        self.assertEqual(daily.parse_payment(" 15  600 ₽ "),
                         {"day": 15, "text": "600 ₽"})
        for bad in ("", "0", "32", "abc", "15a"):
            self.assertIsNone(daily.parse_payment(bad), bad)
        self.assertEqual(str(daily.next_payment(31, "2026-04-10")), "2026-04-30")
        self.assertEqual(str(daily.next_payment(5, "2026-12-06")), "2027-01-05")
        rule = {"day": 1, "text": ""}
        self.assertIn("Через 2 дня (01.03)",
                      daily.payment_notice(rule, "2026-02-27"))
        self.assertIn("Сегодня", daily.payment_notice(rule, "2026-03-01"))
        self.assertIsNone(daily.payment_notice(rule, "2026-03-02"))

    def test_payment_is_said_once_and_not_lost_in_quiet_mode(self):
        app = self.app
        self.assertTrue(app.set_payment(str(datetime.date.today().day)))
        app.store.data["quiet"] = True
        app.payment_step()
        app.alert.assert_not_called()
        app.store.data["quiet"] = False
        app.payment_step()
        app.payment_step()
        app.alert.assert_called_once()
        self.assertTrue(app.set_payment(""))
        self.assertNotIn("pay", app.store.data)

    def test_focus_pauses_the_background_and_lifts_its_own_pauses(self):
        app = self.app
        self.background_program(app)
        app.start_focus(25)
        self.assertIn("steam.exe", app.store.data["blocked"])
        self.assertTrue(app.quiet_now())
        app.stop_focus()
        self.assertNotIn("steam.exe", app.store.data["blocked"])
        self.assertFalse(app.quiet_now())

    def test_focus_ends_by_itself(self):
        app = self.app
        self.background_program(app)
        app.start_focus(25)
        app.store.data["focus"]["until"] = 0
        app.focus_step()
        self.assertNotIn("focus", app.store.data)
        self.assertNotIn("steam.exe", app.store.data["blocked"])

    def test_profile_follows_the_network(self):
        app = self.app
        app.store.set_total_limit(500)
        app.save_profile("Мобильный")
        app.store.set_total_limit(0)
        app.store.data["network_profiles"] = {"phone": "Мобильный"}
        with mock.patch.object(app, "current_network", return_value="phone"):
            app.network_step(now=100)
            self.assertEqual(app.store.data["total_limit"], 500)
            # Changed by hand: the same network does not undo it.
            app.store.set_total_limit(0)
            app.network_step(now=200)
        self.assertNotIn("total_limit", app.store.data)
        app.delete_profile("Мобильный")
        self.assertEqual(app.store.data["network_profiles"], {})

    def test_new_devices(self):
        seen = daily.note_devices({}, ["a"], "2026-01-01")
        daily.note_devices(seen, ["a", "b"], "2026-01-02")
        self.assertEqual(seen, {"a": "", "b": "2026-01-02"})
        self.assertEqual(daily.seen_text("2026-01-02", "2026-01-02"),
                         "сегодня · новое")

    def test_own_sites(self):
        self.assertEqual(daily.parse_sites("https://A.ru/x, b.com:443 a.ru"),
                         ["a.ru", "b.com"])
        self.assertIsNone(daily.parse_sites("просто"))
        self.assertTrue(self.app.set_sites("example.com"))
        self.assertIn(("example.com", "example.com"), self.app.services())

    def test_traffic_since_the_start(self):
        app = self.app
        app.flows = {"a.exe": (10, 20)}
        app.session_step(1)
        app.session_step(1)
        app.set_view("session")
        self.assertEqual(app.period_box.get(), "С запуска")
        self.assertEqual(app.shown_programs()[0], {"a.exe": [20, 40]})
        app.remember_ui()
        self.assertEqual(app.store.data["ui"]["period"], "today")
        app.reset_session()
        self.assertEqual(app.session_apps, {})

    def test_new_settings_survive_a_restart_and_a_backup(self):
        app = self.app
        app.set_payment("5 x")
        app.set_sites("example.com")
        app.save_profile("Дом")
        app.store.data["network_profiles"] = {"home": "Дом"}
        app.store.data["devices_seen"] = {"aa": ""}
        app.save()
        again = core.Store(self.state)
        self.assertIsNone(again.damaged_copy)
        for key in ("pay", "sites", "network_profiles", "devices_seen"):
            self.assertEqual(again.data[key], app.store.data[key], key)
        saved = tools.read_backup(tools.backup_text(app.store.data))
        for key in ("pay", "sites", "network_profiles", "profiles"):
            self.assertIn(key, saved)

    def test_zero_written_differently_switches_off(self):
        for text in ("", "0", "0,0", " 0.00 "):
            self.assertTrue(insight.is_off(text), text)
            self.assertTrue(self.app.set_tariff(text), text)
        self.assertFalse(insight.is_off("."))

    def test_unknown_traffic_cannot_be_blocked(self):
        self.app.store.add(core.UNKNOWN, 1, 1)
        self.app.refresh()
        self.app.tree.selection_set(core.UNKNOWN)
        self.app.update_actions()
        self.assertTrue(self.app.actions[0].instate(["disabled"]))

    def test_expired_allowance_is_not_shown_as_zero_minutes(self):
        self.app.store.data["allow"] = {"a.exe": 1}
        self.assertEqual(self.app.row("a.exe")[0]["note"],
                         "Ждёт повторной блокировки")


class Version119Tests(Version115Tests):
    """Waking a computer, route, check of a site, milestones, the summary of a
    week, a pause that begins later and the 1.19 fixes."""

    def add_exe(self, app, name="a.exe"):
        path = os.path.join(os.path.dirname(self.state), name)
        open(path, "w").close()
        app.paths[name] = [path]
        return path

    def firewall(self):
        return mock.patch.multiple(
            winnet, block=mock.DEFAULT, unblock=mock.DEFAULT,
            is_blocked=mock.DEFAULT)

    # ----- fixes -------------------------------------------------------------
    def test_schedule_applies_again_after_a_limit_block_ends(self):
        app = self.app
        self.add_exe(app)
        data = app.store.data
        now = datetime.datetime.now()
        start = (now.hour * 60 + now.minute - 60) % 1440
        with self.firewall():
            app.set_schedule("a.exe", [start, (start + 180) % 1440])
            self.assertIn("a.exe", data["pause"])
            app.store.set_limit("a.exe", 1, True)
            app.store.add("a.exe", 2_000_000, 0)
            app.check_limits()
            self.assertIn("a.exe", data["auto_blocked"])
            # Midnight: the block of the limit ends inside the window.
            data["auto_blocked"]["a.exe"] = "2000-01-01"
            data["days"] = {}
            app.check_limits()
            app.schedule_step()
        self.assertIn("a.exe", data["blocked"])
        self.assertIn("a.exe", data["pause"])

    def test_focus_pauses_again_after_pauses_were_lifted_on_exit(self):
        app = self.app
        self.add_exe(app, "steam.exe")
        with self.firewall():
            app.start_focus(25)
            with mock.patch.object(main.messagebox, "askyesnocancel",
                                   return_value=True), \
                    mock.patch.object(app.root, "destroy"), \
                    mock.patch.object(winnet, "set_qos"):
                app.close()
        self.assertNotIn("steam.exe", app.store.data["focus"]["paused"])
        self.assertEqual(app.store.data["blocked"], {})

    def test_cleared_history_resets_the_counter_since_the_start(self):
        app = self.app
        app.session, app.session_apps = [5, 5], {"a.exe": [5, 5]}
        with mock.patch.object(dashboard.messagebox, "askyesno",
                               return_value=True):
            app.clear_statistics()
        self.assertEqual((app.session, app.session_apps), ([0, 0], {}))

    def test_sites_from_a_file_are_checked(self):
        app = self.app
        app.store.data["sites"] = ["bad name", ""] + [
            f"s{i}.example.com" for i in range(50)]
        self.assertEqual(len(app.services()),
                         len(toolbox.SERVICES) + daily.MAX_SITES)

    # ----- waking a computer ---------------------------------------------------
    def test_mac_and_name_of_a_device(self):
        for text in ("AA:BB:CC:DD:EE:F0", "aa-bb-cc-dd-ee-f0", "aabb.ccdd.eef0"):
            self.assertEqual(assist.parse_mac(text), "aa-bb-cc-dd-ee-f0")
        for bad in ("", "aa-bb", "01-00-5e-00-00-01", "00-00-00-00-00-00",
                    "zz-bb-cc-dd-ee-f0"):
            self.assertIsNone(assist.parse_mac(bad), bad)
        names = {"aa-bb-cc-dd-ee-f0": "Мой ПК", "aa-bb-cc-dd-ee-f2": "тв",
                 "aa-bb-cc-dd-ee-f4": "ТВ"}
        self.assertEqual(assist.find_device(" мой  пк ", names),
                         "aa-bb-cc-dd-ee-f0")
        self.assertIsNone(assist.find_device("тв", names))  # two of them
        packet = assist.magic_packet("aa-bb-cc-dd-ee-f0")
        self.assertEqual(len(packet), 102)
        self.assertEqual(packet[6:12], bytes.fromhex("aabbccddeef0"))

    def test_wake_sends_to_the_broadcast_addresses(self):
        with mock.patch.object(assist.socket, "socket") as made:
            sock = made.return_value.__enter__.return_value
            self.assertEqual(
                assist.wake("aa-bb-cc-dd-ee-f0", ["192.168.5.7"]), 2)
        self.assertEqual([c.args[1] for c in sock.sendto.call_args_list],
                         [("255.255.255.255", 9), ("192.168.5.255", 9)])

    def test_page_of_a_home_device_only(self):
        self.assertEqual(assist.web_address("192.168.0.1"), "http://192.168.0.1")
        for bad in ("8.8.8.8", "evil.example", "", "192.168.0.1/x"):
            self.assertIsNone(assist.web_address(bad), bad)

    # ----- route and site ----------------------------------------------------
    def test_route_ends_at_the_server_or_after_silence(self):
        hops = {1: ("10.0.0.1", 2.0, False), 2: (None, None, False),
                3: ("8.8.8.8", 20.0, True)}
        found, reached = assist.trace(hops.get)
        self.assertEqual((len(found), reached), (3, True))
        self.assertIn("не отвечает", assist.trace_lines(found, reached)[1])
        found, reached = assist.trace(lambda _: (None, None, False))
        self.assertEqual((len(found), reached), (assist.SILENT_HOPS, False))

    def test_address_of_a_site(self):
        self.assertEqual(assist.parse_site("github.com"),
                         ("github.com", 443, True))
        self.assertEqual(assist.parse_site("http://a.ru/x"), ("a.ru", 80, False))
        self.assertEqual(assist.parse_site("пример.рф")[0], "xn--e1afmkfd.xn--p1ai")
        self.assertEqual(assist.parse_site("[::1]:8080"), ("::1", 8080, True))
        for bad in ("", "a b.ru", "a..ru"):
            self.assertIsNone(assist.parse_site(bad), bad)

    def test_check_of_a_site_against_a_local_server(self):
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_HEAD(self):
                self.send_response(503)
                self.end_headers()

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        result = assist.probe_site("127.0.0.1", port, False)
        self.assertEqual(result["status"], 503)
        self.assertIn("ошибка на стороне сайта",
                      "\n".join(assist.site_lines(result)))
        # The same server does not speak TLS.
        result = assist.probe_site("127.0.0.1", port, True, timeout=3)
        self.assertIn("защищённое", result["error"])

    def test_waiting_for_a_server(self):
        app = self.app
        app.alert = mock.Mock()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(5)
            app.start_waiting("127.0.0.1", listener.getsockname()[1])
            job = app.jobs.get(timeout=10)
        job()
        app.alert.assert_called_once()
        self.assertIsNone(app.waiting)
        app.start_waiting("127.0.0.1", 1)
        stop = app.waiting[0]
        app.stop_waiting()
        self.assertTrue(stop.is_set())
        app.server_answered(stop, 1.0)  # a late answer says nothing
        app.alert.assert_called_once()

    # ----- milestones and the week ----------------------------------------------
    def test_milestones_are_reported_once(self):
        app = self.app
        app.alert = mock.Mock()
        app.store.add("a.exe", 0, 15 * 1024 * 1024)
        app.set_milestone(10)  # what is used already is not news
        app.milestone_step()
        app.alert.assert_not_called()
        app.store.add("a.exe", 0, 20 * 1024 * 1024)
        app.milestone_step()
        app.milestone_step()
        app.alert.assert_called_once()
        self.assertIn("30.0 МБ", app.alert.call_args.args[1])
        app.set_milestone(0)
        self.assertNotIn("milestone_mb", app.store.data)
        self.assertEqual(assist.milestone(25 << 20, 10, ["2000-01-01", 9], "d"),
                         (20, ["d", 2]))

    def test_summary_of_the_last_week(self):
        app = self.app
        app.store.add("a.exe", 100, 100, day="2026-03-04")   # Wednesday
        app.store.add("b.exe", 0, 100, day="2026-02-25")     # the week before
        app.store.add("b.exe", 0, 1, day="2026-02-16")       # recorded earlier
        app.store.add("c.exe", 9, 9, day="2026-03-09")       # this week
        text = assist.week_summary(app.store, "2026-03-11")
        self.assertIn("02.03–08.03: 200 Б", text)
        self.assertIn("+100%", text)
        self.assertNotIn("c.exe", text)
        self.assertIsNone(assist.week_summary(app.store, "2026-06-01"))
        self.assertEqual(assist.monday("2026-03-08"), "2026-03-02")

    def test_weekly_summary_waits_for_the_end_of_quiet(self):
        app = self.app
        app.alert = mock.Mock()
        app.store.data.update(weekly=True, quiet=True)
        app.weekly_step()
        self.assertNotIn("weekly_day", app.store.data)
        app.store.data["quiet"] = False
        app.weekly_step()
        self.assertEqual(app.store.data["weekly_day"], assist.monday())

    def test_notice_when_the_connection_returns(self):
        app = self.app
        app.alert = mock.Mock()
        app.record(("up", 100, 160))
        app.alert.assert_not_called()
        app.store.data["online_alert"] = True
        app.record(("up", 200, 260))
        app.alert.assert_called_once()
        app.record(("up", 300, 360), False)  # the watch was switched off
        app.alert.assert_called_once()

    # ----- a pause that begins later ----------------------------------------------
    def test_pause_that_begins_later(self):
        app = self.app
        self.add_exe(app)
        data = app.store.data
        with self.firewall():
            app.pause_later("a.exe", 10)
            self.assertIn("отложенная пауза",
                          dict(toolkit.ruled_programs(data))["a.exe"])
            app.later_step()
            self.assertNotIn("a.exe", data["blocked"])
            self.assertTrue(app.later_note("a.exe").startswith("Пауза через"))
            data["later"]["a.exe"] = int(time.time()) - 1
            app.later_step()
            self.assertIn("a.exe", data["pause"])
            self.assertEqual(data["later"], {})

    def test_overdue_or_cancelled_later_pause_does_nothing(self):
        app = self.app
        self.add_exe(app)
        data = app.store.data
        with self.firewall():
            data["later"] = {"a.exe": int(time.time()) - 7200}
            app.later_step()
            self.assertEqual((data["blocked"], data["later"]), ({}, {}))
            app.pause_later("a.exe", 10)
            app.pause_later("a.exe", None)
            self.assertEqual(data["later"], {})
            app.pause_later("a.exe", 10)
            with mock.patch.object(main.messagebox, "askyesno",
                                   return_value=True):
                app.unblock_all()
            self.assertNotIn("later", data)

    def test_new_settings_survive_a_restart_and_bad_ones_do_not(self):
        good = {"milestone_mb": 500, "milestone_done": ["2026-01-01", 2],
                "weekly": True, "weekly_day": "2026-01-05",
                "online_alert": True, "wol": "ПК", "later": {"a.exe": 5}}
        clean = core.clean_state(good)
        self.assertEqual({k: clean[k] for k in good}, good)
        bad = core.clean_state({
            "milestone_mb": -1, "milestone_done": [1, 2], "weekly": "yes",
            "weekly_day": "x", "online_alert": 1, "wol": 5,
            "later": {"a.exe": "soon"}})
        self.assertEqual(bad.get("later"), {})
        for key in good:
            if key != "later":
                self.assertNotIn(key, bad)


class Version120Tests(Version115Tests):
    """The search among functions, unusual use, new devices, the pace of the
    day, pauses typed as time and the fixes of 1.20."""

    def days_ago(self, count):
        return (datetime.date.today()
                - datetime.timedelta(days=count)).isoformat()

    # ----- fixes ------------------------------------------------------------
    def test_digest_waits_for_the_end_of_quiet_hours(self):
        data = self.app.store.data
        self.app.store.add("a.exe", 1, 1, day=self.days_ago(1))
        data.update(daily_digest=True, quiet=True)
        data.pop("digest_day", None)
        self.app.alert.reset_mock()
        self.app.digest_step()
        self.assertNotIn("digest_day", data)
        data["quiet"] = False
        self.app.digest_step()
        self.app.alert.assert_called_once()

    def test_milestones_start_anew_with_an_empty_history(self):
        data = {"days": {}, "milestone_done": [core.today(), 5],
                "unusual_done": {"a.exe": core.today()}}
        overview.clear_history(data)
        self.assertNotIn("milestone_done", data)
        self.assertNotIn("unusual_done", data)

    def test_milestone_from_a_file_skips_what_is_used(self):
        self.app.store.add("a.exe", 0, 500 << 20)
        self.app.alert.reset_mock()
        self.app.apply_settings({"milestone_mb": 100})
        self.app.milestone_step()
        self.app.alert.assert_not_called()
        self.assertEqual(self.app.store.data["milestone_done"][1], 5)

    def test_compact_view_keeps_tool_windows(self):
        self.app.show_journal()
        window = self.app.journal_window
        self.app.toggle_compact()
        self.assertTrue(window.winfo_exists())
        self.assertFalse(self.app.cards_row.winfo_manager())
        self.app.toggle_compact()

    def test_week_is_not_compared_with_a_part_of_a_week(self):
        monday = datetime.date.fromisoformat(assist.monday())
        for back in range(1, 9):
            self.app.store.add(
                "a.exe", 0, 100,
                day=(monday - datetime.timedelta(days=back)).isoformat())
        self.assertNotIn("позапрошлой", assist.week_summary(self.app.store))

    def test_outage_over_midnight_names_both_dates(self):
        start = int(datetime.datetime(2026, 3, 1, 23, 50).timestamp())
        text = analysis.provider_report(
            {"outages": [[start, start + 1200]]}, now=start + 3600)
        self.assertIn("— 02.03.2026 00:10", text)

    # ----- unusual use and the pace of the day ------------------------------
    def test_unusual_use_is_reported_once_a_day(self):
        app, store = self.app, self.app.store
        for back in (1, 2, 3):
            store.add("a.exe", 0, 100 << 20, day=self.days_ago(back))
            store.add("b.exe", 0, 900 << 20, day=self.days_ago(back))
        store.add("a.exe", 0, 400 << 20)
        store.add("b.exe", 0, 900 << 20)  # usual for it
        app.alert.reset_mock()
        app.unusual_step(now=1000)
        app.alert.assert_not_called()  # switched off
        app.toggle_unusual()
        app.unusual_step(now=1000)
        text = app.alert.call_args[0][1]
        self.assertIn("a.exe", text)
        self.assertNotIn("b.exe", text)
        app.unusual_step(now=2000)
        app.alert.assert_called_once()

    def test_unusual_use_needs_some_history(self):
        self.app.store.add("a.exe", 0, 900 << 20)
        self.assertEqual(smart.unusual(self.app.store), [])

    def test_today_is_compared_with_the_usual_hour(self):
        store = self.app.store
        now = datetime.datetime(2026, 3, 10, 12, 30)
        for day in ("2026-03-07", "2026-03-08", "2026-03-09"):
            store.add("a.exe", 0, 100, day=day, hour=9)
            store.add("a.exe", 0, 100, day=day, hour=12)
            store.add("a.exe", 0, 999, day=day, hour=20)
        store.add("a.exe", 0, 300, day="2026-03-10", hour=10)
        self.assertEqual(smart.usual_by_now(store, now), (300, 150))
        self.assertIn("+100%", smart.pace_text((300, 150)))
        self.assertIsNone(smart.usual_by_now(
            store, datetime.datetime(2026, 3, 8, 12)))
        self.assertEqual(smart.pace_text(None), "")

    # ----- new devices -------------------------------------------------------
    def test_only_new_devices_of_a_known_network_are_news(self):
        app, data = self.app, self.app.store.data
        router, phone, guest = (
            ("10.0.0.1", "aa-00-00-00-00-01"),
            ("10.0.0.2", "aa-00-00-00-00-02"),
            ("10.0.0.3", "aa-00-00-00-00-03"))
        data["device_watch"] = True
        app.alert.reset_mock()
        app.device_watch_done(("10.0.0.1", [router, phone]))  # first look
        app.alert.assert_not_called()
        app.device_watch_done(("10.0.0.1", [router, phone, guest]))
        self.assertIn(guest[1], app.alert.call_args[0][1])
        app.alert.reset_mock()
        app.device_watch_done(("10.1.0.1", [
            ("10.1.0.1", "bb-00-00-00-00-01"),
            ("10.1.0.2", "bb-00-00-00-00-02")]))  # another network
        app.alert.assert_not_called()
        app.device_watch_done(None)
        app.alert.assert_not_called()

    def test_network_is_not_scanned_unless_asked(self):
        with mock.patch.object(main.winnet, "adapters") as adapters:
            self.app.device_step(now=10 ** 9)
        adapters.assert_not_called()
        self.assertFalse(self.app.device_scanning)

    # ----- pause, search, settings -------------------------------------------
    def test_pause_is_typed_as_length_or_time(self):
        now = datetime.datetime(2026, 3, 10, 18, 0, 30)
        for text, minutes in (("45", 45), (" 2 ч ", 120), ("1ч 30м", 90),
                              ("18:30", 30), ("до 17:00", 1380),
                              ("90 мин", 90)):
            self.assertEqual(smart.parse_pause(text, now), minutes, text)
        for bad in ("", "0", "25:00", "час", "-5", "1441", "25 ч"):
            self.assertIsNone(smart.parse_pause(bad, now), bad)

    def test_every_function_can_be_found(self):
        app = self.app
        app.show_palette()
        app.palette_query.set("мини ффф")
        self.assertEqual(app.palette_list.size(), 0)
        app.palette_query.set("МИНИ-ок")
        self.assertEqual(app.palette_list.get(0), "Мини-окно")
        app.palette_query.set("страница истор")
        window = app.palette_window
        app.run_palette()
        self.assertFalse(window.winfo_exists())
        self.assertEqual(app.page, "history")
        titles = [title for title, _ in app.functions()]
        self.assertEqual(len(titles), len(set(titles)))
        self.assertIn("Программа: a.exe", titles)
        self.assertFalse([t for t in titles if "DNS" in t.upper()])

    def test_new_settings_are_kept(self):
        data = {"unusual_alert": True, "device_watch": True,
                "unusual_done": {"a.exe": core.today(), "b.exe": 5}}
        clean = core.clean_state(data)
        self.assertEqual(clean["unusual_done"], {"a.exe": core.today()})
        saved = tools.read_backup(tools.backup_text(data))
        self.assertTrue(saved["unusual_alert"] and saved["device_watch"])


class Version121Tests(unittest.TestCase):
    """Logic of 1.21 and the bugs fixed in it."""

    def test_port_as_typed(self):
        for text, port in (("8080", 8080), (" :443 ", 443), ("порт 80", 80),
                           ("0", None), ("65536", None), ("http", None),
                           ("", None), (None, None), ("²", None)):
            self.assertEqual(helpers.parse_port(text), port, text)

    def test_owners_of_a_port(self):
        rows = [("TCP", "0.0.0.0:80", "0.0.0.0:0", "ПРОСЛУШИВАНИЕ", 7),
                ("TCP", "10.0.0.2:80", "1.1.1.1:5", "ESTABLISHED", 7),
                ("UDP", "[::]:80", "*:*", "", 4),
                ("TCP", "10.0.0.2:8080", "1.1.1.1:80", "ESTABLISHED", 9)]
        owners = helpers.port_owners(rows, 80, {7: "web.exe", 4: "system"}.get)
        self.assertEqual(owners, [("system", 4, "UDP", True, 0),
                                  ("web.exe", 7, "TCP", True, 1)])
        lines = helpers.port_lines(80, owners)
        self.assertIn("web.exe (PID 7), TCP: открыт для входящих, "
                      "соединений: 1", lines[2])
        self.assertIn("свободен", helpers.port_lines(81, [])[0])

    def test_facts_about_the_connection(self):
        second = {"index": 2, "name": "Wi-Fi", "ip": "10.0.0.2", "total": 50,
                  "gateway": "10.0.0.1", "mtu": 1500}
        first = {**second, "index": 1, "name": "Ethernet", "total": 10}
        lines = helpers.network_lines([second, first],
                                      {1: {"card": "NIC", "rx": 10 ** 9}})
        self.assertEqual(lines[0], "Ethernet (NIC) — основное")
        self.assertIn("1000 Мбит/с", lines[2])
        self.assertIn("не найдено", helpers.network_lines([], {})[0])

    def test_longer_pause(self):
        self.assertEqual(helpers.extended(1000, 15, 500), 1900)
        self.assertEqual(helpers.extended(100, 15, 500), 1400)  # just ended
        day = helpers.MAX_PAUSE
        self.assertEqual(helpers.extended(day, 60, 0), day)
        self.assertEqual(helpers.extended(day + 90, 60, 0), day + 90)

    def test_speed_tests_as_a_table(self):
        self.assertEqual(helpers.speed_csv({}), "")
        text = helpers.speed_csv({"speed_tests": [[2000, 50.0, "=a;b"]],
                                  "upload_tests": [[1000, 5.0, "C"]]})
        lines = text.splitlines()
        self.assertEqual(lines[0], "date;time;direction;mbit;server")
        self.assertTrue(lines[1].endswith(";upload;5.0;C"))
        self.assertTrue(lines[2].endswith(";download;50.0;'=a b"))

    def test_slow_speed_is_reported(self):
        self.assertIsNone(helpers.slow_notice(60, 100))
        self.assertIsNone(helpers.slow_notice(1, None))
        self.assertIn("100 Мбит/с", helpers.slow_notice(40, 100))

    def test_recent_functions_come_first(self):
        recent = helpers.remember(["b", "c"], "✓ c")
        self.assertEqual(recent, ["c", "b"])
        self.assertEqual(len(helpers.remember(list("abcdefg"), "z")),
                         helpers.KEEP_RECENT)
        self.assertEqual(helpers.recent_first(
            ["a", "b", "✓ c"], [0, 1, 2], recent), [2, 1, 0])

    def test_new_settings_survive_a_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            store = core.Store(os.path.join(folder, "s.json"))
            kept = {"speed_daily": True, "speed_day": "2026-01-02",
                    "recent": ["Мой IP"], "last_adapter": "Ethernet"}
            store.data.update(kept)
            store.save()
            again = core.Store(store.path)
            self.assertIsNone(again.damaged_copy)
            for key, value in kept.items():
                self.assertEqual(again.data[key], value)
        self.assertIn("speed_daily", tools.BACKUP_KEYS)

    def test_adapter_name_cannot_leave_its_quotes(self):
        with mock.patch.object(winnet, "powershell") as powershell:
            winnet.restart_adapter("a';calc;'*")
        self.assertIn("-ceq 'a'';calc;''*'", powershell.call_args[0][0])


@unittest.skipUnless(os.name == "nt" or os.environ.get("DISPLAY"), "no display")
class Window121Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.program = os.path.join(folder.name, "old.exe")
        open(self.program, "w").close()
        self.root = tk.Tk()
        with mock.patch.object(main.TrafficMonitor, "start"):
            self.app = main.App(self.root, os.path.join(folder.name, "s.json"))
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.app.stop_tick)
        self.app.paths["old.exe"] = [self.program]
        self.app.background = lambda work, done, failed=None: done(work())

    def test_program_of_another_day_can_be_shown(self):
        self.app.store.add("old.exe", 1, 1, day="2000-01-01")
        self.app.reveal("old.exe")
        self.assertEqual(self.app.tree.selection(), ("old.exe",))

    def test_new_device_appears_and_the_choice_stays(self):
        app = self.app
        with mock.patch.object(app, "find_devices"):
            app.show_devices()
        rows = [("10.0.0.1", "aa"), ("10.0.0.2", "bb")]
        app.devices_found(("10.0.0.1", rows))
        app.devices_tree.selection_set("10.0.0.2")
        app.store.data["device_watch"] = True
        app.device_watch_done(("10.0.0.1", rows + [("10.0.0.3", "cc")]))
        self.assertTrue(app.devices_tree.exists("10.0.0.3"))
        self.assertEqual(app.devices_tree.selection(), ("10.0.0.2",))

    def test_search_lists_every_function_once(self):
        titles = [helpers.plain_title(t) for t, _ in self.app.functions()]
        self.assertEqual(len(titles), len(set(titles)))
        for wanted in ("Автозапуск вместе с Windows", "Кто занял порт",
                       "Очистить историю трафика", "Замер скорости раз в день"):
            self.assertIn(wanted, titles)

    def test_longer_pause_is_kept(self):
        with mock.patch.object(main.winnet, "block"):
            self.app.start_pause("old.exe", 10)
        before = self.app.store.data["pause"]["old.exe"]
        self.app.extend_pause("old.exe", 15)
        self.assertEqual(self.app.store.data["pause"]["old.exe"], before + 900)

    def test_daily_speed_test_runs_once(self):
        app = self.app
        app.store.data.update(speed_daily=True, tariff_mbit=100)
        app.alert = mock.Mock()
        result = {"server": "x", "mbit": 10.0, "bytes": 10 ** 6}
        with mock.patch.object(main.speed, "measure",
                               return_value=result) as measure:
            app.speed_daily_step(app.speed_next - 1)  # too early
            measure.assert_not_called()
            app.speed_daily_step(app.speed_next + 1)
            app.speed_daily_step(app.speed_next + 10 ** 6)
        measure.assert_called_once()
        self.assertEqual(app.store.data["speed_day"], core.today())
        app.alert.assert_called_once()

    def test_no_daily_test_with_a_used_up_limit(self):
        self.app.store.data.update(speed_daily=True, total_limit=1)
        self.app.store.add("old.exe", 0, 2 * 1024 * 1024)
        with mock.patch.object(main.speed, "measure") as measure:
            self.app.speed_daily_step(self.app.speed_next + 1)
        measure.assert_not_called()


class CareTests(unittest.TestCase):
    """Logic of 1.22 and the bugs fixed in it."""

    def test_budget_warns_once_and_ends(self):
        budget = care.new_budget(10)
        self.assertIsNone(care.feed_budget(budget, 7 * 1024 ** 2))
        self.assertEqual(care.feed_budget(budget, 1024 ** 2), "warn")
        self.assertIsNone(care.feed_budget(budget, 0))
        self.assertEqual(care.feed_budget(budget, 2 * 1024 ** 2), "done")
        self.assertEqual(care.budget_left(budget), 0)

    def test_budget_survives_a_restart_and_bad_values_do_not(self):
        good = {"mb": 5, "used": 7, "warned": True}
        self.assertEqual(core.clean_state({"budget": good})["budget"], good)
        for bad in (None, 5, {"mb": 0, "used": 0}, {"mb": 5}, {"mb": 5, "used": -1}):
            self.assertNotIn("budget", core.clean_state({"budget": bad}))

    def test_only_ports_open_to_the_network_are_listed(self):
        rows = [("TCP", "0.0.0.0:3389", "0.0.0.0:0", "LISTENING", 1),
                ("TCP", "[::]:3389", "[::]:0", "LISTENING", 1),
                ("TCP", "127.0.0.1:5000", "0.0.0.0:0", "LISTENING", 2),
                ("TCP", "[::1]:5001", "[::]:0", "LISTENING", 2),
                ("TCP", "192.168.1.2:50000", "1.1.1.1:443", "ESTABLISHED", 3),
                ("UDP", "0.0.0.0:53", "*:*", "", 4),
                ("TCP", "192.168.1.2:80", "0.0.0.0:0", "ABHÖREN", 5)]
        found = care.open_ports(rows, lambda pid: f"p{pid}.exe")
        self.assertEqual(found, [(80, "p5.exe"), (3389, "p1.exe")])
        self.assertIn("3389", care.port_report(found)[1])  # risky ones first
        self.assertEqual(len(care.port_report([])), 1)

    def test_health_of_a_good_and_a_bad_network(self):
        good = care.health_lines("Ethernet", [2] * 10, [20] * 10, True, 5,
                                 [("A", 30)])
        self.assertEqual(good[-1], "Итог: всё в порядке.")
        # A router that ignores ping is not a problem.
        quiet = care.health_lines("Ethernet", [None] * 10, [20] * 10, True, 5,
                                  [("A", 30)])
        self.assertEqual(quiet[-1], "Итог: всё в порядке.")
        bad = care.health_lines("Ethernet", [2] * 10, [None] * 10, False, None,
                                [("A", None)])
        self.assertEqual(bad[-1], "Итог: замечаний — 3.")
        none = care.health_lines(None, [], [], False, None, [])
        self.assertIn("Нет подключения", none[0])

    def store(self, days, mb_a_day):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = core.Store(os.path.join(folder.name, "state.json"))
        for number in range(1, days + 1):
            store.add("a.exe", 0, mb_a_day * 1024 ** 2,
                      day=f"2026-05-{number:02d}", hour=20)
        return store

    def test_plan(self):
        self.assertIn("пока есть 6", care.plan_lines(
            self.store(6, 100), "2026-05-20")[0])
        lines = care.plan_lines(self.store(10, 1024), "2026-05-20")
        self.assertIn("50 ГБ", lines[1])  # 30 GB a month and a fifth more
        self.assertIn("безлимит", care.plan_lines(
            self.store(10, 40 * 1024), "2026-05-20")[1])

    def test_expected_total_of_the_day(self):
        store = self.store(3, 100)  # everything at 20:00
        now = datetime.datetime(2026, 5, 4, 10, 30)
        store.add("a.exe", 0, 5, day="2026-05-04", hour=9)
        self.assertEqual(care.day_end(store, now), 100 * 1024 ** 2 + 5)
        self.assertIsNone(care.day_end(self.store(2, 1), now))

    def test_history_of_one_program(self):
        store = self.store(2, 1)
        self.assertEqual(care.app_csv(store, "a.exe", "2026-05-03").splitlines(), [
            "date;received_bytes;sent_bytes",
            "2026-05-01;1048576;0", "2026-05-02;1048576;0"])
        self.assertEqual(care.app_csv(store, "b.exe", "2026-05-03"), "")

    def test_a_name_the_window_cannot_show(self):
        self.assertEqual(core.printable("a\ud800.exe"), "a\ufffd.exe")
        for name in ("игра.exe", "\U0001F600.exe"):
            self.assertEqual(core.printable(name), name)


class CareWindowTests(unittest.TestCase):
    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def test_budget_counts_the_traffic_and_ends(self):
        app = self.app
        app.set_budget(1)
        app.flows = {"a.exe": (0, 900 * 1024)}
        app.budget_step()
        app.alert.assert_called_once()
        self.assertIn("Бюджет: ещё", app.budget_status())
        app.budget_step()
        self.assertNotIn("budget", app.store.data)
        self.assertEqual(app.alert.call_count, 2)
        self.assertEqual(app.budget_status(), "")

    def test_a_click_on_a_bar_opens_the_program(self):
        app = self.app
        app.store.add("a.exe", 0, 5 * 1024 ** 2)
        app.root.geometry("1100x750")
        app.root.deiconify()
        app.show_page("history")
        app.root.update()
        chart = app.top_chart
        top, bottom, name = chart.rows[0]
        chart.on_pick(chart.name_at((top + bottom) / 2))
        self.assertEqual(app.page, "traffic")
        self.assertEqual(app.tree.selection(), (name,))

    def test_new_theme_keeps_the_column_widths(self):
        app = self.app
        app.tree.column("down", width=170)
        app.toggle_theme()
        self.assertEqual(app.tree.column("down", "width"), 170)

    def test_data_is_saved_even_if_the_drawing_fails(self):
        app = self.app
        app.saved = float("-inf")
        with mock.patch.object(app, "refresh", side_effect=ValueError), \
                mock.patch.object(app, "save") as save:
            app.root.after_cancel(app.after_id)
            with self.assertRaises(ValueError):
                app.tick()
        save.assert_called()


def profile_xml(name, auth, key=None, encryption="AES", protected="false"):
    secret = (f"<sharedKey><protected>{protected}</protected><keyMaterial>"
              f"{key}</keyMaterial></sharedKey>" if key else "")
    return ('<?xml version="1.0"?><WLANProfile xmlns="http://www.microsoft.com'
            f'/networking/WLAN/profile/v1"><name>{name}</name><SSIDConfig><SSID>'
            f'<name>{name}</name></SSID></SSIDConfig><MSM><security>'
            f'<authEncryption><authentication>{auth}</authentication>'
            f'<encryption>{encryption}</encryption></authEncryption>{secret}'
            '</security></MSM></WLANProfile>')


class HomeTests(unittest.TestCase):
    def test_qr_symbols_are_stable(self):
        # The matrices behind these sums were read back by a QR decoder.
        for text, size, expected in (
                ("WIFI:T:WPA;S:home;P:12345678;;", 29, "80cc0a3d6e91b4ae"),
                ("я" * 100, 57, "35589e6d4c035a3e")):
            grid = qr.encode(text)
            self.assertEqual(len(grid), size)
            self.assertEqual({len(row) for row in grid}, {size})
            bits = "".join("1" if dot else "0" for row in grid for dot in row)
            self.assertEqual(hashlib.sha1(bits.encode()).hexdigest()[:16],
                             expected)
        self.assertRaises(ValueError, qr.encode, "a" * 300)

    def test_wifi_profiles(self):
        found = home.saved_networks([
            profile_xml("b", "open", encryption="none"),
            profile_xml("A", "WPA2PSK", "se;cr\\et"),
            profile_xml("c", "WPA2"),
            profile_xml("d", "WPA2PSK", "0102", protected="true"),
            "not xml"], current="c")
        self.assertEqual([n["ssid"] for n in found], ["c", "A", "b", "d"])
        texts = {n["ssid"]: home.wifi_qr_text(n) for n in found}
        self.assertEqual(texts["A"], "WIFI:T:WPA;S:A;P:se\\;cr\\\\et;;")
        self.assertEqual(texts["b"], "WIFI:T:nopass;S:b;;")
        self.assertIsNone(texts["c"])  # a company network has a login
        self.assertIsNone(texts["d"])  # the key was not shown

    def test_saved_networks_are_read_from_windows(self):
        guid = bytes(range(16))
        interfaces = C.create_string_buffer(8 + C.sizeof(wlan.Interface))
        C.c_uint32.from_buffer(interfaces).value = 1
        wlan.Interface.from_buffer(interfaces, 8).guid[:] = guid
        names = C.create_string_buffer(8 + wlan.PROFILE_INFO_SIZE)
        C.c_uint32.from_buffer(names).value = 1
        names[8:12] = "N\0".encode("utf-16-le")
        xml = C.create_string_buffer(
            (profile_xml("N", "WPA2PSK", "пароль") + "\0").encode("utf-16-le"))

        def give(target, buffer):
            target._obj.value = C.addressof(buffer)
            return 0

        def get(handle, guid_, name, reserved, out, flags, access):
            self.assertEqual(flags._obj.value, wlan.PLAINTEXT_KEY)
            return give(out, xml)

        api = types.SimpleNamespace(**{
            "WlanOpenHandle": lambda *a: 0, "WlanCloseHandle": lambda *a: 0,
            "WlanFreeMemory": lambda *a: None,
            "WlanEnumInterfaces": lambda h, r, out: give(out, interfaces),
            "WlanGetProfileList": lambda h, g, r, out: give(out, names),
            "WlanGetProfile": get})
        with mock.patch.object(wlan.C, "WinDLL", create=True, return_value=api):
            found = wlan.profiles()
        self.assertEqual(home.parse_profile(found[0])["password"], "пароль")

    def test_newcomers_and_their_folders(self):
        with tempfile.TemporaryDirectory() as folder:
            store = core.Store(os.path.join(folder, "s.json"))
            store.add("old.exe", 1, 1, day="2026-01-01")
            store.add("old.exe", 1, 1, day="2026-03-10")
            store.add("new.exe", 5, 5, day="2026-03-09")
            found = home.newcomers(store, "2026-03-10")
        self.assertEqual(found, [("new.exe", "2026-03-09", 10)])
        path = "C:\\Users\\a\\Downloads\\new.exe"
        text = "\n".join(home.newcomer_lines(
            found, lambda _: [path], lambda _: ""))
        self.assertIn("из «Загрузок», издатель не указан", text)

    def test_reliability(self):
        now = 1_800_000_000
        text = "\n".join(home.reliability_lines(
            [[now - 100 * 86400, now - 100 * 86400 + 9],
             [now - 3600, now - 3540], [now - 60, now - 30]], True, now))
        self.assertIn("обрывов: 2, без связи всего 1 мин 30 с", text)

    def test_why_slow(self):
        verdict = lambda *a: home.slow_lines(*a)[-1]
        self.assertIn("с роутером", verdict({}, [90] * 10, [95] * 10))
        self.assertIn("game.exe", verdict(
            {"game.exe": 10 ** 6, core.UNKNOWN: 10 ** 7}, [2] * 10, [20] * 10))
        self.assertIn("всё в порядке", verdict({}, [None] * 10, [20] * 10))


class AdapterTests(unittest.TestCase):
    def test_the_routing_table_is_asked_if_the_configuration_fails(self):
        with mock.patch.object(winnet, "powershell",
                               return_value='[null]') as run:
            self.assertEqual(winnet.adapters(), [])
        script = run.call_args[0][0]
        self.assertTrue(script.startswith("try{"))
        self.assertLess(script.index("Get-NetIPConfiguration"),
                        script.index("}catch{"))
        self.assertLess(script.index("}catch{"),
                        script.index("Group-Object InterfaceIndex"))


class HomeWindowTests(unittest.TestCase):
    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def add(self, name):
        path = os.path.join(os.path.dirname(self.app.store.path), name)
        open(path, "w").close()
        self.app.paths[name] = [path]
        self.app.store.add(name, 1000, 1000)

    def test_one_program_alone_and_back(self):
        app = self.app
        self.add("game.exe")
        self.add("chat.exe")
        app.store.add("a.exe", 1, 1)
        with mock.patch.object(main.winnet, "block"), \
                mock.patch.object(main.winnet, "unblock"):
            self.assertEqual(app.start_solo("game.exe", 30), [])
            self.assertEqual(set(app.store.data["pause"]),
                             {"a.exe", "chat.exe"})
            self.add("late.exe")  # appears while the mode is on
            app.solo_step()
            self.assertIn("late.exe", app.store.data["blocked"])
            app.stop_solo()
        self.assertEqual(app.store.data["blocked"], {})
        self.assertNotIn("solo", app.store.data)

    def test_lifting_all_pauses_ends_the_mode(self):
        app = self.app
        self.add("game.exe")
        app.store.add("a.exe", 1, 1)
        with mock.patch.object(main.winnet, "block"), \
                mock.patch.object(main.winnet, "unblock"):
            app.start_solo("game.exe", 30)
            app.lift_pauses()
            app.solo_step()
        self.assertEqual(app.store.data["blocked"], {})

    def test_a_failed_return_is_tried_again_at_once(self):
        app = self.app
        self.add("game.exe")
        app.store.add("a.exe", 1, 1)
        with mock.patch.object(main.winnet, "block"):
            app.start_solo("game.exe", 30)
        with mock.patch.object(main.winnet, "unblock", side_effect=OSError("x")):
            self.assertTrue(app.end_solo())
        with mock.patch.object(main.winnet, "unblock"):
            app.check_pauses()
        self.assertEqual(app.store.data["blocked"], {})

    def test_the_mode_survives_a_restart(self):
        state = {"name": "g.exe", "until": 2000000000, "paused": {"a.exe": 1}}
        self.assertEqual(core.clean_state({"solo": state})["solo"], state)
        self.assertNotIn("solo", core.clean_state({"solo": {"name": 1}}))

    def test_sleep_after_every_download(self):
        app = self.app
        app.monitor = mock.Mock()
        app.wait_all_done("sleep")
        for received in [10 ** 6] * 6 + [0] * 31:
            app.flows = {"a.exe": (0, received)}
            app.all_done_step(1.0)
        self.assertIsNone(app.all_done)
        self.assertEqual(app.power, ["sleep", None])

    def test_names_with_a_broken_character_in_reports(self):
        app = self.app
        app.background = lambda work, done, failed=None: done(work())
        app.say = mock.Mock()
        connections = [("TCP", "0.0.0.0:80", "0.0.0.0:0", "LISTENING", 7)]
        with mock.patch.object(main.winnet, "connections",
                               return_value=connections), \
                mock.patch.object(main.winnet, "process_path",
                                  return_value="/x/bad\udc80.exe"):
            app.find_port(80)
        app.say.call_args[0][0].encode("utf-8")  # no lone surrogate left


class RadarTests(unittest.TestCase):
    def test_channels_of_frequencies(self):
        for khz, found in ((2412000, ("2,4 ГГц", 1)), (2484000, ("2,4 ГГц", 14)),
                           (5180000, ("5 ГГц", 36)), (5955000, ("6 ГГц", 1)),
                           (0, None)):
            self.assertEqual(radar.channel_of(khz), found, khz)

    def test_the_own_network_is_not_a_neighbour(self):
        heard = [{"ssid": "Home", "quality": 99, "khz": 2437000},
                 {"ssid": "A", "quality": 80, "khz": 2412000},
                 {"ssid": "B", "quality": 40, "khz": 2462000}]
        text = "\n".join(radar.scan_lines(heard, "Home"))
        self.assertIn("ваш канал 6 — менять незачем", text)
        heard[0]["khz"] = 2412000  # on top of the strong neighbour
        text = "\n".join(radar.scan_lines(heard, "Home"))
        self.assertIn("свободнее всего канал 6 (ваш 1", text)
        self.assertIn("не слышно", radar.scan_lines([])[0])

    def test_access_points_of_a_list(self):
        size = wlan.BssList.first.offset + 2 * C.sizeof(wlan.BssEntry)
        memory = C.create_string_buffer(size)
        wlan.u32.from_address(C.addressof(memory) + 4).value = 2
        for i, (name, khz) in enumerate(((b"one", 2412000), (b"", 5180000))):
            entry = wlan.BssEntry.from_address(
                C.addressof(memory) + wlan.BssList.first.offset
                + i * C.sizeof(wlan.BssEntry))
            entry.ssid.length, entry.quality = len(name), 70
            entry.ssid.raw[:len(name)] = name
            entry.frequency_khz = khz
        self.assertEqual(wlan.bss_entries(C.addressof(memory)), [
            {"ssid": "one", "quality": 70, "khz": 2412000},
            {"ssid": "", "quality": 70, "khz": 5180000}])

    def test_the_limit_that_ends_first(self):
        speed = radar.average_speed([(1024 ** 2, 0)] * 30)
        self.assertEqual(speed, 1024 ** 2)
        self.assertEqual(radar.average_speed([(1, 1)] * 5), 0)
        self.assertEqual(radar.soonest_end(
            [("day", 600 * 1024 ** 2), ("month", 60 * 1024 ** 2),
             ("over", -5)], speed), ("month", 60.0))
        self.assertIsNone(radar.soonest_end([("day", 10 ** 12)], speed))
        self.assertIsNone(radar.soonest_end([("day", 5)], 10))
        self.assertEqual(radar.eta_text(3700), "≈1 ч 1 мин")

    def test_rules_of_programs_that_are_gone(self):
        data = {"days": {"2026-05-01": {"old.exe": [1, 1]},
                         "2026-05-20": {"fresh.exe": [1, 1]}},
                "blocked": {"old.exe": ["C:\\gone\\old.exe"]},
                "limits": {"fresh.exe": {}, "here.exe": {}, "nopath.exe": {}},
                "notes": {"old.exe": "x", "usb.exe": "y"},
                "paths": {"fresh.exe": ["f"], "here.exe": ["here"],
                          "usb.exe": ["E:\\usb.exe"]}}
        found = radar.stale_rules(
            data, "2026-05-20", exists=lambda p: p == "here",
            present=lambda p: not p.startswith("E:"))
        self.assertEqual(found, [("old.exe", ["блокировка", "пометка"])])

    def test_hours_of_the_week(self):
        monday = [0] * 24
        monday[3] = 3000
        monday[20] = 1000
        table, days = radar.week_hours(
            {"2026-05-04": monday, "2026-05-11": monday, "2026-05-18": monday},
            "2026-05-18")
        self.assertEqual((days, table[0][3]), (2, 3000))
        text = " ".join(radar.week_summary(table))
        self.assertIn("Пн, 03:00", text)
        self.assertIn("75%", text)
        self.assertIn("Пока нет", radar.week_summary([[0] * 24] * 7)[0])

    def test_qr_picture_and_hidden_network(self):
        xml = ("<WLANProfile><SSIDConfig><SSID><name>x</name></SSID>"
               "<nonBroadcast>true</nonBroadcast></SSIDConfig><MSM><security>"
               "<authEncryption><authentication>open</authentication>"
               "<encryption>none</encryption></authEncryption></security></MSM>"
               "</WLANProfile>")
        text = home.wifi_qr_text(home.parse_profile(xml))
        self.assertEqual(text, "WIFI:T:nopass;S:x;H:true;;")
        picture = radar.qr_svg(text)
        self.assertIn("<svg", picture)
        self.assertEqual(picture.count("M"), sum(map(sum, qr.encode(text))))


class RadarWindowTests(unittest.TestCase):
    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy
    add = HomeWindowTests.add

    def test_modes_leave_the_only_program_online(self):
        app = self.app
        self.add("steam.exe")
        self.add("onedrive.exe")
        app.store.add("a.exe", 1, 1)
        with mock.patch.object(main.winnet, "block"), \
                mock.patch.object(main.winnet, "unblock"):
            app.start_solo("steam.exe", 30)
            app.start_focus(25)
            self.assertNotIn("steam.exe", app.store.data["blocked"])
            self.assertNotIn("steam.exe", app.background_apps())
            self.assertNotIn("steam.exe", app.auto_managed())

    def test_a_program_paused_by_focus_can_be_the_only_one(self):
        app = self.app
        self.add("steam.exe")
        with mock.patch.object(main.winnet, "block"), \
                mock.patch.object(main.winnet, "unblock"):
            app.start_focus(25)
            self.assertTrue(app.can_solo("steam.exe"))
            app.start_solo("steam.exe", 30)
            app.focus_step()
        self.assertNotIn("steam.exe", app.store.data["blocked"])

    def test_focus_that_cannot_lift_tries_again_at_once(self):
        app = self.app
        self.add("steam.exe")
        with mock.patch.object(main.winnet, "block"):
            app.start_focus(25)
        with mock.patch.object(main.winnet, "unblock", side_effect=OSError("x")):
            app.end_focus()
        with mock.patch.object(main.winnet, "unblock"):
            app.check_pauses()
        self.assertEqual(app.store.data["blocked"], {})

    def test_rules_stay_while_the_firewall_rule_stays(self):
        app = self.app
        app.store.data["blocked"]["gone.exe"] = ["/no/gone.exe"]
        app.paths["gone.exe"] = ["/no/gone.exe"]
        app.set_note("gone.exe", "x")
        with mock.patch.object(main.winnet, "unblock", side_effect=OSError("x")):
            self.assertTrue(app.forget_rules(["gone.exe"]))
        self.assertIn("gone.exe", app.store.data["notes"])
        with mock.patch.object(main.winnet, "unblock"):
            self.assertEqual(app.forget_rules(["gone.exe"]), [])
        for key in ("blocked", "notes", "paths"):
            self.assertNotIn("gone.exe", app.store.data[key])

    def test_new_windows_and_the_time_left(self):
        app = self.app
        info = {"ssid": "Home", "quality": 80, "rssi": -50, "channel": 6,
                "band": "2,4 ГГц"}
        with mock.patch.object(wlan, "wifi", return_value={"g": info}):
            app.show_signal()
            app.signal_step()
            self.assertIn("80%", app.signal_label.cget("text"))
            app.stop_signal()
        app.show_week_hours()
        app.root.update()
        app.store.data["total_limit"] = 100
        app.samples.extend([(1024 ** 2, 0)] * 30)
        app.home_step(1.0)
        self.assertIn("Лимит дня", app.home_status())
        app.toggle_theme()  # the windows are closed with the rest


class OutlookTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "state.json")

    def test_dates_of_a_period(self):
        for text, expected in (
                ("сегодня", ("2026-07-15", "2026-07-15")),
                ("вчера", ("2026-07-14", "2026-07-14")),
                ("7", ("2026-07-09", "2026-07-15")),
                ("01.07-31.07", ("2026-07-01", "2026-07-31")),
                ("20.12-05.01", ("2025-12-20", "2026-01-05")),
                ("20.12 - 05.01.2026", ("2025-12-20", "2026-01-05")),
                ("20.08", ("2025-08-20", "2025-08-20"))):
            self.assertEqual(outlook.parse_period(text, "2026-07-15"),
                             expected, text)
        for bad in ("", None, "0", "63", "31.02", "a",
                    "02.01.2026-01.01.2026"):
            self.assertIsNone(outlook.parse_period(bad, "2026-07-15"), bad)

    def test_report_of_a_period(self):
        store = core.Store(self.path)
        store.add("=a.exe", 0, 100, "2026-01-01")
        store.add("=a.exe", 50, 100, "2026-01-02")
        lines = outlook.period_lines(store, "2026-01-02", "2026-01-02",
                                     "2026-01-10")
        self.assertIn("К такому же периоду перед этим: +50%", lines)
        self.assertIn("2026-01-02;'=a.exe;100;50",
                      outlook.period_csv(store, "2026-01-02", "2026-01-02"))
        self.assertIsNone(outlook.period_change(
            store, "2026-01-01", "2026-01-02", "2026-01-10"))
        self.assertEqual(outlook.period_csv(store, "2025-01-01",
                                            "2025-01-02"), "")

    def test_password_of_a_guest_network(self):
        for _ in range(100):
            word = outlook.new_password()
            self.assertEqual(len(word), outlook.PASSWORD_LENGTH)
            self.assertFalse(set(word) & set("0O1lI"))
            for group in outlook.ALPHABETS:
                self.assertTrue(set(word) & set(group))
        self.assertIsNone(outlook.network_name("я" * 17))
        self.assertIsNone(outlook.network_name("  "))

    def test_protection_that_could_not_be_checked_is_not_called_good(self):
        lines = outlook.safety_lines(None, None, None, None, care.RISKY)
        self.assertNotIn("Итог: всё в порядке.", lines)
        lines = outlook.safety_lines(
            ["домен"], {"g": {"ssid": "x", "security": "WEP"}},
            [{"ssid": "cafe", "security": "nopass"}],
            [(3389, "a.exe"), (80, "b.exe")], care.RISKY)
        self.assertEqual(lines[-1], "Итог: замечаний — 4.")


@unittest.skipUnless(os.name == "nt" or os.environ.get("DISPLAY"), "no display")
class OutlookWindowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.programs = {}
        for name in ("a.exe", "b.exe"):
            self.programs[name] = os.path.join(folder.name, name)
            open(self.programs[name], "w").close()
        for name, value in (("block", None), ("unblock", None),
                            ("is_blocked", False), ("idle_seconds", 0.0)):
            patch = mock.patch.object(main.winnet, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)
        self.root = tk.Tk()
        with mock.patch.object(main.TrafficMonitor, "start"):
            self.app = main.App(self.root, os.path.join(folder.name, "s.json"))
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.app.stop_tick)
        for name, path in self.programs.items():
            self.app.paths[name] = [path]
            self.app.store.add(name, 1, 1)

    def test_broken_character_in_a_saved_name(self):
        bad, shown = "a\ud800.exe", "a\ufffd.exe"
        path = os.path.join(os.path.dirname(self.programs["a.exe"]), "o.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"days": {core.today(): {bad: [1, 1]}}, "limits": {},
                       "alerted": {}, "ping_host": bad,
                       "blocked": {bad: ["C:/" + bad], shown: ["D:/x"]},
                       "paths": {bad: ["C:/" + bad]}}, f)
        root = tk.Tk()
        self.addCleanup(root.destroy)
        with mock.patch.object(main.TrafficMonitor, "start"):
            app = main.App(root, path)  # the table used to fail here
        self.addCleanup(app.stop_tick)
        self.assertTrue(app.tree.exists(shown))
        app.show_page("route")
        app.show_ping()
        app.ping_window.destroy()
        # The names are replaced; no path, and so no rule, is lost.
        self.assertEqual(app.store.data["blocked"][shown],
                         ["C:/" + bad, "D:/x"])

    def test_pause_of_everything(self):
        self.app.store.data["priority"] = {"name": "b.exe", "hard": False}
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            self.app.pause_all(15)
        self.assertEqual(list(self.app.store.data["pause"]), ["a.exe"])

    def test_traffic_while_away_only(self):
        self.app.flows = {"a.exe": (1, 2)}
        self.app.home_step(1.0)
        self.assertEqual(self.app.away.seconds, 0)
        main.winnet.idle_seconds.return_value = 600.0
        self.app.home_step(1.0)
        self.app.home_step(3600.0)  # the PC slept
        self.assertEqual(self.app.away.programs, {"a.exe": [1, 2]})

    def test_new_windows_and_their_search(self):
        self.app.show_period(*outlook.parse_period("7"))
        self.app.show_away()
        self.app.show_guest("Гости")
        self.root.update()
        titles = [t for t, _ in self.app.functions()]
        for title, _ in self.app.outlook_functions():
            self.assertEqual(titles.count(title), 1, title)


class KitTests(unittest.TestCase):
    """1.26: subnets, file hashes, two days, streaks, proxy, hosts, support
    facts and programs saved under an empty name."""

    def store(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return core.Store(os.path.join(folder.name, "s.json"))

    def test_subnet(self):
        lines = kit.subnet_lines(kit.parse_subnet("192.168.1.10/24"))
        self.assertIn("Сеть: 192.168.1.0/24", lines)
        self.assertIn("Узлы: 192.168.1.1 – 192.168.1.254", lines)
        self.assertIn("Всего узлов: 254", lines)
        for text in ("10.0.0.1 255.0.0.0", " 10.0.0.1 / 8 "):
            self.assertEqual(str(kit.parse_subnet(text)), "10.0.0.1/8", text)
        self.assertIn("Всего узлов: 2", kit.subnet_lines(
            kit.parse_subnet("10.0.0.0/31")))
        self.assertIn("CGNAT", kit.subnet_lines(
            kit.parse_subnet("100.70.1.1/10"))[-1])
        self.assertIsNotNone(kit.parse_subnet("fe80::1/64"))
        for bad in (None, "", "10.0.0.1", "10.0.0.300/24", "a/b", "1/2/3"):
            self.assertIsNone(kit.parse_subnet(bad), bad)

    def test_file_hash(self):
        value = "ab" * 32
        copied = f"{value.upper()}  Setup.exe\n{'cd' * 32}  other.zip\n"
        self.assertIn("✓", kit.hash_lines("a", value, copied)[-1])
        self.assertIn("✗", kit.hash_lines("a", "ef" * 32, copied)[-1])
        self.assertIn("не с чем", kit.hash_lines("a", value, "ab" * 40)[-1])

    def test_two_days(self):
        day = "2026-07-10"
        self.assertEqual(kit.parse_two_days("вчера сегодня", day),
                         ("2026-07-09", "2026-07-10"))
        self.assertEqual(kit.parse_two_days("05.07 и 01.07", day),
                         ("2026-07-01", "2026-07-05"))
        for bad in ("", "вчера", "1 2", "сегодня сегодня", "01.07-02.07 вчера"):
            self.assertIsNone(kit.parse_two_days(bad, day), bad)
        store = self.store()
        store.add("a.exe", 0, 1000, day="2026-07-01")
        store.add("b.exe", 0, 500, day="2026-07-01")
        store.add("a.exe", 0, 5000, day="2026-07-05")
        text = "\n".join(kit.compare_lines(store, "2026-07-01", "2026-07-05"))
        self.assertIn("(+233%)", text)
        self.assertLess(text.index("a.exe"), text.index("b.exe"))
        self.assertEqual(len(kit.compare_lines(store, "2026-07-02",
                                               "2026-07-03")), 1)

    def test_streak(self):
        store = self.store()
        self.assertIn("Пока нет", kit.streak_lines(store, "2026-07-10")[0])
        for number, mb in enumerate((1, 1, 9, 1, 1, 1), 1):
            store.add("a.exe", 0, mb * 1024 * 1024, day=f"2026-07-0{number}")
        store.set_total_limit(2)
        lines = kit.streak_lines(store, "2026-07-10")
        self.assertIn("Дней подряд в пределах: 3", lines)
        self.assertIn("Лучшая серия: 3", lines)
        self.assertIn("Всего в пределах: 5 из 6", lines)

    def test_proxy(self):
        self.assertEqual(kit.proxy_address("http://u:secret@host:3128"),
                         ("host", 3128))
        self.assertEqual(kit.proxy_address("host"), ("host", 80))
        self.assertIsNone(kit.proxy_address("http://[::1"))
        self.assertIsNone(kit.proxy_address("host:99999"))
        self.assertIn("не задан", kit.proxy_lines({"no": "x"}, "", None)[0])
        asked = []
        lines = kit.proxy_lines(
            {"http": "u:secret@h:1", "https": "h:1"}, "",
            lambda *where: asked.append(where) or False)
        self.assertEqual(asked, [("h", 1)])
        self.assertNotIn("secret", "".join(lines))
        self.assertIn("НЕ отвечает", lines[0])

    def test_hosts(self):
        text = ("# 1.2.3.4 comment\n127.0.0.1 localhost\n::1 localhost\n"
                "0.0.0.0 ads.example\n10.1.1.1 bank.example other # x\n"
                "broken line\n")
        self.assertEqual(kit.hosts_entries(text), (
            ["ads.example"], [("bank.example", "10.1.1.1"),
                              ("other", "10.1.1.1")]))
        self.assertIn("✓", kit.hosts_lines("127.0.0.1 localhost")[0])
        path = self.store().path
        self.assertEqual(kit.read_hosts(path), "")
        with open(path, "w", encoding="utf-16") as f:
            f.write("0.0.0.0 ads.example")
        self.assertEqual(kit.hosts_entries(kit.read_hosts(path))[0],
                         ["ads.example"])

    def test_support_facts(self):
        now = 1_800_000_000
        data = {"outages": [[1, 2], [now - 600, now - 300]],
                "speed_tests": [[now, 50.0, "S"]]}
        text = "\n".join(kit.support_lines(
            data, "Windows", None, None, None, None, now))
        self.assertIn("узнать не удалось", text)
        self.assertIn("Обрывы за 7 дней: 1", text)
        self.assertIn("50.0 Мбит/с", text)
        self.assertNotIn("Прокси", text)

    def test_empty_name_does_not_reach_the_window(self):
        state = core.showable({
            "days": {"2026-01-01": {"": [1, 2]}}, "blocked": {"": ["C:\\x"]},
            "priority": {"name": "", "hard": True}})
        self.assertEqual(list(state["days"]["2026-01-01"]), [core.NAMELESS])
        self.assertEqual(state["blocked"], {core.NAMELESS: ["C:\\x"]})
        self.assertEqual(state["priority"]["name"], core.NAMELESS)


class KitWindowTests(unittest.TestCase):
    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def test_table_updates_with_an_empty_name_in_the_file(self):
        store = core.Store(self.state)
        store.add("", 10, 10)
        store.save()
        app = self.open()
        app.refresh()
        self.assertTrue(app.tree.exists(core.NAMELESS))

    def test_new_functions_are_found_and_open(self):
        titles = [title for title, _ in self.app.functions()]
        for title, _ in self.app.kit_functions():
            self.assertIn(title, titles)
        self.app.store.add("a.exe", 1, 1, day="2026-01-01")
        self.app.show_streak()
        self.app.show_streak()  # replaces the window, does not add one
        with mock.patch.object(kit_ui.simpledialog, "askstring",
                               return_value="10.0.0.1/8"):
            self.app.ask_subnet()
        with mock.patch.object(kit_ui.simpledialog, "askstring",
                               return_value="вчера сегодня"):
            self.app.ask_compare()
        with mock.patch.object(kit_ui.kit, "read_hosts", return_value=""):
            self.app.show_hosts()
        self.assertEqual(len(self.app.kit_windows), 4)
        self.assertTrue(all(w.winfo_exists()
                            for w in self.app.kit_windows.values()))


class BonusTests(unittest.TestCase):
    def store(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return core.Store(os.path.join(folder.name, "state.json"))

    def test_who_uses_up_the_plan(self):
        store = self.store()
        self.assertIn("ещё не записано",
                      bonus.eaters_lines(store, "2026-07-10")[0])
        store.set_month_limit(100, 1)
        for day in range(1, 6):
            store.add("big.exe", 0, 30 * 1024 * 1024, day=f"2026-07-0{day}")
        store.add("small.exe", 0, 1024, day="2026-07-05")
        text = "\n".join(bonus.eaters_lines(store, "2026-07-05"))
        self.assertIn("150% лимита", text)
        self.assertIn("→", text)
        self.assertLess(text.index("big.exe"), text.index("small.exe"))

    def test_who_sends_the_most(self):
        store = self.store()
        mb = 1024 * 1024
        store.add("cloud.exe", 50 * mb, mb, day="2026-07-10")
        store.add("web.exe", 20 * mb, 500 * mb, day="2026-07-09")
        store.add("quiet.exe", mb, mb, day="2026-07-10")
        store.add("old.exe", 90 * mb, 0, day="2026-07-01")
        lines = bonus.upload_lines(store, "2026-07-10")
        self.assertTrue(any(l.startswith("⚠") and "cloud.exe" in l
                            for l in lines))
        self.assertTrue(any(l.startswith(" ") and "web.exe" in l
                            for l in lines))
        self.assertNotIn("quiet.exe", "".join(lines))
        self.assertNotIn("old.exe", "".join(lines))

    def test_weekends_against_working_days(self):
        store = self.store()
        store.add("a.exe", 0, 1024, day="2026-07-10")  # Friday
        self.assertIn("Нужны", bonus.weekend_lines(store, "2026-07-13")[0])
        store.add("a.exe", 0, 3072, day="2026-07-11")  # Saturday
        self.assertIn("Выходные к будням: +200%",
                      bonus.weekend_lines(store, "2026-07-13"))

    def test_speed_converter(self):
        self.assertEqual(bonus.parse_speed("100"), 12_500_000)
        self.assertEqual(bonus.parse_speed("100 Мбит/с"), 12_500_000)
        self.assertEqual(bonus.parse_speed("1 Gbit/s"), 125_000_000)
        self.assertEqual(bonus.parse_speed("12,5 МБ/с"), 12.5 * 1024 ** 2)
        for bad in ("", None, "0", "-1", "abc", "5 б", "1e9", "99999999999"):
            self.assertIsNone(bonus.parse_speed(bad), bad)
        self.assertIn("1 ГБ скачается за 1 мин 26 с",
                      bonus.speed_lines(12_500_000))

    def test_stability_finds_the_weak_part(self):
        def verdict(router, internet):
            return bonus.stability_lines(router, internet)[-1]

        steady = [5] * 50
        lost = [5] * 40 + [None] * 10
        self.assertIn("✓", verdict(steady, steady))
        self.assertIn("до роутера", verdict(lost, lost))
        self.assertIn("провайдера", verdict(steady, lost))
        self.assertIn("перезагрузите", verdict(steady, [None] * 50))
        self.assertIn("кабель", verdict([None], [None]))
        self.assertIn("на ping не отвечает", verdict([None] * 50, lost))
        self.assertIn("скачет", verdict([1, 90] * 25, steady))
        self.assertIn("канал", verdict(steady, [10, 90] * 25))


class BonusWindowTests(unittest.TestCase):
    setUp = Version19Tests.setUp
    open = Version19Tests.open
    destroy = Version19Tests.destroy

    def test_functions_are_found_and_open(self):
        titles = [title for title, _ in self.app.functions()]
        for title, _ in self.app.bonus_functions():
            self.assertIn(title, titles)
        self.app.show_eaters()
        self.app.show_uploaders()
        self.app.show_weekend()
        with mock.patch.object(bonus_ui.simpledialog, "askstring",
                               return_value="100"):
            self.app.ask_converter()
        self.app.show_qr("https://example.com")
        self.assertTrue(self.app.qr_window.winfo_exists())
        with mock.patch.object(bonus_ui.messagebox, "showerror") as error:
            self.app.show_qr("x" * 1000)
        error.assert_called_once()

    def test_stability_measurement(self):
        adapters = [{"ip": "192.168.0.2", "gateway": "192.168.0.1",
                     "total": 1}]
        with mock.patch.object(main.winnet, "adapters",
                               return_value=adapters), \
                mock.patch.object(main.winnet, "ping", return_value=7):
            found = bonus_ui.measure_stability(3, 0)
        self.assertEqual(found, ([7, 7, 7], [7, 7, 7]))
        with mock.patch.object(main.winnet, "adapters", return_value=[]):
            self.assertRaises(OSError, bonus_ui.measure_stability, 1, 0)

    def test_all_done_waits_for_a_paused_download(self):
        self.app.monitor.alive = lambda: True
        self.app.wait_all_done("off")
        self.app.flows = {"a.exe": (0, 500 * 1024)}
        for _ in range(10):
            self.app.all_done_step(1.0)
        self.app.store.data["pause"] = {"a.exe": 2 ** 32}
        self.app.flows = {}
        for _ in range(60):
            self.app.all_done_step(1.0)
        self.assertIsNotNone(self.app.all_done)
        self.assertIsNone(self.app.power)
        self.app.store.data["pause"] = {}
        for _ in range(60):
            self.app.all_done_step(1.0)
        self.assertIsNone(self.app.all_done)
        self.assertEqual(self.app.power[0], "off")

    def test_lifting_pauses_ends_the_focus(self):
        for action in (self.app.lift_pauses, self.app.unblock_all):
            self.app.store.data["focus"] = {"until": 2 ** 32, "paused": {}}
            self.app.store.data["blocked"] = {"a.exe": [self.program]}
            self.app.store.data["pause"] = {"a.exe": 2 ** 32}
            with mock.patch.object(main.messagebox, "askyesno",
                                   return_value=True):
                action()
            self.assertNotIn("focus", self.app.store.data)
        self.app.store.data["focus"] = {"until": 2 ** 32, "paused": {}}
        with mock.patch.object(main.messagebox, "showinfo") as info:
            self.app.lift_pauses()
        info.assert_not_called()
        self.assertNotIn("focus", self.app.store.data)


class AdviceTests(unittest.TestCase):
    """1.28: advice from the recorded data and read-only checks."""

    def test_non_ascii_qr_says_that_it_is_utf8(self):
        self.assertTrue(qr._header("пароль".encode(), 3).startswith(
            qr.UTF8_MARK + "0100"))
        self.assertTrue(qr._header(b"password", 3).startswith("0100"))
        for level in ("M", "L"):
            for version in range(1, 11):
                size = qr.capacity(version, level, False)
                self.assertLessEqual(
                    len(qr._header(b"\xff" * size, version)) + 8 * size,
                    (qr.TOTAL[version - 1] - qr.BLOCKS[level][version - 1][0]
                     * qr.BLOCKS[level][version - 1][1]) * 8)

    def test_enough_speed(self):
        text = "\n".join(advice.enough_lines(10, None, 80))
        self.assertIn("✓ Видео Full HD", text)
        self.assertIn("✗ Видео 4K", text)
        self.assertIn("? Видеозвонок вдвоём", text)
        self.assertIn("✗ Онлайн-игры: нужно пинг до 60 мс", text)
        self.assertIn("на 4 потока", "\n".join(advice.enough_lines(100, 50, 5)))
        self.assertIn("на 12 потоков",
                      "\n".join(advice.enough_lines(300, 50, 5)))

    def test_times_of_day(self):
        def at(hour):
            return int(time.mktime((2026, 5, 4, hour, 0, 0, 0, 0, -1)))

        tests = [[at(h), mbit, "s"] for h, mbit in
                 ((3, 100), (4, 100), (20, 40), (21, 60))]
        text = "\n".join(advice.times_lines(tests, [[at(20), at(20) + 600]]))
        self.assertIn("Медленнее всего — вечер 18–24: на 50%", text)
        self.assertIn("обрывов: 1, 10 мин", text)
        self.assertIn("хотя бы по два", "\n".join(
            advice.times_lines(tests[:3], [])))
        self.assertIn("не из чего", advice.times_lines([], [])[0])

    def test_savings(self):
        with tempfile.TemporaryDirectory() as folder:
            store = core.Store(os.path.join(folder, "s.json"))
            self.assertIn("не записано",
                          advice.savings_lines(store, "2026-05-10")[0])
            gb = 1024 ** 3
            store.add("onedrive.exe", 0, gb, "2026-05-10")
            store.add("chrome.exe", 0, 3 * gb, "2026-05-10")
            store.add("qbittorrent.exe", 0, gb, "2026-05-01")  # too old
            store.data["price"] = 10
            text = "\n".join(advice.savings_lines(store, "2026-05-10"))
            self.assertIn("25% (≈ 300,00", text)
            self.assertIn("• onedrive.exe", text)
            self.assertNotIn("qbittorrent", text)
            self.assertNotIn("• chrome.exe", text)

    def test_sign_in_page(self):
        answers = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                status, body = answers.pop(0)
                self.send_response(status)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        for status, body, expected in (
                (200, advice.PORTAL_ANSWER, "open"),
                (200, b"<html>sign in", "portal"), (302, b"", "portal"),
                (503, b"", "offline")):
            answers.append((status, body))
            self.assertEqual(advice.portal_state(
                "127.0.0.1", server.server_port), expected)

    def test_clock_answer(self):
        server = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(server.close)
        server.bind(("127.0.0.1", 0))
        server.settimeout(5)

        def serve(echo):
            data, address = server.recvfrom(100)
            stamp = struct.pack(
                "!II", int(time.time() + 100) + advice.NTP_EPOCH, 0)
            mark = data[40:48] if echo else bytes(8)
            server.sendto(bytes((0x24, 2)) + bytes(22) + mark + stamp + stamp,
                          address)

        for echo in (True, False):
            thread = threading.Thread(target=serve, args=(echo,))
            thread.start()
            ask = lambda: advice.clock_offset(
                ("127.0.0.1",), server.getsockname()[1], 1)
            if echo:
                self.assertAlmostEqual(ask()[0], 100, delta=2)
            else:  # not an answer to our question
                self.assertRaises(OSError, ask)
            thread.join()
        self.assertIn("отстают на 100 с", advice.clock_lines(100, "x")[0])
        self.assertIn("спешат на 3 мин", advice.clock_lines(-180, "x")[0])

    def test_address_translation(self):
        def text(own, *hops):
            return "\n".join(advice.nat_lines(own, list(hops)))

        self.assertIn("NAT нет", text("8.8.4.4"))
        self.assertIn("CGNAT", text("192.168.1.2", "192.168.1.1", "100.64.0.1"))
        self.assertIn("двойной NAT",
                      text("192.168.1.2", "192.168.1.1", "10.0.0.1"))
        self.assertIn("не видно",
                      text("192.168.1.2", "192.168.1.1", "5.6.7.8", "10.0.0.1"))
        self.assertIn("нельзя", text("192.168.1.2", "192.168.1.1", None))


class Version29Tests(unittest.TestCase):
    """Regions, trips, suggested limits, history from CSV and a file to a
    phone."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = folder.name
        self.store = core.Store(os.path.join(folder.name, "s.json"))

    def test_regions_are_sorted_and_silent_ones_listed(self):
        asked = []

        def probe(host):
            asked.append(host)
            return None if "us-" in host else (20 if "north" in host else 90)

        found = voyage.region_delays(
            probe, (("A", "eu-central-1"), ("B", "eu-north-1"),
                    ("C", "us-east-1")), tries=3)
        self.assertEqual(found, [("A", 90), ("B", 20), ("C", None)])
        self.assertEqual(sum("us-" in host for host in asked), 1)
        lines = voyage.region_lines(found)
        self.assertIn("B — 20 мс", lines[0])
        self.assertTrue(any("C — не ответил" in line for line in lines))
        self.assertEqual(len(voyage.region_lines([("A", None)])), 1)

    def test_trip(self):
        self.assertEqual(voyage.parse_hours("1 0,5")[:3], [1.0, 0.5, 0.0])
        for text in ("", "a", "-1", "25", "20 20", "0 0", "nan", "1 " * 8):
            self.assertIsNone(voyage.parse_hours(text), text)
        lines = voyage.trip_lines(10, voyage.parse_hours("0 1"))
        self.assertTrue(any("пакет от 2 ГБ" in line for line in lines))

    def test_suggested_limits(self):
        for day, size in ((1, 200), (2, 400), (3, 4000), (0, 9999)):
            date = f"2026-05-{10 - day:02d}"
            for name in ("a.exe", "b.exe", "svchost.exe", core.UNKNOWN):
                self.store.add(name, 0, size * 1024 * 1024, day=date)
        self.store.set_limit("b.exe", 5, False)
        self.assertEqual(voyage.suggest_limits(self.store, "2026-05-10"),
                         [("a.exe", 600, 400 * 1024 * 1024)])

    def test_history_comes_back_from_csv_once(self):
        self.store.add("=a.exe", 1, 2, day="2026-05-01")
        self.store.add("б.exe", 3, 4, day="2026-05-02")
        path = os.path.join(self.folder, "h.csv")
        self.store.export_csv(path)
        other = core.Store(os.path.join(self.folder, "o.json"))
        days, bad = voyage.read_history(path, "2026-05-03")
        self.assertEqual(bad, 0)
        self.assertEqual(voyage.merge_history(other, days), 2)
        self.assertEqual(voyage.merge_history(other, days), 0)
        self.assertEqual(other.data["days"], self.store.data["days"])
        self.assertEqual(other.data["archive"], {"2026-05": [4, 6]})

    def test_merge_keeps_the_larger_figures_and_the_newest_days(self):
        self.store.add("a.exe", 10, 1, day="2026-05-01")
        added = voyage.merge_history(
            self.store, {"2026-05-01": {"a.exe": [5, 7]},
                         "2020-01-01": {"a.exe": [1, 1]}})
        self.assertEqual(self.store.data["days"]["2026-05-01"]["a.exe"],
                         [10, 7])
        self.assertEqual(added, 2)
        many = {(datetime.date(2026, 1, 1)
                 + datetime.timedelta(days=i)).isoformat(): {"a.exe": [1, 1]}
                for i in range(100)}
        voyage.merge_history(self.store, many)
        self.store.save()  # drops what is beyond the days that are kept
        self.assertEqual(len(self.store.data["days"]), core.KEEP_DAYS)

    def test_bad_csv(self):
        path = os.path.join(self.folder, "h.csv")
        with open(path, "w", encoding="utf-8") as f:
            f.write("date;program;received_bytes;sent_bytes\n"
                    "2026-05-01;a;1;2\nbroken\n2999-01-01;a;1;2\n"
                    "2026-05-01;b;-1;2\n")
        self.assertEqual(voyage.read_history(path, "2026-05-03"),
                         ({"2026-05-01": {"a": [2, 1]}}, 3))
        for content in (b"a;b\n1;2\n", b"\xff\xfe\x00bad"):
            with open(path, "wb") as f:
                f.write(content)
            with self.assertRaises(ValueError):
                voyage.read_history(path)

    def test_home_addresses(self):
        for address in ("192.168.0.5", "10.1.2.3", "172.16.0.1"):
            self.assertTrue(voyage.home_address(address), address)
        for address in ("8.8.8.8", "127.0.0.1", "169.254.1.1", "0.0.0.0",
                        "x"):
            self.assertFalse(voyage.home_address(address), address)

    def test_one_file_is_shared_until_stopped(self):
        path = os.path.join(self.folder, "фото 1.jpg")
        with open(path, "wb") as f:
            f.write(b"picture" * 1000)
        share = voyage.FileShare(path, "127.0.0.1")
        self.addCleanup(share.stop)
        host, port = share.url[7:].split("/")[0].split(":")
        token = share.url[share.url.index("/", 7):]

        def get(address):
            client = http.client.HTTPConnection(host, int(port), timeout=5)
            self.addCleanup(client.close)
            client.request("GET", address)
            reply = client.getresponse()
            return reply.status, reply.read(), reply.headers

        status, body, headers = get(token)
        self.assertEqual((status, body), (200, b"picture" * 1000))
        self.assertIn("%D1%84", headers["Content-Disposition"])
        for address in ("/", token + "x", "/../s.json"):
            self.assertEqual(get(address)[0], 404)
        share.stop()
        share.stop()  # twice is fine
        self.assertFalse(share.open)
        with self.assertRaises(OSError):
            get(token)


class Version29WindowTests(unittest.TestCase):
    setUp, open, destroy = (Version19Tests.setUp, Version19Tests.open,
                            Version19Tests.destroy)

    def test_one_failing_step_does_not_stop_the_others(self):
        ran = []
        with mock.patch.object(self.app, "check_limits",
                               side_effect=RuntimeError("boom")), \
                mock.patch.object(self.app, "digest_step",
                                  lambda: ran.append(1)), \
                mock.patch.object(self.app, "report_error") as report:
            self.app.saved = float("-inf")
            self.app.root.after_cancel(self.app.after_id)
            self.app.tick()
        self.assertEqual(ran, [1])
        self.assertGreater(self.app.saved, 0)
        report.assert_called_once()


class GameTests(unittest.TestCase):
    def test_games_are_recognised_and_can_be_changed(self):
        data = {"game_custom": {"my.exe": "My"}, "game_excluded": {"gta5.exe": True}}
        self.assertTrue(game.is_game("cs2.exe", data))
        self.assertTrue(game.is_game("my.exe", data))
        for name in ("gta5.exe", "chrome.exe", "", None):
            self.assertFalse(game.is_game(name, data), name)

    def test_what_is_paused(self):
        data = {"auto_rules": {"bg.exe": "bg", "onedrive.exe": "keep"},
                "priority": {"name": "dropbox.exe", "hard": True}}
        opts = game.settings(data)
        names = game.pause_targets(data, "cs2.exe", opts)
        self.assertIn("bg.exe", names)
        self.assertIn("qbittorrent.exe", names)
        for name in ("onedrive.exe", "dropbox.exe", "steam.exe", "discord.exe"):
            self.assertNotIn(name, names)
        opts["pause_launchers"] = True
        names = game.pause_targets(data, "cs2.exe", opts)
        self.assertNotIn("steam.exe", names)  # the game needs it
        self.assertIn("epicgameslauncher.exe", names)
        # the launcher of an unknown game is unknown: none is closed
        self.assertNotIn("steam.exe", game.pause_targets(data, "my.exe", opts))

    def test_qos_keeps_voice_and_limits(self):
        opts = game.settings({})
        policies = dict(game.qos((("onedrive.exe", 5000),), "cs2.exe", opts))
        self.assertEqual(policies["cs2.exe"], "priority")
        self.assertEqual(policies["onedrive.exe"], 5000)
        self.assertEqual(policies["steam.exe"], "throttle")
        self.assertNotIn("discord.exe", policies)
        self.assertEqual(game.qos((), "", opts), ())

    def test_ping_statistics_spikes_and_grade(self):
        stats = game.PingStats()
        self.assertFalse(any(stats.add(30) for _ in range(20)))
        self.assertTrue(stats.add(200))
        self.assertTrue(stats.add(None))
        ping, jitter, loss = stats.session()
        self.assertGreater(ping, 30)
        self.assertAlmostEqual(loss, 100 / 22)
        self.assertEqual(stats.spikes, 2)
        self.assertEqual(game.grade(30, 2, 0), "A")
        self.assertEqual(game.grade(30, 2, 10), "F")
        self.assertEqual(game.grade(None, 0, 100), "F")
        self.assertEqual(game.culprit({"a.exe": 10 ** 6, "g.exe": 10 ** 7},
                                      {"g.exe"}), "a.exe")
        self.assertIn("a.exe", game.lag_reason({"a.exe": 3, "": 1}))
        self.assertIn("Wi-Fi", game.lag_reason({"": 4}))

    def test_server_address_of_udp_events(self):
        head = struct.pack("<II", 1, 100)
        local, public = bytes([192, 168, 0, 2]), bytes([155, 133, 1, 2])
        for pair in (local + public, public + local):
            for event in (42, 43):
                self.assertEqual(etw.remote_address(event, head + pair),
                                 "155.133.1.2")
        self.assertIsNone(etw.remote_address(10, head + public + local))  # TCP
        self.assertIsNone(etw.remote_address(42, head + local + local))
        self.assertIsNone(etw.remote_address(58, head + local))  # too short

    def test_state_keeps_and_cleans_game_data(self):
        record = game.session_record(1, 100, "cs2.exe", game.PingStats(),
                                     1, 2, {"": 1})
        good = {"game": {"name": "cs2.exe", "since": 5, "manual": False,
                         "paused": {"a.exe": 9}},
                "game_opts": {"auto": True, "break_min": 30,
                              "overlay_at": [1, 2]},
                "game_custom": {"my.exe": "My"},
                "game_excluded": {"gta5.exe": True},
                "game_sessions": [record]}
        clean = core.clean_state(good)
        for key, value in good.items():
            self.assertEqual(clean[key], value, key)
        bad = core.clean_state({"game": {"name": 1}, "game_sessions": [{}],
                                "game_opts": {"auto": 1, "x": True}})
        self.assertNotIn("game", bad)
        self.assertEqual(bad["game_sessions"], [])
        self.assertEqual(bad["game_opts"], {})

    def test_session_report_and_csv(self):
        stats = game.PingStats()
        for _ in range(20):
            stats.add(50)
        record = game.session_record(0, 3600, "cs2.exe", stats, 10 ** 8, 5, {})
        data = {}
        game.add_session(data, record)
        game.add_session(data, {**record, "seconds": 5})  # did not happen
        self.assertEqual(len(data["game_sessions"]), 1)
        later = {**record, "ping": 90.0}
        text = "\n".join(game.session_lines(later, data, data["game_sessions"]))
        self.assertIn("хуже", text)
        with tempfile.TemporaryDirectory() as folder:
            path = os.path.join(folder, "g.csv")
            game.export_csv(data, path)
            with open(path, encoding="utf-8-sig") as f:
                self.assertIn("cs2.exe;50.0", f.read())
        self.assertIn("Counter-Strike 2", "\n".join(game.history_lines(data)))


class GameWindowTests(unittest.TestCase):
    setUp, open, destroy = (Version19Tests.setUp, Version19Tests.open,
                            Version19Tests.destroy)

    def prepare(self):
        app = self.app
        app.root.after_cancel(app.after_id)
        for name in ("onedrive.exe", "qbittorrent.exe", "cs2.exe"):
            app.paths[name] = [self.program]
        self.front = "cs2.exe"
        for target, name, value in (
                (main.winnet, "foreground_name", lambda: self.front),
                (main.winnet, "get_update_limit", lambda: 0),
                (main.winnet, "set_update_limit", mock.Mock()),
                (app, "game_start_ping", lambda: None),
                (app, "offer_nla", lambda: None)):
            patch = mock.patch.object(target, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        app.store.data["game_opts"] = {"auto": True}
        return app

    def test_starts_with_the_game_and_gives_everything_back(self):
        app = self.prepare()
        app.game_step(1)
        self.assertEqual(app.game_name(), "cs2.exe")
        self.assertIn("onedrive.exe", app.store.data["blocked"])
        self.assertIn("qbittorrent.exe", app.store.data["blocked"])
        self.assertTrue(app.quiet_now())
        self.assertIn(("cs2.exe", "priority"), app.wanted_qos(None, False))
        main.winnet.set_update_limit.assert_called_with(64)
        app.store.data["game"]["since"] -= 600
        self.front = "explorer.exe"
        app.game_seen -= game.IDLE + 1
        app.game_step(1)
        self.assertFalse(app.game_active())
        self.assertEqual(app.store.data["blocked"], {})
        self.assertEqual(app.store.data["pause"], {})
        main.winnet.set_update_limit.assert_called_with(0)
        self.assertEqual(app.store.data["game_sessions"][-1]["game"], "cs2.exe")
        app.alert.assert_called_once()

    def test_sleep_of_the_pc_is_not_played_time(self):
        app = self.prepare()
        app.game_step(1)
        since = app.store.data["game"]["since"]
        app.game_step(3600)
        self.assertEqual(app.store.data["game"]["since"], since + 3600)

    def test_the_users_choice_wins(self):
        app = self.prepare()
        app.store.data["blocked"]["qbittorrent.exe"] = [self.program]
        app.game_step(1)
        app.unblock("onedrive.exe")  # opened by hand
        app.game_step(1)
        self.assertNotIn("onedrive.exe", app.store.data["blocked"])
        app.toggle_game()
        self.assertIn("qbittorrent.exe", app.store.data["blocked"])
        app.game_step(1)  # switched off by hand: not on again at once
        self.assertFalse(app.game_active())

    def test_a_switch_turned_off_lifts_its_pauses(self):
        app = self.prepare()
        app.game_step(1)
        app.set_game_option("pause_background", False)
        self.assertEqual(app.store.data["blocked"], {})
        app.set_game_option("pause_background", True)
        self.assertIn("onedrive.exe", app.store.data["blocked"])

    def test_exit_and_crash_leave_nothing_paused(self):
        app = self.prepare()
        app.game_step(1)
        app.game_live = False  # as after a crash: only the file remains
        app.game_step(1)  # ends the old one, starts a new one
        self.assertTrue(app.game_live)
        app.game_step(1)
        app.monitor = mock.Mock()
        app.monitor.drain.return_value = {}
        with mock.patch.object(main.messagebox, "askyesnocancel") as ask, \
                mock.patch.object(app.root, "destroy"):
            app.close()
        ask.assert_not_called()  # the pauses of the game are not a question
        self.assertEqual(app.store.data["blocked"], {})
        self.assertNotIn("game", app.store.data)

    def test_only_this_program_takes_over_a_game_pause(self):
        app = self.prepare()
        app.game_step(1)
        self.assertTrue(app.can_solo("onedrive.exe"))
        app.start_solo("onedrive.exe", 60)
        self.assertNotIn("onedrive.exe", app.store.data["blocked"])

    def test_lag_names_the_program(self):
        app = self.prepare()
        app.game_step(1)
        app.game_ping_stop = stop = threading.Event()
        for _ in range(15):
            app.game_ping(stop, 30, "")
        app.speed = {"chrome.exe": 10 ** 6}
        app.game_ping(stop, 400, "")
        self.assertEqual(app.game_culprits["chrome.exe"], 1)
        app.game_ping(threading.Event(), 400, "")  # a late answer of an old run
        self.assertEqual(app.game_stats.spikes, 1)

    def test_page_manual_mode_timer_and_night(self):
        app = self.prepare()
        app.show_page("games")
        app.toggle_game()
        app.game_step(1)
        self.assertIn("Counter-Strike", app.game_widgets["status"].cget("text"))
        app.toggle_theme()
        app.game_step(1)
        self.assertTrue(app.overlay.winfo_exists())
        app.set_game_option("overlay", False)
        self.assertIsNone(app.overlay)
        app.set_sleep_timer(1, "sleep")
        app.sleep_timer = (0, "sleep")
        app.sleep_step()
        self.assertEqual(app.power, ["sleep", None])
        self.assertEqual(app.power_reason[1], "по таймеру")
        app.cancel_power()
        self.assertEqual(app.power_reason[1], "после загрузки")
        app.paths["steam.exe"] = [self.program]
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            app.night_launchers()
            self.assertEqual(app.store.data["schedules"]["steam.exe"],
                             game.NIGHT)
            app.night_launchers()
        self.assertEqual(app.store.data["schedules"], {})

    def test_month_card_over_the_limit(self):
        app = self.app
        app.store.set_month_limit(1, 1)
        app.store.add("a.exe", 10 ** 7, 0)
        self.assertNotIn("до 0", app.allowance_line())
        self.assertIn("исчерпан", app.allowance_line())


class Version131Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "s.json")
        self.store = core.Store(self.path)

    def test_lag_after_half_a_minute_without_answers(self):
        stats = game.PingStats()
        for ms in [20] * 15 + [None] * game.BASE:
            stats.add(ms)
        self.assertFalse(stats.add(20))  # raised TypeError before 1.31
        self.assertFalse(stats.add(25))

    def test_correction_of_the_operator(self):
        for day in ("2026-03-01", "2026-03-02", "2026-03-03", "2026-03-04"):
            self.store.add("a.exe", 0, 100 * 1024 ** 2, day=day)
        self.store.set_month_limit(10000, 1)
        day = "2026-03-04"
        self.store.set_remaining(6000 * 1024 ** 2, day)
        self.assertEqual(self.store.month_used(day), 4000 * 1024 ** 2)
        self.assertEqual(self.store.month_recorded(day), 400 * 1024 ** 2)
        # New traffic is added on top, the pace stays that of this computer.
        self.store.add("a.exe", 0, 1024 ** 2, day=day)
        self.assertEqual(self.store.month_used(day), 4001 * 1024 ** 2)
        total = self.store.forecast(day)["total"]
        self.assertLess(total, (4001 + 101 * 28) * 1024 ** 2)
        self.assertEqual(tariff.period(self.store, day)["used"],
                         4001 * 1024 ** 2)
        # It is saved, and it does not reach the next billing month.
        self.store.save()
        again = core.Store(self.path)
        self.assertIsNone(again.damaged_copy)
        self.assertEqual(again.month_used(day), 4001 * 1024 ** 2)
        self.assertEqual(again.carry("2026-04-01"), 0)
        again.set_remaining(None, day)
        self.assertEqual(again.month_used(day), 401 * 1024 ** 2)

    def test_correction_without_a_limit_does_nothing(self):
        self.store.data["carry"] = {"bytes": 10 ** 9, "start": "2026-03-01"}
        self.assertEqual(self.store.month_used("2026-03-02"), 0)

    def test_new_settings_are_kept(self):
        good = {"lag_ms": 150, "away_mb": 200, "theme_auto": True,
                "carry": {"bytes": -5, "start": "2026-03-01"}}
        self.assertEqual({k: core.clean_state(good)[k] for k in good}, good)
        bad = {"lag_ms": 5, "away_mb": "1", "carry": {"bytes": "1"}}
        self.assertFalse(set(bad) & set(core.clean_state(bad)))
        saved = tools.read_backup(tools.backup_text(good))
        self.assertLessEqual({"lag_ms", "away_mb", "theme_auto"}, set(saved))

    def test_slow_connection_and_recovery(self):
        watched = guard.LagWatch()
        news = [watched.feed(ms, 100) for ms in
                (20, 500, None, 30, 400, 20, 20, 500, 20, 20, 20, 20)]
        self.assertEqual(news, [None] * 4 + ["bad"] + [None] * 6 + ["good"])

    def test_traffic_of_an_absence_is_reported_once(self):
        away = guard.Away()
        flows = {"a.exe": (0, 60), "b.exe": (0, 50)}
        self.assertIsNone(away.feed(1, flows, 100))
        self.assertEqual(away.feed(guard.AWAY_AFTER, flows, 100),
                         (110, "a.exe"))
        self.assertIsNone(away.feed(guard.AWAY_AFTER + 1, flows, 100))
        self.assertIsNone(away.feed(0, flows, 100))
        self.assertIsNotNone(away.feed(guard.AWAY_AFTER, flows, 100))

    def test_ports_of_the_router(self):
        found = guard.scan_ports("192.168.0.1", lambda _, p: p in (80, 23))
        self.assertEqual(found, [23, 80])
        text = "\n".join(guard.router_lines("192.168.0.1", found))
        self.assertIn("⚠    23", text)
        self.assertIn("•    80", text)


class Version131WindowTests(unittest.TestCase):
    setUp, open, destroy = (Version19Tests.setUp, Version19Tests.open,
                            Version19Tests.destroy)

    def prepare(self):
        app = self.app
        app.root.after_cancel(app.after_id)
        app.alert = mock.Mock()
        return app

    def test_warning_about_the_connection(self):
        app = self.prepare()
        app.set_lag(100)
        for second in range(3):
            app.lag_result(None, now=1000.0 + second * 15)
        app.alert.assert_called_once()
        for second in range(3, 8):
            app.lag_result(20, now=1000.0 + second * 15)
        self.assertEqual(app.alert.call_count, 2)
        app.set_lag(0)
        self.assertNotIn("lag_ms", app.store.data)

    def test_traffic_while_nobody_is_there(self):
        app = self.prepare()
        app.set_idle_alert(1)
        app.flows = {"a.exe": (0, 2 * 1024 ** 2)}
        with mock.patch.object(main.winnet, "idle_seconds",
                               lambda: guard.AWAY_AFTER + 1):
            app.idle_step()
            app.idle_step()
        app.alert.assert_called_once()

    def test_more_than_the_limit_cannot_be_left(self):
        app = self.prepare()
        app.store.set_month_limit(100, 1)
        self.assertIsNotNone(app.set_remaining(101))
        self.assertIsNone(app.set_remaining(40))
        self.assertEqual(app.store.month_used(), 60 * 1024 ** 2)

    def test_theme_of_windows_until_chosen_by_hand(self):
        app = self.prepare()
        with mock.patch.object(main.winnet, "apps_use_light", lambda: True):
            app.toggle_theme_auto()
            self.assertEqual(app.theme.name, "light")
            app.toggle_theme()
            app.follow_theme()
        self.assertEqual(app.theme.name, "dark")
        self.assertNotIn("theme_auto", app.store.data)

    def test_new_functions_are_found(self):
        titles = [title for title, _ in self.app.functions()]
        for title, _ in self.app.guard_functions():
            self.assertIn(title, titles)

    def test_log_takes_any_text(self):
        app = self.prepare()
        app.say("a\ud800b")
        app.toggle_theme()  # writes the whole log into the new window


class Version132Tests(Version14Tests):
    """Traffic by network, metered networks, day and all time summaries."""

    # Only the set up of the base class is wanted, not its tests again.
    def running(self):
        cloud = os.path.join(self.folder, "onedrive.exe")
        open(cloud, "w").close()
        self.app.paths["onedrive.exe"] = [cloud]
        self.app.flows = {}
        self.app.net_next = float("inf")  # no look at the real network
        for name, value in (("block", None), ("unblock", None),
                            ("is_blocked", False)):
            patch = mock.patch.object(main.winnet, name, return_value=value)
            patch.start()
            self.addCleanup(patch.stop)
        self.app.alert = mock.Mock()
        return self.app.store.data

    def test_network_name(self):
        adapters = [{"index": 3, "name": "Ethernet", "total": 50},
                    {"index": 4, "name": "Беспроводная", "total": 20}]
        links = {4: {"guid": "ab-1"}}
        wifi = {"{AB-1}": {"ssid": "Телефон"}}
        self.assertEqual(places.network_name(adapters, links, wifi), "Телефон")
        self.assertEqual(places.network_name(adapters[:1], links, wifi),
                         "Ethernet")
        self.assertIsNone(places.network_name([], links, wifi))

    def test_traffic_by_network(self):
        data = {}
        places.record(data, "дом", 1, 2, "2026-07-01")
        places.record(data, "дом", 1, 2, "2026-07-05")
        places.record(data, None, 0, 7, "2026-07-05")
        places.record(data, "дом", 0, 0, "2026-07-04")
        self.assertEqual(places.totals(data, 2, "2026-07-05"),
                         {"дом": 3, places.UNKNOWN_NET: 7})
        self.assertEqual(places.totals(data, 7, "2026-07-05")["дом"], 6)
        self.assertNotIn("2026-07-04", data["net_usage"])

    def test_new_state_survives_a_restart(self):
        state = {"net_usage": {"2026-07-05": {"a": [1, 2], "b": [1]},
                               "bad": {}},
                 "metered": {"a": 0, "b": "x"}, "metered_paused": {"c": 5},
                 "metered_warned": {"a": "2026-07-05"}}
        clean = core.clean_state(state)
        self.assertEqual(clean["net_usage"], {"2026-07-05": {"a": [1, 2]}})
        self.assertEqual(clean["metered"], {"a": 0})
        self.assertEqual(clean["metered_paused"], {"c": 5})

    def test_metered_network_pauses_and_gives_back(self):
        data = self.running()
        self.app.net_name = "телефон"
        self.app.set_metered("телефон", True)
        self.assertIn("onedrive.exe", data["blocked"])
        self.assertTrue(self.app.paused_by_metered("onedrive.exe"))
        self.app.net_name = None  # a lost signal changes nothing
        self.app.metered_step()
        self.assertIn("onedrive.exe", data["blocked"])
        self.app.net_name = "дом"
        self.app.metered_step()
        self.assertNotIn("onedrive.exe", data["blocked"])
        self.assertNotIn("metered_paused", data)

    def test_opened_by_hand_stays_open_in_a_metered_network(self):
        data = self.running()
        self.app.net_name = "телефон"
        self.app.set_metered("телефон", True)
        self.app.unblock("onedrive.exe")
        self.app.metered_step()
        data["metered_paused"]["onedrive.exe"] = 0
        self.app.metered_step()
        self.assertNotIn("onedrive.exe", data["blocked"])

    def test_pause_that_ran_out_while_off_is_made_again(self):
        data = self.running()
        self.app.net_name = "телефон"
        self.app.set_metered("телефон", True)
        old = int(time.time()) - 5
        data["pause"]["onedrive.exe"] = old
        data["metered_paused"]["onedrive.exe"] = old
        self.app.net_name = None
        self.app.check_pauses()
        self.assertNotIn("onedrive.exe", data["blocked"])
        self.app.net_name = "телефон"
        self.app.metered_step()
        self.assertIn("onedrive.exe", data["blocked"])

    def test_metered_warning_once_a_day(self):
        data = self.running()
        self.app.net_name = "телефон"
        data["metered"] = {"телефон": 1}
        self.app.background_apps = lambda: []
        places.record(data, "телефон", 0, 2 * 1024 * 1024)
        self.app.metered_warning()
        self.app.metered_warning()
        self.assertEqual(self.app.alert.call_count, 1)

    def test_parse_day(self):
        for text, date in (("вчера", "2026-01-09"), ("05.01", "2026-01-05"),
                           ("31.12", "2025-12-31"), ("2026-01-10", "2026-01-10"),
                           ("11.01.2026", None), ("30.02", None), ("x", None)):
            self.assertEqual(places.parse_day(text, "2026-01-10"), date, text)

    def test_day_and_all_time_texts(self):
        store = self.app.store
        store.add("a.exe", 10, 20, day="2026-07-05", hour=13)
        text = "\n".join(places.day_lines(store.data, "2026-07-05"))
        self.assertIn("13:00", text)
        self.assertIn("a.exe", text)
        self.assertIn("не записан",
                      "\n".join(places.day_lines(store.data, "2026-07-04")))
        text = "\n".join(places.all_time_lines(store.data, 5.0, "2026-07-05"))
        self.assertIn("07.2026", text)
        self.assertEqual(places.all_time_lines({"days": {}}),
                         ["Пока ничего не записано."])

    def test_schedule_for_a_category(self):
        data = self.running()
        self.app.paths["svchost.exe"] = [self.program]
        names = self.app.schedule_category_apps(core.CLOUD)
        self.assertEqual(names, ["onedrive.exe"])
        self.assertEqual(self.app.schedule_category(names, [60, 120]), [])
        self.assertEqual(data["schedules"], {"onedrive.exe": [60, 120]})
        self.app.schedule_category(names, None)
        self.assertEqual(data["schedules"], {})

    def test_cleared_history_forgets_the_operator_correction(self):
        store = self.app.store
        store.set_month_limit(1000, 1)
        store.add("a.exe", 0, 5_000_000)
        store.set_remaining(100 * 1024 * 1024)
        overview.clear_history(store.data)
        self.assertEqual(store.month_used(), 0)

    def test_imported_history_is_not_counted_twice(self):
        store = self.app.store
        store.set_month_limit(1000, 1)
        store.set_remaining(100 * 1024 * 1024)
        before = store.month_used()
        voyage.merge_history(store, {core.today(): {"a.exe": [0, 5_000_000]}})
        self.assertEqual(store.month_used(), before)


for _name in [n for n in vars(Version14Tests) if n.startswith("test")]:
    setattr(Version132Tests, _name, None)


class Version133Tests(unittest.TestCase):
    """The fixes of 1.33 and the tools for a laptop away from home."""

    setUp, open, destroy = (Version19Tests.setUp, Version19Tests.open,
                            Version19Tests.destroy)
    running = Version132Tests.running

    def prepare(self):
        self.app.root.after_cancel(self.app.after_id)
        self.folder = os.path.dirname(self.state)
        return self.running()

    def test_a_vpn_does_not_hide_the_phone(self):
        adapters = [{"index": 4, "name": "Wi-Fi", "total": 40},
                    {"index": 9, "name": "Подключение 2", "total": 5}]
        links = {4: {"guid": "ab-1", "card": "Intel Wireless"},
                 9: {"guid": "cd-2", "card": "TAP-Windows Adapter V9"}}
        wifi = {"ab-1": {"ssid": "Телефон"}}
        self.assertEqual(places.network_name(adapters, links, wifi), "Телефон")
        # Only the VPN has a route: it names the network.
        self.assertEqual(places.network_name(adapters[1:], links, wifi),
                         "Подключение 2")
        # The switch of Hyper-V is virtual but carries the real connection.
        self.assertFalse(places.is_vpn(
            {"index": 1, "name": "vEthernet (LAN)"},
            {1: {"card": "Hyper-V Virtual Ethernet Adapter"}}))

    def test_leap_day_without_a_year(self):
        self.assertEqual(places.parse_day("29.02", "2029-03-10"), "2028-02-29")
        self.assertIsNone(places.parse_day("30.02", "2029-03-10"))

    def test_removed_statistics_keep_the_figure_of_the_operator(self):
        store = self.app.store
        store.set_month_limit(1000, 1)
        store.add("a.exe", 0, 100 * 1024 ** 2)
        store.add("b.exe", 0, 50 * 1024 ** 2)
        store.set_remaining(600 * 1024 ** 2)
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            self.app.forget_statistics("a.exe")
        self.assertEqual(store.month_used(), 400 * 1024 ** 2)

    def test_import_after_a_correction_of_zero(self):
        store = self.app.store
        store.set_month_limit(1000, 1)
        store.add("a.exe", 0, 100 * 1024 ** 2)
        store.set_remaining(900 * 1024 ** 2)  # the operator agrees: carry 0
        voyage.merge_history(store, {core.today(): {"b.exe": [0, 1024 ** 2]}})
        self.assertEqual(store.month_used(), 100 * 1024 ** 2)

    def test_modes_pause_the_chosen_program_again_after_solo(self):
        data = self.prepare()
        self.app.net_name = "телефон"
        self.app.set_metered("телефон", True)
        self.app.start_solo("onedrive.exe", 30)
        self.assertNotIn("onedrive.exe", data["blocked"])
        self.app.metered_step()
        self.assertNotIn("onedrive.exe", data["blocked"])
        self.app.end_solo()
        self.app.metered_step()
        self.assertIn("onedrive.exe", data["blocked"])

    def test_background_waits_while_on_battery(self):
        data = self.prepare()
        self.app.on_battery = lambda: True
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            self.app.toggle_battery_saver()
        self.assertIn("onedrive.exe", data["blocked"])
        self.app.on_battery = lambda: False
        self.app.metered_step()  # the network is not even known yet
        self.app.net_name = "дом"
        self.app.metered_step()
        self.assertNotIn("onedrive.exe", data["blocked"])

    def test_switching_the_battery_mode_off_gives_the_network_back(self):
        data = self.prepare()
        self.app.on_battery = lambda: True
        with mock.patch.object(main.messagebox, "askyesno", return_value=True):
            self.app.toggle_battery_saver()
        self.app.toggle_battery_saver()
        self.assertNotIn("onedrive.exe", data["blocked"])

    def test_weak_signal_is_told_once(self):
        seen = mobile.SignalWatch()
        self.assertEqual(
            [seen.feed(q, 100.0 * n) for n, q in enumerate((20, 20, 20, 40, 20))],
            [False, True, False, False, False])
        self.assertFalse(seen.feed(80, 5000))
        self.assertFalse(seen.feed(20, 5030))
        self.assertTrue(seen.feed(20, 5060))

    def test_open_network_and_phone(self):
        data = self.prepare()
        data["open_network_alert"] = True
        wifi = {"security": "без пароля", "quality": 90}
        for _ in range(2):
            self.app.network_found("кафе", wifi, "192.168.0.1")
        self.assertEqual(self.app.alert.call_count, 1)
        for _ in range(2):
            self.app.network_found("iPhone", None, "172.20.10.1")
        self.assertEqual(self.app.alert.call_count, 2)
        self.assertEqual(data["hotspot_told"], ["iPhone"])

    def test_threshold_of_the_billing_period(self):
        data = self.prepare()
        self.app.net_name = "телефон"
        data["metered"] = {"телефон": 0}
        self.app.background_apps = lambda: []
        self.app.set_period_warning("телефон", 1)
        places.record(data, "телефон", 0, 2 * 1024 ** 2)
        self.app.metered_warning()
        self.app.metered_warning()
        self.assertEqual(self.app.alert.call_count, 1)
        self.app.show_networks()
        self.app.set_period_warning("телефон", 0)
        self.assertNotIn("телефон", data["metered_month"])

    def test_networks_as_a_table(self):
        self.assertEqual(mobile.networks_csv({}), "")
        data = {"net_usage": {"2026-07-05": {"=a;b": [1, 2]}}}
        self.assertEqual(mobile.networks_csv(data).splitlines()[1],
                         "2026-07-05;\"'=a;b\";2;1")

    def test_mini_window_and_new_settings(self):
        self.app.show_mini()
        self.app.set_mini_alpha(60)
        clean = core.clean_state({
            "mini_alpha": 60, "battery_saver": True, "metered_month": {"a": 5},
            "hotspot_told": ["a", 1]})
        self.assertEqual(clean["mini_alpha"], 60)
        self.assertEqual(clean["hotspot_told"], ["a"])
        self.assertEqual(clean["metered_month"], {"a": 5})
        self.assertNotIn("mini_alpha", core.clean_state({"mini_alpha": 5}))
        titles = [title for title, _ in self.app.functions()]
        for title, _ in self.app.mobile_functions():
            self.assertIn(title, titles)
        # The smoke test on Windows expects one answer to this.
        self.assertEqual(len(smart.search(titles, "мини-окно")), 1)


class Version134BugTests(unittest.TestCase):
    """The fixes of 1.34."""

    setUp, open, destroy = (Version19Tests.setUp, Version19Tests.open,
                            Version19Tests.destroy)

    def test_no_daily_speed_test_in_a_metered_network(self):
        app = self.app
        app.store.data["speed_daily"] = True
        app.store.data["metered"] = {"Телефон": 0}
        for name, expected in (("Телефон", 0), (None, 0), ("Дом", 1)):
            app.net_name, app.speed_next, app.busy = name, 0, False
            with mock.patch.object(app, "background") as background:
                app.speed_daily_step(now=10 ** 9)
            self.assertEqual(background.call_count, expected, name)

    def test_charger_ends_the_pauses_without_any_network(self):
        app = self.app
        app.net_name = None
        app.store.data["pause"] = {"a.exe": 10 ** 10}
        app.store.data["blocked"] = {"a.exe": ["x"]}
        app.store.data["metered_paused"] = {"a.exe": 10 ** 10}
        with mock.patch.object(main.winnet, "unblock"):
            app.metered_step()
        self.assertNotIn("a.exe", app.store.data["blocked"])


class Version134Tests(unittest.TestCase):
    """The tools of 1.34."""

    setUp, open, destroy = (Version19Tests.setUp, Version19Tests.open,
                            Version19Tests.destroy)

    def test_search_reads_yo_and_the_other_layout(self):
        titles = ["Счётчик трафика", "Лимит на день", "Мини-окно"]
        self.assertEqual(smart.search(titles, "счетчик"), [0])
        self.assertEqual(smart.search(titles, "kbvbn"), [1])
        self.assertEqual(smart.search(titles, "vbyb-jryj"), [2])
        self.assertEqual(smart.search(titles, "ффф"), [])
        self.assertEqual(smart.search(titles, ""), [0, 1, 2])

    def test_a_second_start_is_answered(self):
        folder = os.path.dirname(self.app.store.path)
        with mock.patch.object(self.app, "bring_to_front") as show:
            self.assertTrue(finishing.ask_to_show(
                folder, sleep=lambda _: self.app.show_request_step()))
        show.assert_called_once()
        self.assertFalse(finishing.ask_to_show(folder, 0.3, lambda _: None))
        self.assertFalse(os.path.exists(self.app.show_request_path()))

    def test_a_hidden_window_comes_back(self):
        self.app.show_mini()
        self.app.bring_to_front()
        self.assertIsNone(self.app.mini)
        self.assertNotEqual(self.app.root.state(), "withdrawn")

    def test_size_of_the_interface(self):
        app = self.app
        usual = app.theme.px(100)
        column = app.tree.column("down", "width")
        app.step_zoom(1)
        self.assertGreater(app.tree.column("down", "width"), column)
        self.assertEqual(app.zoom(), 115)
        self.assertGreater(app.theme.px(100), usual)
        for _ in range(9):
            app.step_zoom(1)
        self.assertEqual(app.zoom(), core.ZOOMS[-1])
        app.show_mini()
        app.step_zoom(0)
        self.assertEqual((app.zoom(), app.theme.px(100)), (100, usual))
        self.assertIsNotNone(app.mini)
        self.assertEqual(core.clean_state({"zoom": 115})["zoom"], 115)
        self.assertNotIn("zoom", core.clean_state({"zoom": 4000}))

    def test_when_the_day_limit_runs_out(self):
        now = datetime.datetime(2030, 1, 1, 12, 0)
        busy = [(1024 ** 2, 0)] * 100
        self.assertEqual(
            finishing.runs_out_at(3600 * 1024 ** 2, busy, now), "13:00")
        self.assertIsNone(finishing.runs_out_at(10 ** 15, busy, now))
        self.assertIsNone(finishing.runs_out_at(0, busy, now))
        self.assertIsNone(finishing.runs_out_at(10, busy[:5], now))
        self.assertIsNone(finishing.runs_out_at(10, [(1, 1)] * 100, now))

    def test_quick_limit_from_the_table(self):
        app = self.app
        with mock.patch.object(main.messagebox, "askyesno",
                               return_value=False):
            app.quick_limit("a.exe", 1024)
            self.assertEqual(app.store.data["limits"]["a.exe"],
                             {"mb": 1024, "block": False})
            app.quick_limit("a.exe", 0)
        self.assertNotIn("a.exe", app.store.data["limits"])

    def test_alerts_without_sound(self):
        app = self.app
        app.alert = types.MethodType(main.App.alert, app)
        app.toggle_setting("silent_alerts", "Уведомления без звука")
        with mock.patch.object(app.root, "bell") as bell:
            app.alert("a", "b")
        bell.assert_not_called()

    def test_news_after_an_update_only(self):
        app = self.app
        with mock.patch.object(app, "show_news") as news:
            app.announce_version()  # a fresh installation
            app.announce_version()
            news.assert_not_called()
            app.store.data["seen_version"] = "1.33.0"
            app.announce_version()
            news.assert_called_once()
        app.show_news()
        self.assertTrue(app.news_window.winfo_exists())

    def test_minimized_window_becomes_the_mini_one(self):
        app = self.app
        app.store.data["mini_on_minimize"] = True
        with mock.patch.object(app.root, "state", return_value="iconic"):
            app.mini_if_minimized()
        self.assertIsNotNone(app.mini)


class Version135Tests(unittest.TestCase):
    """The overview tools and the wrapping rows of 1.35."""

    setUp, open, destroy = (Version19Tests.setUp, Version19Tests.open,
                            Version19Tests.destroy)

    def test_catalog_of_all_programs(self):
        data = {"days": {"2026-01-02": {"b.exe": [0, 10], "a.exe": [1, 1]},
                         "2026-01-05": {"a.exe": [50, 50], "z.exe": [0, 0]}}}
        rows = atlas.catalog(data)
        self.assertEqual([r["name"] for r in rows], ["a.exe", "b.exe"])
        self.assertEqual(rows[0], {
            "name": "a.exe", "first": "2026-01-02", "last": "2026-01-05",
            "days": 2, "total": 102, "average": 51})
        rows[0]["name"] = "=cmd"
        self.assertIn("'=cmd;2026-01-02", atlas.catalog_csv(rows))

    def test_unusual_days_leave_today_out(self):
        mb = 1024 ** 2
        days = {f"2026-01-{n:02d}": {"a.exe": [0, 100 * mb]}
                for n in range(1, 8)}
        days["2026-01-08"] = {"big.exe": [0, 900 * mb]}
        days["2026-01-09"] = {"big.exe": [0, 9000 * mb]}
        usual, found = atlas.unusual_days({"days": days}, "2026-01-09")
        self.assertEqual(usual, 100 * mb)
        self.assertEqual(found, [("2026-01-08", 900 * mb,
                                  [("big.exe", 900 * mb)])])
        self.assertIsNone(atlas.unusual_days({"days": days}, "2026-01-05"))

    def test_night_over_midnight(self):
        hours = [1] * 24
        data = {"hours": {"2026-01-02": hours, "2025-01-01": hours}}
        self.assertEqual(atlas.night_usage(data, 23, 7, "2026-01-03"),
                         [("2026-01-02", 8, 24)])
        self.assertEqual(atlas.night_usage(data, 0, 7, "2026-01-03"),
                         [("2026-01-02", 7, 24)])
        self.assertIn("не записан", atlas.night_lines({}, 0, 7)[-1])

    def test_size_of_a_folder_and_its_time(self):
        with tempfile.TemporaryDirectory() as folder:
            os.mkdir(os.path.join(folder, "in"))
            for name, size in (("a", 10), (os.path.join("in", "b"), 5)):
                with open(os.path.join(folder, name), "wb") as f:
                    f.write(b"x" * size)
            self.assertEqual(atlas.path_size(folder), (15, 2, True))
            self.assertFalse(atlas.path_size(folder, limit=1)[2])
            with self.assertRaises(OSError):
                atlas.path_size(os.path.join(folder, "none"))
        data = {"upload_tests": [[0, 8.0, "s"]]}
        text = "\n".join(atlas.transfer_lines(data, 600_000_000, 1))
        self.assertIn("Отправить (последний замер 8 Мбит/с): 10 мин", text)
        self.assertIn("Скачать (замера ещё не было)", text)

    def test_windows_of_the_new_tools(self):
        app = self.app
        app.store.add("a.exe", 1, 1000)
        app.store.add("b.exe", 1, 10)
        app.show_catalog()
        self.assertEqual(app.catalog_tree.get_children(), ("a.exe", "b.exe"))
        app.sort_catalog("name")
        app.sort_catalog("name")
        self.assertEqual(app.catalog_tree.get_children(), ("b.exe", "a.exe"))
        app.catalog_query.set("A.")
        self.assertEqual(app.catalog_tree.get_children(), ("a.exe",))
        app.show_unusual_days()
        for text, expected in (("22:00-06:00", (22, 6)),
                               ("22:30-06:00", (22, 6))):
            with mock.patch.object(atlas_ui.simpledialog, "askstring",
                                   return_value=text), \
                    mock.patch.object(atlas_ui.messagebox, "showerror"):
                app.ask_night()
            self.assertEqual(app.night, expected, text)
        titles = [title for title, _ in app.functions()]
        for title, _ in app.atlas_functions():
            self.assertIn(title, titles)

    def test_mini_window_has_a_menu(self):
        app = self.app
        app.show_mini()
        self.assertTrue(app.mini.bind("<Button-3>"))
        menu = app.build_mini_menu()
        menu.invoke("Развернуть")
        self.assertIsNone(app.mini)

    def test_the_chosen_opacity_holds_for_a_new_mini_window(self):
        app = self.app
        app.store.data["mini_alpha"] = 60
        with mock.patch.object(main.MiniWindow, "attributes") as attributes:
            app.show_mini()
        attributes.assert_called_with("-alpha", 0.6)

    def test_a_narrow_row_wraps(self):
        sizes = [(100, 20)], [(100, 30), (100, 30)]
        places, height = layout.arrange(*sizes, 500, 10)
        self.assertEqual(places, [(0, 5), (290, 0), (400, 0)])
        self.assertEqual(height, 30)
        places, height = layout.arrange(*sizes, 250, 10)
        self.assertEqual(places, [(0, 5), (110, 0), (0, 35)])
        self.assertEqual(height, 65)
        self.assertEqual(layout.arrange([], [], 100, 10), ([], 0))


class Version36Tests(unittest.TestCase):
    """The tools and fixes of 1.36."""

    setUp, open, destroy = (Version19Tests.setUp, Version19Tests.open,
                            Version19Tests.destroy)

    def test_billing_period_by_program(self):
        store = core.Store(os.path.join(tempfile.mkdtemp(), "s.json"))
        store.add("a.exe", 0, 100, day="2026-01-02")
        store.add("a.exe", 0, 900, day="2026-01-20")  # after the same days
        store.add("a.exe", 0, 150, day="2026-02-02")
        store.add("=b.exe", 0, 50, day="2026-02-03")
        found = beacon.period_programs(store, "2026-02-03")
        self.assertEqual((found["before_start"], found["before_end"]),
                         ("2026-01-01", "2026-01-03"))
        self.assertEqual(found["rows"],
                         [("a.exe", 150, 100), ("=b.exe", 50, 0)])
        self.assertFalse(found["complete"])
        text = "\n".join(beacon.period_lines(store, "2026-02-03"))
        self.assertIn("a.exe  (+50%)", text)
        self.assertIn("=b.exe  (новое)", text)
        self.assertIn("'=b.exe;50;0", beacon.period_csv(store, "2026-02-03"))
        self.assertIsNone(
            beacon.period_programs(store, "2026-01-02")["rows"][0][2])

    def test_will_a_download_fit(self):
        store = core.Store(os.path.join(tempfile.mkdtemp(), "s.json"))
        store.set_total_limit(100)
        store.data["week_limit"] = 10
        store.add("a.exe", 0, 20 * 1024 ** 2, day="2026-01-07")
        text = "\n".join(beacon.fit_lines(store, 50 * 1024 ** 2, "2026-01-07"))
        self.assertIn("✓ Дневной лимит: влезает, останется 30.0 МБ", text)
        self.assertIn("✗ Недельный лимит: не хватает 50.0 МБ", text)
        self.assertIn("тест скорости", text)

    def test_mark_counts_only_what_came_later(self):
        data = {"days": {}}
        now = time.mktime((2026, 1, 5, 12, 0, 0, 0, 0, -1))
        data["days"]["2026-01-05"] = {"a.exe": [10, 10]}
        mark = beacon.make_mark(data, now)
        data["days"]["2026-01-05"] = {"a.exe": [15, 30]}
        data["days"]["2026-01-06"] = {"b.exe": [1, 2]}
        self.assertEqual(beacon.since_mark(data, mark),
                         {"a.exe": [5, 20], "b.exe": [1, 2]})
        data["mark"] = mark
        overview.forget_program(data, "a.exe")
        data["days"]["2026-01-05"]["a.exe"] = [1, 1]
        self.assertEqual(beacon.since_mark(data, mark)["a.exe"], [1, 1])
        del data["days"]["2026-01-05"]  # pruned as too old
        self.assertEqual(beacon.since_mark(data, mark), {"b.exe": [1, 2]})

    def test_week_limit_warns_once_a_level(self):
        mb = 1024 ** 2
        data = {"week_limit": 100, "days": {
            "2026-01-04": {"a.exe": [0, 500 * mb]},  # Sunday of last week
            "2026-01-05": {"a.exe": [0, 85 * mb]}}}
        self.assertEqual(beacon.week_notice(data, "2026-01-05"), (80, 100))
        self.assertIsNone(beacon.week_notice(data, "2026-01-05"))
        data["days"]["2026-01-06"] = {"a.exe": [0, 20 * mb]}
        self.assertEqual(beacon.week_notice(data, "2026-01-06"), (100, 100))
        self.assertIsNone(beacon.week_notice(data, "2026-01-07"))
        self.assertIsNone(beacon.week_notice(data, "2026-01-12"))

    def test_speed_trend(self):
        data = {"speed_tests": [[0, v, "s"] for v in [100] * 6 + [50] * 5]}
        text = "\n".join(beacon.trend_lines(data))
        self.assertIn("Загрузка: стало медленнее", text)
        self.assertIn("-50%", text)
        self.assertIn("Отдача: мало замеров", text)

    def test_new_settings_survive_a_restart(self):
        app = self.app
        app.store.add("a.exe", 1, 1)
        app.set_week_limit(5000)
        with mock.patch.object(beacon_ui.messagebox, "showinfo"):
            app.set_mark()
        app.toggle_title_speed()
        app.save()
        saved = core.Store(app.store.path)
        self.assertIsNone(saved.damaged_copy)
        self.assertEqual(saved.data["week_limit"], 5000)
        self.assertEqual(saved.data["mark"]["seen"], {"a.exe": [1, 1]})
        self.assertTrue(saved.data["title_speed"])

    def test_title_shows_the_speed_and_goes_back(self):
        app = self.app
        plain = f"TrafficGuard {core.VERSION}"
        app.toggle_title_speed()
        self.assertTrue(app.root.title().startswith(plain + " — ↓ "))
        app.toggle_title_speed()
        self.assertEqual(app.root.title(), plain)

    def test_new_tools_open_and_are_found(self):
        app = self.app
        app.store.add("a.exe", 1, 1000)
        app.show_period_programs()
        app.show_speed_trend()
        with mock.patch.object(beacon_ui.simpledialog, "askstring",
                               return_value="2 ГБ"):
            app.ask_fit()
        with mock.patch.object(beacon_ui.messagebox, "showinfo"):
            app.set_mark()
        app.show_since_mark()
        titles = [title for title, _ in app.functions()]
        for title, _ in app.beacon_functions():
            self.assertIn(title, titles)

    def test_clearing_the_history_drops_the_mark(self):
        data = {"days": {"2026-01-05": {}}, "alerted": {},
                "mark": {"time": 0, "day": "2026-01-05", "seen": {}}}
        overview.clear_history(data)
        self.assertNotIn("mark", data)


class Version137Tests(unittest.TestCase):
    """The tools and fixes of 1.37."""

    setUp, open, destroy = (Version19Tests.setUp, Version19Tests.open,
                            Version19Tests.destroy)

    def store(self):
        return core.Store(os.path.join(tempfile.mkdtemp(), "s.json"))

    def test_limit_of_a_program_for_the_period(self):
        store = self.store()
        mb = 1024 ** 2
        store.data["app_period_limits"] = {"a.exe": 100}
        store.add("a.exe", 0, 500 * mb, day="2025-12-31")  # the period before
        store.add("a.exe", 0, 85 * mb, day="2026-01-02")
        self.assertEqual(compass.period_used(store, "a.exe", "2026-01-02"),
                         85 * mb)
        self.assertEqual(compass.app_notices(store, "2026-01-02"),
                         [("a.exe", 80, 100)])
        self.assertEqual(compass.app_notices(store, "2026-01-02"), [])
        store.add("a.exe", 0, 20 * mb, day="2026-01-03")
        self.assertEqual(compass.app_notices(store, "2026-01-03"),
                         [("a.exe", 100, 100)])
        self.assertEqual(compass.app_notices(store, "2026-02-03"), [])
        self.assertIn("a.exe", store.names("2026-01-09"))

    def test_every_limit_the_fullest_first(self):
        store = self.store()
        store.add("a.exe", 0, 50 * 1024 ** 2, day="2026-01-07")
        store.set_total_limit(200)
        store.set_limit("a.exe", 50, False)
        rows = compass.all_limits(store, 0, "2026-01-07")
        self.assertEqual([r[0] for r in rows], ["app_day", "day"])
        self.assertIn("превышен на", compass.limit_text(rows[0][3], rows[0][4]))

    def test_the_period_that_ended(self):
        store = self.store()
        self.assertIsNone(compass.previous_period(store, "2026-02-01"))
        store.add("a.exe", 1, 2, day="2026-01-05")
        store.add("a.exe", 100, 200, day="2026-02-01")
        found = compass.previous_period(store, "2026-02-01")
        self.assertEqual((found["start"], found["end"], found["sent"]),
                         ("2026-01-01", "2026-01-31", 1))
        self.assertFalse(found["complete"])
        self.assertFalse(compass.period_changed(store, "2026-01-31"))
        self.assertTrue(compass.period_changed(store, "2026-02-01"))
        self.assertFalse(compass.period_changed(store, "2026-02-02"))
        store.set_month_limit(0, 15)  # another first day is no news
        self.assertFalse(compass.period_changed(store, "2026-02-02"))

    def test_today_against_the_usual_day(self):
        store = self.store()
        for day in ("2026-01-01", "2026-01-02", "2026-01-03"):
            store.add("a.exe", 0, 100, day=day)
        store.add("a.exe", 0, 900, day="2026-01-04")
        store.add("new.exe", 0, 5000, day="2026-01-04")
        self.assertEqual(compass.against_usual(store, "2026-01-04"),
                         [("a.exe", 900, 100), ("new.exe", 5000, None)])

    def test_quiet_for_a_while(self):
        self.assertEqual(compass.quiet_left({"quiet_until": 160}, 100), 60)
        self.assertEqual(compass.quiet_left({"quiet_until": 99}, 100), 0)
        self.assertEqual(compass.quiet_left({"quiet_until": 10 ** 9}, 100), 0)
        self.assertEqual(
            compass.until_morning(datetime.datetime(2026, 1, 1, 23, 30)),
            datetime.datetime(2026, 1, 2, 8, 0))
        app = self.app
        app.quiet_for(60)
        self.assertTrue(app.quiet_now())
        app.quiet_for(0)
        self.assertFalse(app.quiet_now())

    def test_new_settings_are_cleaned_and_saved(self):
        clean = core.clean_state({
            "app_period_limits": {"a.exe": 5, "b.exe": 0, "c.exe": True},
            "period_seen": [0, "x"], "quiet_until": -1, "period_report": 1})
        self.assertEqual(clean["app_period_limits"], {"a.exe": 5})
        for key in ("period_seen", "quiet_until", "period_report"):
            self.assertNotIn(key, clean)
        self.assertIn("app_period_limits", tools.BACKUP_KEYS)
        self.app.set_period_limit("a.exe", 7)
        self.assertEqual(core.Store(self.state).data["app_period_limits"],
                         {"a.exe": 7})
        self.app.drop_rules("a.exe")
        self.assertEqual(self.app.store.data["app_period_limits"], {})

    def test_the_window_of_limits_is_updated_in_place(self):
        app = self.app
        app.store.set_total_limit(10)
        app.show_limits()
        row = app.limits_body.winfo_children()[0]
        app.store.add("a.exe", 0, 1024 ** 2)
        app.fill_limits()
        self.assertEqual(app.limits_body.winfo_children(), [row])
        titles = [title for title, _ in app.functions()]
        for title, _ in app.compass_functions():
            self.assertIn(title, titles)

    def test_a_low_page_scrolls(self):
        root = self.app.root
        window = tk.Toplevel(root)
        window.geometry("200x100")
        inner = layout.scrollable(window, "black")
        tk.Frame(inner, height=400, width=10).pack()
        window.update()
        inner.fit()
        self.assertEqual(inner.master.cget("scrollregion").split()[-1], "400")
        self.assertEqual(len(window.pack_slaves()), 2)  # with a scroll bar


class FakeTray:
    """The icon without Windows: keeps what the program said to it."""

    def __init__(self, menu, visible=True):
        self.menu, self.events = menu, queue.Queue()
        self.added, self.tip, self.state = visible, "", ""
        self.said, self.keys, self.stopped = [], None, False

    def update(self, tip, state):
        self.tip, self.state = tip, state

    def notify(self, title, text, silent=False):
        self.said.append((title, text, silent))
        return True

    def set_hotkeys(self, on):
        self.keys = on
        return []

    def stop(self):
        self.stopped = True


class Version38Tests(unittest.TestCase):
    """The tray, the hotkeys and the automatic daily limit of 1.38."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.object(main.TrafficMonitor, "start"),
                      mock.patch.object(main.App, "tray_factory",
                                        staticmethod(FakeTray))):
            patch.start()
            self.addCleanup(patch.stop)
        root = tk.Tk()
        self.app = main.App(root, data_path=os.path.join(folder.name, "s.json"))
        self.addCleanup(self.destroy)
        root.update()

    def destroy(self):
        try:
            self.app.stop_tick()
            self.app.stop_tray()
            self.app.root.update_idletasks()
            self.app.root.destroy()
        except tk.TclError:
            pass

    def test_level_and_pixels(self):
        self.assertEqual([tray.level(s) for s in ([], [0.5], [0.8, 0.1], [2])],
                         ["ok", "ok", "warn", "over"])
        pixels = tray.icon_pixels("over")
        self.assertEqual(len(pixels), tray.SIZE * tray.SIZE * 4)
        self.assertEqual(pixels[3], 0)  # the corner is transparent
        self.assertEqual(len(tray.clip("я" * 300, tray.TIP_LENGTH)), 127)

    def test_limit_size(self):
        self.assertEqual(
            [core.limit_size(mb) for mb in (500, 1024, 1536, 1024 ** 2)],
            ["500 МБ", "1 ГБ", "1.5 ГБ", "1024 ГБ"])

    def test_icon_tells_the_state(self):
        app = self.app
        app.store.set_total_limit(1)
        app.store.add("a.exe", 0, 2 * 1024 * 1024)
        with mock.patch.object(app.monitor, "alive", return_value=True):
            app.update_tray()
        self.assertEqual(app.tray_icon.state, "over")
        self.assertIn("Сегодня: 2.0 МБ из 1 МБ", app.tray_icon.tip)

    def test_cross_closes_unless_asked_to_hide(self):
        app = self.app
        with mock.patch.object(app, "close") as close:
            app.window_closed()
        close.assert_called_once_with()
        app.toggle_close_to_tray()
        with mock.patch.object(app, "close") as close:
            app.window_closed()
            app.bring_to_front()
            app.window_closed()
        close.assert_not_called()
        self.assertEqual(app.root.state(), "withdrawn")
        self.assertEqual(len(app.tray_icon.said), 1)  # told once only

    def test_no_icon_no_hiding(self):
        app = self.app
        app.toggle_close_to_tray()
        app.tray_icon.added = False
        with mock.patch.object(app, "close") as close:
            app.window_closed()
        close.assert_called_once_with()

    def test_switching_the_icon_off_shows_the_window(self):
        app = self.app
        app.hide_to_tray()
        icon = app.tray_icon
        app.toggle_tray_icon()
        self.assertTrue(icon.stopped)
        self.assertIsNone(app.tray_icon)
        self.assertNotEqual(app.root.state(), "withdrawn")
        app.toggle_close_to_tray()  # it needs the icon back
        self.assertIsNotNone(app.tray_icon)

    def test_alert_reaches_a_hidden_window(self):
        app = self.app
        app.alert("Раз", "видно")
        self.assertEqual(app.tray_icon.said, [])
        app.hide_to_tray()
        app.alert("Два", "спрятано")
        app.store.data["quiet"] = True
        app.alert("Три", "тихо")
        self.assertEqual([s[0] for s in app.tray_icon.said], ["Два"])

    def test_menu_and_hotkeys(self):
        app = self.app
        app.tray_action("toggle")
        self.assertEqual(app.root.state(), "withdrawn")
        app.tray_action("toggle")
        self.assertEqual(app.root.state(), "normal")
        app.tray_action("mini")
        self.assertIsNotNone(app.mini)
        app.tray_action("mini")
        self.assertIsNone(app.mini)
        app.tray_action("quiet")
        self.assertTrue(app.quiet_now())
        app.tray_action("quiet")
        self.assertFalse(app.quiet_now())
        with mock.patch.object(main.messagebox, "showinfo"):
            app.toggle_global_keys()
        self.assertTrue(app.tray_icon.keys)
        app.tray_icon.events.put("exit")
        with mock.patch.object(app, "close") as close:
            app.poll_tray()
        close.assert_called_once_with()

    def test_no_second_box_from_the_menu(self):
        app = self.app

        def close():  # the question is open: "exit" is chosen once more
            app.tray_icon.events.put("exit")
            app.poll_tray()

        app.tray_icon.events.put("exit")
        with mock.patch.object(app, "close", side_effect=close) as closed:
            app.poll_tray()
        closed.assert_called_once_with()

    def test_daily_limit_follows_the_tariff(self):
        app, data = self.app, self.app.store.data
        with mock.patch.object(main.messagebox, "showinfo") as said:
            app.toggle_auto_day_limit()  # no tariff yet
        said.assert_called_once()
        self.assertNotIn("auto_day_limit", data)
        app.store.set_month_limit(31000, 1)
        app.toggle_auto_day_limit()
        days = insight.days_left(1)
        self.assertEqual(data["total_limit"], 31000 // days)
        data["alerted"][core.TOTAL] = core.today()
        app.store.set_month_limit(62000, 1)
        app.follow_tariff()
        self.assertEqual(data["total_limit"], 62000 // days)
        self.assertEqual(data["alerted"][core.TOTAL], core.today())
        with mock.patch.object(main.simpledialog, "askstring",
                               return_value="700"):
            app.total_limit()  # typed by hand: it stays
        app.follow_tariff()
        self.assertEqual(data["total_limit"], 700)

    def test_settings_survive_loading(self):
        keys = {"tray_off": True, "close_to_tray": True,
                "minimize_to_tray": True, "global_keys": True,
                "auto_day_limit": True}
        self.assertEqual({k: core.clean_state(keys)[k] for k in keys}, keys)
        saved = tools.read_backup(tools.backup_text(keys))
        self.assertEqual({k: saved[k] for k in keys}, keys)


class Version39Tests(unittest.TestCase):
    """The fixes and the new tools of 1.39."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.object(main.TrafficMonitor, "start"),
                      mock.patch.object(main.App, "tray_factory",
                                        staticmethod(FakeTray)),
                      mock.patch.object(main.winnet, "block"),
                      mock.patch.object(main.winnet, "unblock"),
                      mock.patch.object(main.winnet, "is_blocked",
                                        return_value=True)):
            patch.start()
            self.addCleanup(patch.stop)
        root = tk.Tk()
        self.app = main.App(root, data_path=os.path.join(folder.name, "s.json"))
        self.addCleanup(self.destroy)
        self.app.stop_tick()
        for name in ("onedrive.exe", "dropbox.exe", "a.exe"):
            program = os.path.join(folder.name, name)
            open(program, "w").close()
            self.app.paths[name] = [program]
        root.update()

    def destroy(self):
        try:
            self.app.stop_tick()
            self.app.stop_tray()
            self.app.root.update_idletasks()
            self.app.root.destroy()
        except tk.TclError:
            pass

    def use(self, name, mb):
        self.app.store.add(name, 0, mb * 1024 * 1024)

    # ----- fixes --------------------------------------------------------------
    def test_speed_stays_in_the_title_through_a_tick(self):
        app = self.app
        app.toggle_title_speed()
        app.beacon_step()
        app.refresh()
        self.assertIn(" — ↓ ", app.root.title())

    def test_hotkeys_do_not_bring_back_a_switched_off_icon(self):
        app = self.app
        app.store.data.update(tray_off=True, global_keys=True)
        app.stop_tray()
        app.start_tray()
        self.assertFalse(app.tray_icon.added)
        self.assertTrue(app.tray_icon.keys)
        icon = tray.TrayIcon(lambda: [], start=False, visible=False)
        icon._window = 1
        self.assertFalse(icon.notify("t", "x"))

    def test_limit_of_a_profile_is_not_overwritten_by_the_tariff(self):
        app = self.app
        app.store.set_month_limit(100_000, 1)
        app.store.set_total_limit(500)
        app.store.data["profiles"] = {"m": toolbox.make_profile(app.store.data)}
        app.store.data["auto_day_limit"] = True
        app.follow_tariff()
        self.assertNotEqual(app.store.data["total_limit"], 500)
        app.apply_profile("m")
        app.follow_tariff()
        self.assertEqual(app.store.data["total_limit"], 500)

    def test_profile_saved_with_the_automatic_limit_brings_it_back(self):
        app = self.app
        app.store.data["auto_day_limit"] = True
        app.store.data["profiles"] = {"a": core._profile(
            toolbox.make_profile(app.store.data))}
        app.store.data["auto_day_limit"] = False
        app.apply_profile("a")
        self.assertTrue(app.store.data["auto_day_limit"])

    # ----- the early warning ----------------------------------------------------
    def test_chosen_early_warning(self):
        app = self.app
        app.store.set_total_limit(100)
        self.use("a.exe", 60)
        self.assertEqual(app.store.near_limits(), [])
        app.set_warn_percent(50)
        self.assertEqual(app.store.near_limits(), [(core.TOTAL, 100)])
        self.assertEqual(tray.level([0.6], core.warn_share(app.store.data)),
                         "warn")

    # ----- categories -----------------------------------------------------------
    def test_category_limit_pauses_and_lifts(self):
        app = self.app
        self.use("onedrive.exe", 60)
        self.use("dropbox.exe", 50)
        self.use("a.exe", 500)
        app.set_category_limit(core.CLOUD, 100, True)
        self.assertEqual(sorted(app.store.data["blocked"]),
                         ["dropbox.exe", "onedrive.exe"])
        app.set_category_limit(core.CLOUD, 0, False)
        self.assertEqual(app.store.data["blocked"], {})
        self.assertEqual(app.store.data["category_paused"], {})

    def test_program_opened_by_hand_stays_open(self):
        app = self.app
        self.use("onedrive.exe", 200)
        app.set_category_limit(core.CLOUD, 100, True)
        app.unblock("onedrive.exe")
        app.category_step()
        self.assertNotIn("onedrive.exe", app.store.data["blocked"])

    def test_category_without_pause_only_warns_once(self):
        app = self.app
        self.use("onedrive.exe", 200)
        app.set_category_limit(core.CLOUD, 100, False)
        with mock.patch.object(app, "alert") as alert:
            app.stars_step()
            app.stars_step()
        alert.assert_called_once()
        self.assertEqual(app.store.data["blocked"], {})

    def test_only_this_program_overrides_the_category_pause(self):
        app = self.app
        self.use("onedrive.exe", 200)
        app.set_category_limit(core.CLOUD, 100, True)
        self.assertTrue(app.can_solo("onedrive.exe"))
        app.start_solo("onedrive.exe", 60)
        self.assertNotIn("onedrive.exe", app.store.data["blocked"])

    def test_category_is_among_all_limits(self):
        self.app.set_category_limit(core.TORRENT, 100, False)
        self.assertIn("category", [r[0] for r in self.app.limit_rows()])
        self.app.show_limits()

    # ----- favourites and the overview -----------------------------------------
    def test_favorites_in_search_and_tray(self):
        app = self.app
        title = "Обзор: всё важное на одном экране"
        self.assertTrue(app.toggle_favorite(title))
        app.show_palette()
        self.assertEqual(app.palette_list.get(0), "★ " + title)
        app.update_tray()
        self.assertIn(f"fav:{title}", [i[0] for i in app.tray_items])
        self.assertEqual(app.tray_items[-1][0], "exit")
        app.tray_action(f"fav:{title}")
        self.assertTrue(app.overview_field.winfo_exists())
        app.show_palette()
        app.star_chosen()
        self.assertEqual(app.favorites(), [])

    def test_favorites_are_limited(self):
        full = [str(n) for n in range(core.MAX_FAVORITES)]
        self.assertEqual(stars.toggle_favorite(full, "new"), (full, None))
        self.assertEqual(stars.toggle_favorite(full, "✓ 0")[1], False)

    def test_overview(self):
        app = self.app
        self.use("a.exe", 90)
        app.store.set_total_limit(100)
        app.store.set_month_limit(1000, 1)
        app.store.add_speed_test(time.time(), 50, "s")
        app.store.add_outage(time.time() - 120, time.time() - 60)
        text = "\n".join(app.overview_text())
        for part in ("Требуют внимания", "a.exe", "50 Мбит/с",
                     "Обрывов за 7 дней: 1", "Тариф:"):
            self.assertIn(part, text)

    def test_new_settings_survive_a_restart(self):
        app = self.app
        self.use("onedrive.exe", 200)
        app.set_category_limit(core.CLOUD, 100, True)
        app.set_warn_percent(70)
        app.toggle_favorite("x")
        app.stars_step()
        app.save()
        saved = core.Store(app.store.path)
        self.assertIsNone(saved.damaged_copy)
        for key in ("category_limits", "category_paused", "category_warned",
                    "warn_percent", "favorites"):
            self.assertEqual(saved.data[key], app.store.data[key])
        clean = core.clean_state({"warn_percent": 55, "category_limits": {
            "x": {"mb": -1, "pause": True}}, "favorites": [1, "a"]})
        self.assertEqual(clean.get("category_limits"), {})
        self.assertEqual(clean.get("favorites"), ["a"])
        self.assertNotIn("warn_percent", clean)


class RecentTests(unittest.TestCase):
    def test_minutes_are_summed_and_the_largest_comes_first(self):
        recent = pulse.Recent()
        recent.add({"a.exe": (1, 2)}, 0)
        recent.add({"a.exe": (3, 4), "b.exe": (0, 100)}, 70)
        self.assertEqual(recent.rows(5, 70),
                         [("b.exe", 0, 100), ("a.exe", 4, 6)])
        self.assertEqual(recent.rows(1, 70),
                         [("b.exe", 0, 100), ("a.exe", 3, 4)])
        self.assertEqual(recent.series(3, 70), [0, 3, 107])
        self.assertEqual(recent.series(3, 70, "a.exe"), [0, 3, 7])

    def test_only_an_hour_is_kept(self):
        recent = pulse.Recent()
        for minute in range(200):
            recent.add({"a.exe": (0, 1)}, minute * 60)
        self.assertEqual(len(recent.minutes), pulse.KEPT)
        recent.add({}, 1000 * 60)  # silence empties it too
        self.assertEqual(recent.rows(pulse.KEPT, 1000 * 60), [])

    def test_text_and_line(self):
        recent = pulse.Recent()
        self.assertIsNone(pulse.hour_line(recent, 0))
        recent.add({"a.exe": (0, 2048), "idle.exe": (0, 0)}, 0)
        self.assertIn("a.exe", pulse.hour_line(recent, 0))
        text = pulse.lines(recent.rows(5, 0), "5 минут")
        self.assertEqual(len(text), 3)
        self.assertNotIn("idle.exe", " ".join(text))

    def test_threshold_is_cleaned(self):
        self.assertEqual(core.clean_state({"download_mb": 300})["download_mb"],
                         300)
        for bad in (0, -1, "5", True, 10 ** 12):
            self.assertNotIn("download_mb",
                             core.clean_state({"download_mb": bad}))


class Version40WindowTests(unittest.TestCase):
    """The window of the last hour and the fixes of 1.40."""

    setUp = Version39Tests.setUp
    destroy = Version39Tests.destroy

    def test_window_lists_programs_and_copies_them(self):
        app = self.app
        app.flows = {"a.exe": (1024, 5 * 1024 * 1024)}
        app.pulse_step()
        app.show_pulse()
        app.root.update()
        self.assertEqual(app.pulse_table.get_children(), ("a.exe",))
        app.pulse_table.selection_set("a.exe")
        app.root.update()
        self.assertIn("a.exe", app.pulse_title.cget("text"))
        app.copy_pulse()
        self.assertIn("a.exe", app.root.clipboard_get())
        for minutes, _ in pulse.PERIODS:
            app.set_pulse(minutes)
        app.pulse_window.destroy()
        app.pulse_step()  # a closed window is left alone

    def test_large_download_uses_the_chosen_size(self):
        app = self.app
        app.alert = mock.Mock()
        app.store.data.update(download_alert=True, download_mb=100)
        app.flows = {"a.exe": (0, 99 * 1024 * 1024)}
        app.big_download_step(now=0)
        app.alert.assert_not_called()
        app.flows = {"a.exe": (0, 2 * 1024 * 1024)}
        app.big_download_step(now=1)
        app.alert.assert_called_once()

    def test_zero_switches_the_warning_off(self):
        app = self.app
        app.ask_mb = lambda *a: 0
        app.store.data["download_alert"] = True
        app.ask_download_threshold()
        self.assertFalse(app.store.data["download_alert"])

    def test_two_windows_of_limits_do_not_disturb_each_other(self):
        app = self.app
        for back in range(1, 5):
            app.store.add("a.exe", 0, 500 * 1024 * 1024, day=(
                datetime.date.today()
                - datetime.timedelta(days=back)).isoformat())
        app.show_suggested_limits()
        app.show_limits()
        app.root.update()
        app.compass_step()
        self.assertTrue(app.suggest_window.winfo_exists())
        self.assertTrue(app.limits_window.winfo_exists())

    def test_shortcuts_with_caps_lock(self):
        for key in ("<Control-H>", "<Control-U>"):
            self.assertTrue(self.app.root.bind(key), key)


class Version141Logic(unittest.TestCase):
    DAY = "2026-12-23"  # a Wednesday

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = core.Store(os.path.join(folder.name, "s.json"))

    def add(self, name, day, mb):
        self.store.add(name, 0, mb * 1024 * 1024, day=day)

    def test_habits(self):
        for day in ("2026-12-20", "2026-12-21", "2026-12-22"):
            self.add("a.exe", day, 10)
        self.add("once.exe", "2026-12-22", 500)
        self.add("today.exe", self.DAY, 500)
        count, rows = craft.habits(self.store, self.DAY)
        self.assertEqual((count, rows), (3, [("a.exe", 3, 30 * 1024 * 1024)]))

    def test_compare(self):
        self.add("a.exe", "2026-12-22", 1)
        self.add("b.exe", self.DAY, 2)
        self.assertEqual(craft.compare(self.store, "a.exe", "b.exe", 7, self.DAY),
                         [(self.DAY, 0, 2 * 1024 * 1024),
                          ("2026-12-22", 1024 * 1024, 0)])

    def test_weekly_goal_warns_once_a_level(self):
        self.store.data["goal"] = 10
        self.add("a.exe", "2026-12-14", 1000)  # Monday of the week before
        self.add("a.exe", "2026-12-21", 800)
        self.assertEqual(craft.goal_notice(self.store, self.DAY), 80)
        self.assertIsNone(craft.goal_notice(self.store, self.DAY))
        self.add("a.exe", self.DAY, 200)
        self.assertEqual(craft.goal_notice(self.store, self.DAY), 100)
        self.assertIn("превышена", craft.goal_line(craft.week(self.store, self.DAY)))

    def test_weekly_goal_waits_for_a_whole_week(self):
        self.store.data["goal"] = 10
        self.add("a.exe", "2026-12-17", 1000)
        self.assertIsNone(craft.week(self.store, self.DAY)["target"])
        self.assertIsNone(craft.goal_notice(self.store, self.DAY))

    def test_new_settings_are_validated_and_exported(self):
        clean = core.clean_state({"goal": 200, "goal_told": [1, 2], "provider": {
            "name": "N", "phone": 5, "other": "x"}})
        self.assertNotIn("goal", clean)
        self.assertNotIn("goal_told", clean)
        self.assertEqual(clean["provider"], {"name": "N"})
        data = {"goal": 10, "provider": {"name": "N"}, "download_mb": 2048}
        self.assertEqual(tools.read_backup(tools.backup_text(data)),
                         {"limits": {}, **data})

    def test_average_of_the_last_hour_right_after_the_start(self):
        recent = pulse.Recent()
        recent.add({"a.exe": (0, 100)}, 1000.0)
        self.assertEqual(recent.seconds(60, 1009.0), 10)
        self.assertEqual(recent.seconds(5, 5000.0), 300)

    def test_removed_statistics_leave_the_last_hour(self):
        recent = pulse.Recent()
        recent.add({"a.exe": (0, 1), "b.exe": (0, 2)}, 60.0)
        recent.forget("a.exe")
        self.assertEqual(recent.rows(5, 60.0), [("b.exe", 0, 2)])
        recent.forget()
        self.assertEqual(recent.rows(5, 60.0), [])

    def test_group_limit_warns_again_after_removal(self):
        data = self.store.data
        data["category_warned"] = {core.CLOUD: ["2026-12-23", 100]}
        overview.forget_program(data, "onedrive.exe")
        self.assertEqual(data["category_warned"], {})
        data["category_warned"] = {core.GAMES: ["2026-12-23", 100]}
        overview.clear_history(data)
        self.assertNotIn("category_warned", data)


class Version141Window(Version14Tests):
    def test_countdown_of_a_shutdown_outranks_a_sleep_timer(self):
        self.app.power = ["off", None]
        self.app.sleep_timer = (0.0, "sleep")
        self.app.sleep_step()
        self.assertEqual(self.app.power[0], "off")
        self.app.power = ["sleep", None]
        self.app.request_power("off", ("Сработал таймер", "по таймеру"))
        self.assertEqual(self.app.power[0], "off")
        self.assertEqual(self.app.power_reason[1], "по таймеру")
        self.app.cancel_power()
        self.app.request_power("sleep")
        self.assertEqual(self.app.power_reason[1], "после загрузки")

    def test_new_windows(self):
        for day in range(1, 6):
            date = (datetime.date.today()
                    - datetime.timedelta(days=day)).isoformat()
            for name in ("a.exe", "b.exe"):
                self.app.store.add(name, 0, 5 * 1024 * 1024, day=date)
        self.app.show_habits()
        self.assertTrue(self.app.habits_tree.exists("a.exe"))
        self.app.show_compare()
        self.assertEqual(len(self.app.compare_lines()), 8)
        self.app.show_provider()
        self.app.provider_fields["phone"].insert(0, " 8 800 ")
        self.app.save_provider()
        self.assertEqual(self.app.store.data["provider"], {"phone": "8 800"})
        with mock.patch("craft_ui.simpledialog.askinteger", return_value=20), \
                mock.patch("craft_ui.messagebox.showinfo"):
            self.app.ask_goal()
        self.assertIn("Цель недели", "\n".join(self.app.overview_text()))

    def test_windows_pages_open(self):
        with mock.patch.object(main.winnet, "open_page") as page, \
                mock.patch.object(main.winnet, "open_tool") as tool:
            for title, action in self.app.craft_functions():
                if title.startswith("Открыть в Windows"):
                    action()
        self.assertEqual((page.call_count, tool.call_count), (4, 2))


class Version42LogicTests(unittest.TestCase):
    MB = 1024 * 1024

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.store = core.Store(os.path.join(folder.name, "s.json"))

    def test_hour_limit_warns_once_and_again_after_falling(self):
        watch_ = shine.HourWatch()
        self.assertFalse(watch_.feed(99, 100))
        self.assertTrue(watch_.feed(100, 100))
        self.assertFalse(watch_.feed(150, 100))
        self.assertFalse(watch_.feed(90, 100))   # not well below yet
        self.assertFalse(watch_.feed(100, 100))
        self.assertFalse(watch_.feed(50, 100))
        self.assertTrue(watch_.feed(101, 100))
        self.assertFalse(watch_.feed(10 ** 9, 0))

    def test_speed_has_to_stay_for_a_minute(self):
        watch_ = shine.SpeedWatch()
        fast = 2_000_000  # bytes a second: 16 Mbit/s
        for _ in range(59):
            self.assertIsNone(watch_.feed(fast, 1, 10))
        self.assertAlmostEqual(watch_.feed(fast, 1, 10), 16)
        for _ in range(300):  # quiet after a warning
            self.assertIsNone(watch_.feed(fast, 1, 10))

    def test_speed_starts_over_after_a_dip_or_sleep(self):
        watch_ = shine.SpeedWatch()
        for _ in range(59):
            watch_.feed(2_000_000, 1, 10)
        watch_.feed(0, 1, 10)
        self.assertIsNone(watch_.feed(2_000_000, 1, 10))
        for _ in range(58):
            watch_.feed(2_000_000, 1, 10)
        self.assertIsNone(watch_.feed(10 ** 10, 3600, 10))
        self.assertEqual(watch_.held, 0)

    def test_quiet_hours_may_go_over_midnight(self):
        row = [10] * 24
        row[23] = row[0] = row[1] = 0
        row[12] = 1000
        self.store.data["hours"] = {f"2026-01-0{i}": row for i in (1, 2, 3)}
        count, averages = shine.hour_averages(self.store, "2026-01-04")
        calm, busy = shine.windows(averages)
        self.assertEqual((count, calm[0]), (3, 23))
        self.assertIn(12, [(busy[0] + i) % 24 for i in range(3)])
        self.assertIn("23:00–02:00",
                      "\n".join(shine.quiet_lines(self.store, "2026-01-04")))
        self.assertIn("Нужно хотя бы",
                      shine.quiet_lines(self.store, "2026-01-02")[0])

    def test_dates_as_typed(self):
        parse = lambda text: shine.parse_day(text, "2026-03-10")
        self.assertEqual(parse(""), "2026-03-10")
        self.assertEqual(parse("Вчера"), "2026-03-09")
        self.assertEqual(parse("5.03"), "2026-03-05")
        self.assertEqual(parse("25.12"), "2025-12-25")
        self.assertEqual(parse("29.02"), "2024-02-29")
        self.assertEqual(parse("01.02.26"), "2026-02-01")
        for bad in ("11.03.2026", "31.04", "abc", "1", "1.1.1.1",
                    "1.1." + "9" * 30):
            self.assertIsNone(parse(bad), bad)

    def test_notes_are_kept_and_removed(self):
        shine.set_note(self.store.data, "2026-01-01", "  игра \n скачана ")
        self.assertEqual(shine.note_rows(self.store),
                         [("2026-01-01", None, "игра скачана")])
        shine.set_note(self.store.data, "2026-01-01", "")
        self.assertNotIn("day_notes", self.store.data)

    def test_claim_counts_only_the_month(self):
        def at(*parts):
            return int(datetime.datetime(*parts).timestamp())

        outages = [[at(2026, 3, 31, 23, 0), at(2026, 4, 1, 1, 0)],
                   [at(2026, 4, 10, 12, 0), at(2026, 4, 10, 13, 0)],
                   [at(2026, 5, 2, 0, 0), at(2026, 5, 2, 1, 0)]]
        data = {"outages": outages, "provider": {"name": "Связь"}}
        text = "\n".join(shine.claim_lines(data, 720, 0, "2026-04-20"))
        self.assertIn("Связь", text)
        self.assertIn("2 ч 0 мин", text)
        self.assertIn("2,00 ₽", text)  # 2 of 720 hours of April
        self.assertIsNone(shine.claim_lines(data, 720, 0, "2026-06-01"))
        self.assertIn("1 ч 0 мин", "\n".join(
            shine.claim_lines(data, 0, 1, "2026-04-20")))

    def test_links(self):
        self.assertEqual(shine.check_link_text("example.com/a.zip"),
                         "https://example.com/a.zip")
        self.assertEqual(shine.check_link_text("http://пример.рф/файл"),
                         "http://xn--e1afmkfd.xn--p1ai/%D1%84%D0%B0%D0%B9%D0%BB")
        for bad in ("", "a b", "file:///etc/passwd", "ftp://x.ru/a",
                    "http://", "http://x:port/", "http://[::1"):
            self.assertIsNone(shine.check_link_text(bad), bad)

    def test_size_from_a_server(self):
        class Reply:
            def __init__(self, status, headers):
                self.status, self.headers = status, headers

            def __enter__(self):
                return self

            def __exit__(self, *_):
                return False

        def opener(*replies):
            found = iter(replies)
            return lambda request, timeout: next(found)

        self.assertEqual(shine.link_size("http://x", opener(
            Reply(200, {"Content-Length": "500"}))), (500, False))
        self.assertEqual(shine.link_size("http://x", opener(
            Reply(200, {}),
            Reply(206, {"Content-Range": "bytes 0-0/900"}))), (900, False))
        with self.assertRaises(ValueError):
            shine.link_size("http://x", opener(Reply(200, {}), Reply(200, {})))

    def test_a_redirect_does_not_download_the_file(self):
        seen = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def do_HEAD(self):
                seen.append(self.command)
                if self.path == "/r":
                    self.send_response(302)
                    self.send_header("Location", "/file")
                else:
                    self.send_response(200)
                    self.send_header("Content-Length", "5000")
                self.end_headers()

            def do_GET(self):
                seen.append(self.command)
                self.send_error(500)

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        with mock.patch.dict(os.environ, {"no_proxy": "*"}):
            found = shine.link_size(
                f"http://127.0.0.1:{server.server_port}/r")
        self.assertEqual((found, seen), ((5000, False), ["HEAD", "HEAD"]))

    def test_new_settings_survive_the_file(self):
        good = {"hour_limit_mb": 500, "speed_alert_mbit": 20,
                "day_notes": {"2026-01-01": "x"}, "monthly_fee": 600.5}
        cleaned = core.clean_state(good)
        self.assertEqual({k: cleaned[k] for k in good}, good)
        saved = tools.read_backup(tools.backup_text(good))
        self.assertEqual({k: saved[k] for k in good}, good)
        bad = core.clean_state({"hour_limit_mb": -1, "speed_alert_mbit": "x",
                                "day_notes": {"x": "y"}, "monthly_fee": True})
        self.assertNotIn("hour_limit_mb", bad)
        self.assertNotIn("speed_alert_mbit", bad)
        self.assertEqual(bad["day_notes"], {})
        self.assertNotIn("monthly_fee", bad)

    def test_favorite_outlives_the_value_in_its_title(self):
        self.assertEqual(stars.key_of("Порог большой загрузки: 1 ГБ…"),
                         stars.key_of("Порог большой загрузки: 2 ГБ…"))
        self.assertEqual(
            stars.key_of("✓ Снова показывать уведомления (тихо до 10:00)"),
            "Снова показывать уведомления")

    def test_removed_statistics_may_be_warned_about_again(self):
        self.store.data.update(goal_told=["2026-01-05", 100],
                               week_warned=["2026-01-05", 100])
        overview.forget_program(self.store.data, "a.exe")
        self.assertNotIn("goal_told", self.store.data)
        self.assertNotIn("week_warned", self.store.data)


@unittest.skipUnless(os.name == "nt" or os.environ.get("DISPLAY"), "no display")
class Version42WindowTests(unittest.TestCase):
    setUp = Version39Tests.setUp
    destroy = Version39Tests.destroy
    use = Version39Tests.use

    def titles(self):
        return [w.title().split(" — ")[0]
                for w in self.app.root.winfo_children()
                if isinstance(w, tk.Toplevel)]

    def test_both_provider_windows_open_together(self):
        app = self.app
        for first, second in ((app.show_provider_report, app.show_provider),
                              (app.show_provider, app.show_provider_report)):
            first()
            second()
            self.assertIn("Мой провайдер", self.titles())
            self.assertIn("Отчёт для провайдера", self.titles())
            for window in list(app.root.winfo_children()):
                if isinstance(window, tk.Toplevel):
                    window.destroy()

    def test_long_text_in_a_card_does_not_widen_it(self):
        # It did, and at some sizes the window then froze for good: the new
        # width moved the columns, which wrapped the text again, endlessly.
        app = self.app
        card = app.cards["month"]
        app.root.update()
        before = card.winfo_reqwidth()
        card.hint.config(text="очень длинная подсказка " * 5, wraplength=0)
        app.root.update_idletasks()
        self.assertEqual(card.winfo_reqwidth(), before)

    def test_what_is_on_can_be_switched_off(self):
        app = self.app
        app.set_speed_alert(20)
        app.show_active()
        titles = [title for title, _ in app.active_found]
        title = "Предупреждать о долгой высокой скорости…"
        self.assertIn(title, titles)
        app.active_tree.selection_set(str(titles.index(title)))
        with mock.patch("shine_ui.simpledialog.askinteger", return_value=0):
            app.switch_active()
        self.assertNotIn("speed_alert_mbit", app.store.data)
        self.assertNotIn(title, [t for t, _ in app.active_found])

    def test_hour_limit_alerts_and_is_among_the_limits(self):
        app = self.app
        app.alert = mock.Mock()
        app.set_hour_limit(10)
        app.flows = {"a.exe": (0, 11 * 1024 * 1024)}
        app.pulse_step()
        app.shine_step(1)
        app.shine_step(1)
        app.alert.assert_called_once()
        self.assertIn("a.exe", app.alert.call_args[0][1])
        self.assertIn("hour", [row[0] for row in app.limit_rows()])
        app.show_limits()
        app.set_hour_limit(0)
        self.assertNotIn("hour", [row[0] for row in app.limit_rows()])

    def test_notes_window(self):
        app = self.app
        app.show_notes()
        with mock.patch("shine_ui.simpledialog.askstring",
                        side_effect=["", "гости"]):
            app.ask_note()
        self.assertEqual(app.notes_tree.get_children(), (core.today(),))
        app.copy_notes()
        self.assertIn("гости", app.root.clipboard_get())
        app.notes_tree.selection_set(core.today())
        with mock.patch("shine_ui.messagebox.askyesno", return_value=True):
            app.delete_note()
        self.assertEqual(app.notes_tree.get_children(), ())

    def test_claim_asks_for_the_fee(self):
        app = self.app
        now = int(time.time())
        app.store.add_outage(now - 120, now)
        with mock.patch("shine_ui.simpledialog.askstring",
                        return_value="600"):
            app.show_claim(0)
        self.assertEqual(app.store.data["monthly_fee"], 600)
        self.assertIn("Перерасчёт за обрывы", self.titles())


class Version43LogicTests(unittest.TestCase):
    MB = 1024 * 1024

    def run_transfer(self, tracker, seconds, received, start=1000,
                     least=None):
        done = []
        for step in range(seconds):
            flows = {"a.exe": (0, received)} if received else {}
            done += tracker.feed(flows, 1.0, start + step + 1,
                                 self.MB if least is None else least)
        return done

    def test_a_transfer_is_written_down_after_it_ends(self):
        tracker = transfer.Tracker()
        self.assertEqual(self.run_transfer(tracker, 10, self.MB), [])
        done = self.run_transfer(tracker, transfer.QUIET, 0, start=1010)
        self.assertEqual(done, [[1000, 10, "a.exe", 0, 10 * self.MB,
                                 self.MB]])
        self.assertEqual(tracker.open, {})

    def test_a_short_pause_does_not_split_a_transfer(self):
        tracker = transfer.Tracker()
        self.run_transfer(tracker, 5, self.MB)
        self.run_transfer(tracker, 8, 1000, start=1005)  # a slow moment
        self.run_transfer(tracker, 5, self.MB, start=1013)
        (record,) = tracker.flush(1)
        self.assertEqual(record[1], 18)
        self.assertEqual(record[4], 10 * self.MB + 8000)

    def test_small_transfers_and_a_log_switched_off(self):
        for least in (100 * self.MB, 0):
            tracker = transfer.Tracker()
            self.run_transfer(tracker, 5, self.MB)
            self.assertEqual(tracker.flush(least), [])

    def test_sleep_ends_a_transfer_at_its_last_second(self):
        tracker = transfer.Tracker()
        self.run_transfer(tracker, 5, self.MB)
        (record,) = tracker.feed({}, 3600.0, 9999, 1)
        self.assertEqual(record[:2], [1000, 5])

    def test_the_log_keeps_the_latest(self):
        data = {}
        transfer.keep(data, [[i, 1, "a", 0, 1, 1]
                             for i in range(transfer.KEEP + 5)])
        self.assertEqual(len(data["transfers"]), transfer.KEEP)
        self.assertEqual(data["transfers"][0][0], 5)

    def test_one_late_event_is_no_record_speed(self):
        peaks, data = transfer.Peaks(), {}
        for flows in ({}, {}, {"a.exe": (0, 9 * self.MB)}):
            peaks.feed(data, flows, 1.0, 50, day="2026-05-01")
        speed, _, name = data["peaks"]["ever"]["down"]
        self.assertEqual((speed, name), (3 * self.MB, "a.exe"))
        # The step after a sleep holds hours of traffic: not a speed.
        self.assertFalse(peaks.feed(data, {"a.exe": (0, 10 ** 12)}, 900, 60))

    def test_a_new_day_starts_its_own_record(self):
        peaks, data = transfer.Peaks(), {}
        for day, size in (("2026-05-01", 9), ("2026-05-02", 1)):
            for _ in range(transfer.PEAK_STEPS * 2):
                peaks.feed(data, {"a.exe": (0, size * self.MB)}, 1.0, 1,
                           day=day)
        self.assertEqual(data["peaks"]["day"], "2026-05-02")
        self.assertLess(data["peaks"]["today"]["down"][0], 9 * self.MB)
        self.assertEqual(data["peaks"]["ever"]["down"][0], 9 * self.MB)

    def test_forecast_of_limits(self):
        rate = transfer.Rate()
        for _ in range(20):
            rate.add({"a.exe": (0, self.MB), "b.exe": (0, self.MB)}, 1.0)
        noon = datetime.datetime(2026, 5, 1, 12)
        rows = [("app_day", "a.exe", "a", 0, 60 * self.MB),
                ("day", "", "all", 0, 60 * self.MB),
                ("month", "", "month", 0, 10 ** 15),
                ("hour", "", "hour", 0, self.MB),
                ("day", "", "over", 2, 1)]
        found = transfer.limit_forecast(rows, rate, noon)
        self.assertEqual([(r[0], r[1]) for r in found],
                         [(30, "all"), (60, "a"), (None, "month")])

    def test_rate_forgets_what_is_older_than_a_minute(self):
        rate = transfer.Rate()
        for size in [10 * self.MB] * 60 + [0] * 60:
            rate.add({"a.exe": (0, size)}, 1.0)
        self.assertEqual(rate.speed(), 0)

    def test_free_channel_needs_half_a_minute_of_silence(self):
        wait = transfer.FreeChannel()
        for _ in range(transfer.FREE_FOR - 1):
            self.assertFalse(wait.feed(0, 1.0))
        self.assertFalse(wait.feed(self.MB, 1.0))
        found = [wait.feed(0, 1.0) for _ in range(transfer.FREE_FOR)]
        self.assertEqual(found.index(True), transfer.FREE_FOR - 1)

    def test_new_settings_survive_loading_and_junk_does_not(self):
        good = [1, 2, "a.exe", 0, 5, 5]
        data = core.clean_state({
            "transfers": [good, [1, 0, "a", 0, 0, 0], "x", [1, 2, 3]],
            "transfer_mb": 0, "transfer_alert": True,
            "peaks": {"day": "2026-05-01", "today": {"down": [1, 2, "a"]},
                      "ever": {"up": [1, "x", "a"], "side": []}}})
        self.assertEqual(data["transfers"], [good])
        self.assertEqual(data["transfer_mb"], 0)
        self.assertEqual(data["peaks"]["today"], {"down": [1, 2, "a"]})
        self.assertEqual(data["peaks"]["ever"], {})
        saved = tools.read_backup(tools.backup_text(data))
        self.assertEqual(saved["transfer_mb"], 0)
        self.assertNotIn("transfers", saved)

    def test_removed_statistics_leave_the_log_and_the_records(self):
        data = {"days": {}, "transfers": [[1, 1, "a", 0, 1, 1],
                                          [2, 1, "b", 0, 1, 1]],
                "peaks": {"ever": {"down": [1, 1, "a"], "up": [1, 1, "b"]}}}
        overview.forget_program(data, "a")
        self.assertEqual([r[2] for r in data["transfers"]], ["b"])
        self.assertEqual(data["peaks"]["ever"], {"up": [1, 1, "b"]})
        overview.clear_history(data)
        self.assertNotIn("transfers", data)
        self.assertNotIn("peaks", data)

    def test_a_link_with_half_a_character_is_refused(self):
        self.assertIsNone(shine.check_link_text("example.com/\ud800"))

    def test_no_method_of_the_window_hides_another_by_accident(self):
        # 1.42 had two "edit_note": the program note stopped working.
        mine = [c for c in main.App.__mro__ if c is not object]
        seen = {}
        for cls in mine:
            for name, value in vars(cls).items():
                if callable(value) and not name.startswith("__"):
                    seen.setdefault(name, []).append(value)
        self.assertEqual(len(seen["edit_note"]), 1)
        for name, found in seen.items():
            required = [len(inspect.signature(f).parameters) for f in found]
            # The one that wins must take what callers of the others pass.
            self.assertGreaterEqual(required[0], max(required), name)


class Version43WindowTests(unittest.TestCase):
    setUp = Version39Tests.setUp
    destroy = Version39Tests.destroy
    use = Version39Tests.use

    def test_the_note_of_a_program_can_be_written_again(self):
        app = self.app
        with mock.patch.object(more.simpledialog, "askstring",
                               return_value="работа"):
            app.edit_note("a.exe")
        self.assertEqual(app.store.data["notes"], {"a.exe": "работа"})

    def test_a_note_of_a_day_is_still_edited(self):
        app = self.app
        app.save_note(core.today(), "old")
        app.show_notes()
        app.notes_tree.selection_set(core.today())
        with mock.patch.object(shine_ui.simpledialog, "askstring",
                               return_value="new"):
            app.edit_day_note()
        self.assertEqual(app.store.data["day_notes"], {core.today(): "new"})

    def test_a_download_appears_in_the_window_and_is_told(self):
        app = self.app
        app.set_transfer_size(1)
        app.toggle_transfer_alert()
        app.show_transfers()
        with mock.patch.object(app, "alert") as alert:
            for step in range(5):
                app.flows = {"1e3": (0, 2 * transfer.MB)}
                app.transfer_step(1.0, now=1000 + step)
            app.flows = {}
            for step in range(transfer.QUIET):
                app.transfer_step(1.0, now=1010 + step)
        self.assertEqual(alert.call_args[0][0], "Закончилась загрузка")
        self.assertEqual(len(app.transfers_tree.get_children()), 1)
        app.transfers_tree.selection_set("0")
        with mock.patch.object(app, "reveal") as reveal, \
                mock.patch.object(app, "raise_window"):
            app.reveal_transfer()
        reveal.assert_called_once_with("1e3")

    def test_what_still_runs_is_written_down_on_exit(self):
        app = self.app
        app.set_transfer_size(1)
        app.flows = {"a.exe": (0, 2 * transfer.MB)}
        app.transfer_step(1.0, now=1000)
        app.end_transfers()
        self.assertEqual(len(app.store.data["transfers"]), 1)

    def test_removed_statistics_do_not_come_back_from_a_running_one(self):
        app = self.app
        app.set_transfer_size(1)
        app.flows = {"a.exe": (0, 2 * transfer.MB),
                     "b.exe": (0, 2 * transfer.MB)}
        app.transfer_step(1.0, now=1000)
        with mock.patch.object(dashboard.messagebox, "askyesno",
                               return_value=True):
            app.forget_statistics("a.exe")
            self.assertEqual(list(app.tracker.open), ["b.exe"])
            app.clear_statistics()
        app.end_transfers()
        self.assertNotIn("transfers", app.store.data)

    def test_every_new_function_opens(self):
        app = self.app
        app.store.data["total_limit"] = 100
        with mock.patch.object(transfer_ui.messagebox, "showinfo"):
            for title, action in app.transfer_functions():
                action()
                app.root.update()
        self.assertTrue(app.channel_wait)
        self.assertIn("✓ Сообщить, когда канал освободится",
                      [t for t, _ in app.functions()])


class Version144Tests(unittest.TestCase):
    def store(self, state=None):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = os.path.join(folder.name, "s.json")
        if state is not None:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(state, f)
        return core.Store(path)

    def test_damaged_log_and_records_do_not_reach_the_program(self):
        for key, value in (("transfers", 1), ("peaks", "a"),
                           ("transfer_mb", "a"), ("transfer_alert", 3),
                           ("upload_day_mb", "a"), ("upload_day_told", 5)):
            store = self.store({key: value})
            self.assertNotIn(key, store.data, key)
            self.assertIsNotNone(store.damaged_copy, key)

    def test_every_cleaned_key_is_known(self):
        source = inspect.getsource(core.clean_state)
        for key in ("transfers", "transfer_mb", "transfer_alert", "peaks",
                    "upload_day_mb", "upload_day_told"):
            self.assertIn(f'"{key}"', source)
            self.assertIn(key, core.KNOWN)

    def test_cells_are_sorted_by_what_they_stand_for(self):
        def ordered(*cells, **options):
            return order.sorted_items([(c, c) for c in cells], False,
                                      today=datetime.date(2026, 1, 5),
                                      **options)

        for cells in (("900.0 МБ", "1.5 ГБ", "1.0 ТБ"),
                      ("45 с", "2 мин 3 с", "1 ч 5 мин"),
                      ("31.12 10:00", "01.01 09:00", "01.01 10:00"),
                      ("-5%", "+3%", "+27%"),
                      ("9.0 МБ/с", "80.0 Мбит/с")):
            self.assertEqual(ordered(*reversed(cells)), list(cells))
        self.assertEqual(ordered("a10", "a9", "—", names=True),
                         ["a9", "a10", "—"])
        self.assertEqual(ordered("1e3", "200", names=True), ["1e3", "200"])
        # An empty cell stays last in both directions.
        self.assertEqual(order.sorted_items(
            [(1, "—"), (2, "1 Б"), (3, "2 Б")], True), [3, 2, 1])
        self.assertIsNone(order.value_of("99.99"))
        self.assertIsNone(order.value_of("chrome.exe"))

    def test_search_typed_with_the_other_layout(self):
        texts = ["chrome.exe", "браузер"]
        self.assertEqual(order.search_variant("сркщ", texts), "chro")
        self.assertEqual(order.search_variant(",hfep", texts), "брауз")
        self.assertEqual(order.search_variant("chr", texts), "chr")
        self.assertEqual(order.search_variant("zzz", texts), "zzz")

    def test_weeks(self):
        store = self.store()
        store.add("a.exe", 0, 100, day="2026-01-01")   # Thursday
        store.add("a.exe", 50, 250, day="2026-01-06")
        rows = order.week_rows(store, day="2026-01-07")
        self.assertEqual([r["start"] for r in rows],
                         ["2026-01-05", "2025-12-29"])
        self.assertEqual(rows[0]["change"], 200)
        self.assertIsNone(rows[1]["change"])
        self.assertEqual(order.week_values(rows[0])[0], "05.01–11.01")
        self.assertIn("2026-01-05;2026-01-11;1;50;250", order.weeks_csv(rows))
        self.assertEqual(order.week_rows(self.store()), [])

    def test_upload_of_the_day_is_reported_once(self):
        data = {"upload_day_mb": 1}
        self.assertIsNone(order.upload_reached(data, order.MB - 1, "d"))
        self.assertEqual(order.upload_reached(data, order.MB, "d"), 1)
        self.assertIsNone(order.upload_reached(data, 2 * order.MB, "d"))
        self.assertEqual(order.upload_reached(data, order.MB, "e"), 1)

    def test_totals_of_the_log_and_the_corners(self):
        records = [[0, 5, "a", 1, 9, 1], [9, 5, "b", 0, 99, 1],
                   [20, 5, "a", 0, 10, 1]]
        self.assertEqual(order.transfer_summary(records),
                         [("b", 1, 99, 5), ("a", 2, 20, 10)])
        self.assertEqual(order.corner("lt", 100, 50, 800, 600), (12, 12))
        self.assertEqual(order.corner("rb", 100, 50, 800, 600), (688, 490))


class Version144WindowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = tk.Tk()
        self.addCleanup(self.root.destroy)
        for target, name in ((main.TrafficMonitor, "start"),
                             (main.App, "start_tray"),
                             (main.App, "tick")):
            patch = mock.patch.object(target, name)
            patch.start()
            self.addCleanup(patch.stop)
        self.app = main.App(self.root, os.path.join(folder.name, "s.json"))
        self.app.alert = mock.Mock()

    def records(self, *names):
        return [[1000 + i, 5, name, 0, (i + 1) * order.MB, 1]
                for i, name in enumerate(names)]

    def cells(self, table, column):
        return [table.set(item, column) for item in table.get_children()]

    def test_chosen_transfer_stays_chosen_when_a_new_one_arrives(self):
        app = self.app
        app.store.data["transfers"] = self.records("a", "b")
        app.show_transfers()
        app.transfers_tree.selection_set("1")  # "a", the older one
        app.keep_transfers(self.records("c"))
        chosen = app.transfers_tree.selection()
        self.assertEqual(app.transfers_tree.set(chosen[0], "app"), "a")

    def test_log_is_searched_and_stays_sorted(self):
        app = self.app
        app.store.data["transfers"] = self.records("bb", "aa", "cc")
        app.show_transfers()
        table = app.transfers_tree
        app.sort_table(table, "size")
        self.assertEqual(self.cells(table, "app"), ["cc", "aa", "bb"])
        app.sort_table(table, "size")
        app.keep_transfers([[2000, 5, "dd", 0, 10, 1]])
        self.assertEqual(self.cells(table, "app"), ["dd", "bb", "aa", "cc"])
        self.assertTrue(table.heading("size", "text").endswith("▲"))
        app.transfers_query.set("фф")  # "aa" with the Russian layout
        self.assertEqual(self.cells(table, "app"), ["aa"])
        table.selection_set(table.get_children()[0])
        app.reveal = mock.Mock()
        app.reveal_transfer()
        app.reveal.assert_called_once_with("aa")

    def test_weeks_window_and_upload_limit(self):
        app = self.app
        app.store.add("a.exe", 3 * order.MB, 1)
        app.show_weeks()
        self.assertEqual(len(app.weeks_tree.get_children()), 1)
        app.set_upload_day(2)
        app.upload_day_step()
        app.upload_day_step()
        app.alert.assert_called_once()
        self.assertIn("✓ Лимит отдачи за день: 2 МБ…",
                      [t for t, _ in app.functions()])
        self.assertIn("upload_day_mb", tools.backup_text(app.store.data))

    def test_every_text_window_can_be_saved(self):
        app = self.app
        app.save_text = mock.Mock()
        field = app.text_window("Отчёт", ["строка"])
        buttons = [w for frame in field.master.winfo_children()
                   for w in frame.winfo_children()
                   if str(w.cget("text")) == "Сохранить…"]
        self.assertEqual(len(buttons), 1)
        buttons[0].invoke()
        self.assertEqual(app.save_text.call_args[0][3], "строка\n")

    def test_search_of_the_table_with_the_other_layout(self):
        app = self.app
        app.store.add("chrome.exe", 1, 1)
        app.search.set("сркщ")
        self.assertEqual(app.tree.get_children(), ("chrome.exe",))


class Version145Tests(unittest.TestCase):
    def store(self, days=None):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        store = core.Store(os.path.join(folder.name, "s.json"))
        for date, apps in (days or {}).items():
            for name, size in apps.items():
                store.add(name, 0, size, day=date)
        return store

    def test_shares_group_the_small_programs(self):
        store = self.store({"2026-03-10": {f"{i}.exe": i for i in range(1, 10)},
                            "2026-03-03": {"old.exe": 1000}})
        rows = vista.shares(store, 7, day="2026-03-10")
        self.assertEqual(rows[0][:2], ("9.exe", 9))
        self.assertEqual(rows[-1][:2], (vista.OTHERS, 1 + 2 + 3))
        self.assertAlmostEqual(sum(r[2] for r in rows), 100)
        self.assertEqual(vista.shares(store, 1, day="2026-03-11"), [])
        # One program left over keeps its name.
        store = self.store({"2026-03-10": {f"{i}.exe": i for i in range(1, 8)}})
        self.assertNotIn(vista.OTHERS, [
            r[0] for r in vista.shares(store, 1, day="2026-03-10")])

    def test_days_are_found_by_their_traffic(self):
        data = self.store({"2026-03-01": {"a.exe": 5, "b.exe": 20},
                           "2026-03-02": {"a.exe": 30},
                           "2026-03-03": {"b.exe": 1}}).data
        found = vista.heavy_days(data, 25)
        self.assertEqual([(r["date"], r["top"]) for r in found],
                         [("2026-03-02", "a.exe"), ("2026-03-01", "b.exe")])
        self.assertEqual([r["date"] for r in vista.heavy_days(data, 0, "b.exe")],
                         ["2026-03-03", "2026-03-01"])
        self.assertEqual(vista.heavy_days(data, 10, "a.exe")[0]["received"], 30)
        self.assertEqual(vista.heavy_days(data, 0, "none.exe"), [])

    def test_years(self):
        store = self.store({"2025-12-31": {"a.exe": 10},
                            "2026-01-01": {"a.exe": 20},
                            "2026-02-01": {"a.exe": 40}})
        rows = vista.year_rows(store.data)
        self.assertEqual([(r["year"], r["months"], r["received"])
                          for r in rows], [("2026", 2, 60), ("2025", 1, 10)])
        self.assertEqual(vista.years_csv(rows).splitlines()[1], "2026;2;0;60")


class Version145WindowTests(unittest.TestCase):
    def setUp(self):
        Version144WindowTests.setUp(self)
        self.app.copy_text = mock.Mock()

    def test_own_traffic_is_left_out_but_not_its_namesakes(self):
        app = self.app
        name = "pythonw.exe"
        app.monitor.drain = mock.Mock(return_value={os.getpid(): (1, 100),
                                                    os.getpid() + 1: (2, 200)})
        app.name_of = lambda pid: name
        app.collect()
        self.assertEqual(app.own_flows(), {name: (2, 200)})
        app.monitor.drain.return_value = {os.getpid(): (1, 100)}
        app.collect()
        self.assertEqual(app.own_flows(), {})
        # The statistics still count everything.
        self.assertEqual(app.store.usage()[name], [4, 400])

    def test_unknown_traffic_asks_for_no_check(self):
        app = self.app
        app.store.add(core.UNKNOWN, 200 * order.MB, 1)
        app.store.add("a.exe", 200 * order.MB, 1)
        self.assertEqual(app.row(core.UNKNOWN)[2], "")
        self.assertEqual(app.row("a.exe")[2], "warn")

    def test_row_of_the_table_is_copied(self):
        app = self.app
        app.store.add("a.exe", 1, 2)
        app.refresh()
        app.copy_row()
        app.copy_text.assert_not_called()
        app.tree.selection_set("a.exe")
        app.copy_row()
        line = app.copy_text.call_args[0][0]
        self.assertTrue(line.startswith("a.exe\t"))
        self.assertNotIn("\n", line)

    def test_copies_follow_the_sorted_table(self):
        app = self.app
        app.store.data["transfers"] = [[1000, 5, "bb", 0, 10, 1],
                                       [2000, 5, "aa", 0, 30, 1],
                                       [3000, 5, "cc", 0, 20, 1]]
        app.show_transfers()
        app.sort_table(app.transfers_tree, "size")
        app.copy_transfers()
        lines = app.copy_text.call_args[0][0].splitlines()[1:]
        self.assertEqual([re.search(r"  ([a-z]{2}):", t)[1] for t in lines],
                         ["aa", "cc", "bb"])
        app.store.add("a.exe", 5, 0, day="2026-03-02")
        app.store.add("a.exe", 9, 0, day="2026-03-09")
        app.show_weeks()
        app.sort_table(app.weeks_tree, "total")
        app.sort_table(app.weeks_tree, "total")
        app.copy_weeks()
        lines = app.copy_text.call_args[0][0].splitlines()[1:]
        self.assertTrue(lines[0].startswith("02.03"))

    def test_new_windows(self):
        app = self.app
        titles = [t for t, _ in app.functions()]
        for title, _ in app.vista_functions():
            self.assertIn(title, titles)
        for show in (app.show_shares, app.show_heavy_days, app.show_years):
            show()  # empty at first
        app.store.add("a.exe", 0, 3 * 1024 * order.MB)
        app.show_shares()
        for count in (1, 7, 30):
            app.draw_shares(count)
        self.assertIn("a.exe", app.share_lines()[1])
        app.show_heavy_days()
        self.assertEqual(app.days_tree.get_children(), (core.today(),))
        app.days_least.set("5 ГБ")
        self.assertEqual(app.days_tree.get_children(), ())
        app.days_least.set("oops")
        self.assertIn("Не понял", app.days_hint.cget("text"))
        app.days_least.set("1")
        app.days_tree.selection_set(core.today())
        app.text_window = mock.Mock()
        app.open_heavy_day()
        app.text_window.assert_called_once()
        app.copy_heavy_days()
        self.assertIn("a.exe", app.copy_text.call_args[0][0])
        app.show_years()
        self.assertEqual(app.years_tree.get_children(), (core.today()[:4],))

    def test_pause_of_everything_for_an_own_time(self):
        app = self.app
        app.pause_all = mock.Mock()
        for text, expected in (("2 ч", 120), ("45", 45), (None, None),
                               ("abc", None)):
            app.pause_all.reset_mock()
            with mock.patch.object(main.simpledialog, "askstring",
                                   return_value=text), \
                    mock.patch.object(main.messagebox, "showerror"):
                app.ask_pause_all()
            if expected:
                app.pause_all.assert_called_once_with(expected)
            else:
                app.pause_all.assert_not_called()


class Version146Tests(unittest.TestCase):
    def test_password_has_every_kind_of_character(self):
        for signs in (True, False):
            text = spark.password(16, signs)
            self.assertEqual(len(text), 16)
            self.assertTrue(any(c.isdigit() for c in text))
            self.assertTrue(any(c.isupper() for c in text))
            self.assertEqual(any(c in spark.SIGNS for c in text), signs)
        self.assertEqual(len(spark.password(1)), 8)

    def test_strength(self):
        self.assertEqual(spark.strength("12345678")[1], "очень слабый")
        self.assertEqual(spark.strength("aaaaaaaaaaaaaaaa")[1], "очень слабый")
        self.assertEqual(spark.strength(spark.password(20))[1], "надёжный")
        self.assertEqual(spark.strength("")[0], 0)

    def test_new_programs(self):
        days = {"2026-01-01": {"old.exe": [1, 1]},
                "2026-01-02": {"new.exe": [1, 1]}}
        paths = dict.fromkeys(("old.exe", "new.exe", "svchost.exe", "k.exe"))
        self.assertEqual(spark.new_programs(
            paths, {"k.exe"}, days, "2026-01-02"), ["new.exe"])

    def test_last_week_is_complete(self):
        for day in ("2027-01-04", "2027-01-10"):
            self.assertEqual(spark.last_week(day),
                             ("2026-12-28", "2027-01-03"))

    def test_merge_only_adds(self):
        data = {"days": {"2026-01-02": {"a": [5, 50]}},
                "archive": {"2026-01": [5, 50]}}
        copy = {"days": {"2026-01-01": {"a": [1, 2]},
                         "2026-01-02": {"a": [9, 9]}},
                "archive": {"2025-12": [7, 7], "2026-01": [10, 11]}}
        self.assertEqual(spark.merge_history(data, copy), (7, 2))
        self.assertEqual(data["days"]["2026-01-02"]["a"], [9, 50])
        self.assertEqual(data["archive"]["2025-12"], [7, 7])
        self.assertEqual(data["archive"]["2026-01"], [10, 52])
        self.assertEqual(spark.merge_history(data, copy), (0, 0))

    def test_new_settings_survive_loading(self):
        kept = {"new_limit": {"mb": 5, "block": True}, "weekly_report": True,
                "weekly_report_done": "2026-01-05"}
        self.assertLessEqual(kept.items(), core.clean_state(kept).items())
        bad = {"new_limit": {"mb": -1}, "weekly_report": "yes",
               "weekly_report_done": "soon"}
        self.assertFalse(set(bad) & set(core.clean_state(bad)))

    @unittest.skipUnless(hasattr(time, "tzset"), "needs a settable time zone")
    def test_pause_ends_at_midnight_when_the_clocks_change(self):
        with mock.patch.dict(os.environ, {"TZ": "Europe/Berlin"}):
            time.tzset()
            try:
                for day in ((2026, 3, 29), (2026, 10, 25)):
                    now = datetime.datetime(*day, 0, 30)
                    end = datetime.datetime.fromtimestamp(
                        now.timestamp() + 60 * tools.minutes_to_midnight(now))
                    self.assertEqual((end.hour, end.minute), (0, 0))
                    end = datetime.datetime.fromtimestamp(
                        now.timestamp()
                        + 60 * smart.parse_pause("до 18:30", now))
                    self.assertEqual((end.hour, end.minute), (18, 30))
            finally:
                os.environ.pop("TZ")
                time.tzset()


class Version146WindowTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.program = os.path.join(folder.name, "a.exe")
        open(self.program, "w").close()
        self.root = tk.Tk()
        with mock.patch.object(main.TrafficMonitor, "start"):
            self.app = main.App(self.root, os.path.join(folder.name, "s.json"))
        self.addCleanup(self.root.destroy)
        self.addCleanup(self.app.stop_tick)
        self.app.flows = {}

    def test_a_new_program_gets_the_limit_once(self):
        app = self.app
        app.set_new_limit(5, False)
        app.paths["a.exe"] = [self.program]
        app.new_limit_step()
        self.assertEqual(app.store.data["limits"]["a.exe"],
                         {"mb": 5, "block": False})
        app.apply_limit("a.exe", 0, False)  # removed by the user
        app.new_limit_step()
        self.assertNotIn("a.exe", app.store.data["limits"])

    def test_weekly_report_is_written_once(self):
        app = self.app
        day = spark.last_week(core.today())[0]
        app.store.add("a.exe", 1, 1, day=day)
        app.store.data["weekly_report"] = True
        app.weekly_report_step()
        path = os.path.join(app.reports_folder(), f"week-{day}.html")
        self.assertTrue(os.path.exists(path))
        os.remove(path)
        app.weekly_report_step()
        self.assertFalse(os.path.exists(path))

    def test_live_graph_and_peaks(self):
        app = self.app
        app.show_live("a.exe")
        for bytes_ in (100, 3000, 0):
            app.flows = {"a.exe": (0, bytes_)}
            app.spark_step(1.0)
        self.assertEqual(app.session_peaks["a.exe"][0], 3000)
        self.assertIn("a.exe", app.peak_lines()[-1])

    def test_menu_of_a_program_from_the_keyboard(self):
        app = self.app
        with mock.patch.object(app, "context_menu") as menu:
            self.assertEqual(app.keyboard_menu(), "break")  # nothing chosen
            menu.assert_not_called()
            app.store.add("a.exe", 1, 1)
            app.refresh()
            app.tree.selection_set("a.exe")
            self.root.geometry("1120x740")
            self.root.update()
            app.keyboard_menu()
        event = menu.call_args[0][0]
        self.assertEqual(app.tree.identify_row(event.y), "a.exe")

    def test_history_comes_back(self):
        app = self.app
        app.store.add("a.exe", 10, 20, day="2026-01-01")
        app.store.save()
        shutil.copyfile(app.store.path, app.store.path + ".bak")
        app.store.data["days"].clear()
        with mock.patch.object(spark_ui.messagebox, "askyesno",
                               return_value=True), \
                mock.patch.object(spark_ui.messagebox, "showinfo"):
            app.restore_history()
        self.assertEqual(app.store.usage("2026-01-01")["a.exe"], [10, 20])

    def test_functions_are_in_the_search(self):
        titles = [t for t, _ in self.app.functions()]
        for title, _ in self.app.spark_functions():
            self.assertIn(title, titles)


class Version147Tests(unittest.TestCase):
    """The fixes of 1.47 and the logic of its tools."""

    def test_copy_does_not_count_pruned_days_twice(self):
        start = datetime.date(2026, 1, 1)
        dates = [(start + datetime.timedelta(days=i)).isoformat()
                 for i in range(core.KEEP_DAYS + 1)]
        data = {"days": {d: {"a.exe": [1, 1]} for d in dates[1:]},
                "archive": {"2026-01": [31, 31]}}
        backup = {"days": {d: {"a.exe": [1, 1]} for d in dates[:-1]},
                  "hours": {dates[0]: [1] * 24},
                  "archive": {"2026-01": [31, 31]}}
        self.assertEqual(spark.merge_history(data, backup), (0, 0))
        self.assertEqual(data["archive"]["2026-01"], [31, 31])
        self.assertNotIn(dates[0], data["days"])
        self.assertNotIn(dates[0], data.get("hours", {}))

    def test_dates_at_the_ends_of_the_calendar_are_dropped(self):
        cleaned = core.clean_state({"days": {
            "0001-01-01": {"a.exe": [1, 1]}, "9999-12-31": {"a.exe": [1, 1]},
            "2026-01-01": {"a.exe": [1, 1]}}})
        self.assertEqual(list(cleaned["days"]), ["2026-01-01"])

    def test_awake_needs_a_steady_transfer_and_ends_in_silence(self):
        awake = wave.Awake()
        fast = wave.AWAKE_SPEED
        self.assertFalse(awake.feed(10 * fast, 1))  # a single burst
        self.assertFalse(awake.feed(0, 1))
        for _ in range(wave.AWAKE_AFTER):
            held = awake.feed(fast, 1)
        self.assertTrue(held)
        for _ in range(wave.AWAKE_QUIET - 1):
            self.assertTrue(awake.feed(0, 1))
        self.assertFalse(awake.feed(0, 1))

    def test_quota_is_spent(self):
        quotas = {"a.exe": [100, 100], "b.exe": [100, 100]}
        self.assertEqual(wave.spend(quotas, {"a.exe": (30, 30)}), [])
        self.assertEqual(wave.spend(quotas, {"a.exe": (30, 30)}), ["a.exe"])
        self.assertEqual(quotas, {"a.exe": [100, 0], "b.exe": [100, 100]})

    def test_address_change(self):
        known = {}
        self.assertIsNone(wave.address_change(known, "1.2.3.4"))
        self.assertIsNone(wave.address_change(known, "1.2.3.4"))
        self.assertIsNone(wave.address_change(known, "2001:db8::1"))
        self.assertIsNone(wave.address_change(known, "2001:db8::ffff"))
        self.assertEqual(wave.address_change(known, "2001:db9::1"),
                         "2001:db8::ffff")
        self.assertEqual(wave.address_change(known, "5.6.7.8"), "1.2.3.4")
        self.assertIsNone(wave.address_change(known, "junk"))

    def test_month_against_the_previous_one(self):
        days = {"2026-02-01": {"a.exe": [0, 1000]},
                "2026-02-20": {"a.exe": [0, 9999]},  # after the same day
                "2026-03-02": {"a.exe": [0, 1500], "b.exe": [0, 500]}}
        lines = "\n".join(wave.month_lines({"days": days}, "2026-03-05"))
        self.assertIn("Изменение: +100%", lines)
        self.assertIn("b.exe", lines)
        self.assertNotIn("неполное", lines)
        self.assertIn("сравнить пока не с чем", "\n".join(
            wave.month_lines({"days": {}}, "2026-03-31")))


class Window147Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for patch in (mock.patch.object(main.TrafficMonitor, "start"),
                      mock.patch.object(main.App, "tray_factory",
                                        staticmethod(FakeTray))):
            patch.start()
            self.addCleanup(patch.stop)
        self.root = tk.Tk()
        self.app = main.App(self.root,
                            data_path=os.path.join(folder.name, "s.json"))
        self.addCleanup(self.destroy)
        self.program = os.path.join(folder.name, "a.exe")
        open(self.program, "w").close()
        self.app.paths["a.exe"] = [self.program]

    def destroy(self):
        try:
            self.app.stop_tick()
            self.app.stop_tray()
            self.root.update_idletasks()
            self.root.destroy()
        except tk.TclError:
            pass

    def test_program_is_paused_after_its_volume(self):
        app = self.app
        app.set_quota("a.exe", 1)
        with mock.patch.object(main.winnet, "block") as block, \
                mock.patch.object(app, "alert"):
            app.quota_step({"a.exe": (0, 600 * 1024)})
            block.assert_not_called()
            app.quota_step({"a.exe": (0, 600 * 1024)})
        self.assertIn("a.exe", app.store.data["blocked"])
        self.assertGreater(app.store.data["pause"]["a.exe"], time.time())
        self.assertEqual(app.store.data["quotas"], {})

    def test_failed_pause_is_told_once_and_stays_owed(self):
        app = self.app
        app.set_quota("a.exe", 1)
        with mock.patch.object(main.winnet, "block", side_effect=OSError("x")), \
                mock.patch.object(main.winnet, "is_blocked",
                                  return_value=False), \
                mock.patch.object(app, "alert") as alert:
            app.quota_step({"a.exe": (0, 2 * 1024 * 1024)})
            app.quota_retry["a.exe"] = 0
            app.quota_step({})
        alert.assert_called_once()
        self.assertIn("a.exe", app.store.data["quotas"])

    def test_new_settings_survive_a_restart(self):
        app = self.app
        app.set_quota("a.exe", 5)
        app.store.data.update(keep_awake=True, ip_watch=True,
                              ip_last={"4": "1.2.3.4"})
        app.store.save()
        loaded = core.Store(app.store.path)
        self.assertIsNone(loaded.damaged_copy)
        for key in ("quotas", "keep_awake", "ip_watch", "ip_last"):
            self.assertEqual(loaded.data[key], app.store.data[key])

    def test_sleep_is_put_off_and_allowed_again(self):
        app = self.app
        app.store.data["keep_awake"] = True
        with mock.patch.object(main.winnet, "keep_awake") as keep:
            for _ in range(wave.AWAKE_AFTER + 1):
                app.awake_step({"a.exe": (0, wave.AWAKE_SPEED)}, 1)
            keep.assert_called_once_with(True)
            with mock.patch.object(wave_ui.messagebox, "showinfo"):
                app.toggle_awake()
            keep.assert_called_with(False)

    def test_windows_and_itself_are_never_closed(self):
        app = self.app
        self.assertTrue(app.why_not_end("svchost.exe", [self.program]))
        self.assertTrue(app.why_not_end("python", [sys.executable]))
        self.assertTrue(app.why_not_end("a.exe", []))
        self.assertIsNone(app.why_not_end("a.exe", [self.program]))
        with mock.patch.object(wave_ui.messagebox, "askyesno",
                               return_value=False), \
                mock.patch.object(main.winnet, "end_program",
                                  create=True) as end:
            app.end_selected("a.exe")
        end.assert_not_called()

    def test_changed_address_is_reported(self):
        app = self.app
        app.store.data["ip_watch"] = True
        with mock.patch.object(app, "alert") as alert:
            app.address_found("1.2.3.4")
            app.address_found(None)
            alert.assert_not_called()
            app.address_found("5.6.7.8")
        alert.assert_called_once()

    def test_functions_are_in_the_search(self):
        titles = [t for t, _ in self.app.functions()]
        for title, _ in self.app.wave_functions():
            self.assertIn(title, titles)


if __name__ == "__main__":
    unittest.main()
