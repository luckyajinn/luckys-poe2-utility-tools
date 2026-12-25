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
    """The white number in img[y0:y1, x0:x1], read from its white pixels only.

    Only white, unsaturated pixels are kept, so orange or magenta loot labels
    and the red icon drop out. The digits are the tall shapes in the run that
    ends furthest right; the + sign and the comma are shorter and left out.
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
    Found by the word "Hiveblood", or, when the OCR joined that word to a
    loot label, by a box that is only "+1,158": a plus sign and a number with
    nothing else. Damage numbers have no plus sign, and item text has words.
    Gold pickups look the same ("+4,656 Gold") and are left out by the word
    Gold beside them.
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
    for b in plus:
        if any(in_area(b, a) for a in areas):
            continue                       # already read through its "Hiveblood" word
        h = max(8, b["y1"] - b["y0"])
        r = white_number(img, b["x0"] - 0.3 * h, b["y0"] - 0.3 * h, b["x1"] + 0.3 * h,
                         b["y1"] + 0.3 * h, h, reader)
        if r:
            out.append({"value": r[0], "conf": r[1], "x": b["x1"], "y": b["yc"], "h": h,
                        "src": "pixels"})
        out.append(text_reading(b, b["x1"], b["yc"], h))
    return out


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
    support = {}
    for v, _c in reads:
        if v in support:
            continue
        sv = str(v)
        support[v] = sum(c for w, c in reads if w == v) + \
            PART_WEIGHT * sum(c for w, c in reads if w != v and str(w) in sv)
    return max(support, key=lambda v: (round(support[v], 6), len(str(v))))


class Popup:
    """One popup followed across reads."""

    def __init__(self, r, now):
        self.x, self.y, self.h = r.get("x"), r.get("y"), r.get("h") or 20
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
        return abs(r["x"] - self.x) <= 1.5 * h and self.y - 12 * h <= r["y"] <= self.y + 0.6 * h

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
        self.auto = False
        self.run_total = 0
        self.run_start = None
        self.run_count = 0
        self.last_found = 0.0
        self.open = []            # Popups still on screen, counted once they fade
        self.ignored = []         # [(time, value)] single digits left out
        self.reads = []           # [(time, texts, [(value, conf)], counted)] for the debug window
        self.error = None

    def save(self):
        try:
            save_json(self.path, {"session_total": self.session_total,
                                  "session_start": self.session_start,
                                  "pickups": self.pickups[-300:]})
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
        for p in done:
            v = best_value(p.reads)
            if v < MIN_VALUE:
                self.ignored = (self.ignored + [(round(p.last, 1), v)])[-20:]
                continue                   # a single digit: another popup's, not Hiveblood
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

    def per_hour(self, now):
        if not self.run_start or now - self.run_start < 60:
            return None
        return self.run_total * 3600 / (now - self.run_start)
