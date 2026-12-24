"""Breach: count the Hiveblood you pick up from the "+1,402 Hiveblood" popups.

While tracking is on, the app reads a box around your character (the middle
of the screen, where the popups rise) a couple of times a second. A popup
is the word "Hiveblood" with a white number left of its icon. The number is
read from its white pixels only, so a loot label behind it does not get in
the way.

One popup stays up for a second or two and is seen on several reads, so a
value seen again within REPEAT_SECONDS counts once. A read that differs by
one digit from a recent one is taken as the same popup misread. The total is
close, not exact: a popup hidden by effects is missed, and two equal pickups
within a second or two count as one.
"""

import re
import time

from .core import DATA_DIR, load_json, save_json

BREACH_PATH = DATA_DIR / "breach.json"
REPEAT_SECONDS = 3.5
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
    value = reader(out)
    return value if value and 0 < value < 1_000_000 else None


def number_area(word):
    """Where the number sits for a "Hiveblood" word: left of the icon, which
    is about 1.6 word heights wide."""
    h = max(8, word["y1"] - word["y0"])
    x1 = word["x0"] - 1.6 * h
    return (x1 - 7 * h, word["y0"] - 0.3 * h, x1, word["y1"] + 0.3 * h, h)


def popup_number(img, word, reader):
    """The amount left of one "Hiveblood" word, or None."""
    x0, y0, x1, y1, h = number_area(word)
    return white_number(img, x0, y0, x1, y1, h, reader)


def read_popups(img, boxes, reader):
    """[(value, box)] for every Hiveblood popup in an OCR'd image.

    Found by the word "Hiveblood", or, when the OCR joined that word to a
    loot label, by a box that is only "+1,158": a plus sign and a number with
    nothing else. Damage numbers have no plus sign, and item text has words.
    """
    out, areas = [], []
    for word in hiveblood_boxes(boxes):
        a = number_area(word)
        areas.append(a)
        v = white_number(img, *a, reader)
        if v:
            out.append((v, word))
    for b in boxes:
        if not PLUS_RE.match(b["text"].replace(" ", "")):
            continue
        cx, cy = b["xc"], b["yc"]
        if any(a[0] - a[4] <= cx <= a[2] + a[4] and a[1] <= cy <= a[3] for a in areas):
            continue                       # already read through its "Hiveblood" word
        h = max(8, b["y1"] - b["y0"])
        v = white_number(img, b["x0"] - 0.3 * h, b["y0"] - 0.3 * h, b["x1"] + 0.3 * h,
                         b["y1"] + 0.3 * h, h, reader)
        if v:
            out.append((v, b))
    return out


def same_popup(a, b):
    """Equal, or one digit misread (same length, one place different)."""
    if a == b:
        return True
    sa, sb = str(a), str(b)
    return len(sa) == len(sb) and sum(x != y for x, y in zip(sa, sb)) == 1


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
        self.recent = []          # [(value, last seen)] popups still on screen
        self.reads = []           # [(time, texts seen, values counted)] for the debug window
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
        self.auto = on
        self.error = None
        if on:
            self.run_total, self.run_count, self.run_start = 0, 0, now
            self.last_found = now
            self.recent = []

    def reset(self, now=None):
        """New session: totals back to zero (a run in progress starts over too)."""
        now = time.time() if now is None else now
        self.session_total, self.session_start, self.pickups = 0, now, []
        self.run_total, self.run_count = 0, 0
        self.run_start = now if self.auto else None
        self.recent = []
        self.save()

    def auto_expired(self, now):
        minutes = float(self.cfg.get("breach_off_minutes") or 0)
        return self.auto and minutes > 0 and now - self.last_found > minutes * 60

    def add(self, values, now, texts=()):
        """Count the popups read at `now`. Returns the values that were new."""
        self.recent = [(v, t) for v, t in self.recent if now - t <= REPEAT_SECONDS]
        new = []
        for v in values:
            hit = next((i for i, (r, _t) in enumerate(self.recent) if same_popup(v, r)), None)
            if hit is not None:
                self.recent[hit] = (self.recent[hit][0], now)
                continue
            self.recent.append((v, now))
            new.append(v)
        if new:
            self.last_found = now
            for v in new:
                self.run_total += v
                self.run_count += 1
                self.session_total += v
                self.pickups.append([round(now, 1), v])
            self.save()
        if texts or values:
            self.reads = (self.reads + [(now, list(texts), new)])[-40:]
        return new

    def per_hour(self, now):
        if not self.run_start or now - self.run_start < 60:
            return None
        return self.run_total * 3600 / (now - self.run_start)
