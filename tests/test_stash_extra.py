import tempfile
import unittest
from pathlib import Path

from luckys_tools import stash


class RomanTests(unittest.TestCase):
    def test_values(self):
        self.assertEqual([stash.roman_value(t) for t in ("II", "IV", "XIV", "XVIII", "XIX", "XX")],
                         [2, 4, 14, 18, 19, 20])
        self.assertIsNone(stash.roman_value("XA"))
        self.assertIsNone(stash.roman_value(""))

    def test_level_names_share_a_base(self):
        self.assertEqual(stash.base_name("Thaumaturgic Flux (Level 18)"), "Thaumaturgic Flux")


class ExtraTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = stash.ICON_DIR, stash.ICON_INDEX
        stash.ICON_DIR = Path(self.tmp.name)
        stash.ICON_INDEX = stash.ICON_DIR / "index.json"

    def tearDown(self):
        stash.ICON_DIR, stash.ICON_INDEX = self.old
        self.tmp.cleanup()

    def test_extra_list_has_the_league_items(self):
        version, items = stash.extra_items()
        self.assertGreaterEqual(version, 1)
        for name in ("Bloodvial of Eldra", "Crimson Iron", "Sanguine Iron", "Incurable Hide"):
            self.assertIn(name, items)
            self.assertTrue(items[name].startswith("https://cdn.poe2db.tw/"))

    def test_fetch_extra_adds_icons_once_and_keeps_ninja_ones(self):
        stash.save_json(stash.ICON_INDEX, {"time": 1, "items": {
            "Crimson Iron": {"file": "ninja.webp", "type": "Currency"}}})
        self.assertFalse(stash.extras_current())
        calls = []

        def get(url, raw=False):
            calls.append(url)
            return b"png"
        index = stash.fetch_extra(get)
        self.assertEqual(index["Crimson Iron"]["file"], "ninja.webp")
        self.assertEqual(index["Bloodvial of Eldra"]["type"], "Extra")
        self.assertTrue(stash.extras_current())
        n = len(calls)
        stash.fetch_extra(get)
        self.assertEqual(len(calls), n)          # files on disk are not fetched again


if __name__ == "__main__":
    unittest.main()
