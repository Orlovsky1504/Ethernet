import ctypes as C
import datetime
import json
import os
import struct
import tempfile
import unittest
from unittest import mock

import core
import etw
import main
import winnet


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
        self.app.refresh = mock.Mock()
        self.app.selected = lambda: "a.exe"
        self.app.root = mock.Mock()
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


if __name__ == "__main__":
    unittest.main()
