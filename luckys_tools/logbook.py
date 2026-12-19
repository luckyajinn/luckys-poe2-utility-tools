"""Logbook: read Island Rumours from the Uncharted Waters panel and grade them.

Logic only; the window lives in ui.py. Nothing here sends input to the game.
"""

import csv
import difflib
import re
import time
from datetime import datetime

from .core import LOG_PATH, RUMOURS_PATH, load_json, norm, save_json

GRADES = ["S", "A", "B", "C", "D", "F"]

# Community grades, December 2026. Consensus of: novatus9 cheatsheet (0.5.2),
# AOEAH tier list (0.5), poe2-exp.gnejs.app / poe2mt.com, and ConquestCapped
# and Exile Codex (1.0). Island names are left out where the guides disagree.
RATINGS = {
    "Fallen stars": "S Moor of Fallen Skies (Runestones)",
    "Crazed Chieftain": "S The Jade Isles (Manoki bosses)",
    "Unknown ruins": "A Exhumed Ruins (free logbook region)",
    "Origin of the fall": "A Obscure Island (Olroth, pinnacle key)",
    "Cold as ice": "A Frigid Bluffs (Old Expedition)",
    "Sulphite": "A Scorched Cay (rarity)",
    "Nothin' to drink": "A Stagnant Basin (oil)",
    "Endless cliffs": "A Craggy Peninsula (rarity, Rogue Exiles)",
    "All that glitters": "B Castaway (gold)",
    "Warm but risky": "B (exp, Beyond, hoards)",
    "It's warm": "B (exp, Beyond, hoards)",
    "Stardrinker": "C Secluded Temple (Uhtred)",
    "Somethin' fishy": "C (gold, pearl amulets)",
    "Reflective waters": "C Lake of Kalandra (ring bases)",
    "A good fellow": "C Moment of Zen (merchant)",
    "Almost paradise": "D Untainted Paradise (exp, no items)",
    "Wild roaming free": "D (exp, Azmeri spirits)",
    "It's dry at least": "D Sloughed Gully (monster effectiveness)",
    "Bleak and awful": "D (strongboxes)",
    "End of the circle": "D Sprawling Jungle (Medved)",
    "The last to fall": "D Mournful Cliffside (Vorana)",
}


def find_anchor(boxes, key, below=None):
    hits = [b for b in boxes if key in norm(b["text"])
            and (below is None or b["yc"] > below["yc"])]
    return min(hits, key=lambda b: b["yc"]) if hits else None


def clean_rumour(text):
    """'A good fellow..' and 'A good fellow...' are the same rumour."""
    t = re.sub(r"[.!\u2026]+$", "", text.strip())
    t = re.sub(r"\s+", " ", t).strip(" ,;:")
    return t


def parse_panel(boxes):
    """Read the rumours panel. Returns a dict or raises ValueError."""
    head = find_anchor(boxes, "islandrumour")
    if not head:
        raise ValueError("Rumours panel not found. Hover or move the logbook.")
    # "Consumes:" when a logbook is hovered, "Requires:" on the map panel.
    foot = (find_anchor(boxes, "consumes", below=head)
            or find_anchor(boxes, "requires", below=head))
    if not foot:
        raise ValueError("Rumours panel is cut off. Is it fully on screen?")

    # The rumour lines sit between the two labels, centred under the heading.
    width = max(head["x1"] - head["x0"], foot["x1"] - foot["x0"])
    cx = head["xc"]
    lines = [b for b in boxes
             if head["y1"] < b["yc"] < foot["y0"]
             and abs(b["xc"] - cx) < 1.5 * width
             and len(re.findall(r"[A-Za-z]", b["text"])) >= 2]
    rumours = [clean_rumour(b["text"]) for b in sorted(lines, key=lambda b: b["yc"])]
    rumours = [r for r in rumours if r]
    if not rumours:
        raise ValueError("No rumour lines read.")

    under = [b for b in boxes
             if b["yc"] > foot["y1"] and abs(b["xc"] - foot["xc"]) < 2 * width
             and b["y0"] - foot["y1"] < 3 * (foot["y1"] - foot["y0"])]
    logbook = min(under, key=lambda b: b["yc"])["text"] if under else None

    return {"rumours": rumours, "logbook": logbook,
            "pos": (int(head["xc"]), int(head["yc"]))}


def best_match(text, candidates):
    """Return (best, score, runner_up_score) for OCR text against a list."""
    low = norm(text)
    scores = []
    for k in candidates:
        nk = norm(k)
        sc = difflib.SequenceMatcher(None, low, nk).ratio()
        # "Nothin to drink" vs "Nothing to drink", or a missing word.
        if len(nk) >= 8 and len(low) >= 8 and (nk in low or low in nk):
            sc = max(sc, 0.9)
        scores.append((sc, k))
    scores.sort(reverse=True)
    if not scores:
        return None, 0.0, 0.0
    return scores[0][1], scores[0][0], scores[1][0] if len(scores) > 1 else 0.0


def match_rumour(text, known):
    """Snap OCR text to the most likely rumour.

    The preset list is checked first. OCR slips like "Warw but risks" score
    about 0.83 against "Warm but risky", while different presets never score
    above about 0.56 against each other, so a 0.70 floor with a clear lead
    over the runner-up corrects typos without mixing up real rumours.
    """
    if text in RATINGS:
        return text
    best, score, second = best_match(text, list(RATINGS))
    if best and score >= 0.70 and score - second >= 0.15:
        return best
    # Then your own graded rumours from rumours.json.
    own = [k for k, v in known.items() if v and k not in RATINGS]
    if text in own:
        return text
    best, score, second = best_match(text, own)
    if best and score >= 0.80 and score - second >= 0.10:
        return best
    return text


def grade_of(rating):
    g = (rating or "").split(" ")[0].upper()
    return g if g in GRADES else None


def load_rumours():
    """Built-in ratings, overridden by any non-empty entry in rumours.json."""
    rumours = dict(RATINGS)
    saved = load_json(RUMOURS_PATH, {})
    if not isinstance(saved, dict):
        saved = {}
    cleaned = {}
    for k, v in saved.items():
        # Drop ungraded misreads saved by older versions, e.g. "Warw but risks".
        if not v and match_rumour(k, {}) in RATINGS:
            continue
        cleaned[k] = v
        if v or k not in rumours:
            rumours[k] = v
    if cleaned != saved or not RUMOURS_PATH.exists():
        save_json(RUMOURS_PATH, cleaned)
    return rumours


def save_rumours(rumours):
    """Only save your own entries, so built-in grades can be updated later."""
    save_json(RUMOURS_PATH, {k: v for k, v in rumours.items() if RATINGS.get(k) != v})


def island_of(rating):
    """'A Frigid Bluffs (Old Expedition)' -> 'Frigid Bluffs (Old Expedition)'."""
    parts = (rating or "").split(" ", 1)
    if parts and parts[0].upper() in GRADES:
        return parts[1] if len(parts) > 1 else ""
    return rating or ""


def grade_rank(grade):
    return GRADES.index(grade) if grade in GRADES else len(GRADES)


LOG_HEADER = ["time", "section", "logbook", "rumours", "island_types"]


def append_log(row, path=None):
    path = path or LOG_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        with path.open(encoding="utf-8") as f:
            header = f.readline().strip().split(",")
        if header != LOG_HEADER:
            old = path.with_name("rumours_log_old.csv")
            n = 1
            while old.exists():              # never overwrite an earlier old log
                old = path.with_name(f"rumours_log_old{n}.csv")
                n += 1
            path.replace(old)
    new = not path.exists()
    with path.open("a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if new:
            w.writerow(LOG_HEADER)
        w.writerow(row)


class LogbookState:
    """Sections, de-duplication and the data the window draws."""

    def __init__(self, cfg, rumours, log_path=None):
        self.cfg = cfg
        self.rumours = rumours
        self.log_path = log_path
        self.section = 1
        self.seen_sets = set()       # rumour sets already logged this section
        self.seen_names = {}         # unique rumours this section, in order seen
        self.last_key = None
        self.last = None             # {"lines": [...], "logbook", "status"}
        self.error = None
        self.auto = False
        self.last_found = time.time()

    def reset(self):
        self.section += 1
        self.seen_sets.clear()
        self.seen_names.clear()
        self.last_key = None
        self.last = None
        self.error = None

    def set_auto(self, on):
        self.auto = on
        self.last_found = time.time()

    def auto_expired(self, now):
        minutes = float(self.cfg.get("auto_off_minutes") or 0)
        return self.auto and minutes > 0 and now - self.last_found > minutes * 60

    def no_panel(self, message, manual):
        if manual:
            self.error = message
        else:
            self.last_key = None      # panel closed, the next one counts as new

    def handle(self, panel, manual, now=None):
        """Process one read. Returns 'new', 'seen' or None (unchanged auto read)."""
        now = now if now is not None else time.time()
        self.last_found = now
        names = [match_rumour(r, self.rumours) for r in panel["rumours"]]
        key = (tuple(names), panel["pos"][0] // 20, panel["pos"][1] // 20)
        if not manual and key == self.last_key:
            return None
        self.last_key = key
        self.error = None

        if any(n not in self.rumours for n in names):
            for n in names:
                self.rumours.setdefault(n, "")
            save_rumours(self.rumours)

        lines = []
        for raw, n in zip(panel["rumours"], names):
            rating = self.rumours.get(n) or ""
            lines.append({"name": n, "grade": grade_of(rating),
                          "island": island_of(rating) or "not graded",
                          "raw": raw if norm(raw) != norm(n) else None})
        rumour_set = frozenset(names)
        status = "seen" if rumour_set in self.seen_sets else "new"
        self.last = {"lines": lines, "logbook": panel["logbook"], "status": status}
        if status == "seen":
            return status

        self.seen_sets.add(rumour_set)
        for n in names:
            self.seen_names.setdefault(n, None)
        try:
            self.write_log(panel, names)
        except OSError as exc:              # e.g. the CSV is open in Excel
            self.error = f"Could not write the log ({exc.strerror}). Close the CSV if it is open."
        return status

    def write_log(self, panel, names):
        append_log([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), self.section,
                    panel["logbook"] or "", " | ".join(names),
                    " | ".join(self.rumours.get(n) or "?" for n in names)],
                   self.log_path)

    def history(self):
        """All-time numbers from rumours_log.csv: books, and how many had S or A."""
        path = self.log_path or LOG_PATH
        books = s_books = a_books = 0
        try:
            with path.open(encoding="utf-8") as f:
                for row in csv.DictReader(f):
                    grades = [t.strip().split(" ")[0].upper()
                              for t in (row.get("island_types") or "").split("|")]
                    books += 1
                    if "S" in grades:
                        s_books += 1
                    if "S" in grades or "A" in grades:
                        a_books += 1
        except (OSError, ValueError, csv.Error):
            pass
        return {"books": books, "s": s_books, "a_or_better": a_books}

    def best_grade(self):
        if not self.last:
            return None
        grades = [l["grade"] for l in self.last["lines"] if l["grade"]]
        return min(grades, key=grade_rank) if grades else None

    def tally(self):
        """Unique rumours this section, best grade first. No counts."""
        out = []
        for n in self.seen_names:
            rating = self.rumours.get(n) or ""
            out.append({"name": n, "grade": grade_of(rating),
                        "island": island_of(rating) or "not graded"})
        return sorted(out, key=lambda r: grade_rank(r["grade"]))
