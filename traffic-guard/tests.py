import ctypes as C
import os
import struct
import tempfile
import unittest

import core
import etw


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


if __name__ == "__main__":
    unittest.main()
