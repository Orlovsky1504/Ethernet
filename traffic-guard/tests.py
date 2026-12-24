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


if __name__ == "__main__":
    unittest.main()
