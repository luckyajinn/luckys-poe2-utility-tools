import unittest

from luckys_tools import core, debuginfo


class HotkeyTests(unittest.TestCase):
    def setUp(self):
        self.fired, self.debug = [], []
        self.m = core.KeyMatcher(["<f1>", "<f5>", "<ctrl>+<alt>+r", "<ctrl>+<f5>"],
                                 self.fired.append, lambda: self.debug.append(1))

    def tap(self, *keys):
        for k in keys:
            self.m.press(k)
        for k in reversed(keys):
            self.m.release(k)

    def test_ctrl_f5_opens_debug_only(self):
        self.tap("ctrl_l", "f5")
        self.assertEqual((self.fired, self.debug), ([], [1]))
        self.tap("f5")
        self.assertEqual(self.fired, ["<f5>"])

    def test_plain_binds_still_fire_with_other_modifiers_held(self):
        self.tap("shift", "f1")
        self.tap("ctrl_r", "alt_l", "r")
        self.assertEqual(self.fired, ["<f1>", "<ctrl>+<alt>+r"])

    def test_held_key_fires_once(self):
        self.m.press("f1")
        self.m.press("f1")
        self.m.release("f1")
        self.assertEqual(self.fired, ["<f1>"])

    def test_debug_combo_is_reserved(self):
        self.assertTrue(core.is_debug_hotkey("<CTRL>+<F5>"))
        self.assertFalse(core.is_debug_hotkey("<f5>"))
        self.assertEqual(core.resolve_hotkey({"a": "<Ctrl>+<F8>"}, "<ctrl>+<f8>", "x"), "a")


class ReportTests(unittest.TestCase):
    def test_stash_report_lists_each_slot_under_its_label(self):
        slots = [
            {"slot": (0, 0, 60, 60), "name": "Divine Orb", "guess": "Divine Orb",
             "score": 0.98, "count": 7, "top": [(0.98, "Divine Orb")]},
            {"slot": (62, 0, 60, 60), "name": None, "guess": "Omen of Light",
             "score": 0.6, "count": 2, "top": [(0.6, "Omen of Light"), (0.5, "Vaal Orb")]},
            {"slot": (0, 62, 60, 60), "name": "Chaos Orb", "guess": "Chaos Orb",
             "score": 0.97, "count": None, "top": []},
        ]
        res = {"items": {"Divine Orb": 7}, "slots": slots, "unknown": 1, "no_count": 1}
        text = debuginfo.report_text(debuginfo.stash_report(res))
        self.assertIn("1 not known, 1 without a count", text)
        self.assertIn("[STASH-UNKNOWN] Not known (1)\n  Row 1, col 2. Best guess Omen of Light", text)
        self.assertIn("[STASH-NOCOUNT] Without a count (1)\n  Row 2, col 1. Chaos Orb", text)
        self.assertIn("Row 1, col 1. Divine Orb x 7", text)

    def test_failure_goes_on_top_of_a_report_from_the_same_read(self):
        log = debuginfo.DebugLog()
        log.add(debuginfo.stash_report({"items": {}, "slots": []}, now=100))
        log.failed("cx_stash", "No stash items found.", since=99)
        rep = log.get("stash")
        self.assertEqual(rep["sections"][0]["code"], "STASH-FAILED")
        self.assertIn("STASH-UNKNOWN", [s["code"] for s in rep["sections"]])
        log.failed("cx_stash", "again", since=200)
        self.assertEqual([s["code"] for s in log.get("stash")["sections"]],
                         ["STASH-FAILED", "STASH-FILES"])


if __name__ == "__main__":
    unittest.main()


class GoldTests(unittest.TestCase):
    def test_gold_beside_the_stash(self):
        from luckys_tools.trades import parse_gold

        def b(t, x, y, h=22):
            w = 12 * len(t)
            return {"text": t, "x0": x, "y0": y, "x1": x + w, "y1": y + h,
                    "xc": x + w / 2, "yc": y + h / 2}
        boxes = [b("NVENTORY", 2040, 82), b("INVENTORY", 1805, 101), b("2,650", 30, 300),
                 b("349", 55, 614), b("8,344,679", 1741, 1162)]
        self.assertEqual(parse_gold(boxes), 8344679)
        self.assertEqual(parse_gold(boxes[:1] + boxes[2:]), 8344679)   # "I" dropped
        self.assertIsNone(parse_gold(boxes[2:]))                        # inventory closed


class MaskTests(unittest.TestCase):
    def test_own_windows_are_blacked_out_in_reads(self):
        import numpy as np
        from luckys_tools.core import mask_rects
        img = np.full((100, 200, 3), 255, np.uint8)
        area = {"left": 1000, "top": 500, "width": 200, "height": 100}
        # one window inside the capture, one half off its edge, one elsewhere
        mask_rects(img, area, [(1010, 510, 20, 10), (1190, 590, 50, 50), (0, 0, 50, 50)])
        self.assertTrue((img[10:20, 10:30] == 0).all())
        self.assertTrue((img[90:100, 190:200] == 0).all())
        self.assertEqual(int((img == 0).all(axis=2).sum()), 20 * 10 + 10 * 10)


class BreachReportTests(unittest.TestCase):
    def test_counted_pickups_are_listed(self):
        import tempfile
        from pathlib import Path
        from luckys_tools import breach
        br = breach.BreachState({}, path=Path(tempfile.mkdtemp()) / "b.json")
        br.set_auto(True, 0)
        br.add([{"value": 713, "conf": 0.98, "x": 1, "y": 1, "h": 20}], 1, ["+713"])
        br.settle(5)
        text = debuginfo.report_text(debuginfo.breach_report(br, 6))
        self.assertIn("[BREACH-COUNTED] Counted (1 this session)\n  ", text)
        self.assertIn("+713\n", text.split("[BREACH-READS]")[0])
