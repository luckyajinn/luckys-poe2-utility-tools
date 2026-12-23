"""Tests for the logic modules. Run with: py -3 -m unittest discover tests"""

import io
import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from luckys_tools import core, exchange, logbook, ritual, updater


def pair(have, want, have_qty, want_qty, fee=None):
    return {"have": have, "want": want, "have_qty": have_qty, "want_qty": want_qty,
            "rate": want_qty / have_qty, "fee": fee,
            "fee_per_have": fee / have_qty if fee else None}


def cfg():
    return json.loads(json.dumps(core.DEFAULT_CONFIG))


class ExchangeTests(unittest.TestCase):
    def setUp(self):
        self.state = exchange.ExchangeState(cfg())
        self.now = time.time()
        for p in (pair("Divine Orb", "Exalted Orb", 1, 244),
                  pair("Exalted Orb", "Reaver Catalyst", 40, 1),
                  pair("Reaver Catalyst", "Divine Orb", 4.5, 1)):
            self.state.add(p, self.now)

    def test_best_loop_margin(self):
        best = self.state.loops(self.now)[0]
        self.assertEqual(best["cycle"], ["Divine Orb", "Exalted Orb", "Reaver Catalyst"])
        self.assertAlmostEqual(best["margin"], 244 / 40 / 4.5 - 1, places=6)

    def test_rates_expire(self):
        self.assertEqual(self.state.loops(self.now + 1000), [])

    def test_alert_once(self):
        loops = self.state.loops(self.now)
        self.assertEqual(len(self.state.new_alerts(loops)), 1)
        self.assertEqual(self.state.new_alerts(loops), [])

    def test_progress_names_missing_leg(self):
        s = exchange.ExchangeState(cfg())
        s.add(pair("Divine Orb", "Exalted Orb", 1, 244), self.now)
        s.add(pair("Exalted Orb", "Reaver Catalyst", 40, 1), self.now)
        self.assertEqual(s.progress(self.now), (2, "Reaver Catalyst", "Divine Orb"))

    def test_plans_whole_items(self):
        best = self.state.loops(self.now)[0]
        plans = self.state.plans(best, self.now)
        self.assertTrue(plans)
        for run in plans:
            self.assertGreater(run["profit"], 0)
            self.assertGreaterEqual(run["keeps"], 0.9)
            for st in run["steps"]:
                self.assertIsInstance(st["give"], int)
                self.assertIsInstance(st["get"], int)
        even = [r for r in plans if "even" in r["label"]]
        self.assertTrue(even and not even[0]["leftovers"])

    def test_plan_starts_with_chosen_currency(self):
        self.state.cfg["plan_start"] = "reaver"
        best = self.state.loops(self.now)[0]
        for run in self.state.plans(best, self.now):
            self.assertEqual(run["steps"][0]["have"], "Reaver Catalyst")
            self.assertEqual(run["steps"][-1]["want"], "Reaver Catalyst")

    def test_losing_loop_has_no_plan(self):
        edges = {("A", "B"): pair("A", "B", 1, 2), ("B", "A"): pair("B", "A", 3, 1)}
        self.assertEqual(exchange.plan_runs(["A", "B"], edges), [])

    def test_rate_text_shows_the_side_that_is_one(self):
        self.assertEqual(exchange.rate_text("Divine Orb", "Exalted Orb", 244), "1 Divine = 244 Exalted")
        self.assertEqual(exchange.rate_text("Exalted Orb", "Reaver Catalyst", 1 / 40),
                         "40 Exalted = 1 Reaver Catalyst")


class AnchorTests(unittest.TestCase):
    def test_want_without_the_i(self):
        b = lambda t: {"text": t, "x0": 0, "x1": 10, "y0": 0, "y1": 10, "xc": 5, "yc": 5}
        self.assertEqual(exchange.find_anchor([b("WANT")], "iwant")["text"], "WANT")
        self.assertEqual(exchange.find_anchor([b("I HAVE")], "ihave")["text"], "I HAVE")
        self.assertIsNone(exchange.find_anchor([b("WANTED")], "iwant"))


class HistoryTests(unittest.TestCase):
    def test_history_survives_restart_and_gives_range(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log.csv"
            h = exchange.RateHistory(path)
            s = exchange.ExchangeState(cfg(), h)
            now = time.time()
            for i, r in enumerate((240, 251, 238)):
                s.add(pair("Divine Orb", "Exalted Orb", 1, r), now - 100 + i)
            again = exchange.RateHistory(path)
            self.assertEqual(again.range_text("Divine Orb", "Exalted Orb"), "7d: 238 to 251 (3 reads)")
            s.add(pair("Exalted Orb", "Divine Orb", 245, 1), now)
            s.add(pair("Exalted Orb", "Divine Orb", 250, 1), now)
            self.assertEqual(s.history.range_text("Exalted Orb", "Divine Orb"),
                             "7d: 245 to 250 (2 reads)")


class BadFileTests(unittest.TestCase):
    def test_truncated_exchange_log_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log.csv"
            now = time.time()
            path.write_text("time,league,have,want,have_qty,want_qty,rate\n"
                            f"{now},,Divine Orb,Exalted Orb,1,240,240\n"
                            f"{now},,Divine Orb,Exalted Orb,1,250,250\n"
                            f"{now},Std,Divine\n")
            h = exchange.RateHistory(path)
            self.assertEqual(h.range_text("Divine Orb", "Exalted Orb"), "7d: 240 to 250 (2 reads)")

    def test_truncated_rumours_log_is_skipped(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "log.csv"
            path.write_text("time,section,logbook,rumours,island_types\n"
                            "t,1,X,a | b,S x | C y\n"
                            "t,1\n")
            lb = logbook.LogbookState(cfg(), {}, path)
            self.assertEqual(lb.history()["s"], 1)


class LogbookTests(unittest.TestCase):
    def test_typo_snaps_to_preset(self):
        for raw, want in (("Warw but risks", "Warm but risky"), ("Cold as lce", "Cold as ice"),
                          ("Sowethiw' fishs", "Somethin' fishy"), ("A gpod fellow", "A good fellow")):
            self.assertEqual(logbook.match_rumour(raw, {}), want)

    def test_unknown_text_is_kept(self):
        self.assertEqual(logbook.match_rumour("Totally different", {}), "Totally different")

    def box(self, text, x, y, w=200, h=30):
        return {"text": text, "x0": x - w / 2, "x1": x + w / 2, "y0": y - h / 2,
                "y1": y + h / 2, "xc": x, "yc": y}

    def test_parse_panel_with_requires_label(self):
        boxes = [self.box("Island Rumours", 800, 160), self.box("Reflective waters...", 800, 210),
                 self.box("Somethin' fishy...", 800, 260), self.box("Requires:", 800, 380),
                 self.box("Expedition Logbook", 800, 425)]
        panel = logbook.parse_panel(boxes)
        self.assertEqual(panel["rumours"], ["Reflective waters", "Somethin' fishy"])
        self.assertEqual(panel["logbook"], "Expedition Logbook")

    def test_dedupe_and_sections(self):
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(logbook, "save_rumours", lambda r: None):
            lb = logbook.LogbookState(cfg(), dict(logbook.RATINGS), Path(tmp) / "log.csv")
            p = {"rumours": ["Cold as ice", "Sulphite"], "logbook": "X", "pos": (100, 100)}
            self.assertEqual(lb.handle(p, True), "new")
            self.assertIsNone(lb.handle(p, False))                   # same spot, auto read
            self.assertEqual(lb.handle(dict(p, pos=(500, 500)), False), "seen")
            lb.reset()
            self.assertEqual(lb.handle(p, True), "new")
            self.assertEqual(lb.section, 2)
            hist = lb.history()
            self.assertEqual(hist, {"books": 2, "s": 0, "a_or_better": 2})


ITEM = "Item Class: Belts\nRarity: Unique\nMageblood\nUtility Belt\n--------\nRequirements:\n"


class FakePrices:
    data = {"time": 0, "prices": {"Mageblood": 404.0, "Omen of Light": 10.0, "Divine Orb": 1.0}}

    def value(self, name, stack=1):
        v = self.data["prices"].get(name)
        return v * stack if v is not None else None


class RitualTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        t = Path(self.tmp.name)
        self.patches = [mock.patch.object(ritual, "STATS_PATH", t / "s.json"),
                        mock.patch.object(ritual, "LOG_PATH", t / "l.csv")]
        for p in self.patches:
            p.start()
        self.rt = ritual.RitualState(cfg(), FakePrices())

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.tmp.cleanup()

    def test_parse_currency_with_stack_and_cost(self):
        text = ("Item Class: Stackable Currency\r\nRarity: Currency\r\nOmen of Light\r\n"
                "--------\r\nStack Size: 2/10\r\n--------\r\nCosts 1,250 Tribute")
        info = ritual.parse_item_text(text)
        self.assertEqual((info["name"], info["stack"], info["cost"]), ("Omen of Light", 2, 1250))

    def test_not_an_item(self):
        self.assertIsNone(ritual.parse_item_text("just some text"))

    def test_only_reads_while_armed(self):
        self.assertIsNone(self.rt.add_text(ITEM))
        self.rt.new_screen()
        self.rt.last_clip = None
        item = self.rt.add_text(ITEM)
        self.assertEqual(item["tag"], "CHASE")
        self.assertIsNone(self.rt.add_text(ITEM + " "))              # same favour again

    def test_tags_and_ranking(self):
        self.rt.new_screen()
        for name, cls in (("Omen of Light", "Stackable Currency"), ("Rusty Junk", "Belts")):
            self.rt.add_text(f"Item Class: {cls}\nRarity: Currency\n{name}\n--------\n")
        tags = {i["name"]: i["tag"] for i in self.rt.items}
        self.assertEqual(tags, {"Omen of Light": "BUY", "Rusty Junk": "SKIP"})
        self.assertEqual(self.rt.best()["name"], "Omen of Light")

    def test_stats_persist(self):
        self.rt.new_screen()
        self.rt.last_clip = None
        self.rt.add_text(ITEM)
        again = ritual.RitualState(cfg(), FakePrices())
        self.assertEqual(again.stats["seen"]["Mageblood"], 1)
        self.assertEqual(again.stats["screens"], 1)

    def test_reroll_advice_uses_your_average(self):
        omen = "Item Class: Stackable Currency\nRarity: Currency\nOmen of Light\n--------\n"
        junk = "Item Class: Belts\nRarity: Unique\nRusty Junk\n--------\n"
        for _ in range(6):                     # six screens with a 10 div favour
            self.rt.new_screen()
            self.rt.last_clip = None
            self.rt.add_text(omen)
        self.rt.new_screen()                   # finishes the sixth screen
        self.assertAlmostEqual(self.rt.average_best(), 10.0)
        self.rt.prices.data["prices"]["Rusty Junk"] = 0.5
        self.rt.add_text(junk)
        self.assertEqual(self.rt.reroll_advice(), "reroll")

    def test_ignores_copies_that_are_not_favours(self):
        self.rt.new_screen()
        rare = "Item Class: Bows\nRarity: Rare\nLoath Thunder\nWarmonger Bow\n--------\n"
        self.assertIsNone(self.rt.add_text(rare))

    def test_same_text_counts_again_when_copied_again(self):
        self.rt.new_screen()
        self.rt.last_clip = None
        self.assertIsNotNone(self.rt.add_text(ITEM))
        self.rt.new_screen()                   # deferred favour comes back later
        self.assertIsNotNone(self.rt.add_text(ITEM, fresh_copy=True))

    def test_log_written_with_final_cost(self):
        self.rt.new_screen()
        self.rt.last_clip = None
        item = self.rt.add_text(ITEM)
        self.rt.set_cost(item, 9500)
        self.rt.next_map()
        self.assertIn("9500", ritual.LOG_PATH.read_text())

    def test_active_time_ignores_breaks(self):
        t = 1_000_000.0
        self.rt.new_screen(t)
        self.rt.new_screen(t + 60)              # one minute of farming
        self.rt.new_screen(t + 60 + 3600)       # an hour away does not count
        self.assertAlmostEqual(self.rt.stats["active_seconds"], 60)
        self.rt.stats.update(screens=2000, timed_screens=2000, active_seconds=40 * 3600)
        self.assertEqual(self.rt.chase_eta(2), "1 in 1,000 screens, about 20.0 h each")
        self.assertEqual(self.rt.chase_eta(0), "none in 2,000 screens (about 40.0 h)")

    def test_hours_after_upgrade_use_only_timed_screens(self):
        # 1,903 screens from before time tracking, then one hour with 60 timed screens
        self.rt.stats.update(screens=1963, timed_screens=60, active_seconds=3600)
        self.assertEqual(self.rt.chase_eta(9), "1 in 218 screens, about 3.6 h each")
        self.rt.stats.update(timed_screens=10)
        self.assertEqual(self.rt.chase_eta(9), "1 in 218 screens")     # too little timing yet

    def test_large_counts_do_not_underflow(self):
        lo, hi = ritual.poisson_range(800)
        self.assertTrue(740 < lo < 760 and 840 < hi < 860)

    def test_chase_odds(self):
        self.rt.stats.update(screens=100)
        self.assertIsNone(self.rt.chase_odds("Mageblood", 0))       # too few screens
        self.rt.stats.update(screens=3000, last_screen={"Mageblood": 2500})
        self.assertEqual(self.rt.chase_odds("Headhunter", 0), "likely rarer than 1 in 1,000 screens")
        text = self.rt.chase_odds("Mageblood", 2)
        self.assertIn("500 screens since the last one", text)
        self.assertIn("% chance in the next 100 screens", text)

    def test_session_rates(self):
        omen = "Item Class: Stackable Currency\nRarity: Currency\nOmen of Light\n--------\n"
        t = 1_000_000.0
        for i in range(4):                     # a screen every 3 minutes
            self.rt.new_screen(t + i * 180)
            self.rt.last_clip = None
            self.rt.add_text(omen, t + i * 180 + 10)
        self.rt.new_screen(t + 4 * 180)
        screens_h, buy_h = self.rt.session_rates()
        self.assertAlmostEqual(screens_h, 25.0)     # 5 screens in 12 minutes
        self.assertAlmostEqual(buy_h, 200.0)        # 4 x 10 div in 0.2 h

    def test_cost_from_ocr_boxes(self):
        boxes = [{"text": "Tribute", "xc": 100, "yc": 50, "y0": 40, "y1": 60},
                 {"text": "1,400", "xc": 160, "yc": 51, "y0": 41, "y1": 61}]
        self.assertEqual(ritual.cost_from_boxes(boxes), 1400)


class CoreTests(unittest.TestCase):
    def test_defaults_have_no_conflicts(self):
        self.assertEqual(core.hotkey_conflicts(core.DEFAULT_CONFIG["hotkeys"]), {})

    def test_toggle_cannot_share(self):
        hk = dict(core.DEFAULT_CONFIG["hotkeys"], app_toggle="<f1>")
        self.assertIn("<f1>", core.hotkey_conflicts(hk))

    def test_shared_key_prefers_view(self):
        hk = core.DEFAULT_CONFIG["hotkeys"]
        self.assertEqual(core.resolve_hotkey(hk, "<f2>", "lb"), "lb_reset")
        self.assertEqual(core.resolve_hotkey(hk, "<f2>", "cx"), "cx_clear")

    def test_old_config_gets_new_keys(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"monitor": 2, "hotkeys": {"cx_read": "<f9>"}}))
            with mock.patch.object(core, "CONFIG_PATH", path):
                c = core.load_config()
            self.assertEqual(c["monitor"], 2)          # a deliberate choice stays
            self.assertEqual(c["hotkeys"]["cx_read"], "<f9>")
            self.assertEqual(c["hotkeys"]["rt_screen"], "<f7>")


class MonitorTests(unittest.TestCase):
    # Windows' main display is entry 2 here, as on the reporter's PC
    MONS = [{"left": -1920, "top": 0, "width": 4480, "height": 1440},
            {"left": -1920, "top": 0, "width": 1920, "height": 1080},
            {"left": 0, "top": 0, "width": 2560, "height": 1440}]

    def test_automatic_uses_game_window(self):
        m = core.pick_monitor(self.MONS, 0, center=(-900, 500))
        self.assertEqual(m["left"], -1920)

    def test_automatic_falls_back_to_main_display(self):
        self.assertEqual(core.pick_monitor(self.MONS, 0)["width"], 2560)

    def test_explicit_monitor_is_kept(self):
        self.assertEqual(core.pick_monitor(self.MONS, 1)["width"], 1920)

    def test_old_default_moves_to_automatic_once(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"monitor": 1}))
            with mock.patch.object(core, "CONFIG_PATH", path):
                self.assertEqual(core.load_config()["monitor"], 0)
                c = json.loads(path.read_text())
                c["monitor"] = 1                       # chosen on purpose later
                path.write_text(json.dumps(c))
                self.assertEqual(core.load_config()["monitor"], 1)


class ConfigTests(unittest.TestCase):
    def test_bad_values_fall_back_to_defaults(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "config.json"
            path.write_text(json.dumps({"hotkeys": None, "window_x": None, "monitor": "x",
                                        "opacity": 1, "region": {"left": 5}}))
            with mock.patch.object(core, "CONFIG_PATH", path):
                c = core.load_config()
            self.assertEqual(c["window_x"], 40)
            self.assertEqual(c["monitor"], 0)
            self.assertEqual(c["opacity"], 1)
            self.assertEqual(c["region"], {"left": 5})
            self.assertEqual(c["hotkeys"]["cx_read"], "<f1>")


class ExchangeAlertTests(unittest.TestCase):
    def test_alert_again_after_expiry(self):
        s = exchange.ExchangeState(cfg())
        t = time.time()
        legs = (pair("Divine Orb", "Exalted Orb", 1, 244), pair("Exalted Orb", "Reaver Catalyst", 40, 1),
                pair("Reaver Catalyst", "Divine Orb", 4.5, 1))
        for p in legs:
            s.add(dict(p), t)
        self.assertEqual(len(s.new_alerts(s.loops(t))), 1)
        later = t + 1000                      # everything expired
        s.new_alerts(s.loops(later))
        for p in legs:
            s.add(dict(p), later)
        self.assertEqual(len(s.new_alerts(s.loops(later))), 1)


class UpdaterTests(unittest.TestCase):
    def test_versions(self):
        self.assertGreater(updater.parse_version("1.10.0"), updater.parse_version("1.9.9"))
        self.assertFalse(updater.is_newer({"version": "0.0.1"}))

    def test_install_keeps_data(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            app = tmp / "app"
            (app / "luckys_tools").mkdir(parents=True)
            (app / "luckys_tools" / "__init__.py").write_text('__version__ = "0.1.0"\n')
            (app / "data").mkdir()
            (app / "data" / "config.json").write_text("{}")
            (app / "requirements.txt").write_text("mss\n")
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                z.writestr("repo-abc/luckys_tools/__init__.py", '__version__ = "9.0.0"\n')
                z.writestr("repo-abc/luckys_tools/new.py", "")
                z.writestr("repo-abc/README.md", "new")
                z.writestr("repo-abc/requirements.txt", "mss\n")
            fake = mock.MagicMock()
            fake.__enter__.return_value.read.return_value = buf.getvalue()
            with mock.patch.object(updater, "APP_DIR", app), \
                    mock.patch.object(updater, "DATA_DIR", app / "data"), \
                    mock.patch.object(updater, "PENDING", app / "data" / "pending.json"), \
                    mock.patch.object(updater.urllib.request, "urlopen", return_value=fake), \
                    mock.patch.object(updater, "install_requirements") as pip:
                updater.install({"zip": "https://example.invalid/x", "version": "9.0.0"})
            self.assertIn("9.0.0", (app / "luckys_tools" / "__init__.py").read_text())
            self.assertTrue((app / "luckys_tools" / "new.py").exists())
            self.assertTrue((app / "data" / "config.json").exists())
            pip.assert_not_called()
            self.assertTrue((app / "luckys_tools.prev" / "__init__.py").exists())
            pending = json.loads((app / "data" / "pending.json").read_text())
            self.assertEqual(pending["to"], "9.0.0")

    def test_install_rejects_wrong_archive(self):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("other/readme.txt", "x")
        fake = mock.MagicMock()
        fake.__enter__.return_value.read.return_value = buf.getvalue()
        with tempfile.TemporaryDirectory() as tmp, \
                mock.patch.object(updater, "APP_DIR", Path(tmp)), \
                mock.patch.object(updater, "PENDING", Path(tmp) / "pending.json"), \
                mock.patch.object(updater.urllib.request, "urlopen", return_value=fake):
            with self.assertRaises(ValueError):
                updater.install({"zip": "https://example.invalid/x", "version": "9.0.0"})


class LauncherTests(unittest.TestCase):
    def make(self, tmp, pending, broken=False, missing=False):
        import importlib.util
        root = Path(tmp)
        (root / "data").mkdir()
        (root / "luckys_tools.prev").mkdir()
        (root / "luckys_tools.prev" / "__init__.py").write_text("OLD = True\n")
        if not missing:
            (root / "luckys_tools").mkdir()
            (root / "luckys_tools" / "__init__.py").write_text("NEW = True\n")
        (root / "data" / "update_pending.json").write_text(json.dumps(pending))
        launcher = Path(__file__).resolve().parent.parent / "launch.py"
        spec = importlib.util.spec_from_file_location("launch_under_test", launcher)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.HERE, mod.DATA = root, root / "data"
        mod.PENDING = root / "data" / "update_pending.json"
        return mod, root

    def test_rolls_back_after_two_failed_starts(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, root = self.make(tmp, {"from": "1.0", "to": "2.0", "failures": 0})
            self.assertFalse(mod.check_pending_update())
            mod.record_failure("boom")
            mod.record_failure("boom")
            self.assertTrue(mod.check_pending_update())
            self.assertIn("OLD", (root / "luckys_tools" / "__init__.py").read_text())
            self.assertEqual((root / "data" / "skip_version.txt").read_text(), "2.0")

    def test_restores_after_interrupted_install(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, root = self.make(tmp, {"from": "1.0", "to": "2.0", "failures": 0}, missing=True)
            self.assertTrue(mod.check_pending_update())
            self.assertIn("OLD", (root / "luckys_tools" / "__init__.py").read_text())

    def test_healthy_starts_do_not_roll_back(self):
        with tempfile.TemporaryDirectory() as tmp:
            mod, root = self.make(tmp, {"from": "1.0", "to": "2.0", "failures": 0})
            for _ in range(5):                  # many quick launches, no crash
                self.assertFalse(mod.check_pending_update())
            self.assertIn("NEW", (root / "luckys_tools" / "__init__.py").read_text())


if __name__ == "__main__":
    unittest.main()
