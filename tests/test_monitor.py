"""日志接收器对独立层、重载、缺行和筛选的回归检查。"""
import argparse
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import Yue_CI_monitor as monitor


def line(layer, seq, event, **fields):
    return monitor.parse("[Yue_CI-D1] " + " ".join(
        f"{k}={v}" for k, v in dict(layer=layer, seq=seq, t=7, event=event, **fields).items()
    ))


def filters(**overrides):
    values = dict(alerts=False, layer=None, event=None, group=None, turn=None, city=None, plot=None)
    values.update(overrides)
    return argparse.Namespace(**values)


class MonitorTests(unittest.TestCase):
    def test_layers_have_independent_sequences(self):
        check = monitor.Check()
        for layer in ("GP", "UI", "PLOT"):
            self.assertEqual(check.scan(line(layer, 1, "BOOT")), [])
        for layer in ("UI", "GP", "PLOT"):
            self.assertEqual(check.scan(line(layer, 2, "CITY")), [])
        self.assertIn("SEQ_GAP", check.scan(line("GP", 4, "CITY")))
        self.assertEqual(check.scan(line("UI", 3, "CITY")), [])

    def test_reload_resets_only_that_layer(self):
        check = monitor.Check()
        check.scan(line("GP", 1, "BOOT"))
        check.scan(line("UI", 1, "BOOT"))
        check.scan(line("GP", 2, "CITY"))
        check.scan(line("UI", 2, "CITY"))
        self.assertEqual(check.scan(line("UI", 1, "BOOT")), [])
        self.assertEqual(check.scan(line("UI", 2, "CITY")), [])
        self.assertEqual(check.scan(line("GP", 3, "CITY")), [])
        self.assertEqual(check.scan({"event": "LOG_RESET"}), ["LOG_RESET"])
        self.assertEqual(check.scan(line("GP", 1, "BOOT")), [])

    def test_late_land_and_return_alerts(self):
        check = monitor.Check()
        check.scan(line("GP", 1, "CITY", via="found-after", id=0, city=1, center=10, count=7))
        self.assertIn("LAND_LATE", check.scan(line("GP", 2, "CITY", via="turn", id=0, city=1,
                                                     center=10, count=8, colonies=44)))
        self.assertIn("NO_RETURN", check.scan(line("GP", 3, "RELEASE_END", attached="true",
                                                    source=10, owner=0, hostCenter=11)))

    def test_parse_and_filter_intersection(self):
        f = line("GP", 1, "CITY", city=3, center=10, plots="10,20,30", colonies="20")
        self.assertTrue(monitor.matches(f, [], filters(layer=["GP"], group="found", turn=7, city=3, plot=20)))
        for mismatch in (dict(layer=["UI"]), dict(turn=8), dict(city=4), dict(plot=200),
                         dict(event=["BOOT"]), dict(group="return"), dict(alerts=True)):
            with self.subTest(mismatch=mismatch):
                self.assertFalse(monitor.matches(f, [], filters(**mismatch)))
        self.assertTrue(monitor.matches(f, ["LAND_LATE"], filters(alerts=True)))

    def test_non_diagnostic_lines(self):
        self.assertIsNone(monitor.parse("ordinary log"))
        self.assertEqual(monitor.parse("Runtime Error: example")["event"], "RUNTIME_ERROR")
        self.assertEqual(monitor.parse("[Yue_CI-D1] invalid")["event"], "UNPARSED")


if __name__ == "__main__":
    unittest.main()
