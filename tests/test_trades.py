import tempfile
import unittest
from pathlib import Path

from luckys_tools import trades


def box(text, x, y, w=120, h=24):
    return {"text": text, "x0": x - w / 2, "x1": x + w / 2, "y0": y - h / 2,
            "y1": y + h / 2, "xc": x, "yc": y}


# The "Even ending" run from the mockup: 20 Divine > 4,880 Ex > 122 Reaver > 27 Div
PLAN = {"label": "even ending", "start": 20, "end": 27, "gold": 30333,
        "steps": [{"give": 20, "have": "Divine Orb", "get": 4880, "want": "Exalted Orb"},
                  {"give": 4880, "have": "Exalted Orb", "get": 122, "want": "Reaver Catalyst"},
                  {"give": 122, "have": "Reaver Catalyst", "get": 27, "want": "Divine Orb"}]}
CYCLE = ["Divine Orb", "Exalted Orb", "Reaver Catalyst"]


def row(give_qty, get_qty, y, x=450, status="Order Completed"):
    """An order card as the game draws it: Buying (what you get) left,
    Selling (what you give) right, status line 56 px under the quantities."""
    return [box(f"{get_qty:,}", x - 49, y - 56, w=40), box(f"{give_qty:,}", x + 49, y - 56, w=40),
            box("1:2.50", x - 40, y - 24, w=50, h=12), box(status, x, y, w=160, h=15)]


class FakePrices:
    def value(self, name, stack=1):
        v = {"Divine Orb": 1.0, "Chaos Orb": 1 / 27, "Exalted Orb": 1 / 245}.get(name)
        return v * stack if v is not None else None


class ParseTests(unittest.TestCase):
    def test_reads_only_completed_cards(self):
        boxes = row(20, 4850, 200) + row(4850, 121, 320) + row(300, 11, 440, status="ORDER LISTED")
        rows, listed = trades.parse_orders(boxes)
        self.assertEqual(len(rows), 2)
        self.assertEqual(listed, 1)
        self.assertEqual((rows[0]["a_qty"], rows[0]["b_qty"]), (4850, 20))

    def test_split_listed_status_counts_once(self):
        boxes = [box("ORDER", 420, 488, w=50, h=13), box("LISTED", 465, 488, w=40, h=13)]
        self.assertEqual(trades.parse_orders(boxes)[1], 1)

    def test_scale_from_window(self):
        # window drawn 1.28x bigger (1440p): title to Place Order 255 px
        s = 199 * 1.28
        boxes = [box("CURRENCY EXCHANGE", 650, 100), box("PLACE ORDER", 650, 100 + s),
                 box("2", 450 - 49 * 1.28, 700 - 56 * 1.28, w=12),
                 box("5", 450 + 49 * 1.28, 700 - 56 * 1.28, w=12),
                 box("ORDER COMPLETED", 450, 700, w=200, h=20)]
        rows, _ = trades.parse_orders(boxes)
        self.assertEqual((rows[0]["a_qty"], rows[0]["b_qty"]), (2, 5))

    def test_reader_fills_quantities_ocr_missed(self):
        import numpy as np
        boxes = [box("Order Completed", 450, 300, w=160, h=15)]
        img = np.zeros((600, 900, 3), np.uint8)
        calls = iter([2, 5])
        rows, _ = trades.parse_orders(boxes, img, reader=lambda c: next(calls))
        self.assertEqual((rows[0]["a_qty"], rows[0]["b_qty"]), (2, 5))

    def test_names_from_a_pair_read_with_the_same_ratio(self):
        rows, _ = trades.parse_orders(row(5, 2, 300))
        edges = {("Breach Splinter", "Exalted Orb"): {"rate": 0.4},
                 ("Chaos Orb", "Divine Orb"): {"rate": 0.037}}
        t = trades.name_trade(trades.oriented(rows[0]), rows[0], edges)
        self.assertEqual((t["give"], t["get"]), ("Breach Splinter", "Exalted Orb"))
        self.assertNotIn("guess", t)

    def test_icon_guess_when_nothing_else(self):
        r = {"a": None, "a_qty": 2, "b": None, "b_qty": 5,
             "a_icons": [(0.6, "Exalted Orb")], "b_icons": [(0.48, "Breach Splinter")]}
        t = trades.name_trade(trades.oriented(r), r, {})
        self.assertEqual((t["give"], t["get"], t["guess"]), ("Breach Splinter", "Exalted Orb", True))

    def test_clock_is_not_a_quantity(self):
        self.assertEqual(trades.numbers_in("12:34"), [])
        self.assertEqual(trades.numbers_in("4,850"), [4850])

    def test_gold_in_inventory(self):
        boxes = [box("INVENTORY", 1653, 72, h=17), box("INVENTORY", 1449, 86, h=14),
                 box("300", 1400, 627), box("83", 1456, 628), box("8,170,192", 1395, 918),
                 box("2", 1712, 1005)]
        self.assertEqual(trades.parse_gold(boxes), 8170192)
        self.assertIsNone(trades.parse_gold([box("8,170,192", 1395, 918)]))


class BookTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.book = trades.TradeBook(d / "t.csv", d / "s.json")

    def tearDown(self):
        self.tmp.cleanup()

    def rows(self, *specs):
        boxes = []
        for i, (g, r) in enumerate(specs):
            boxes += row(g, r, 200 + 120 * i)
        return trades.parse_orders(boxes)[0]

    def test_first_trade_starts_a_run_and_legs_fill(self):
        b = self.book
        b.set_gold(1_000_000, 0)
        found = b.found(self.rows((20, 4850)), 1, plans=[(PLAN, CYCLE)])
        self.assertEqual(found[0]["leg"], 0)
        self.assertEqual(found[0]["trade"]["give"], "Divine Orb")
        b.log(1)
        run = b.active()
        self.assertEqual(trades.run_progress(run), 1)
        self.assertEqual(run["gold_start"], 1_000_000)
        self.assertAlmostEqual(trades.run_projection(run), 4850 * 122 / 4880 * 27 / 122, 3)

        # the same filled order is still on the list: nothing new
        self.assertEqual(b.found(self.rows((20, 4850)), 2), [])
        # leg 2 and 3 fill
        found = b.found(self.rows((20, 4850), (4850, 121), (121, 26)), 3)
        self.assertEqual([f["leg"] for f in found], [1, 2])
        b.set_gold(969_900, 3)
        b.log(4)
        self.assertIsNone(b.active())
        res = trades.run_result(b.runs[-1])
        self.assertEqual((res["start"], res["end"], res["profit"]), (20, 26, 6))
        self.assertEqual((res["gold"], res["gold_source"]), (30_100, "inventory"))
        s = b.summary(FakePrices())
        self.assertAlmostEqual(s["exp"], 7)
        self.assertAlmostEqual(s["real"], 6)
        self.assertEqual(s["gold_exp"], 30333)

    def named(self, give, give_qty, get, get_qty, y=0):
        return {"a": get, "a_qty": get_qty, "b": give, "b_qty": give_qty,
                "a_icons": [], "b_icons": [], "y": y}

    def test_own_amount_and_rate_still_make_a_run_and_expected_scales(self):
        b = self.book
        # half the suggested Divine, at a ratio 10% worse than read
        found = b.found([self.named("Divine Orb", 10, "Exalted Orb", 2196)], 1,
                        plans=[(PLAN, CYCLE)])
        self.assertEqual(found[0]["leg"], 0)
        b.log(1)
        found = b.found([self.named("Divine Orb", 10, "Exalted Orb", 2196),
                         self.named("Exalted Orb", 2196, "Reaver Catalyst", 55, 1),
                         self.named("Reaver Catalyst", 55, "Divine Orb", 12, 2)], 2)
        self.assertEqual([f["leg"] for f in found], [1, 2])
        b.log(2)
        run = b.runs[-1]
        self.assertTrue(run["done"])
        self.assertAlmostEqual(trades.run_expected(run), (27 / 20 - 1) * 10)
        self.assertEqual(trades.run_result(run)["profit"], 2)
        s = b.summary(FakePrices())
        self.assertEqual(len(s["runs"]), 1)

    def test_a_loop_of_single_trades_becomes_a_run(self):
        b = self.book
        edges = {("Divine Orb", "Exalted Orb"): {"rate": 244, "have_qty": 1, "want_qty": 244,
                                                 "fee_per_have": 500},
                 ("Exalted Orb", "Divine Orb"): {"rate": 1 / 240, "have_qty": 240,
                                                 "want_qty": 1, "fee_per_have": 2}}
        b.found([self.named("Divine Orb", 5, "Exalted Orb", 1220)], 1, edges=edges)
        b.log(1, edges)
        self.assertEqual((len(b.runs), len(b.loose)), (0, 1))
        b.found([self.named("Divine Orb", 5, "Exalted Orb", 1220),
                 self.named("Exalted Orb", 1220, "Divine Orb", 6, 1)], 2, edges=edges)
        b.log(2, edges)
        self.assertEqual((len(b.runs), len(b.loose)), (1, 0))
        run = b.runs[0]
        self.assertTrue(run["auto"] and run["done"])
        self.assertAlmostEqual(trades.run_expected(run), 5 * 244 / 240 - 5)
        self.assertEqual(trades.run_result(run)["profit"], 1)
        self.assertEqual(b.last_done[1], run)

    def test_unrelated_single_trades_stay_single(self):
        b = self.book
        b.found([self.named("Divine Orb", 5, "Exalted Orb", 1220),
                 self.named("Chaos Orb", 50, "Exalted Orb", 300, 1)], 1)
        b.log(1)
        self.assertEqual((len(b.runs), len(b.loose)), (0, 2))

    def test_wrong_side_setting_still_matches_the_run(self):
        found = self.book.found(self.rows((20, 4850)), 1, plans=[(PLAN, CYCLE)],
                                give_side="left")
        self.assertEqual(found[0]["leg"], 0)

    def test_trade_outside_a_run_is_valued(self):
        rows = trades.parse_orders(row(300, 11, 200))[0]
        b = self.book
        found = b.found(rows, 1, edges={("Chaos Orb", "Divine Orb"): {"rate": 11 / 300}})
        self.assertIsNone(found[0]["leg"])
        b.log(1, prices=FakePrices())
        self.assertAlmostEqual(b.loose[0]["value"], 11 - 300 / 27, 6)

    def test_order_that_leaves_and_returns_is_new(self):
        b = self.book
        b.found(self.rows((300, 11)), 1)
        b.skip()
        self.assertEqual(b.found(self.rows((300, 11)), 2), [])
        b.skip()
        b.found([], 3)
        b.skip()
        self.assertEqual(len(b.found(self.rows((300, 11)), 4)), 1)

    def test_unticked_rows_are_not_logged(self):
        b = self.book
        found = b.found(self.rows((300, 11), (20, 4850)), 1)
        found[0]["on"] = False
        self.assertEqual(b.log(1), 1)
        self.assertEqual(len(b.path.read_text().splitlines()), 2)    # header + 1

    def test_state_survives_a_restart(self):
        b = self.book
        b.found(self.rows((20, 4850)), 1, plans=[(PLAN, CYCLE)])
        b.log(1)
        again = trades.TradeBook(b.path, b.state_path)
        self.assertEqual(trades.run_progress(again.active()), 1)
        self.assertEqual(again.found(self.rows((20, 4850)), 2), [])


if __name__ == "__main__":
    unittest.main()
