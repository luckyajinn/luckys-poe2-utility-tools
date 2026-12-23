"""Ritual: price the favours you copy with Ctrl+C and keep a long-term log.

How it is used: open a Ritual altar, press the "new screen" key, then hover
each favour and press Ctrl+C (the game's own copy). The game puts the item
text on the clipboard and this module reads it. Nothing here sends input to
the game.

Prices come from poe.ninja's public PoE2 economy data, in Divine Orbs.
"""

import csv
import json
import math
import re
import threading
import time
import urllib.parse
import urllib.request
from datetime import datetime

from .core import DATA_DIR, load_json, save_json

PRICES_PATH = DATA_DIR / "prices.json"
STATS_PATH = DATA_DIR / "ritual_stats.json"
LOG_PATH = DATA_DIR / "ritual_log.csv"

NINJA = "https://poe.ninja/poe2/api/economy"
EXCHANGE_TYPES = ["Currency", "Ritual", "Fragments", "Essences", "Runes", "Abyss", "Breach",
                  "Delirium", "Expedition", "SoulCores", "Idols", "UncutGems", "Verisium"]
UNIQUE_TYPES = ["UniqueAccessories", "UniqueArmours", "UniqueWeapons",
                "UniqueFlasks", "UniqueJewels", "UniqueCharms"]

# Top uniques the Rite of the Nameless can offer with Hour of the Nameless,
# plus anything priced at or above chase_min_div.
CHASE_NAMES = ["Mageblood", "Headhunter", "Kalandra's Touch", "Queen of the Forest",
               "Alpha's Howl", "Defiance of Destiny", "Yoke of Suffering", "Astramentis",
               "Dream Fragments", "Original Sin"]
ALWAYS_SHOWN = ["Mageblood", "Headhunter"]


# ---------------------------------------------------------------- prices

def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": "luckys-poe2-utility-tools",
                                               "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def current_league():
    leagues = _get(f"{NINJA}/leagues")
    return leagues[0]["id"]          # first entry is the current challenge league


def fetch_prices(league=None):
    """Return {"league", "time", "prices": {name: divine}} from poe.ninja."""
    league = league or current_league()
    q = urllib.parse.quote(league)
    prices, failed = {}, []
    for t in EXCHANGE_TYPES:
        try:
            d = _get(f"{NINJA}/exchange/current/overview?league={q}&type={t}")
        except Exception:
            failed.append(t)
            continue
        names = {i["id"]: i["name"] for i in d.get("items", [])}
        for line in d.get("lines", []):
            name = names.get(line.get("id"))
            if name and line.get("primaryValue") is not None:
                prices.setdefault(name, float(line["primaryValue"]))
        time.sleep(0.5)
    for t in UNIQUE_TYPES:
        try:
            d = _get(f"{NINJA}/stash/current/item/overview?league={q}&type={t}")
        except Exception:
            failed.append(t)
            continue
        for line in d.get("lines", []):
            name, val = line.get("name"), line.get("primaryValue")
            if not name or val is None or line.get("corrupted"):
                continue
            # several variants can share a name: keep the cheapest normal one
            prices[name] = min(prices.get(name, float(val)), float(val))
        time.sleep(0.5)
    if not prices:
        raise RuntimeError("poe.ninja returned no prices")
    return {"league": league, "time": time.time(), "prices": prices, "failed": failed}


class Prices:
    """Cached price table, refreshed in the background every hour."""

    def __init__(self, cfg):
        self.cfg = cfg
        cached = load_json(PRICES_PATH, {})
        self.data = cached if isinstance(cached, dict) and "prices" in cached else None
        self.error = None
        self.busy = False
        self.again = False

    def age(self, now=None):
        if not self.data:
            return None
        return (now or time.time()) - self.data["time"]

    def stale(self, now=None):
        age = self.age(now)
        return age is None or age > 3600

    def refresh_async(self):
        if self.busy:
            self.again = True        # e.g. the league changed mid-fetch
            return
        self.busy = True
        self.again = False

        def run():
            try:
                data = fetch_prices(self.cfg.get("league") or None)
                self.data = data
                self.error = None
                save_json(PRICES_PATH, data)
            except Exception as exc:
                self.error = f"Prices unavailable: {exc}"
            finally:
                self.busy = False
                if self.again:
                    self.refresh_async()
        threading.Thread(target=run, daemon=True).start()

    def value(self, name, stack=1):
        if not self.data or not name:
            return None
        v = self.data["prices"].get(name)
        return v * stack if v is not None else None


# ---------------------------------------------------------------- item text

def parse_item_text(text):
    """Read the text PoE2 puts on the clipboard for Ctrl+C over an item.

    Returns {"name", "base", "rarity", "cls", "stack", "cost"} or None when
    the text is not an item.
    """
    if not text or "Rarity:" not in text:
        return None
    lines = [l.strip() for l in text.replace("\r", "").split("\n")]
    head = []
    for l in lines:
        if l.startswith("--------"):
            break
        head.append(l)
    cls = next((l.split(":", 1)[1].strip() for l in head if l.startswith("Item Class:")), "")
    rarity = next((l.split(":", 1)[1].strip() for l in head if l.startswith("Rarity:")), "")
    names = [l for l in head if l and not l.startswith(("Item Class:", "Rarity:"))]
    if not names:
        return None
    name = names[0]
    base = names[1] if len(names) > 1 else names[0]
    stack = 1
    m = re.search(r"Stack Size:\s*([\d,]+)\s*/", text)
    if m:
        stack = int(m.group(1).replace(",", ""))
    return {"name": name, "base": base, "rarity": rarity, "cls": cls, "stack": stack,
            "cost": find_cost(text)}


def find_cost(text):
    """A Tribute cost written in text, for example 'Costs 1,400 Tribute'."""
    for line in (text or "").replace("\r", "").split("\n"):
        if "tribute" in line.lower():
            nums = re.findall(r"\d[\d,]*", line)
            if nums:
                return int(nums[-1].replace(",", ""))
    return None


def cost_from_boxes(boxes):
    """Tribute cost from OCR of the tooltip area, if the tooltip shows one."""
    for b in boxes:
        if "tribute" in b["text"].lower():
            cost = find_cost(b["text"])
            if cost:
                return cost
            # the number may be its own box on the same line
            same = [o for o in boxes if o is not b and abs(o["yc"] - b["yc"]) < 0.6 * (b["y1"] - b["y0"])
                    and re.fullmatch(r"[\d,]+", o["text"].strip())]
            if same:
                near = min(same, key=lambda o: abs(o["xc"] - b["xc"]))
                return int(near["text"].replace(",", ""))
    return None


# ---------------------------------------------------------------- odds

def _poisson_cdf(k, lam):
    """P(X <= k), summed in log space so large counts do not underflow."""
    if lam <= 0:
        return 1.0
    logs = [-lam + i * math.log(lam) - math.lgamma(i + 1) for i in range(k + 1)]
    top = max(logs)
    return min(1.0, math.exp(top) * sum(math.exp(x - top) for x in logs))


def poisson_range(count, tail=0.025):
    """Exact two-sided 95% range for a Poisson mean after seeing `count` events."""
    def solve(f, lo, hi):
        for _ in range(100):
            mid = (lo + hi) / 2
            if f(mid):
                hi = mid
            else:
                lo = mid
        return (lo + hi) / 2
    upper_cap = count * 10 + 20
    # lower: the smallest mean where seeing >= count is at least 2.5% likely
    low = solve(lambda m: 1 - _poisson_cdf(count - 1, m) >= tail, 0.0, upper_cap)
    # upper: the largest mean where seeing <= count is still at least 2.5% likely
    high = solve(lambda m: _poisson_cdf(count, m) <= tail, 0.0, upper_cap)
    return low, high


# ---------------------------------------------------------------- state

class RitualState:
    """Favours on the current screen, the session, and the all-time record."""

    def __init__(self, cfg, prices):
        self.cfg = cfg
        self.prices = prices
        self.items = []               # favours copied on this screen
        self.map = 1
        self.screen = 0               # screens this session
        self.session = {"screens": 0, "items": 0, "maps": 1, "best": 0.0,
                        "seconds": 0.0, "buy_value": 0.0}
        stats = load_json(STATS_PATH, {})
        self.stats = stats if isinstance(stats, dict) else {}
        self.stats.setdefault("screens", 0)
        self.stats.setdefault("items", 0)
        self.stats.setdefault("seen", {})
        self.stats.setdefault("best_sum", 0.0)     # best favour value per finished screen
        self.stats.setdefault("best_n", 0)
        self.stats.setdefault("active_seconds", 0.0)   # time spent between favour screens
        self.stats.setdefault("last_screen", {})       # screen number a chase item was last seen
        # screens counted while time was tracked: hours per item use only these,
        # so screens from before time tracking do not distort the hours
        self.stats.setdefault("timed_screens", 0)
        self.last_activity = None
        self.armed_until = 0.0
        self.last_clip = None
        self.error = None

    # -------------------------------------------------- keys

    def finish_screen(self):
        """Log the screen just left and add it to the running average."""
        for i in self.items:
            if not i.get("logged"):
                self.log(i)
                i["logged"] = True
        values = [i["value"] for i in self.items if i["value"] is not None]
        buys = [i["value"] for i in self.items if i["tag"] == "BUY" and i["value"]]
        if buys:                              # best BUY per screen: what you could take
            self.session["buy_value"] = self.session.get("buy_value", 0.0) + max(buys)
        if values:
            self.stats["best_sum"] += min(max(values), float(self.cfg.get("chase_min_div", 100)))
            self.stats["best_n"] += 1

    def average_best(self):
        """Your typical best favour per screen (chase items capped), or None."""
        n = self.stats.get("best_n", 0)
        return self.stats["best_sum"] / n if n >= 5 else None

    def reroll_advice(self):
        """'reroll', 'keep' or None, comparing this screen with your average."""
        avg = self.average_best()
        best = self.best()
        if avg is None or not best or best["value"] is None:
            return None
        if best["tag"] == "CHASE":
            return "keep"
        return "reroll" if best["value"] < avg else "keep"

    def track_time(self, now):
        """Count time between Ritual actions, ignoring breaks over 10 minutes."""
        if self.last_activity is not None and 0 < now - self.last_activity < 600:
            self.stats["active_seconds"] += now - self.last_activity
            self.session["seconds"] = self.session.get("seconds", 0.0) + now - self.last_activity
        self.last_activity = now

    def session_rates(self):
        """(screens per hour, best BUY value offered per hour) this session, or None."""
        hours = self.session.get("seconds", 0.0) / 3600
        if hours < 0.05:
            return None
        return self.session["screens"] / hours, self.session.get("buy_value", 0.0) / hours

    def hours(self):
        return self.stats.get("active_seconds", 0.0) / 3600

    def hours_per_screen(self):
        timed = self.stats.get("timed_screens", 0)
        return self.hours() / timed if timed >= 50 else None

    def chase_eta(self, count):
        """Plain text: how often you see an item, in screens and Ritual hours."""
        screens = self.stats.get("screens", 0)
        per = self.hours_per_screen()
        if not count:
            when = f" (about {screens * per:.1f} h)" if per else ""
            return f"none in {screens:,} screens{when}"
        text = f"1 in {screens / count:,.0f} screens"
        if per:
            text += f", about {screens / count * per:.1f} h each"
        return text

    def chase_odds(self, name, count):
        """A second line of honest numbers for a chase item, or None.

        Gives the exact 95% Poisson range for how many screens one sighting
        takes, the chance of at least one in the next 100 screens at your
        rate, and the current dry streak.
        """
        n = self.stats["screens"]
        if n < 200:
            return None
        if not count:
            return f"likely rarer than 1 in {n / 3:,.0f} screens"
        lo, hi = poisson_range(count)
        parts = [f"likely 1 in {n / hi:,.0f} to 1 in {n / lo:,.0f}",
                 f"{(1 - (1 - count / n) ** 100) * 100:.0f}% chance in the next 100 screens"]
        last = self.stats.get("last_screen", {}).get(name)
        if last is not None:
            parts.append(f"{n - last:,} screens since the last one")
        return "; ".join(parts)

    def new_screen(self, now=None):
        now = now or time.time()
        if self.last_activity is not None and 0 < now - self.last_activity < 600:
            self.stats["timed_screens"] = self.stats.get("timed_screens", 0) + 1
        self.track_time(now)
        self.finish_screen()
        self.items = []
        self.screen += 1
        self.session["screens"] += 1
        self.stats["screens"] += 1
        self.armed_until = now + 300          # accept copies for 5 minutes
        self.error = None
        self.save_stats()

    def next_map(self, now=None):
        self.track_time(now or time.time())
        self.finish_screen()
        self.save_stats()
        self.map += 1
        self.session["maps"] += 1
        self.items = []
        self.armed_until = 0.0

    def armed(self, now=None):
        return (now or time.time()) < self.armed_until

    # -------------------------------------------------- items

    def is_chase(self, name, value):
        limit = float(self.cfg.get("chase_min_div", 100))
        return name in ALWAYS_SHOWN or (value is not None and value >= limit)

    def tag(self, item):
        v = item["value"]
        if self.is_chase(item["name"], v):
            return "CHASE"
        if v is not None and v >= float(self.cfg.get("buy_min_div", 1.0)):
            return "BUY"
        return "SKIP"

    def add_text(self, text, now=None, fresh_copy=False):
        """A clipboard change. Returns the new item, or None if ignored.

        fresh_copy: the caller knows this is a new Ctrl+C (Windows clipboard
        sequence number), so the same text copied again still counts.
        """
        now = now or time.time()
        if text == self.last_clip and not fresh_copy:
            return None
        self.last_clip = text
        if not self.armed(now):
            return None
        info = parse_item_text(text)
        # Favours are uniques and omens/currency; other copies are not favours.
        if not info or info["rarity"] not in ("Unique", "Currency"):
            return None
        key = (info["name"], info["base"], info["stack"])
        if any((i["name"], i["base"], i["stack"]) == key for i in self.items):
            return None                       # copied twice on the same screen
        info["value"] = self.prices.value(info["name"], info["stack"])
        info["tag"] = self.tag(info)
        info["time"] = now
        self.items.append(info)
        self.armed_until = now + 300
        self.track_time(now)
        self.session["items"] += 1
        self.stats["items"] += 1
        self.stats["seen"][info["name"]] = self.stats["seen"].get(info["name"], 0) + 1
        if info["name"] in CHASE_NAMES or info["tag"] == "CHASE":
            self.stats.setdefault("last_screen", {})[info["name"]] = self.stats["screens"]
        if info["value"]:
            self.session["best"] = max(self.session["best"], info["value"])
        self.save_stats()
        return info

    def reprice(self):
        """Fill in values and tags after a price refresh."""
        for i in self.items:
            i["value"] = self.prices.value(i["name"], i["stack"])
            i["tag"] = self.tag(i)

    def set_cost(self, item, cost):
        if cost and item in self.items and not item.get("cost"):
            item["cost"] = cost

    def ranked(self):
        order = {"CHASE": 0, "BUY": 1, "SKIP": 2}
        # Divine per 100 Tribute only when every favour has a cost, so the
        # sort never mixes that with plain Divine values.
        all_costs = all(i.get("cost") for i in self.items)

        def score(i):
            v = i["value"] or 0
            return v / i["cost"] * 100 if all_costs else v
        return sorted(self.items, key=lambda i: (order[i["tag"]], -score(i)))

    def best(self):
        r = self.ranked()
        return r[0] if r else None

    # -------------------------------------------------- records

    def chase_record(self):
        """[(name, times seen)] for the two headline belts plus any chase seen."""
        names = list(ALWAYS_SHOWN) + [n for n in self.stats["seen"]
                                      if n in CHASE_NAMES and n not in ALWAYS_SHOWN]
        return [(n, self.stats["seen"].get(n, 0)) for n in names]

    def save_stats(self):
        try:
            save_json(STATS_PATH, self.stats)
        except OSError:
            pass

    def log(self, item):
        try:
            LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
            new = not LOG_PATH.exists()
            with LOG_PATH.open("a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["time", "map", "screen", "name", "base", "rarity", "stack",
                                "value_div", "tribute", "tag"])
                w.writerow([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), self.map,
                            self.stats["screens"], item["name"], item["base"], item["rarity"],
                            item["stack"], "" if item["value"] is None else round(item["value"], 3),
                            item.get("cost") or "", item["tag"]])
        except OSError:
            pass
