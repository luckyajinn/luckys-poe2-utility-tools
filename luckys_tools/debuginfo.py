"""What the last read of each kind saw, for the debug window (Ctrl+F5).

Each read leaves a report: a summary line and sections. Every section has a
code (STASH-UNKNOWN, ORDERS-FILLED, ...) and the label the app uses for it
elsewhere ("not known", "without a count"), so a number in a banner can be
traced to the exact slots or cards behind it. Rows can carry a small PNG of
what was looked at. report_text() turns a report into plain text to paste.
"""

import io
import threading
import time

from .stash import MATCH_MIN, base_name

TITLES = {
    "stash": "Stash tab (F11)",
    "orders": "Exchange orders (F10)",
    "exchange": "Exchange pair (F1)",
    "logbook": "Logbook (F4)",
    "trades": "Trade log (F10 twice)",
    "breach": "Breach (F10)",
}
ACTION_KIND = {"cx_stash": "stash", "cx_log": "orders", "cx_read": "exchange",
               "cx_calibrate": "exchange", "lb_read": "logbook"}


class DebugLog:
    """The last report per kind. Written by read threads, read by the UI."""

    def __init__(self):
        self.reports = {}
        self.lock = threading.Lock()
        self.version = 0

    def add(self, report):
        with self.lock:
            self.reports[report["kind"]] = report
            self.version += 1

    def get(self, kind):
        with self.lock:
            return self.reports.get(kind)

    def failed(self, action, message, since, now=None):
        """A read that started at `since` failed. If it already left a report,
        the failure goes on top of it; otherwise it becomes the report."""
        kind = ACTION_KIND.get(action)
        if not kind:
            return
        rep = self.get(kind)
        if rep and rep["time"] >= since:
            rep = dict(rep, summary="Read failed. " + rep["summary"],
                       sections=[section(f"{kind.upper()}-FAILED", "Read failed",
                                         "The message the window showed.",
                                         [row(message, tone="bad")])] + rep["sections"])
            self.add(rep)
        else:
            self.add(failed_report(kind, message, now))


def section(code, label, why, rows, open_=True):
    return {"code": code, "label": label, "why": why, "rows": rows, "open": open_}


def row(text, thumb=None, tone=None):
    return {"text": text, "thumb": thumb, "tone": tone}


def report(kind, summary, sections, now=None, boxes=None):
    sections = list(sections)
    if boxes:
        sections.append(ocr_section(boxes))
    return {"kind": kind, "title": TITLES.get(kind, kind), "time": now or time.time(),
            "summary": summary, "sections": sections}


def failed_report(kind, message, now=None):
    return report(kind, "Read failed.", [
        section(f"{kind.upper()}-FAILED", "Read failed", "The message the window showed.",
                [row(message, tone="bad")]),
        section(f"{kind.upper()}-FILES", "Saved files",
                "The screenshot and OCR text of this read, in data\\debug.",
                [row(f"{kind}_last.jpg and {kind}_last.txt")]),
    ], now)


def ocr_section(boxes, limit=80):
    rows = [row(f'"{b["text"]}" at {int(b["x0"])},{int(b["y0"])}')
            for b in sorted(boxes, key=lambda b: (round(b["y0"] / 12), b["x0"]))[:limit]]
    more = f" First {limit} of {len(boxes)}." if len(boxes) > limit else ""
    return section("OCR-TEXT", "Text on screen", "Everything the OCR read, top to bottom." + more,
                   rows, open_=False)


# ---------------------------------------------------------------- images

def png(img, box, size=48):
    """PNG bytes of img[y:y+h, x:x+w] (numpy RGB), size pixels tall; None if not possible."""
    try:
        from PIL import Image
        x, y, w, h = (int(v) for v in box)
        x, y = max(0, x), max(0, y)
        part = img[y:y + h, x:x + w, :3]
        if part.size == 0:
            return None
        im = Image.fromarray(part)
        if im.height != size:
            im = im.resize((max(1, round(im.width * size / im.height)), size), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "PNG")
        return buf.getvalue()
    except Exception:
        return None


# ---------------------------------------------------------------- stash

def grid_places(slots):
    """{slot box: (row, col)} counted from 1, from the slot positions."""
    def ranks(values, size):
        out, last, n = {}, None, 0
        for v in sorted(set(values)):
            if last is None or v - last > size / 2:
                n += 1
            out[v] = n
            last = v
        return out
    if not slots:
        return {}
    size = sorted(s[2] for s in slots)[len(slots) // 2]
    cols = ranks([s[0] for s in slots], size)
    rows = ranks([s[1] for s in slots], size)
    return {s: (rows[s[1]], cols[s[0]]) for s in slots}


def stash_report(res, img=None, boxes=None, now=None):
    slots = res.get("slots", [])
    places = grid_places([tuple(s["slot"]) for s in slots])

    def where(s):
        r, c = places.get(tuple(s["slot"]), (0, 0))
        return f"Row {r}, col {c}"

    def thumb(s):
        return png(img, s["slot"]) if img is not None else None

    def others(s, skip):
        alt = [f"{n} {sc:.2f}" for sc, n in s.get("top", []) if n != skip][:2]
        return f" Next: {', '.join(alt)}." if alt else ""

    unknown, no_count, ok = [], [], []
    for s in slots:
        count = s.get("count")
        count_txt = f"count {count}" if count else "count not read"
        if not s.get("name") and s.get("level_unread"):
            unknown.append(row(f"{where(s)}. {base_name(s['guess'])}, match {s['score']:.2f}, "
                               f"but the level numeral could not be read. "
                               f"{count_txt.capitalize()}.", thumb(s), "wait"))
        elif not s.get("name"):
            guess = s.get("guess")
            text = (f"{where(s)}. Best guess {guess}, match {s['score']:.2f} "
                    f"(needs {MATCH_MIN:.2f}).{others(s, guess)} {count_txt.capitalize()}."
                    if guess else f"{where(s)}. No icon came close. {count_txt.capitalize()}.")
            unknown.append(row(text, thumb(s), "wait"))
        elif not count:
            no_count.append(row(f"{where(s)}. {s['name']}, match {s['score']:.2f}. "
                                f"The stack size was not read, so it is left out.",
                                thumb(s), "wait"))
        else:
            ok.append(row(f"{where(s)}. {s['name']} x {count:,}, match {s['score']:.2f}.",
                          thumb(s)))
    kinds = len(res.get("items", {}))
    summary = (f"{len(slots)} slots with an item. {kinds} kinds of currency read, "
               f"{len(unknown)} not known, {len(no_count)} without a count.")
    return report("stash", summary, [
        section("STASH-UNKNOWN", f"Not known ({len(unknown)})",
                f"The icon did not match any item icon closely enough (match below "
                f"{MATCH_MIN:.2f}). Usually an item poe.ninja does not list, or a slot "
                f"covered by a tooltip or highlight. Not counted.", unknown),
        section("STASH-NOCOUNT", f"Without a count ({len(no_count)})",
                "The item was recognised but its stack size could not be read. Not counted. "
                "Full size pictures of these and the unknown slots are in "
                "data\\debug\\stash_slots.",
                no_count),
        section("STASH-GOLD", "Inventory gold",
                "The number under INVENTORY when the inventory is open beside the stash.",
                [row(f"{res['gold']:,}") if res.get("gold") is not None else
                 row("Not read. Open the inventory (I) with the stash to include it.",
                     tone="dim")]),
        section("STASH-READ", f"Read ({len(ok)} slots, {kinds} kinds)",
                "Recognised and counted. Slots holding the same item are added together.",
                ok, open_=not (unknown or no_count)),
    ], now, boxes)


def save_slots(res, img, folder):
    """Full size pictures of the slots that were not known or had no count,
    named by place and label, for a closer look. Old ones are removed first."""
    try:
        from PIL import Image
        folder.mkdir(parents=True, exist_ok=True)
        for old in folder.glob("*.png"):
            old.unlink()
        places = grid_places([tuple(s["slot"]) for s in res.get("slots", [])])
        for s in res.get("slots", []):
            label = "unknown" if not s.get("name") else ("nocount" if not s.get("count") else None)
            if not label:
                continue
            r, c = places.get(tuple(s["slot"]), (0, 0))
            x, y, w, h = s["slot"]
            Image.fromarray(img[y:y + h, x:x + w, :3]).save(folder / f"r{r}c{c}_{label}.png")
    except Exception:
        pass


# ---------------------------------------------------------------- orders

def _icons_text(icons):
    return ", ".join(f"{n} {sc:.2f}" for sc, n in icons[:3]) or "no icon match"


def orders_report(rows, listed, gold, pair, img=None, boxes=None, now=None):
    cards = []
    gaps = []
    for i, r in enumerate(rows, 1):
        get = f"{r.get('a_qty') or '?'} {r.get('a') or '(name not sure)'}"
        give = f"{r.get('b_qty') or '?'} {r.get('b') or '(name not sure)'}"
        cards.append(row(f"Card {i}: got {get}, gave {give}. Icons: got side "
                         f"{_icons_text(r.get('a_icons', []))}; gave side "
                         f"{_icons_text(r.get('b_icons', []))}."))
        missing = [w for w, ok in (("got amount", r.get("a_qty")), ("gave amount", r.get("b_qty")),
                                   ("got name", r.get("a")), ("gave name", r.get("b"))) if not ok]
        if missing:
            gaps.append(row(f"Card {i}: {', '.join(missing)} not read. Names can still come "
                            f"from the pair on screen or the run you started.", tone="wait"))
    pair_rows = [row(f"{pair['have']} to {pair['want']}, {pair['have_qty']:g} : "
                     f"{pair['want_qty']:g}, fee {pair.get('fee') or 'not read'}.")] if pair \
        else [row("No pair on screen.", tone="dim")]
    summary = (f"{len(rows)} filled, {listed} still listed, inventory gold "
               f"{f'{gold:,}' if gold is not None else 'not read'}.")
    return report("orders", summary, [
        section("ORDERS-FILLED", f"Filled orders ({len(rows)})",
                "Cards marked ORDER COMPLETED. Got is the left side, gave is the right.", cards),
        section("ORDERS-MISSING", f"Parts not read ({len(gaps)})",
                "Amounts or names on a filled card that the OCR or icon match missed.", gaps),
        section("ORDERS-LISTED", f"Still listed ({listed})",
                "Cards marked ORDER LISTED. These are waiting and are not logged.",
                [row(f"{listed} listed order{'s' if listed != 1 else ''}.")]),
        section("ORDERS-GOLD", "Inventory gold",
                "The number under INVENTORY, when the inventory is open.",
                [row(f"{gold:,}" if gold is not None else "Not read. Open the inventory "
                     "to include gold.", tone=None if gold is not None else "dim")]),
        section("ORDERS-PAIR", "Pair on screen", "Also used to name the cards.", pair_rows),
    ], now, boxes)


# ---------------------------------------------------------------- exchange and logbook

def exchange_report(pair, region=None, boxes=None, now=None):
    rows = [row(f"I have: {pair['have']} x {pair['have_qty']:g}"),
            row(f"I want: {pair['want']} x {pair['want_qty']:g}"),
            row(f"Rate: {pair['rate']:.4g} {pair['want']} per {pair['have']}"),
            row(f"Fee: {pair['fee']:,} gold" if pair.get("fee") is not None else
                "Fee: not read", tone=None if pair.get("fee") is not None else "dim")]
    where = [row(f"Saved read area: {region}" if region else
                 "Read inside the saved area (or the whole screen when it was off).")]
    return report("exchange", f"{pair['have']} to {pair['want']}.", [
        section("EXCHANGE-PAIR", "Pair read", "What the next F1 rate is built from.", rows),
        section("EXCHANGE-AREA", "Read area", "Where on screen the window was found.", where),
    ], now, boxes)


def logbook_report(panel, matched=None, boxes=None, now=None):
    rows = []
    for i, text in enumerate(panel.get("rumours", [])):
        m = (matched or [None] * 99)[i] if matched else None
        rows.append(row(f'"{text}"' + (f" matched to {m}" if m else ""),
                        tone=None if m or matched is None else "wait"))
    return report("logbook", f"{len(rows)} rumours, logbook {panel.get('logbook') or 'not read'}.", [
        section("LOGBOOK-RUMOURS", f"Rumours ({len(rows)})", "Lines read from the panel.", rows),
        section("LOGBOOK-NAME", "Logbook", "The name under the panel.",
                [row(panel.get("logbook") or "Not read.")]),
    ], now, boxes)


# ---------------------------------------------------------------- text

def report_text(rep):
    when = time.strftime("%H:%M:%S", time.localtime(rep["time"]))
    lines = [f"{rep['title']} at {when}", rep["summary"], ""]
    for sec in rep["sections"]:
        lines.append(f"[{sec['code']}] {sec['label']}")
        for r in sec["rows"] or [{"text": "(none)"}]:
            lines.append(f"  {r['text']}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


# ---------------------------------------------------------------- trade log

def _rate_off(trade, step):
    if not trade.get("give_qty") or not trade.get("get_qty"):
        return None
    return (trade["get_qty"] / trade["give_qty"]) / (step["get"] / step["give"]) - 1


def explain_trade(p, run, plans):
    """Why a pending trade is or is not part of a run."""
    from .trades import run_progress, short_name
    t = p["trade"]
    if p.get("start"):
        return "Starts the suggested run " + " > ".join(map(short_name, p["start"][1])) + "."
    if p.get("leg") is not None:
        return f"Leg {p['leg'] + 1} of the run in progress."
    if run and run_progress(run):
        i = run_progress(run)
        if i < len(run["steps"]):
            st = run["steps"][i]
            off = _rate_off(t, st)
            why = f"The run in progress waits for leg {i + 1}: {short_name(st['have'])} to " \
                  f"{short_name(st['want'])}."
            if t.get("give") != st["have"] or t.get("get") != st["want"]:
                return why + " This trade is a different pair."
            if off is not None:
                return why + f" Same pair, but the ratio is {off * 100:+.0f}% from the rate " \
                             f"you read, or the amount is far from what the last leg gave."
            return why
    if not plans:
        return ("No run started, and no suggested run to compare with. Kept as a single "
                "trade. A chain of single trades that comes back to where it started "
                "becomes a run by itself.")
    best = None
    for plan, cycle in plans:
        st = plan["steps"][0]
        same = t.get("give") == st["have"] and t.get("get") == st["want"]
        off = _rate_off(t, st)
        key = (same, -abs(off) if off is not None else -9)
        if best is None or key > best[0]:
            best = (key, st, off, same)
    _k, st, off, same = best
    first = f"{short_name(st['have'])} to {short_name(st['want'])}"
    if not same:
        why = f"It is not the first trade of a suggested run (closest starts {first})."
    else:
        why = f"Same pair as the first leg of a suggested run ({first}), but the ratio is " \
              f"{off * 100:+.0f}% from the rate you read."
    return why + (" Kept as a single trade. A chain of single trades that comes back to "
                  "where it started becomes a run by itself.")


def trades_report(book, prices=None, plans=(), now=None):
    from .trades import (run_currency, run_expected, run_progress, run_result, short_name,
                         trade_text)
    run = book.active()
    pend = [row(f"{trade_text(p['trade'])}{' (unticked)' if not p['on'] else ''}. "
                f"{explain_trade(p, run, plans)}",
                tone=None if p.get("leg") is not None or p.get("start") else "wait")
            for p in book.pending]
    runs = []
    for r in book.runs[-10:]:
        cur = short_name(run_currency(r))
        route = " > ".join(map(short_name, r["cycle"] + r["cycle"][:1]))
        res = run_result(r)
        exp = run_expected(r)
        how = "found from your trades" if r.get("auto") else "started from a suggestion"
        if r.get("abandoned"):
            state = "dropped (another run was started)"
        elif r.get("done"):
            state = "done"
        else:
            state = f"{run_progress(r)} of {len(r['steps'])} legs"
        real = f"{res['profit']:+,.1f} {cur}" if res and res["profit"] is not None else "not yet"
        expt = f"{exp:+,.1f} {cur}" if exp is not None else "no rate read for every pair"
        runs.append(row(f"Run {r['id']}: {route}, {how}, {state}. Expected {expt}, "
                        f"realized {real}.", tone=None if r.get("done") else "wait"))
    loose = [row(f"{trade_text(t)}" + (f", {t['value']:+.2f} div at poe.ninja prices"
                                       if t.get("value") is not None else ", no price"))
             for t in book.loose[-15:]]
    s = book.summary(prices)
    def n(k, word):
        return f"{k} {word}{'' if k == 1 else 's'}"
    summary = (f"Session {book.session}: {n(len(s['runs']), 'finished run')}, "
               f"{n(len(book.loose), 'single trade')}, {len(book.pending)} waiting to be logged.")
    return report("trades", summary, [
        section("TRADES-PENDING", f"Waiting to be logged ({len(pend)})",
                "Read with F10. Press F10 again to log the ticked ones; until then they "
                "count nowhere.", pend),
        section("TRADES-RUNS", f"Runs ({len(runs)})",
                "Only finished runs go into expected vs realized on the Trades tab.", runs),
        section("TRADES-SINGLE", f"Single trades ({len(book.loose)})",
                "Logged trades that are not part of a run. Shown under Not in a run.", loose),
    ], now)


# ---------------------------------------------------------------- breach

def breach_report(br, now=None):
    """Hiveblood popups counted, and what each read saw near the word."""
    now = now or time.time()

    def clock(t):
        return time.strftime("%H:%M:%S", time.localtime(t))
    counted = [row(f"{clock(t)}  +{v:,}") for t, v in reversed(br.pickups[-30:])]
    reads = []
    for t, texts, readings, faded in reversed(br.reads[-25:]):
        seen = ", ".join(f'"{x}"' for x in texts) or "(none)"
        got = ", ".join(f"{r[0]:,} ({r[1]:.2f}{', screen text' if r[2:] == ('text',) else ''})"
                        for r in readings) or "no number"
        what = f"Read {got}."
        if faded:
            what += f" Counted {', '.join(f'+{v:,}' for v in faded)} (a popup that faded)."
        reads.append(row(f"{clock(t)}  {what} Text: {seen}", tone=None if faded else "dim"))
    state = "on" if br.auto else "off"
    summary = (f"Tracking {state}. This run +{br.run_total:,} from {br.run_count} pickups; "
               f"session {br.session_total:,}.")
    return report("breach", summary, [
        section("BREACH-COUNTED", f"Counted ({len(br.pickups)} this session)",
                "Each popup counted once. Newest first, last 30.", counted),
        section("BREACH-READS", f"Reads with Hiveblood on screen ({len(br.reads)})",
                "Each read, with every number found and its confidence (0 to 1): one from "
                "the popup's white pixels and, when the screen OCR also read it, one from "
                "its text. A popup counts once when it fades, with the number its readings "
                "support best.", reads),
        section("BREACH-IGNORED", f"Left out ({len(br.ignored)})",
                "Popups not counted, and why: a single digit (gold or a bit of another "
                "popup), one weak reading, or the popup just counted seen again.",
                [row(f"{clock(e[0])}  {e[1]:,}" + (f": {e[2]}" if len(e) > 2 else ""), tone="dim")
                 for e in reversed(br.ignored)]),
        section("BREACH-AREA", "Area read",
                "The middle of the game window, around your character: 28% to 72% across, "
                "10% to 58% down. Popups outside it are not seen.",
                [row(br.error, tone="wait")] if br.error else []),
    ], now)
