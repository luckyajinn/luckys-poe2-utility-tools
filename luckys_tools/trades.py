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
from .exchange import FEE_RE, currency_score, short

TRADES_PATH = DATA_DIR / "trades.csv"
STATE_PATH = DATA_DIR / "trades_state.json"
HEADER = ["time", "session", "run", "leg", "give", "give_qty", "get", "get_qty",
          "gold", "gold_source", "source"]

# Text that marks a filled order. "Order Completed" is what PoE2 shows; the
# others cover wording changes and OCR that drops a word.
DONE_WORDS = ("ordercompleted", "completed", "complete", "fulfilled", "filled")
PARTIAL_WORDS = ("partial",)
NUM_RE = re.compile(r"(?<![\d:])(\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?(?![\d:])")
RATE_TOL = 0.08          # a trade matches a leg if its ratio is within 8%
QTY_TOL = 0.25           # and what it gave is within 25% of what was expected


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


def parse_orders(boxes, give_side="right"):
    """Filled orders on screen: [{"a", "a_qty", "b", "b_qty", "partial", "y"}].

    A row is every box on the same line as a "completed" marker. The two
    quantities are taken left to right; currency names are read when the row
    shows them as text (icons alone give None). Which side you gave is not
    known for sure from one row, so both are returned as left (a) and right
    (b), and orient() decides using the run or the give_side setting.
    """
    marks = [b for b in boxes if any(w in norm(b["text"]) for w in DONE_WORDS)
             and len(norm(b["text"])) <= 24]
    rows = []
    for m in sorted(marks, key=lambda b: b["yc"]):
        h = max(8, m["y1"] - m["y0"])
        if any(abs(r["y"] - m["yc"]) < h for r in rows):
            continue                            # same row read twice
        reach = 30 * h
        line = [b for b in boxes if b is not m and abs(b["yc"] - m["yc"]) <= 1.1 * h
                and abs(b["xc"] - m["xc"]) <= reach]
        line.sort(key=lambda b: b["x0"])
        qtys, names = [], []
        for b in line:
            words = norm(b["text"])
            if any(w in words for w in DONE_WORDS):
                continue
            nums = numbers_in(b["text"])
            if nums:
                qtys.append((b["xc"], nums[0]))
            if len(words) >= 4:
                score, name = currency_score(b["text"])
                if name and score >= 0.8:
                    names.append((b["xc"], name))
        if len(qtys) < 2:
            continue
        (xa, qa), (xb, qb) = qtys[0], qtys[-1]
        mid = (xa + xb) / 2
        left = [n for x, n in names if x < mid]
        right = [n for x, n in names if x >= mid]
        rows.append({"a": left[0] if left else None, "a_qty": qa,
                     "b": right[0] if right else None, "b_qty": qb,
                     "partial": any(any(w in norm(b["text"]) for w in PARTIAL_WORDS)
                                    for b in line + [m]),
                     "y": m["yc"]})
    return rows


def parse_gold(boxes):
    """Gold in the inventory panel, or None when the inventory is not open.

    The amount is the lowest plain number inside the panel below its
    "Inventory" heading. Item stack sizes sit higher up, in the grid.
    """
    inv = None
    for b in boxes:
        if norm(b["text"]) == "inventory":
            inv = b
            break
    if not inv:
        return None
    h = max(8, inv["y1"] - inv["y0"])
    best = None
    for b in boxes:
        txt = b["text"].replace(" ", "")
        if b["yc"] <= inv["y1"] or abs(b["xc"] - inv["xc"]) > 20 * h or b["yc"] > inv["y1"] + 45 * h:
            continue
        if not FEE_RE.match(txt):
            continue
        value = int(re.sub(r"[,.]", "", txt))
        key = (b["yc"], value)
        if best is None or key > best[0]:
            best = (key, value)
    return best[1] if best else None


# ---------------------------------------------------------------- matching

def oriented(row, give_side="right"):
    """The row as a trade, giving the side the setting says."""
    if give_side == "left":
        return {"give": row["a"], "give_qty": row["a_qty"], "get": row["b"], "get_qty": row["b_qty"]}
    return {"give": row["b"], "give_qty": row["b_qty"], "get": row["a"], "get_qty": row["a_qty"]}


def leg_fits(trade, step, expect_give):
    """Does a trade look like this leg of a run?"""
    if trade["give"] and trade["give"] != step["have"]:
        return False
    if trade["get"] and trade["get"] != step["want"]:
        return False
    plan_rate = step["get"] / step["give"]
    rate = trade["get_qty"] / trade["give_qty"]
    if abs(rate / plan_rate - 1) > RATE_TOL:
        return False
    return abs(trade["give_qty"] / expect_give - 1) <= QTY_TOL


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
        expect = prev["get_qty"] if prev else step["give"]
        for side in sides:
            t = oriented(row, side)
            if leg_fits(t, step, expect):
                t["give"], t["get"] = step["have"], step["want"]
                return i, t
        break                                    # legs fill in order
    return None


def order_key(row):
    return (row["a"] or "", row["a_qty"], row["b"] or "", row["b_qty"])


# ---------------------------------------------------------------- the book

def new_run(plan, cycle, now, gold=None, run_id=1):
    return {"id": run_id, "time": now, "cycle": list(cycle), "label": plan.get("label", ""),
            "steps": [dict(s) for s in plan["steps"]], "legs": [None] * len(plan["steps"]),
            "exp_start": plan["start"], "exp_end": plan["end"],
            "exp_gold": plan.get("gold") or 0.0, "gold_start": gold, "gold_end": None,
            "done": None}


def run_currency(run):
    return run["steps"][0]["have"]


def run_progress(run):
    return sum(1 for leg in run["legs"] if leg is not None)


def run_projection(run):
    """Where the run ends at the read rates, given the legs logged so far."""
    amount = None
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
                                if isinstance(k, list) and len(k) == 4})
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

    def found(self, rows, now, plans=(), give_side="right"):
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
                out.append({"row": r, "trade": oriented(r, give_side), "leg": None,
                            "start": None, "on": True})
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
        return count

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
            e_profit = run["exp_end"] - run["exp_start"]
            if unit is None:
                unpriced = True
            else:
                exp += e_profit * unit
                real += res["profit"] * unit
            gold_exp += run["exp_gold"]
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


def trade_text(t):
    give = short(t["give"]) if t.get("give") else "?"
    get = short(t["get"]) if t.get("get") else "?"
    return f"{t['give_qty']:,} {give} > {t['get_qty']:,} {get}"
