import tempfile
import unittest
from pathlib import Path

from luckys_tools import breach


class BreachTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.br = breach.BreachState({"breach_off_minutes": 10},
                                     path=Path(self.tmp.name) / "b.json")
        self.br.set_auto(True, 0)

    def tearDown(self):
        self.tmp.cleanup()

    def test_one_popup_seen_on_several_reads_counts_once(self):
        for t in (1, 1.5, 2, 2.5):
            self.br.add([1402], t)
        self.assertEqual((self.br.run_total, self.br.run_count), (1402, 1))

    def test_a_misread_digit_is_the_same_popup(self):
        self.br.add([1402], 1)
        self.br.add([1462], 1.5)
        self.assertEqual(self.br.run_total, 1402)

    def test_the_same_amount_later_is_a_new_pickup(self):
        self.br.add([880], 1)
        self.br.add([880], 1 + breach.REPEAT_SECONDS + 1)
        self.assertEqual(self.br.run_total, 1760)

    def test_two_popups_at_once(self):
        self.br.add([1402, 640], 1)
        self.br.add([1402, 640, 2215], 1.5)
        self.assertEqual((self.br.run_total, self.br.run_count), (4257, 3))

    def test_session_survives_a_restart_and_resets(self):
        self.br.add([1000], 1)
        again = breach.BreachState({}, path=self.br.path)
        self.assertEqual(again.session_total, 1000)
        again.reset(5)
        self.assertEqual((again.session_total, again.pickups), (0, []))

    def test_turns_itself_off_when_quiet(self):
        self.assertFalse(self.br.auto_expired(9 * 60))
        self.assertTrue(self.br.auto_expired(11 * 60))

    def test_same_popup(self):
        self.assertTrue(breach.same_popup(1402, 1402))
        self.assertTrue(breach.same_popup(1402, 1408))
        self.assertFalse(breach.same_popup(1402, 140))
        self.assertFalse(breach.same_popup(1402, 2502))


if __name__ == "__main__":
    unittest.main()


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
