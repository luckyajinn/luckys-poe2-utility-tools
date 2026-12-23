"""Trade log: filled exchange orders, runs, and expected vs realized profit.

Logic only; the window lives in ui/views/exchange.py. It reads the screen and
nothing else: you collect and place every order yourself.

A run is a suggested run (see exchange.plan_runs) that you said you were doing,
or that the first logged trade matched. Each logged trade fills one leg. When
the last leg is in, the run is done and its realized profit and gold are set.
"""

import csv
import re
import time
from collections import Counter

from .core import DATA_DIR, load_json, norm, save_json
from .exchange import short

TRADES_PATH = DATA_DIR / "trades.csv"
STATE_PATH = DATA_DIR / "trades_state.json"
HEADER = ["time", "session", "run", "leg", "give", "give_qty", "get", "get_qty",
          "gold", "gold_source", "source"]

# An order card on the Currency Exchange, measured on a screenshot where the
# window's title sits 199 px above Place Order (scale 1.0):
#
#    Buying                         Selling
#   [icon]    2    <->    5    [icon]          <- quantities 56 px above status
#             1 : 2.50   1 : 2.50
#             ORDER COMPLETED                   <- status, centre of the card
#
# Buying (left) is what you get; Selling (right) is what you give.
REF_SPAN = 199.0                     # title to Place Order at scale 1.0
QTY_DX, QTY_DY, QTY_W, QTY_H = 49, -56, 64, 28
ICON_DX, ICON_DY, ICON_R = 134, -43, 27
DONE_WORDS = ("ordercompleted", "completed", "complete", "fulfilled")
LISTED_WORDS = ("orderlisted", "listed")
NUM_RE = re.compile(r"(?<![\d:])(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d:])")
RATE_TOL = 0.30          # a trade named by its icons matches a leg within 30% of the ratio
QTY_TOL = 0.50           # and within 50% of what the last leg gave you
STRICT_RATE = 0.08       # by quantities alone (names not read) it must be much closer
STRICT_QTY = 0.25
LOOP_WINDOW = 3 * 3600   # trades this close together can form a loop by themselves
ICON_SURE = 0.70         # an icon match this good names the currency
ICON_GUESS = 0.45        # this good: a guess, marked with "?" for you to check


# ---------------------------------------------------------------- reading

def numbers_in(text):
    """Quantities in a piece of OCR text. Clock times like 12:34 are skipped."""
    out = []
    for m in NUM_RE.finditer(text.replace(" ", "")):
        try:
            out.append(int(m.group(1).replace(",", "")))
        except ValueError:
            pass
    return [n for n in out if n > 0]


def card_scale(boxes, marks):
    """How big the exchange window is drawn, from its title and Place Order."""
    title = next((b for b in boxes if "currencyexchange" in norm(b["text"])), None)
    button = next((b for b in boxes if "placeorder" in norm(b["text"])), None)
    if title and button and button["yc"] > title["yc"]:
        return (button["yc"] - title["yc"]) / REF_SPAN
    if marks:                                   # status text is about 15 px tall
        return max(0.5, sum(m["y1"] - m["y0"] for m in marks) / len(marks) / 15)
    return 1.0


def find_marks(boxes):
    """Status lines of order cards: [(box, "done" or "listed")], one per card."""
    out = []
    for b in sorted(boxes, key=lambda b: (b["yc"], b["xc"])):
        t = norm(b["text"])
        if len(t) > 24:
            continue
        kind = "done" if any(w in t for w in DONE_WORDS) else \
            "listed" if any(w in t for w in LISTED_WORDS) else None
        if not kind:
            continue
        if kind == "listed" and t == "listed":
            # "ORDER" and "LISTED" read as two boxes: centre on both
            order = next((o for o in boxes if norm(o["text"]) == "order"
                          and abs(o["yc"] - b["yc"]) < 10 and 0 < b["x0"] - o["x1"] < 40), None)
            if order:
                b = dict(b, x0=order["x0"], xc=(order["x0"] + b["x1"]) / 2)
        h = b["y1"] - b["y0"]
        if any(abs(o["yc"] - b["yc"]) < h and abs(o["xc"] - b["xc"]) < 6 * h for o, _k in out):
            continue
        out.append((b, kind))
    return out


def box_number(boxes, x, y, w, h):
    """A plain number from screen OCR centred near (x, y), or None."""
    for b in boxes:
        if abs(b["xc"] - x) <= w * 0.6 and abs(b["yc"] - y) <= h * 0.6:
            t = b["text"].replace(" ", "")
            if re.fullmatch(r"\d{1,3}(?:,\d{3})+|\d+", t):
                return int(t.replace(",", ""))
    return None


def crop(img, x, y, w, h):
    H, W = img.shape[:2]
    x0, y0 = int(max(0, x - w / 2)), int(max(0, y - h / 2))
    x1, y1 = int(min(W, x + w / 2)), int(min(H, y + h / 2))
    if x1 - x0 < 4 or y1 - y0 < 4:
        return None
    return img[y0:y1, x0:x1]


def icon_names(img, x, y, r, lib):
    """[(score, name)] for the icon centred at (x, y), best first."""
    if lib is None or img is None:
        return []
    from .stash import pick_tier, tier_strokes
    c = crop(img, x, y, 2 * r, 2 * r)
    if c is None:
        return []
    c = c[..., :3].astype(float)
    matches = lib.match_on(c)
    name, score = pick_tier(matches, tier_strokes(c))
    if name and matches and name != matches[0][1]:
        matches = [(score, name)] + [m for m in matches if m[1] != name]
    return matches


def sure_name(matches):
    return matches[0][1] if matches and matches[0][0] >= ICON_SURE else None


def parse_orders(boxes, img=None, reader=None, lib=None):
    """Order cards on screen: filled ones in full, listed ones counted.

    Returns (rows, listed). Each row: {"a", "a_qty", "b", "b_qty", "a_icons",
    "b_icons", "y"}, where a is the Buying side (what you get) and b the
    Selling side (what you give). reader(crop) -> int reads one quantity
    (core.read_number); lib is a stash.IconLibrary for the currency names.
    """
    marks = find_marks(boxes)
    s = card_scale(boxes, [m for m, _k in marks])
    rows, listed = [], 0
    for m, kind in marks:
        if kind == "listed":
            listed += 1
            continue
        y = m["yc"] + QTY_DY * s
        qty = []
        for dx in (-QTY_DX, QTY_DX):
            x = m["xc"] + dx * s
            n = box_number(boxes, x, y, QTY_W * s, QTY_H * s)
            if n is None and img is not None and reader is not None:
                c = crop(img, x, y, QTY_W * s, QTY_H * s)
                n = reader(c) if c is not None else None
            qty.append(n)
        if not all(qty):
            continue
        iy = m["yc"] + ICON_DY * s
        a_icons = icon_names(img, m["xc"] - ICON_DX * s, iy, ICON_R * s, lib)
        b_icons = icon_names(img, m["xc"] + ICON_DX * s, iy, ICON_R * s, lib)
        rows.append({"a": sure_name(a_icons), "a_qty": qty[0], "b": sure_name(b_icons),
                     "b_qty": qty[1], "a_icons": a_icons[:4], "b_icons": b_icons[:4],
                     "y": m["yc"]})
    return rows, listed


def parse_gold(boxes):
    """Gold in the inventory panel, or None when the inventory is not open.

    The amount is the lowest number with thousands separators (or 4+ digits)
    inside the panel below its "Inventory" heading. Stack sizes and flask
    charges are short numbers, so they never count.
    """
    heads = [b for b in boxes if norm(b["text"]) in ("inventory", "nventory")]
    if not heads:
        return None
    inv = min(heads, key=lambda b: (norm(b["text"]) != "inventory", b["y0"]))
    h = max(8, inv["y1"] - inv["y0"])
    best = None
    for b in boxes:
        txt = b["text"].replace(" ", "")
        if b["yc"] <= inv["y1"] or abs(b["xc"] - inv["xc"]) > 20 * h \
                or b["yc"] > inv["y1"] + 60 * h:
            continue
        if not re.fullmatch(r"\d{1,3}(?:[,.]\d{3})+|\d{4,}", txt):
            continue
        value = int(re.sub(r"[,.]", "", txt))
        if best is None or b["yc"] > best[0]:
            best = (b["yc"], value)
    return best[1] if best else None


# ---------------------------------------------------------------- matching

def oriented(row, give_side="right"):
    """The row as a trade, giving the side the setting says."""
    if give_side == "left":
        return {"give": row["a"], "give_qty": row["a_qty"], "get": row["b"], "get_qty": row["b_qty"]}
    return {"give": row["b"], "give_qty": row["b_qty"], "get": row["a"], "get_qty": row["a_qty"]}


def leg_fits(trade, step, expect_give, strict=False):
    """Does a trade look like this leg of a run?

    expect_give None (the first leg) accepts any amount: you can start a run
    with more or less than suggested, and the expected result scales with it.
    """
    if trade["give"] and trade["give"] != step["have"]:
        return False
    if trade["get"] and trade["get"] != step["want"]:
        return False
    if not trade["give_qty"] or not trade["get_qty"]:
        return False
    plan_rate = step["get"] / step["give"]
    rate = trade["get_qty"] / trade["give_qty"]
    if abs(rate / plan_rate - 1) > (STRICT_RATE if strict else RATE_TOL):
        return False
    if expect_give is None:
        return True
    return abs(trade["give_qty"] / expect_give - 1) <= (STRICT_QTY if strict else QTY_TOL)


def match_row(row, run, give_side="right"):
    """(leg index, trade) for the first open leg of a run this row fits, else None.

    Both orientations are tried, the give_side setting first, so a wrong
    setting still matches a run.
    """
    if not run or run.get("done"):
        return None
    sides = [give_side, "left" if give_side == "right" else "right"]
    for i, step in enumerate(run["steps"]):
        if run["legs"][i] is not None:
            continue
        prev = run["legs"][i - 1] if i else None
        expect = prev["get_qty"] if prev else None
        # names from icons first; then quantities alone, in case an icon misread
        for use_names in (True, False):
            for side in sides:
                t = oriented(row, side)
                if not use_names:
                    t["give"] = t["get"] = None
                    if i == 0:
                        expect = step["give"]
                elif not (t["give"] and t["get"]):
                    continue
                if leg_fits(t, step, expect, strict=not use_names):
                    t["give"], t["get"] = step["have"], step["want"]
                    return i, t
        break                                    # legs fill in order
    return None


def order_key(row):
    """Quantities only: icon names can differ between two reads of one card."""
    return (row["a_qty"], row["b_qty"])


def name_trade(trade, row, edges=None, give_side="right"):
    """Fill in missing currency names: a pair you read with the same ratio
    first, then the icon match as a guess (trade["guess"] is set)."""
    if trade["give"] and trade["get"]:
        return trade
    gi, ge = ("b_icons", "a_icons") if give_side == "right" else ("a_icons", "b_icons")
    give_opts = [n for _s, n in row.get(gi, [])]
    get_opts = [n for _s, n in row.get(ge, [])]
    rate = trade["get_qty"] / trade["give_qty"]
    best = None
    for (have, want), e in (edges or {}).items():
        if trade["give"] and have != trade["give"] or trade["get"] and want != trade["get"]:
            continue
        err = abs(rate / e["rate"] - 1)
        # a pair whose icons also match wins over one that only has the ratio,
        # and may differ more: you can list an order away from the market ratio
        bonus = (have in give_opts[:3]) + (want in get_opts[:3])
        if err > (0.05, 0.25, 0.6)[bonus]:
            continue
        key = (bonus, -err)
        if best is None or key > best[0]:
            best = (key, have, want)
    if best:
        trade["give"], trade["get"] = best[1], best[2]
        return trade
    for side, opts in (("give", row.get(gi, [])), ("get", row.get(ge, []))):
        if not trade[side] and opts and opts[0][0] >= ICON_GUESS:
            trade[side] = opts[0][1]
            trade["guess"] = True
    return trade


# ---------------------------------------------------------------- the book

def new_run(plan, cycle, now, gold=None, run_id=1):
    return {"id": run_id, "time": now, "cycle": list(cycle), "label": plan.get("label", ""),
            "steps": [dict(s) for s in plan["steps"]], "legs": [None] * len(plan["steps"]),
            "exp_start": plan["start"], "exp_end": plan["end"],
            "exp_gold": plan.get("gold") or 0.0, "gold_start": gold, "gold_end": None,
            "done": None}


def run_start(run):
    """What the run really started with: the first leg's amount once logged."""
    first = run["legs"][0]
    return first["give_qty"] if first else run["exp_start"]


def run_expected(run):
    """Expected profit, scaled to what you really started with."""
    if run.get("exp_end") is None or not run["exp_start"]:
        return None
    return (run["exp_end"] / run["exp_start"] - 1) * run_start(run)


def run_expected_gold(run):
    if not run["exp_start"]:
        return run.get("exp_gold") or 0.0
    return (run.get("exp_gold") or 0.0) * run_start(run) / run["exp_start"]


def run_currency(run):
    return run["steps"][0]["have"]


def run_progress(run):
    return sum(1 for leg in run["legs"] if leg is not None)


def run_projection(run):
    """Where the run ends at the read rates, given the legs logged so far."""
    amount = run_start(run) if run["legs"][0] is None else None
    for step, leg in zip(run["steps"], run["legs"]):
        if leg is not None:
            amount = leg["get_qty"]
        else:
            if amount is None:
                amount = step["give"]
            amount = amount * step["get"] / step["give"]
    return amount


def run_result(run):
    """Realized profit in the run's start currency, and gold spent.

    Gold comes from the inventory reads at the start and end of the run when
    both exist and make sense, else from the fees read with each pair.
    """
    legs = [leg for leg in run["legs"] if leg is not None]
    if not legs:
        return None
    start = run["legs"][0]["give_qty"] if run["legs"][0] else run["exp_start"]
    end = run["legs"][-1]["get_qty"] if run["legs"][-1] else None
    profit = (end - start) if end is not None else None
    est = sum(leg.get("gold") or 0 for leg in legs)
    gold, source = est, "fees"
    if run.get("gold_start") is not None and run.get("gold_end") is not None:
        spent = run["gold_start"] - run["gold_end"]
        if 0 <= spent <= max(est * 3, run["exp_gold"] * 3, 1):
            gold, source = spent, "inventory"
    return {"start": start, "end": end, "profit": profit, "gold": gold,
            "gold_source": source}


class TradeBook:
    """Logged trades and runs for the current session, saved between starts."""

    def __init__(self, path=None, state_path=None):
        self.path = path or TRADES_PATH
        self.state_path = state_path or STATE_PATH
        st = load_json(self.state_path, {})
        if not isinstance(st, dict):
            st = {}
        self.session = int(st.get("session") or 1)
        self.session_start = float(st.get("session_start") or time.time())
        self.runs = [r for r in st.get("runs", []) if isinstance(r, dict) and "steps" in r]
        self.loose = [t for t in st.get("loose", []) if isinstance(t, dict)]
        self.visible = Counter({tuple(k): n for k, n in st.get("visible", [])
                                if isinstance(k, list) and len(k) == 2})
        self.gold = st.get("gold")                # {"value", "time"} last inventory read
        self.pending = []                         # rows waiting for confirm
        self.pending_time = 0.0
        self.last_done = None                     # (time, run) of the last finished run

    # -------------------------------------------------------- state

    def save(self):
        try:
            save_json(self.state_path, {
                "session": self.session, "session_start": self.session_start,
                "runs": self.runs[-40:], "loose": self.loose[-200:],
                "visible": [[list(k), n] for k, n in self.visible.items()],
                "gold": self.gold})
        except OSError:
            pass

    def new_session(self, now=None):
        self.session += 1
        self.session_start = now or time.time()
        self.runs, self.loose, self.pending = [], [], []
        self.last_done = None
        self.save()

    def active(self):
        for r in reversed(self.runs):
            if not r.get("done"):
                return r
        return None

    def set_gold(self, value, now):
        if value is None:
            return
        self.gold = {"value": value, "time": now}
        run = self.active()
        if run and run.get("gold_start") is None and run_progress(run) == 0:
            run["gold_start"] = value
        self.save()

    def start_run(self, plan, cycle, now):
        """Start a run from a suggested plan. An unfinished run is dropped."""
        old = self.active()
        if old and run_progress(old) == 0:
            self.runs.remove(old)
        elif old:
            old["done"] = now
            old["abandoned"] = True
        gold = self.gold["value"] if self.gold and now - self.gold["time"] < 600 else None
        run = new_run(plan, cycle, now, gold, run_id=max([r["id"] for r in self.runs] or [0]) + 1)
        self.runs.append(run)
        self.save()
        return run

    # -------------------------------------------------------- reading orders

    def found(self, rows, now, plans=(), give_side="right", edges=None):
        """Orders from a read. Returns the new ones, each with its match.

        A filled order stays on the list until you collect it, so an order
        seen on the last read is not offered again. One that left the list
        and comes back later counts as new.
        """
        seen = Counter(order_key(r) for r in rows)
        left = self.visible.copy()
        new = []
        for r in rows:
            k = order_key(r)
            if left[k] > 0:
                left[k] -= 1
                continue
            new.append(r)
        self.visible_next = seen
        out = []
        run = self.active()
        sim = None
        if run:
            sim = {"steps": run["steps"], "legs": list(run["legs"]), "done": None}
        for r in new:
            m = match_row(r, sim, give_side) if sim else None
            start = None
            if not m and not (sim and run_progress(sim) > 0):
                for plan, cycle in plans:            # does it start a suggested run?
                    trial = new_run(plan, cycle, now)
                    m = match_row(r, trial, give_side)
                    if m and m[0] == 0:
                        start, sim = (plan, cycle), trial
                        break
                    m = None
            if m:
                sim["legs"][m[0]] = m[1]
                out.append({"row": r, "trade": m[1], "leg": m[0], "start": start, "on": True})
            else:
                t = name_trade(oriented(r, give_side), r, edges, give_side)
                out.append({"row": r, "trade": t, "leg": None, "start": None, "on": True})
        self.pending = out
        self.pending_time = now
        return out

    def skip(self):
        self.visible = getattr(self, "visible_next", self.visible)
        self.pending = []
        self.save()

    def log(self, now, edges=None, prices=None):
        """Log the ticked pending trades. Returns how many were logged."""
        count = 0
        for p in self.pending:
            if not p["on"]:
                continue
            t = dict(p["trade"], time=now)
            fee = None
            e = (edges or {}).get((t["give"], t["get"])) if t["give"] and t["get"] else None
            if e and e.get("fee_per_have") is not None:
                fee = e["fee_per_have"] * t["give_qty"]
            t["gold"] = fee
            if p["start"]:
                self.start_run(p["start"][0], p["start"][1], now)
            run = self.active()
            if p["leg"] is not None and run and run["legs"][p["leg"]] is None:
                run["legs"][p["leg"]] = t
                t["run"], t["leg"] = run["id"], p["leg"]
                if all(leg is not None for leg in run["legs"]):
                    run["done"] = now
                    if self.gold and self.gold["time"] >= run["time"]:
                        run["gold_end"] = self.gold["value"]
                    self.last_done = (now, run)
            else:
                t["run"], t["leg"] = None, None
                t["value"] = loose_value(t, prices)
                self.loose.append(t)
            self.write(t)
            count += 1
        self.skip()
        if count:
            self.chain_loose(now, edges)
        return count

    def chain_loose(self, now, edges=None):
        """Trades outside a run that close a loop become a run of their own.

        Looks back from the newest trade outside a run for a chain where each
        trade gives what the one before got, ending in what the first gave
        (Divine > Exalted > Catalyst > Divine). Its expected result uses the
        rates you read for those pairs; with a pair unread, a run shows the
        realized result only. Returns the new run or None.
        """
        free = [t for t in self.loose if t.get("run") is None and t.get("give")
                and t.get("get") and now - t.get("time", now) <= LOOP_WINDOW]
        if len(free) < 2:
            return None
        chain = [free[-1]]
        for t in reversed(free[:-1]):
            if t["get"] != chain[0]["give"]:
                continue
            chain.insert(0, t)
            if chain[0]["give"] == chain[-1]["get"]:
                break
            if len(chain) >= 5:
                return None
        if len(chain) < 2 or chain[0]["give"] != chain[-1]["get"]:
            return None
        cycle = [t["give"] for t in chain]
        if len(set(cycle)) != len(cycle):
            return None
        steps, amount, gold, known = [], chain[0]["give_qty"], 0.0, True
        for t in chain:
            e = (edges or {}).get((t["give"], t["get"]))
            if e:
                steps.append({"have": t["give"], "want": t["get"],
                              "give": e["have_qty"], "get": e["want_qty"]})
                if e.get("fee_per_have") is not None:
                    gold += e["fee_per_have"] * amount
                amount *= e["rate"]
            else:
                known = False
                steps.append({"have": t["give"], "want": t["get"],
                              "give": t["give_qty"], "get": t["get_qty"]})
        start = chain[0]["give_qty"]
        plan = {"label": "your loop", "steps": steps, "start": start,
                "end": amount if known else None, "gold": gold if known else 0.0}
        run = new_run(plan, cycle, chain[0]["time"],
                      run_id=max([r["id"] for r in self.runs] or [0]) + 1)
        run["legs"] = [dict(t) for t in chain]
        run["done"] = now
        run["auto"] = True
        for t, leg in zip(chain, run["legs"]):
            t["run"] = leg["run"] = run["id"]
        ids = {id(t) for t in chain}
        self.loose = [t for t in self.loose if id(t) not in ids]
        self.runs.append(run)
        self.last_done = (now, run)
        self.save()
        return run

    def write(self, t):
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = not self.path.exists()
            with self.path.open("a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(HEADER)
                w.writerow([round(t["time"], 1), self.session, t.get("run") or "",
                            "" if t.get("leg") is None else t["leg"] + 1,
                            t["give"] or "", t["give_qty"], t["get"] or "", t["get_qty"],
                            "" if t.get("gold") is None else round(t["gold"]),
                            "fees" if t.get("gold") is not None else "", "read"])
        except OSError:
            pass                              # a CSV open in Excel must not stop logging

    # -------------------------------------------------------- totals

    def summary(self, prices=None):
        """Session totals in Divine where prices allow, else per currency."""
        exp = real = gold_exp = gold_real = 0.0
        rows = []
        unpriced = False
        for run in self.runs:
            if not run.get("done") or run.get("abandoned"):
                continue
            res = run_result(run)
            if not res or res["profit"] is None:
                continue
            cur = run_currency(run)
            unit = to_div(cur, prices)
            e_profit = run_expected(run)
            if e_profit is None:
                e_profit = res["profit"]          # no rate read for a leg: nothing to compare
            if unit is None:
                unpriced = True
            else:
                exp += e_profit * unit
                real += res["profit"] * unit
            gold_exp += run_expected_gold(run)
            gold_real += res["gold"]
            rows.append({"run": run, "result": res, "exp": e_profit, "unit": unit})
        loose = sum(t.get("value") or 0 for t in self.loose)
        return {"exp": exp, "real": real, "gold_exp": gold_exp, "gold_real": gold_real,
                "runs": rows, "loose": loose, "unpriced": unpriced}


def to_div(name, prices):
    if name == "Divine Orb":
        return 1.0
    v = prices.value(name) if prices else None
    return v


def loose_value(t, prices):
    """Profit of a trade outside a run, in Divine at poe.ninja prices."""
    if not prices or not t.get("give") or not t.get("get"):
        return None
    a, b = to_div(t["give"], prices), to_div(t["get"], prices)
    if a is None or b is None:
        return None
    return b * t["get_qty"] - a * t["give_qty"]


def short_name(name):
    return short(name) if name else "?"


def trade_text(t):
    give = short(t["give"]) if t.get("give") else "?"
    get = short(t["get"]) if t.get("get") else "?"
    return f"{t['give_qty']:,} {give} > {t['get_qty']:,} {get}"
