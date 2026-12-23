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


def row(give_qty, get_qty, y, give=None, get=None):
    """An order row as the game might draw it: what you get left, what you give right."""
    out = [box(f"{get_qty:,}", 300, y), box(f"{give_qty:,}", 600, y),
           box("Order Completed", 800, y, w=160)]
    if get:
        out.append(box(get, 380, y, w=140))
    if give:
        out.append(box(give, 680, y, w=140))
    return out


class FakePrices:
    def value(self, name, stack=1):
        v = {"Divine Orb": 1.0, "Chaos Orb": 1 / 27, "Exalted Orb": 1 / 245}.get(name)
        return v * stack if v is not None else None


class ParseTests(unittest.TestCase):
    def test_reads_only_completed_rows(self):
        boxes = row(20, 4850, 200) + row(4850, 121, 240) + [
            box("300", 600, 280), box("11", 300, 280), box("Waiting", 800, 280)]
        rows = trades.parse_orders(boxes)
        self.assertEqual(len(rows), 2)
        self.assertEqual((rows[0]["a_qty"], rows[0]["b_qty"]), (4850, 20))

    def test_reads_names_when_shown(self):
        rows = trades.parse_orders(row(300, 11, 200, give="Chaos Orb", get="Divine Orb"))
        t = trades.oriented(rows[0])
        self.assertEqual((t["give"], t["give_qty"], t["get"], t["get_qty"]),
                         ("Chaos Orb", 300, "Divine Orb", 11))

    def test_clock_is_not_a_quantity(self):
        self.assertEqual(trades.numbers_in("12:34"), [])
        self.assertEqual(trades.numbers_in("4,850"), [4850])

    def test_gold_in_inventory(self):
        boxes = [box("Inventory", 2100, 100), box("20", 1950, 400), box("7", 2000, 500),
                 box("1,204,500", 2200, 900), box("99", 500, 950)]
        self.assertEqual(trades.parse_gold(boxes), 1204500)
        self.assertIsNone(trades.parse_gold([box("1,204,500", 2200, 900)]))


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
            boxes += row(g, r, 200 + 40 * i)
        return trades.parse_orders(boxes)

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
        self.assertEqual((s["exp"], s["real"]), (7, 6))
        self.assertEqual(s["gold_exp"], 30333)

    def test_wrong_side_setting_still_matches_the_run(self):
        found = self.book.found(self.rows((20, 4850)), 1, plans=[(PLAN, CYCLE)],
                                give_side="left")
        self.assertEqual(found[0]["leg"], 0)

    def test_trade_outside_a_run_is_valued(self):
        rows = trades.parse_orders(row(300, 11, 200, give="Chaos Orb", get="Divine Orb"))
        b = self.book
        found = b.found(rows, 1)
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
