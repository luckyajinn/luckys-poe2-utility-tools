import tempfile
import unittest
from pathlib import Path

from luckys_tools import breach


def r(value, conf=0.8, x=600, y=300, h=20):
    return {"value": value, "conf": conf, "x": x, "y": y, "h": h}


class BreachTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.br = breach.BreachState({"breach_off_minutes": 10},
                                     path=Path(self.tmp.name) / "b.json")
        self.br.set_auto(True, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def rise(self, values, start=1.0, x=600):
        """One popup rising 15 px per read, read every 0.4 s, then gone."""
        for i, v in enumerate(values):
            val, conf = v if isinstance(v, tuple) else (v, 0.8)
            self.br.add([r(val, conf, x=x, y=300 - 15 * i)], start + 0.4 * i)
        return start + 0.4 * len(values)

    def test_one_popup_counts_once_when_it_fades(self):
        end = self.rise([1402, 1402, 1402, 1402])
        self.assertEqual(self.br.run_total, 0)            # still on screen
        self.br.settle(end + breach.GONE_SECONDS + 0.1)
        self.assertEqual((self.br.run_total, self.br.run_count), (1402, 1))

    def test_a_lost_digit_is_the_same_popup_and_the_full_number_wins(self):
        # the reported case: 771 first read as 77, then right
        end = self.rise([(77, 0.6), (771, 0.7), (771, 0.8)])
        self.br.settle(end + 2)
        self.assertEqual((self.br.run_total, self.br.run_count), (771, 1))

    def test_a_partial_reading_backs_the_longer_number(self):
        end = self.rise([(77, 0.7), (771, 0.6)])
        self.br.settle(end + 2)
        self.assertEqual(self.br.run_total, 771)

    def test_a_misread_digit_loses_to_the_majority(self):
        end = self.rise([(1462, 0.5), (1402, 0.8), (1402, 0.8)])
        self.br.settle(end + 2)
        self.assertEqual(self.br.run_total, 1402)

    def test_a_new_popup_below_the_old_one_is_new(self):
        self.br.add([r(880, y=250)], 1)
        self.br.add([r(880, y=235), r(880, y=320)], 1.4)   # same spot, new one starts lower
        self.br.settle(5)
        self.assertEqual((self.br.run_total, self.br.run_count), (1760, 2))

    def test_two_popups_side_by_side(self):
        self.br.add([r(1402, x=500), r(640, x=900)], 1)
        self.br.add([r(1402, x=500, y=285), r(640, x=900, y=285)], 1.4)
        self.br.settle(5)
        self.assertEqual((self.br.run_total, self.br.run_count), (2042, 2))

    def test_the_same_amount_later_is_a_new_pickup(self):
        end = self.rise([880, 880])
        self.br.settle(end + 2)
        end = self.rise([880, 880], start=end + 3)
        self.br.settle(end + 2)
        self.assertEqual(self.br.run_total, 1760)

    def test_a_lone_digit_is_left_out(self):
        end = self.rise([(7, 0.9), (7, 0.9)])
        self.br.settle(end + 2)
        self.assertEqual((self.br.run_total, self.br.run_count), (0, 0))
        self.assertEqual(self.br.ignored[-1][1], 7)

    def test_a_lone_digit_still_backs_its_popup(self):
        end = self.rise([(1, 0.9), (1158, 0.7)])
        self.br.settle(end + 2)
        self.assertEqual(self.br.run_total, 1158)

    def test_turning_off_counts_what_is_still_on_screen(self):
        self.br.add([r(500)], 1)
        self.br.set_auto(False, 1.1)
        self.assertEqual(self.br.run_total, 500)

    def test_session_survives_a_restart_and_resets(self):
        self.br.add([r(1000)], 1)
        self.br.settle(5)
        again = breach.BreachState({}, path=self.br.path)
        self.assertEqual(again.session_total, 1000)
        again.reset(6)
        self.assertEqual((again.session_total, again.pickups), (0, []))

    def test_turns_itself_off_when_quiet(self):
        self.assertFalse(self.br.auto_expired(9 * 60))
        self.assertTrue(self.br.auto_expired(11 * 60))

    def test_related_and_best_value(self):
        self.assertTrue(breach.related(77, 771))
        self.assertTrue(breach.related(1402, 1408))
        self.assertFalse(breach.related(1402, 2502))
        self.assertEqual(breach.best_value([(77, 0.65), (771, 0.6)]), 771)   # close call
        self.assertEqual(breach.best_value([(1462, 0.4), (1402, 0.9)]), 1402)
        # the reported case: one stray extra digit loses to readings that agree
        self.assertEqual(breach.best_value([(713, 0.98), (7131, 0.91), (713, 0.98),
                                            (713, 0.98)]), 713)
        # even with the screen text vote missing, two agreeing beat one longer
        self.assertEqual(breach.best_value([(713, 0.9), (713, 0.9), (7131, 0.95)]), 713)
        # a fragment never beats readings that agree with each other
        self.assertEqual(breach.best_value([(1402, 0.8), (1402, 0.8), (140, 0.9)]), 1402)


class KeyTests(unittest.TestCase):
    def test_f10_is_shared_by_view_and_has_no_conflict(self):
        from luckys_tools import core
        hk = dict(core.DEFAULT_CONFIG["hotkeys"])
        self.assertEqual(hk["br_auto"], "<f10>")
        self.assertEqual(core.hotkey_conflicts(hk), {})
        self.assertEqual(core.resolve_hotkey(hk, "<f10>", "br"), "br_auto")
        self.assertEqual(core.resolve_hotkey(hk, "<f10>", "cx"), "cx_log")

    def test_word_with_a_zero_still_matches(self):
        boxes = [{"text": "Hiveblo0d"}, {"text": "Hiveblood:100,000"}, {"text": "Hive"}]
        self.assertEqual(len(breach.hiveblood_boxes(boxes)), 2)


if __name__ == "__main__":
    unittest.main()


class TextVoteTests(unittest.TestCase):
    def test_screen_text_settles_a_digit_added_by_the_pixels(self):
        import tempfile
        from pathlib import Path
        with tempfile.TemporaryDirectory() as d:
            br = breach.BreachState({}, path=Path(d) / "b.json")
            br.set_auto(True, 0)
            # the reported read sequence, with the "+713" text box as a vote each time
            seq = [(713, 0.98), (7131, 0.91), (713, 0.98), (713, 0.98)]
            for i, (v, c) in enumerate(seq):
                br.add([r(v, c, y=300 - 10 * i), dict(r(713, 0.85, y=300 - 10 * i), src="text")],
                       1 + 0.4 * i)
            br.settle(9)
            self.assertEqual((br.run_total, br.run_count), (713, 1))


class GoldTests(unittest.TestCase):
    def box(self, text, x, y, w=None, h=24):
        w = w or 13 * len(text)
        return {"text": text, "x0": x, "y0": y, "x1": x + w, "y1": y + h,
                "xc": x + w / 2, "yc": y + h / 2}

    def test_gold_popup_is_not_hiveblood(self):
        import numpy as np
        img = np.zeros((400, 900, 3), np.uint8)       # no pixels: only the text votes
        boxes = [self.box("+1,353", 200, 100), self.box("Hiveblood", 340, 100),
                 self.box("+4,656", 420, 160), self.box("Goldo.", 510, 160)]
        got = breach.read_popups(img, boxes, lambda crop: (None, 0))
        self.assertEqual([g["value"] for g in got], [1353])

    def test_plus_number_without_the_word_is_not_counted(self):
        import numpy as np
        img = np.zeros((400, 900, 3), np.uint8)
        boxes = [self.box("+1,158", 200, 100), self.box("13X BREACH", 20, 60),
                 self.box("+4,656", 420, 160), self.box("Goldo.", 510, 160)]
        got = breach.read_popups(img, boxes, lambda crop: (None, 0))
        self.assertEqual(got, [])

    def test_number_and_word_in_one_box(self):
        import numpy as np
        img = np.zeros((400, 900, 3), np.uint8)
        got = breach.read_popups(img, [self.box("+713 Hiveblood", 200, 100)],
                                 lambda crop: (None, 0))
        self.assertEqual([g["value"] for g in got], [713])

    def test_tree_panel_total_is_not_a_pickup(self):
        import numpy as np
        img = np.zeros((400, 900, 3), np.uint8)
        got = breach.read_popups(img, [self.box("Hiveblo0d:100,000", 200, 100)],
                                 lambda crop: (None, 0))
        self.assertEqual(got, [])


class SafetyNetTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from pathlib import Path
        self.tmp = tempfile.TemporaryDirectory()
        self.br = breach.BreachState({}, path=Path(self.tmp.name) / "b.json")
        self.br.set_auto(True, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_the_reported_double_1560(self):
        # first seen, then lost for longer than GONE_SECONDS, then seen again higher up
        self.br.add([r(1560, 0.85, y=300)], 1.0)
        self.br.settle(2.5)                          # counted once here
        self.br.add([r(1560, 0.83, y=280), r(1560, 0.85, y=280)], 2.6)
        self.br.add([r(1560, 0.85, y=265)], 3.0)
        self.br.settle(6)
        self.assertEqual((self.br.run_total, self.br.run_count), (1560, 1))
        self.assertIn("seen again", self.br.ignored[-1][2])

    def test_one_weak_reading_is_left_out(self):
        self.br.add([r(11, 0.45)], 1.0)
        self.br.settle(3)
        self.assertEqual(self.br.run_total, 0)
        self.assertEqual(self.br.ignored[-1][2], "one weak reading")


class TreeTests(unittest.TestCase):
    def test_parse_tree(self):
        def b(t):
            return {"text": t}
        self.assertEqual(breach.parse_tree([b("THE GENESIS TREE"), b("Hiveblo0d:100,000")]), 100000)
        self.assertEqual(breach.parse_tree([b("Hiveblood: 2,450")]), 2450)
        self.assertIsNone(breach.parse_tree([b("+713 Hiveblood")]))
        self.assertIsNone(breach.parse_tree([b("Hiveblood")]))

    def test_balance_adds_pickups_after_the_tree_read(self):
        import tempfile
        from pathlib import Path
        br = breach.BreachState({}, path=Path(tempfile.mkdtemp()) / "b.json")
        br.set_auto(True, 0)
        br.add([r(500)], 1)
        br.settle(3)                       # before the tree read: not added
        br.set_tree(100000, 10)
        br.add([r(713)], 11)
        br.settle(14)
        self.assertEqual(br.balance(), (100713, 713))
        again = breach.BreachState({}, path=br.path)
        self.assertEqual(again.balance(), (100713, 713))
