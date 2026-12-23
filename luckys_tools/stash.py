"""Stash tab reader: what currency you hold, as a starting point for trading.

Reads a screenshot of an open stash tab. Each slot's icon is matched against
poe.ninja's item icons (cached in data/icons), the stack size comes from OCR,
and tiers that share one icon (II, III) are told apart by counting the
numeral's strokes. Logic only: nothing here sends input to the game.
"""

import json
import re
import time
import urllib.parse

from .core import DATA_DIR, load_json, save_json

ICON_DIR = DATA_DIR / "icons"
ICON_INDEX = ICON_DIR / "index.json"
HOLDINGS_PATH = DATA_DIR / "holdings.json"
ICON_TYPES = ["Currency", "Ritual", "Fragments", "Essences", "Runes", "Abyss", "Breach",
              "Delirium", "Expedition", "SoulCores", "Idols", "UncutGems",
              "LineageSupportGems", "Verisium"]
SIZE = 32                 # icons and slots are compared at this size
MATCH_MIN = 0.85          # below this a slot is shown as unknown
TIE = 0.015               # matches this close count as the same icon
SLOT_BG = (13, 14, 34)    # the navy behind a filled stash slot
COUNT_RE = re.compile(r"^\d{1,5}$")


# ---------------------------------------------------------------- icons

def fetch_icons(league, get, progress=None):
    """Download poe.ninja's item icons into data/icons. Returns the index.

    get(url, raw=False) fetches JSON (or bytes with raw=True). Icons already
    on disk are kept, so a refresh only downloads new items.
    """
    ICON_DIR.mkdir(parents=True, exist_ok=True)
    index = load_json(ICON_INDEX, {}).get("items", {})
    q = urllib.parse.quote(league)
    for t in ICON_TYPES:
        try:
            d = get(f"https://poe.ninja/poe2/api/economy/exchange/current/overview"
                    f"?league={q}&type={t}")
        except Exception:
            continue
        for item in d.get("items", []):
            url, name = item.get("image"), item.get("name")
            if not url or not name:
                continue
            file = url.rsplit("/", 1)[-1]
            path = ICON_DIR / file
            if not path.exists():
                try:
                    path.write_bytes(get(url, raw=True))
                except Exception:
                    continue
            index[name] = {"file": file, "type": t}
        if progress:
            progress(t)
        time.sleep(0.3)
    save_json(ICON_INDEX, {"time": time.time(), "items": index})
    return index


def http_get(url, raw=False, timeout=20):
    import urllib.request
    req = urllib.request.Request(url, headers={"User-Agent": "luckys-poe2-utility-tools"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read()
    return data if raw else json.loads(data)


def icons_age(now=None):
    data = load_json(ICON_INDEX, {})
    if not data.get("items"):
        return None
    return (now or time.time()) - float(data.get("time") or 0)


class IconLibrary:
    """Icon features ready to compare with stash slots."""

    def __init__(self, index=None, folder=None):
        import numpy as np
        from PIL import Image
        folder = folder or ICON_DIR
        if index is None:
            index = load_json(ICON_INDEX, {}).get("items", {})
        bg = np.array(SLOT_BG, float)
        self.names, feats, rgba = [], [], []
        for name, info in sorted(index.items()):
            try:
                img = Image.open(folder / info["file"]).convert("RGBA")
            except Exception:
                continue
            a = np.asarray(img.resize((SIZE, SIZE), Image.LANCZOS), float)
            alpha = a[..., 3:4] / 255
            rgb = a[..., :3] * alpha + bg * (1 - alpha)
            self.names.append(name)
            feats.append(features(rgb))
            rgba.append(a)
        self.feats = np.stack(feats) if feats else None
        self.rgba = np.stack(rgba) if rgba else None

    def __len__(self):
        return len(self.names)

    def match_on(self, rgb, bg=None):
        """Like match, with the icons laid on the crop's own background colour.

        For icons outside the stash (exchange order cards), where the slot is
        grey rather than navy. bg defaults to the median of the crop's edge.
        """
        import numpy as np
        if self.rgba is None:
            return []
        small = resize(rgb, SIZE)
        if bg is None:
            edge = np.concatenate([small[:2].reshape(-1, 3), small[-2:].reshape(-1, 3),
                                   small[:, :2].reshape(-1, 3), small[:, -2:].reshape(-1, 3)])
            bg = np.median(edge, axis=0)
        alpha = self.rgba[..., 3:4] / 255
        lib = self.rgba[..., :3] * alpha + np.asarray(bg, float) * (1 - alpha)
        m = _mask()
        v = lib[:, m]                                   # (N, pixels, 3)
        v = v - v.mean(axis=1, keepdims=True)
        v /= np.linalg.norm(v, axis=(1, 2), keepdims=True) + 1e-6
        f = small[m]
        f = f - f.mean(axis=0)
        f /= np.linalg.norm(f) + 1e-6
        scores = (v * f).sum(axis=(1, 2))
        order = np.argsort(-scores)[:6]
        return [(float(scores[i]), self.names[i]) for i in order]

    def match(self, rgb):
        """[(score, name)] best first for one slot image (any size, RGB)."""
        import numpy as np
        if self.feats is None:
            return []
        f = features(resize(rgb, SIZE))
        scores = (self.feats * f).sum(axis=(1, 2))
        order = np.argsort(-scores)[:6]
        return [(float(scores[i]), self.names[i]) for i in order]


def _mask():
    import numpy as np
    m = np.ones((SIZE, SIZE), bool)
    m[:int(SIZE * .38), :int(SIZE * .6)] = False     # stack size, top left
    m[int(SIZE * .7):, int(SIZE * .6):] = False      # tier numeral, bottom right
    return m


def features(rgb):
    """Colour pattern with the stack size and numeral corners left out, normalised."""
    import numpy as np
    v = rgb.reshape(-1, 3)[_mask().reshape(-1)]
    v = v - v.mean(axis=0)
    return v / (np.linalg.norm(v) + 1e-6)


def resize(rgb, size):
    import cv2
    import numpy as np
    return cv2.resize(np.asarray(rgb, np.float32), (size, size),
                      interpolation=cv2.INTER_AREA).astype(float)


# ---------------------------------------------------------------- slots

def navy_mask(img):
    import numpy as np
    a = np.asarray(img).astype(int)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    return ((b - r) >= 12) & ((b - g) >= 10) & (r < 60) & (g < 60) & (b < 110)


def find_slots(img):
    """Filled stash slots as (x, y, w, h), top to bottom, left to right.

    First pass: navy squares. Second pass: places on the same rows and
    columns where a big icon hides most of the navy.
    """
    import cv2
    import numpy as np
    navy = navy_mask(img)
    m = cv2.morphologyEx(navy.astype(np.uint8) * 255, cv2.MORPH_CLOSE,
                         np.ones((5, 5), np.uint8))
    n, _lab, st, _c = cv2.connectedComponentsWithStats(m)
    found = []
    for i in range(1, n):
        x, y, w, h, area = (int(v) for v in st[i])
        if w >= 30 and h >= 30 and area > 0.15 * w * h and 0.75 < w / h < 1.33:
            found.append((x, y, w, h))
    if not found:
        return []
    side = int(np.median([max(w, h) for _x, _y, w, h in found]))
    found = [s for s in found if abs(max(s[2], s[3]) - side) <= 0.15 * side]
    found = [(x, y, side, side) for x, y, _w, _h in found]

    def near(v, vals):
        return any(abs(v - u) <= side * 0.15 for u in vals)

    cols = sorted({x for x, *_ in found})
    rows = sorted({y for _x, y, *_ in found})
    H, W = navy.shape
    for y in rows:
        for x in cols:
            if x + side > W or y + side > H:
                continue
            if any(abs(x - fx) < side * 0.8 and abs(y - fy) < side * 0.8
                   for fx, fy, *_ in found):
                continue
            if navy[y:y + side, x:x + side].mean() >= 0.08:
                found.append((x, y, side, side))
    found.sort(key=lambda s: (round(s[1] / (side * 0.5)), s[0]))
    return found


def tier_strokes(slot_rgb):
    """1 for no numeral or 'I', 2 for 'II', 3 for 'III' in the bottom right."""
    import numpy as np
    a = np.asarray(slot_rgb).astype(int)
    h, w = a.shape[:2]
    corner = a[int(h * .62):int(h * .97), int(w * .55):int(w * .97)]
    white = (corner.min(axis=2) > 170)
    cols = white.sum(axis=0) >= max(3, int(corner.shape[0] * 0.3))
    runs, prev = 0, False
    for c in cols:
        if c and not prev:
            runs += 1
        prev = c
    return min(max(runs, 1), 3)


TIER_WORDS = {1: "", 2: "Greater ", 3: "Perfect "}


def base_name(name):
    return name.replace("Greater ", "").replace("Perfect ", "").replace("Lesser ", "")


def pick_tier(matches, strokes):
    """Among near-equal matches that differ only by tier, take the numeral's tier."""
    if not matches:
        return None, 0.0
    best = matches[0][0]
    close = [n for s, n in matches if s >= best - TIE]
    if len(close) > 1 and len({base_name(n) for n in close}) == 1:
        want = TIER_WORDS[strokes]
        for n in close:
            if (want and n.startswith(want)) or (not want and n == base_name(n)):
                return n, best
    return matches[0][1], best


def slot_count(slot, boxes):
    """Stack size from OCR boxes whose centre sits in the slot's top half."""
    x, y, w, h = slot
    best = None
    for b in boxes:
        t = b["text"].replace(" ", "").replace(",", "")
        if not COUNT_RE.match(t):
            continue
        if x - 2 <= b["xc"] <= x + w * 0.75 and y - 2 <= b["yc"] <= y + h * 0.5:
            if best is None or b["x0"] < best[0]:
                best = (b["x0"], int(t))
    return best[1] if best else None


def count_crop(img, slot):
    """The stack size digits from a slot's top left corner, as clean light
    digits on dark, with every bit of the icon left out.

    Digits are white shapes of one height in a row from the left edge. Shapes
    of another height, or ones that run on below the digits, are icon.
    """
    import cv2
    import numpy as np
    x, y, w, h = slot
    c = np.asarray(img)[y + 1:y + int(h * .45), x + 1:x + int(w * .62), :3].astype(int)
    white = (c.min(axis=2) > 185).astype(np.uint8)
    n, lab, st, _c = cv2.connectedComponentsWithStats(white, connectivity=8)
    parts = [(int(st[i][0]), int(st[i][1]), int(st[i][2]), int(st[i][3]), i)
             for i in range(1, n) if st[i][4] >= 3]
    if not parts:
        return None
    parts.sort()
    # the first tall shape from the left sets the digit height
    tall = [p for p in parts if p[3] >= h * 0.12]
    if not tall:
        return None
    first = tall[0]
    dh, top = first[3], first[1]
    keep, right = [], None
    for px, py, pw, ph, i in parts:
        if py + ph > top + dh * 1.25 or py < top - dh * 0.3:
            continue                      # runs above or below the digit row: icon
        if ph < dh * 0.55 and pw < dh * 0.3:
            continue                      # a speck
        if right is not None and px - right > dh * 0.6:
            break                         # a gap wider than between digits
        if ph > dh * 1.25:
            continue
        keep.append(i)
        right = px + pw if right is None else max(right, px + pw)
    if not keep:
        return None
    mask = np.isin(lab, keep)
    ys, xs = np.where(mask)
    m = max(2, dh // 3)
    y0, y1 = max(0, ys.min() - m), ys.max() + m + 1
    x0, x1 = max(0, xs.min() - m), xs.max() + m + 1
    out = np.where(mask[..., None], 235, 25).astype(np.uint8)
    return np.repeat(out, 3, axis=2)[y0:y1, x0:x1]


def read_count(img, slot, boxes, reader=None):
    """Stack size: read from the slot's corner, else from the screen OCR."""
    if reader is not None:
        crop = count_crop(img, slot)
        if crop is not None and crop.size:
            n = reader(crop)
            if n:
                return n
    return slot_count(slot, boxes)


def read_stash(img, boxes, lib, reader=None):
    """Read a stash tab. Returns {"items": {name: count}, "slots": [...], "unknown": n}.

    reader(crop) -> int reads one stack size (core.read_number in the app).
    """
    import numpy as np
    a = np.asarray(img)
    slots = []
    for s in find_slots(a):
        x, y, w, h = s
        crop = a[y:y + h, x:x + w, :3].astype(float)
        matches = lib.match(crop)
        strokes = tier_strokes(crop)
        name, score = pick_tier(matches, strokes)
        tiered = len({base_name(n) for sc, n in matches if sc >= score - TIE}) == 1 and \
            sum(1 for sc, _n in matches if sc >= score - TIE) > 1
        if score < 0.5:
            continue                    # an empty place, not an item
        count = read_count(a, s, boxes, reader)
        ok = name is not None and (score >= MATCH_MIN or tiered and score >= 0.78)
        slots.append({"slot": s, "name": name if ok else None, "guess": name,
                      "score": round(score, 3), "count": count, "strokes": strokes,
                      "top": [(round(sc, 3), n) for sc, n in matches[:3]]})
    items = {}
    for sl in slots:
        if sl["name"] and sl["count"]:
            items[sl["name"]] = items.get(sl["name"], 0) + sl["count"]
    unknown = sum(1 for sl in slots if not sl["name"])
    missing = sum(1 for sl in slots if sl["name"] and not sl["count"])
    return {"items": items, "slots": slots, "unknown": unknown, "no_count": missing}


# ---------------------------------------------------------------- holdings

class Holdings:
    """Your currency, from the tabs you read, saved between starts.

    Each tab read replaces the items that tab held before, so reading the
    same tab again updates it rather than adding twice. Tabs are told apart
    by the set of items they hold.
    """

    def __init__(self, path=None):
        self.path = path or HOLDINGS_PATH
        d = load_json(self.path, {})
        self.tabs = d.get("tabs", []) if isinstance(d, dict) else []
        self.start = d.get("start") if isinstance(d, dict) else None

    def save(self):
        try:
            save_json(self.path, {"tabs": self.tabs[-12:], "start": self.start})
        except OSError:
            pass

    def add_tab(self, items, now):
        """Store one tab read. A tab sharing most item names with an old one replaces it."""
        names = set(items)
        for t in self.tabs:
            old = set(t["items"])
            if names and old and len(names & old) >= 0.6 * min(len(names), len(old)):
                t.update(items=dict(items), time=now)
                break
        else:
            self.tabs.append({"items": dict(items), "time": now})
        self.save()

    def totals(self):
        out = {}
        for t in self.tabs:
            for n, c in t["items"].items():
                out[n] = out.get(n, 0) + c
        return out

    def value(self, prices):
        """(total in Divine, [(name, count, divine)] biggest first, unpriced names)."""
        rows, unpriced, total = [], [], 0.0
        for n, c in self.totals().items():
            v = 1.0 if n == "Divine Orb" else (prices.value(n) if prices else None)
            if v is None:
                unpriced.append(n)
                continue
            rows.append((n, c, v * c))
            total += v * c
        rows.sort(key=lambda r: -r[2])
        return total, rows, unpriced

    def mark_start(self, prices, now):
        """Remember today's total as the starting point to compare against."""
        total, _rows, _u = self.value(prices)
        self.start = {"value": total, "time": now, "items": self.totals()}
        self.save()
        return total

    def clear(self):
        self.tabs, self.start = [], None
        self.save()
