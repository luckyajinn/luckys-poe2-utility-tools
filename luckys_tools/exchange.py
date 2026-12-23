"""Currency Exchange: read rates with OCR and find loops between them.

Logic only; the window lives in ui.py. Nothing here sends input to the game.
"""

import csv
import difflib
import math
import re
import time
from fractions import Fraction

from .core import DATA_DIR, norm

HISTORY_PATH = DATA_DIR / "exchange_log.csv"
HISTORY_HEADER = ["time", "league", "have", "want", "have_qty", "want_qty", "rate"]

KNOWN_CURRENCIES = [
    "Exalted Orb", "Greater Exalted Orb", "Perfect Exalted Orb",
    "Divine Orb", "Orb of Annulment", "Chaos Orb", "Greater Chaos Orb",
    "Perfect Chaos Orb", "Regal Orb", "Greater Regal Orb", "Perfect Regal Orb",
    "Orb of Alchemy", "Vaal Orb", "Mirror of Kalandra", "Orb of Chance",
    "Orb of Augmentation", "Greater Orb of Augmentation",
    "Perfect Orb of Augmentation", "Orb of Transmutation",
    "Greater Orb of Transmutation", "Perfect Orb of Transmutation",
    "Gemcutter's Prism", "Glassblower's Bauble", "Artificer's Orb",
    "Fracturing Orb", "Hinekora's Lock", "Arcanist's Etcher",
    "Armourer's Scrap", "Blacksmith's Whetstone", "Scroll of Wisdom",
]

RATIO_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*[:;]\s*(\d[\d,]*(?:\.\d+)?)")
FEE_RE = re.compile(r"^\d{1,3}(?:[,.]\d{3})+$|^\d+$")



# OCR sometimes drops the small "I" of "I want" / "I have".
SHORT_KEYS = {"iwant": "want", "ihave": "have"}


def find_anchor(boxes, key):
    for b in boxes:
        if key in norm(b["text"]):
            return b
    alt = SHORT_KEYS.get(key)
    if alt:
        for b in boxes:
            if norm(b["text"]) == alt:
                return b
    return None


def to_number(s):
    return float(s.replace(",", ""))


def clean_name(raw):
    raw = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", raw)     # "BreachSplinter" from newer OCR
    cleaned = re.sub(r"[^A-Za-z' ]", " ", raw)
    return re.sub(r"\s+", " ", cleaned).strip()


def currency_score(text):
    """Best (score, known name) for a piece of OCR text."""
    low = clean_name(text).lower()
    if not low:
        return 0.0, None
    best = (0.0, None)
    words_set = set(low.split())
    tier = {"greater", "perfect"} & words_set
    for name in KNOWN_CURRENCIES:
        nwords = set(name.lower().replace("'", "' ").split())
        key = nwords - {"orb", "of", "greater", "perfect"}
        # "Divine" alone, or "Divine" with stray words, still means Divine Orb.
        if key and key <= words_set and tier == (nwords & {"greater", "perfect"}):
            best = (0.95, name)
    for name in sorted(KNOWN_CURRENCIES, key=len, reverse=True):
        n = name.lower()
        if n in low:
            return 1.0, name
        words = low.split()
        # compare against every run of words the same length as the name
        k = len(n.split())
        runs = [" ".join(words[i:i + k]) for i in range(max(1, len(words) - k + 1))]
        score = max(difflib.SequenceMatcher(None, r, n).ratio() for r in runs)
        if score > best[0]:
            best = (score, name)
    return best


def canonical_currency(boxes):
    """Pick the currency name from the boxes on one side of the window."""
    if not boxes:
        return None
    joined = " ".join(b["text"] for b in sorted(boxes, key=lambda b: b["x0"]))
    candidates = [joined] + [b["text"] for b in boxes]
    score, name = max((currency_score(c) for c in candidates), key=lambda s: s[0])
    if name and score >= 0.75:
        return name
    return clean_name(joined) or None


def parse_exchange(boxes):
    """Read one pair from OCR boxes. Returns a dict or raises ValueError."""
    want_lbl = find_anchor(boxes, "iwant")
    have_lbl = find_anchor(boxes, "ihave")
    order_btn = find_anchor(boxes, "placeorder")
    if not (want_lbl and have_lbl and order_btn):
        raise ValueError("Exchange window not found. Is it open and unobstructed?")

    mid_x = (want_lbl["xc"] + have_lbl["xc"]) / 2
    top = min(want_lbl["y1"], have_lbl["y1"])
    bottom = order_btn["y0"]

    # The market ratio sits inside the window: ignore clocks or chat
    # timestamps elsewhere on screen that also look like "12:34".
    span = have_lbl["x1"] - want_lbl["x0"]
    left, right = want_lbl["x0"] - 0.5 * span, have_lbl["x1"] + 0.5 * span
    title = find_anchor(boxes, "currencyexchange")
    upper = (title["y0"] if title else top - 400) - 20
    ratio = None
    for b in sorted(boxes, key=lambda b: b["yc"]):
        if not (left <= b["xc"] <= right and upper <= b["yc"] <= order_btn["y1"]):
            continue
        m = RATIO_RE.search(b["text"])
        if m:
            ratio = (to_number(m.group(1)), to_number(m.group(2)))
            break
    if not ratio or ratio[0] <= 0 or ratio[1] <= 0:
        raise ValueError("Could not read the market ratio.")

    row = [b for b in boxes
           if top < b["yc"] < bottom
           and len(re.findall(r"[A-Za-z]", b["text"])) >= 3]
    if not row:
        raise ValueError("Could not read the currency names.")
    # Keep only the line that looks most like currency names, so tooltips or
    # other text near the window are not mixed in.
    anchor = max(row, key=lambda b: currency_score(b["text"])[0])
    tol = 0.6 * (anchor["y1"] - anchor["y0"])
    row = [b for b in row if abs(b["yc"] - anchor["yc"]) <= tol]
    want = canonical_currency([b for b in row if b["xc"] < mid_x])
    have = canonical_currency([b for b in row if b["xc"] > mid_x])
    if not want or not have:
        raise ValueError("Could not read both currency names.")

    row_bottom = max(b["y1"] for b in row)
    fee = None
    for b in boxes:
        txt = b["text"].replace(" ", "")
        if row_bottom < b["yc"] < bottom and FEE_RE.match(txt) and abs(b["xc"] - mid_x) < 200:
            fee = int(re.sub(r"[,.]", "", txt))
            break

    want_qty, have_qty = ratio
    return {
        "want": want,
        "have": have,
        "want_qty": want_qty,
        "have_qty": have_qty,
        "rate": want_qty / have_qty,
        "fee_per_have": (fee / have_qty) if fee is not None else None,
        "fee": fee,
    }


def region_from_boxes(boxes, offset_x=0, offset_y=0):
    title = find_anchor(boxes, "currencyexchange")
    want_lbl = find_anchor(boxes, "iwant")
    have_lbl = find_anchor(boxes, "ihave")
    order_btn = find_anchor(boxes, "placeorder")
    if not (want_lbl and have_lbl and order_btn):
        return None
    top = (title["y0"] if title else want_lbl["y0"] - 100) - 30
    width = have_lbl["x1"] - want_lbl["x0"]
    left = want_lbl["x0"] - 0.25 * width
    right = have_lbl["x1"] + 0.25 * width
    bottom = order_btn["y1"] + 60
    return {
        "left": int(max(0, left + offset_x)),
        "top": int(max(0, top + offset_y)),
        "width": int(right - left),
        "height": int(bottom - top),
    }


def find_loops(edges, max_len):
    """edges: {(have, want): edge}. Returns loops sorted by margin, best first."""
    graph = {}
    for (have, want), e in edges.items():
        graph.setdefault(have, []).append(want)
    seen = set()
    loops = []

    def walk(path):
        node = path[-1]
        for nxt in graph.get(node, []):
            if nxt == path[0] and len(path) >= 2:
                cycle = list(path)
                k = cycle.index(min(cycle))
                key = tuple(cycle[k:] + cycle[:k])
                if key in seen:
                    continue
                seen.add(key)
                loops.append(evaluate(list(key), edges))
            elif nxt not in path and len(path) < max_len:
                walk(path + [nxt])

    for start in graph:
        walk([start])
    return sorted(loops, key=lambda l: l["margin"], reverse=True)


def evaluate(cycle, edges):
    amount = 1.0
    gold = 0.0
    gold_known = True
    for i, have in enumerate(cycle):
        want = cycle[(i + 1) % len(cycle)]
        e = edges[(have, want)]
        if e["fee_per_have"] is None:
            gold_known = False
        else:
            gold += e["fee_per_have"] * amount
        amount *= e["rate"]
    return {
        "cycle": cycle,
        "end_amount": amount,
        "margin": amount - 1.0,
        "gold": gold if gold_known else None,
    }


# ---------------------------------------------------------------- run sizes

def simulate(cycle, edges, start):
    """Trade whole items around a loop, starting with `start` of cycle[0].

    At each leg you only hand over what the next whole item costs, so the rest
    stays with you as a leftover. Returns the run or None if it stalls.
    """
    amount = start
    steps, leftovers, gold = [], {}, 0.0
    for i, have in enumerate(cycle):
        want = cycle[(i + 1) % len(cycle)]
        e = edges[(have, want)]
        rate = Fraction(str(e["want_qty"])) / Fraction(str(e["have_qty"]))
        get = math.floor(amount * rate)
        if get < 1:
            return None
        give = math.ceil(get / rate)
        if give < amount and i > 0:
            leftovers[have] = leftovers.get(have, 0) + amount - give
        if i == 0:
            start = give                    # no point bringing more than this
        if e.get("fee_per_have") is not None:
            gold += e["fee_per_have"] * give
        steps.append({"give": give, "have": have, "get": get, "want": want})
        amount = get
    return {"start": start, "end": amount, "profit": amount - start, "steps": steps,
            "leftovers": leftovers, "gold": gold, "margin": amount / start - 1}


def plan_runs(cycle, edges, max_start=1000):
    """Suggest run sizes that end close to the loop's full margin with few items.

    Whole items mean small runs lose part of the margin to rounding. Returns up
    to two runs that keep at least 90% of the margin: the smallest one (fewest
    items in each step, maybe with a few items left over) and the smallest one
    that leaves nothing over (even ending). Falls back to the best run found.
    """
    ideal = evaluate(cycle, edges)["margin"]
    if ideal <= 0:
        return []
    seen, runs = set(), []
    for n in range(1, int(max_start) + 1):
        run = simulate(cycle, edges, n)
        if not run or run["start"] in seen or run["profit"] < 1:
            continue
        seen.add(run["start"])
        run["keeps"] = run["margin"] / ideal
        runs.append(run)
    if not runs:
        return []
    good = [r for r in runs if r["keeps"] >= 0.90]
    picks = []
    fewest = good[0] if good else None                        # fewest items per step
    even = next((r for r in good if not r["leftovers"]), None)  # nothing left over
    for r, label in ((fewest, "fewest items"), (even, "even ending")):
        if r and r not in picks:
            r["label"] = label
            picks.append(r)
    if even and fewest is even:
        even["label"] = "fewest items, even ending"
    if not picks:
        best = max(runs, key=lambda r: (r["keeps"], -r["start"]))
        best["label"] = "best found"
        picks.append(best)
    return picks


def run_text(run):
    parts = [f"{run['steps'][0]['give']:,} {short(run['steps'][0]['have'])}"]
    parts += [f"{st['get']:,} {short(st['want'])}" for st in run["steps"]]
    return " > ".join(parts)


# ---------------------------------------------------------------- display

def short(name):
    return name.replace("Orb of ", "").replace(" Orb", "")


def fmt_num(x):
    if x >= 100:
        return f"{x:,.0f}"
    if x >= 10:
        return f"{x:.1f}".rstrip("0").rstrip(".")
    return f"{x:.2f}".rstrip("0").rstrip(".")


def rate_text(have, want, rate):
    """Always show the side that is 1: '1 Divine = 244 Exalted', '40 Exalted = 1 Reaver'."""
    if rate >= 1:
        return f"1 {short(have)} = {fmt_num(rate)} {short(want)}"
    return f"{fmt_num(1 / rate)} {short(have)} = 1 {short(want)}"


def route_text(cycle):
    return " > ".join(short(n) for n in cycle + [cycle[0]])


def clock(seconds):
    seconds = max(0, int(seconds))
    return f"{seconds // 60}:{seconds % 60:02d}"


# ---------------------------------------------------------------- history

class RateHistory:
    """Every rate you read, kept in data/exchange_log.csv, with recent ranges."""

    def __init__(self, path=None, days=7):
        self.path = path or HISTORY_PATH
        self.days = days
        self.rows = {}                       # (have, want) -> [(time, rate)]
        cutoff = time.time() - days * 86400
        self.league = ""
        try:
            with self.path.open(encoding="utf-8") as f:
                for r in csv.DictReader(f):
                    try:                      # skip a cut-off or hand-edited row
                        t, rate = float(r["time"]), float(r["rate"])
                        key = (r.get("league") or "", r["have"], r["want"])
                    except (ValueError, KeyError, TypeError):
                        continue
                    if t >= cutoff and None not in key:
                        self.rows.setdefault(key, []).append((t, rate))
        except (OSError, csv.Error):
            pass

    def add(self, pair, league=""):
        self.league = league
        self.rows.setdefault((league, pair["have"], pair["want"]), []).append(
            (pair["time"], pair["rate"]))
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            new = not self.path.exists()
            with self.path.open("a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(HISTORY_HEADER)
                w.writerow([round(pair["time"], 1), league, pair["have"], pair["want"],
                            pair["have_qty"], pair["want_qty"], round(pair["rate"], 8)])
        except OSError:
            pass                             # a locked CSV must not stop reading

    def range_text(self, have, want, now=None):
        """'7d: 238 to 251 (12 reads)' in the same units as rate_text, or ''."""
        now = now or time.time()
        rates = [r for t, r in self.rows.get((self.league, have, want), [])
                 if now - t <= self.days * 86400]
        if len(rates) < 2:
            return ""
        lo, hi = min(rates), max(rates)
        if sum(rates) / len(rates) >= 1:      # one orientation for the whole range
            a, b = lo, hi
        else:                                # shown as "N have = 1 want"
            a, b = 1 / hi, 1 / lo
        return f"{self.days}d: {fmt_num(a)} to {fmt_num(b)} ({len(rates)} reads)"


# ---------------------------------------------------------------- state

class ExchangeState:
    """Stored rates plus everything the window needs to draw."""

    def __init__(self, cfg, history=None):
        self.cfg = cfg
        self.history = history
        if history is not None:
            history.league = cfg.get("league") or ""
        self.edges = {}            # (have, want) -> pair dict with "time"
        self.last = None           # last pair read
        self.error = None          # last error text, cleared by a good read
        self.alerted = set()
        self._plans = {}

    def add(self, pair, now=None):
        pair["time"] = now if now is not None else time.time()
        self.edges[(pair["have"], pair["want"])] = pair
        self.last = pair
        self.error = None
        if self.history is not None:
            self.history.add(pair, self.cfg.get("league") or "")

    def clear(self):
        self.edges.clear()
        self.alerted.clear()
        self.last = None
        self.error = None

    def max_age(self):
        return float(self.cfg["max_age_seconds"])

    def fresh(self, now):
        return {k: e for k, e in self.edges.items() if now - e["time"] <= self.max_age()}

    def time_left(self, edge, now):
        return self.max_age() - (now - edge["time"])

    def loops(self, now):
        fresh = self.fresh(now)
        out = find_loops(fresh, int(self.cfg["max_loop_length"]))
        for lp in out:
            legs = [fresh[(a, lp["cycle"][(i + 1) % len(lp["cycle"])])]
                    for i, a in enumerate(lp["cycle"])]
            lp["expires_in"] = min(self.time_left(e, now) for e in legs)
        return out

    def plan_start(self, cycle):
        """Rotate a loop so runs start with the currency named in settings."""
        want = norm(self.cfg.get("plan_start") or "")
        if want:
            for i, name in enumerate(cycle):
                if want in norm(name):
                    return cycle[i:] + cycle[:i]
        return list(cycle)

    def plans(self, loop, now):
        """Run sizes for a loop, cached until one of its rates changes."""
        fresh = self.fresh(now)
        cyc = self.plan_start(loop["cycle"])
        legs = tuple((a, cyc[(i + 1) % len(cyc)]) for i, a in enumerate(cyc))
        key = tuple((leg, fresh[leg]["want_qty"], fresh[leg]["have_qty"]) for leg in legs) \
            + (int(self.cfg.get("plan_max_start", 1000)),)
        if key not in self._plans:
            if len(self._plans) > 50:
                self._plans.clear()
            self._plans[key] = plan_runs(cyc, fresh, self.cfg.get("plan_max_start", 1000))
        return self._plans[key]

    def progress(self, now):
        """When no loop is complete: (legs read, have, want) of the leg to read next.

        Follows the chain forward from the last pair read using fresh rates.
        The missing leg is the one that closes the chain back to its start.
        """
        fresh = self.fresh(now)
        if not self.last or (self.last["have"], self.last["want"]) not in fresh:
            return None
        # walk back to find where the chain starts
        chain = [self.last["have"], self.last["want"]]
        by_want = {w: h for (h, w) in fresh}
        by_have = {h: w for (h, w) in fresh}
        while chain[0] in by_want and by_want[chain[0]] not in chain:
            chain.insert(0, by_want[chain[0]])
        while chain[-1] in by_have and by_have[chain[-1]] not in chain:
            chain.append(by_have[chain[-1]])
        return len(chain) - 1, chain[-1], chain[0]

    def new_alerts(self, loops):
        """Loops that just crossed the alert threshold."""
        threshold = float(self.cfg["alert_margin_pct"]) / 100
        # Forget loops that dropped out (expired rates), so a later good read alerts again.
        self.alerted &= {tuple(lp["cycle"]) for lp in loops}
        hits = []
        for lp in loops:
            key = tuple(lp["cycle"])
            if lp["margin"] >= threshold:
                if key not in self.alerted:
                    self.alerted.add(key)
                    hits.append(lp)
            else:
                self.alerted.discard(key)
        return hits
