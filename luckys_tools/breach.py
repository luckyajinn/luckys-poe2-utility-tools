"""Breach: count the Hiveblood you pick up from the "+1,402 Hiveblood" popups.

While tracking is on, the app reads a box around your character (the middle
of the screen, where the popups rise) a couple of times a second. A popup
is the word "Hiveblood" with a white number left of its icon. The number is
read from its white pixels only, so a loot label behind it does not get in
the way.

One popup stays up for a second or two and rises in a straight line, so it
is followed by its place on screen: a reading in the same column, at or
above where it was last seen, is the same popup. While a popup is on screen
it is read again as fast as the OCR allows. Once it is gone (not seen for
GONE_SECONDS) it counts once, with the value best supported by its readings:
each reading votes with its confidence for the number it read (the screen
OCR's own text, like "+713", is one more reading), and a shorter reading
that is part of a longer one ("77" inside "771") backs it a little. The total is close, not exact: a popup hidden by effects for its
whole life is missed.
"""

import re
import time

from .core import DATA_DIR, load_json, save_json

BREACH_PATH = DATA_DIR / "breach.json"
GONE_SECONDS = 1.2        # a popup not seen for this long has faded: count it
MAX_SECONDS = 6.0         # count a popup after this long even if still "seen"
TEXT_CONF = 0.85          # weight of the screen OCR's own text ("+713") as a reading
PART_WEIGHT = 0.25        # a fragment ("77") backs a longer reading ("771") this much
MIN_SUPPORT = 0.6         # a popup needs this much confidence in total (one shaky read is not enough)
AGAIN_SECONDS = 4.0       # a popup like one just counted, in the same place, is that one again
MIN_VALUE = 10            # Hiveblood comes in hundreds: a lone 1 or 7 is gold or noise
# Part of the screen read, as fractions of the game window: the popups rise
# above the character, who stays in the middle.
AREA = (0.28, 0.10, 0.72, 0.58)     # left, top, right, bottom


def area_box(width, height):
    l, t, r, b = AREA
    return int(width * l), int(height * t), int(width * r), int(height * b)


def hiveblood_boxes(boxes):
    """Boxes holding the word Hiveblood, allowing for a 0 read for an o and
    the like ("Hiveblo0d")."""
    def letters(t):
        t = t.lower().translate(str.maketrans("01|5", "olls"))
        return re.sub(r"[^a-z]", "", t)
    return [b for b in boxes if "hiveblood" in letters(b["text"])]


PLUS_RE = re.compile(r"^\+\d{1,3}(?:[,.]\d{3})+$|^\+\d{2,6}$")


def white_number(img, x0, y0, x1, y1, h, reader):
    """The white "+number" in img[y0:y1, x0:x1], read from its white pixels.

    Only white, unsaturated pixels are kept, so orange or magenta loot labels
    and the red icon drop out. The digits are the tall shapes in the run that
    ends furthest right. A + sign (a shorter, squarish shape) must sit right
    before them, or it is not a popup amount and None is returned.
    """
    import cv2
    import numpy as np
    x0, y0 = max(0, int(x0)), max(0, int(y0))
    c = np.asarray(img)[y0:int(y1), x0:int(x1), :3].astype(int)
    if c.size == 0:
        return None
    white = ((c.min(axis=2) > 190) & (np.ptp(c, axis=2) < 50)).astype(np.uint8)
    n, lab, st, _c = cv2.connectedComponentsWithStats(white, connectivity=8)
    parts = [(int(st[i][0]), int(st[i][1]), int(st[i][2]), int(st[i][3]), i)
             for i in range(1, n) if st[i][4] >= 3]
    if not parts:
        return None
    dh = max(p[3] for p in parts)
    if dh < h * 0.35:
        return None
    digits = sorted(p for p in parts if p[3] >= 0.7 * dh and p[2] <= dh)
    if not digits:
        return None
    run = [digits[-1]]
    for p in reversed(digits[:-1]):
        if run[0][0] - (p[0] + p[2]) <= dh * 0.9:
            run.insert(0, p)
        else:
            break
    first = run[0][0]
    if not any(0.35 * dh <= p[3] <= 0.85 * dh and 0.35 * dh <= p[2] <= 1.1 * dh
               and -1 <= first - (p[0] + p[2]) <= dh * 0.9 for p in parts):
        return None                        # no + sign before the digits
    mask = np.isin(lab, [p[4] for p in run])
    ys, xs = np.where(mask)
    m = max(2, dh // 3)
    out = np.where(mask[..., None], 235, 25).astype(np.uint8)
    out = np.repeat(out, 3, axis=2)[max(0, ys.min() - m):ys.max() + m + 1,
                                    max(0, xs.min() - m):xs.max() + m + 1]
    value, conf = reader(out)
    return (value, conf) if value and 0 < value < 1_000_000 else None


def number_area(word):
    """Where the number sits for a "Hiveblood" word: left of the icon, which
    is about 1.6 word heights wide."""
    h = max(8, word["y1"] - word["y0"])
    x1 = word["x0"] - 1.6 * h
    return (x1 - 7 * h, word["y0"] - 0.3 * h, x1, word["y1"] + 0.3 * h, h)


def popup_number(img, word, reader):
    """The amount left of one "Hiveblood" word, or None."""
    x0, y0, x1, y1, h = number_area(word)
    r = white_number(img, x0, y0, x1, y1, h, reader)
    return r[0] if r else None


def read_popups(img, boxes, reader):
    """Every Hiveblood popup in an OCR'd image, as readings:
    {"value", "conf", "x", "y", "h"} with x, y the right end and middle of
    the number (the same point whichever way the popup was found).

    reader(crop) -> (number, confidence), core.read_number_scored in the app.
    Only "+number Hiveblood" counts: the word Hiveblood must be found, with a
    "+number" just left of its icon, read from the pixels (the + sign
    included) or as screen text ("+713"). A "+number" without the word, a
    gold pickup for one, is never read. When the OCR joins the word to a loot
    label that popup is missed rather than guessed.
    """
    out, areas = [], []

    def gold(b):
        # "+4,656 Gold": a gold pickup, same look. The word sits right of the number
        # on the same line (read loosely: "Goldo.", "Gol d").
        h = max(8, b["y1"] - b["y0"])
        for c in boxes:
            if c is b or abs(c["yc"] - b["yc"]) > 0.7 * h:
                continue
            if -0.5 * h <= c["x0"] - b["x1"] <= 6 * h and \
                    "gol" in re.sub(r"[^a-z]", "", c["text"].lower().replace("0", "o")):
                return True
        return False

    plus = [b for b in boxes if PLUS_RE.match(b["text"].replace(" ", "")) and not gold(b)]

    def in_area(b, a):
        return a[0] - a[4] <= b["xc"] <= a[2] + a[4] and a[1] <= b["yc"] <= a[3]

    def text_reading(b, x, y, h):
        # the screen OCR read the number too ("+713"): a second, independent reading
        v = int(re.sub(r"[^0-9]", "", b["text"]))
        return {"value": v, "conf": TEXT_CONF, "x": x, "y": y, "h": h, "src": "text"}

    for word in hiveblood_boxes(boxes):
        m = re.search(r"\+\s?(\d{1,3}(?:[,.]\d{3})+|\d{2,6})\D*hive", word["text"], re.I)
        if m:                              # "+713 Hiveblood" read as one box
            h = max(8, word["y1"] - word["y0"])
            frac = m.end(1) / max(1, len(word["text"]))
            x = word["x0"] + frac * (word["x1"] - word["x0"])
            v = int(re.sub(r"[^0-9]", "", m.group(1)))
            out.append({"value": v, "conf": TEXT_CONF, "x": x, "y": word["yc"], "h": h,
                        "src": "text"})
            r = white_number(img, word["x0"] - 0.3 * h, word["y0"] - 0.3 * h, x + 0.3 * h,
                             word["y1"] + 0.3 * h, h, reader)
            if r:
                out.append({"value": r[0], "conf": r[1], "x": x, "y": word["yc"], "h": h,
                            "src": "pixels"})
            continue
        a = number_area(word)
        areas.append(a)
        x, y = a[2], (a[1] + a[3]) / 2
        r = white_number(img, *a, reader)
        if r:
            out.append({"value": r[0], "conf": r[1], "x": x, "y": y, "h": a[4], "src": "pixels"})
        near = [b for b in plus if in_area(b, a)]
        if near:                           # the one right before the icon
            b = min(near, key=lambda b: abs(b["x1"] - a[2]))
            out.append(text_reading(b, x, y, a[4]))
    return out


TREE_RE = re.compile(r"hive\s*b\w*\s*[:;.]?\s*(\d[\d,.\s]*)", re.I)


def parse_tree(boxes):
    """The Hiveblood balance on the Genesis Tree panel ("Hiveblood: 100,000"),
    or None. A popup ("+713 Hiveblood") has the number before the word, so it
    never matches."""
    for b in boxes:
        text = b["text"].replace("0d", "od").replace("O", "o")
        m = TREE_RE.search(text)
        if m and "+" not in text[:m.start()]:
            digits = re.sub(r"[^0-9]", "", m.group(1))
            if digits:
                return int(digits)
    return None


def related(a, b):
    """Could two readings be the same number? Equal, one digit different, or
    one is part of the other (digits lost at an edge or as it faded)."""
    sa, sb = str(a), str(b)
    if sa == sb or sa in sb or sb in sa:
        return True
    if len(sa) == len(sb):
        return sum(x != y for x, y in zip(sa, sb)) == 1
    return False


same_popup = related


def best_value(reads):
    """The value a popup's readings [(value, conf)] support best.

    Each reading votes with its confidence for the number it read. A shorter
    reading that is part of a longer one ("77" in "771") also backs the
    longer one a little (PART_WEIGHT), which settles a lone full reading
    against a lone fragment. It is not enough to outvote readings that agree:
    digits get lost as a popup fades, but a stray mark can also add one
    (713 read once as 7131 next to a gold popup). Ties go to the longer number.
    """
    support = supports(reads)
    return max(support, key=lambda v: (round(support[v], 6), len(str(v))))


def supports(reads):
    """{value: support} for a popup's readings, as best_value weighs them."""
    support = {}
    for v, _c in reads:
        if v in support:
            continue
        sv = str(v)
        support[v] = sum(c for w, c in reads if w == v) + \
            PART_WEIGHT * sum(c for w, c in reads if w != v and str(w) in sv)
    return support


class Popup:
    """One popup followed across reads."""

    def __init__(self, r, now):
        self.x, self.y, self.h = r.get("x"), r.get("y"), r.get("h") or 20
        self.y0 = self.y              # where it was first seen (a new popup starts low)
        self.first = self.last = now
        self.reads = [(r["value"], r.get("conf", 0.5))]

    def takes(self, r, now):
        if now - self.last > GONE_SECONDS:
            return False
        if self.x is None or r.get("x") is None:
            return any(related(r["value"], v) for v, _c in self.reads)
        h = max(self.h, r.get("h") or 20)
        # same column; it rises, so not lower than last seen (a new popup at the
        # same spot starts below the old one)
        return abs(r["x"] - self.x) <= 2.5 * h and self.y - 12 * h <= r["y"] <= self.y + 1.0 * h

    def add(self, r, now):
        self.x = r.get("x", self.x)
        self.y = r.get("y", self.y)
        self.last = now
        self.reads.append((r["value"], r.get("conf", 0.5)))


class BreachState:
    """Hiveblood counted this run (since tracking was turned on) and session."""

    def __init__(self, cfg, path=None):
        self.cfg = cfg
        self.path = path or BREACH_PATH
        d = load_json(self.path, {})
        d = d if isinstance(d, dict) else {}
        self.session_total = int(d.get("session_total") or 0)
        self.session_start = float(d.get("session_start") or time.time())
        self.pickups = [p for p in d.get("pickups", []) if isinstance(p, list) and len(p) == 2]
        tree = d.get("tree")
        self.tree = tree if isinstance(tree, dict) and "value" in tree else None
        self.paused = False       # the game is not the window in front: nothing is read
        self.auto = False
        self.run_total = 0
        self.run_start = None
        self.run_count = 0
        self.last_found = 0.0
        self.open = []            # Popups still on screen, counted once they fade
        self.ignored = []         # [(time, value, why)] popups left out
        self.closed = []          # [(last seen, value, x, y, h)] popups just counted
        self.reads = []           # [(time, texts, [(value, conf)], counted)] for the debug window
        self.error = None

    def save(self):
        try:
            save_json(self.path, {"session_total": self.session_total,
                                  "session_start": self.session_start,
                                  "pickups": self.pickups[-300:], "tree": self.tree})
        except OSError:
            pass

    def set_auto(self, on, now=None):
        now = time.time() if now is None else now
        if not on:
            self.settle(now, force=True)
        self.auto = on
        self.error = None
        if on:
            self.run_total, self.run_count, self.run_start = 0, 0, now
            self.last_found = now
            self.open = []

    def reset(self, now=None):
        """New session: totals back to zero (a run in progress starts over too)."""
        now = time.time() if now is None else now
        self.session_total, self.session_start, self.pickups = 0, now, []
        self.run_total, self.run_count = 0, 0
        self.run_start = now if self.auto else None
        self.open = []
        self.save()

    def auto_expired(self, now):
        minutes = float(self.cfg.get("breach_off_minutes") or 0)
        return self.auto and minutes > 0 and now - self.last_found > minutes * 60

    def add(self, readings, now, texts=()):
        """Take the popups read at `now` (from read_popups, or bare values).
        Nothing is counted yet: see settle(). Returns the values counted by
        popups that faded before this read."""
        readings = [r if isinstance(r, dict) else {"value": r, "conf": 0.5} for r in readings]
        counted = self.settle(now)
        for r in readings:
            hits = [p for p in self.open if p.takes(r, now)]
            if hits:
                p = min(hits, key=lambda p: abs((p.y or 0) - (r.get("y") or 0)))
                p.add(r, now)
            else:
                self.open.append(Popup(r, now))
        if readings:
            self.last_found = now
        if texts or readings or counted:
            self.reads = (self.reads + [(now, list(texts),
                                         [(r["value"], round(r.get("conf", 0), 2),
                                           r.get("src", "pixels")) for r in readings],
                                         counted)])[-40:]
        return counted

    def settle(self, now, force=False):
        """Count the popups that faded (or all with force). Returns their values."""
        done = [p for p in self.open if force or now - p.last > GONE_SECONDS
                or now - p.first > MAX_SECONDS]
        if not done:
            return []
        self.open = [p for p in self.open if p not in done]
        counted = []
        self.closed = [c for c in self.closed if now - c[0] <= AGAIN_SECONDS + MAX_SECONDS]
        for p in sorted(done, key=lambda p: p.first):
            v = best_value(p.reads)
            why = None
            if v < MIN_VALUE:
                why = "a single digit, not Hiveblood"
            elif supports(p.reads)[v] < MIN_SUPPORT:
                why = "one weak reading"
            elif any(p.first - t <= AGAIN_SECONDS and related(v, cv) and
                     (p.x is None or cx is None or
                      (abs(p.x - cx) <= 2.5 * max(p.h, ch) and p.y0 <= cy + 0.5 * max(p.h, ch)))
                     for t, cv, cx, cy, ch in self.closed):
                why = "the popup just counted, seen again"
            if why:
                self.ignored = (self.ignored + [(round(p.last, 1), v, why)])[-20:]
                continue
            self.closed.append((p.last, v, p.x, p.y, p.h))
            counted.append(v)
            self.run_total += v
            self.run_count += 1
            self.session_total += v
            self.pickups.append([round(p.first, 1), v])
        if counted:
            self.save()
        return counted

    def waiting(self):
        """True while a popup is on screen: read again right away."""
        return bool(self.open)

    def set_tree(self, value, now):
        """The Genesis Tree showed this balance: the start for the estimate."""
        self.tree = {"value": int(value), "time": now}
        self.save()

    def balance(self):
        """(estimated Hiveblood now, picked up since the tree was read), or None:
        the tree's balance plus every pickup counted after it was read."""
        if not self.tree:
            return None
        since = sum(v for t, v in self.pickups if t >= self.tree["time"])
        return self.tree["value"] + since, since

    def per_hour(self, now):
        if not self.run_start or now - self.run_start < 60:
            return None
        return self.run_total * 3600 / (now - self.run_start)
