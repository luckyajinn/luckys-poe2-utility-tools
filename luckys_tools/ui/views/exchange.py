"""Exchange: the best currency loop, a suggested run, other loops and rates.

Default flyout: the margin of the best loop, its route, one suggested run and
how fresh its oldest rate is. Details: one table at a time (Runs, Other loops,
Rates), picked with sub-tabs.
"""

import tkinter as tk

from ...exchange import clock, fmt_num, rate_text, route_text, short
from ...trades import run_progress
from ..theme import P, font
from ..widgets import Bar, clear
from .base import View
from .trades_ui import TradesMixin

TABS = (("runs", "Runs"), ("loops", "Other loops"), ("rates", "Rates"), ("trades", "Trades"))
SOON = 30          # seconds: an oldest leg under this turns amber


class ExchangeView(TradesMixin, View):
    key = "cx"
    title = "Exchange"
    short = "EX"
    tile_action = "cx_read"
    keys = (("cx_read", "read"), ("cx_clear", "clear"), ("cx_log", "log"), ("cx_stash", "stash"))

    def __init__(self, app):
        super().__init__(app)
        self.tab = "runs"          # sub-tab shown in Details

    def threshold(self):
        return float(self.cfg["alert_margin_pct"]) / 100

    def margin_color(self, margin, expires_in):
        if margin < 0:
            return P["bad"]
        if expires_in < SOON:
            return P["wait"]
        if margin >= self.threshold():
            return P["go"]
        return P["text"]

    def oldest_left(self, now):
        """Seconds left on the oldest fresh rate, or None."""
        fresh = self.app.cx.fresh(now)
        if not fresh:
            return None
        return min(self.app.cx.time_left(e, now) for e in fresh.values())

    # -------------------------------------------------------- tile and status

    def tile(self, now):
        over = self.trades_tile(now)
        if over:
            return over
        cx, loops = self.app.cx, self.app.loops
        best = loops[0] if loops else None
        if best:
            m, left = best["margin"], best["expires_in"]
            frac = left / cx.max_age() if cx.max_age() else 0
            if m < 0:
                state, sub = "bad", "losing"
            elif left < SOON:
                state, sub = "wait", f"{clock(left)} left"
            elif m >= self.threshold():
                state, sub = "go", f"{clock(left)} left"
            else:
                state, sub = "off", "below alert"
            return {"head": f"{m * 100:+.1f}%", "sub": sub, "state": state, "bar": frac}
        if cx.error:
            return {"head": "-", "sub": "no read", "state": "bad"}
        prog = cx.progress(now)
        if prog:
            done = prog[0]
            left = self.oldest_left(now) or 0
            frac = left / cx.max_age() if cx.max_age() else 0
            return {"head": f"{done}/{done + 1}", "sub": "read next pair", "state": "wait",
                    "bar": frac}
        return {"head": "-", "sub": "no rates yet", "state": "off"}

    def status(self, now):
        busy = self.busy_status()
        if busy:
            return busy
        over = self.trades_status(now)
        if over:
            return over
        cx = self.app.cx
        if cx.error:
            return "No read", P["bad"]
        if cx.last:
            return f"Read {clock(now - cx.last['time'])} ago", P["go"]
        return "Ready", P["dim"]

    # -------------------------------------------------------- small builders

    def rule(self, parent, top=6, bottom=0):
        tk.Frame(parent, bg=P["line"], height=1).pack(fill="x", pady=(self.px(top),
                                                                       self.px(bottom)))

    def label(self, parent, text, right=""):
        """Small upper-case section label, with an optional right-hand note."""
        bg = P["bg"]
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(self.px(6), self.px(2)))
        tk.Label(row, text=text.upper(), bg=bg, fg=P["faint"],
                 font=font(8, "bold")).pack(side="left")
        note = tk.Label(row, text=right, bg=bg, fg=P["faint"], font=font(8))
        note.pack(side="right")
        return note

    def text(self, parent, text, color=None, size=9, weight="normal", indent=0, pady=0):
        lbl = tk.Label(parent, text=text, bg=P["bg"], fg=color or P["text"],
                       font=font(size, weight), anchor="w", justify="left",
                       wraplength=self.app.flyout.wrap - self.px(indent + 4))
        lbl.pack(fill="x", padx=(self.px(indent), 0), pady=pady)
        return lbl

    def big_hero(self, fly, big, color, line1, line2="", line2_color=None, size=26):
        """Large number on the left, two short lines beside it."""
        bg = P["bg"]
        num = tk.Label(fly.hero, text=big, bg=bg, fg=color, font=font(size, "bold"),
                       padx=self.px(2))
        num.pack(side="left", pady=(self.px(2), self.px(4)))
        col = tk.Frame(fly.hero, bg=bg)
        col.pack(side="left", fill="x", expand=True, padx=(self.px(10), 0))
        wrap = fly.wrap - self.px(int(size * 5.8))
        first = tk.Label(col, text=line1, bg=bg, fg=P["text"], font=font(10, "bold"),
                         anchor="w", justify="left", wraplength=wrap)
        first.pack(fill="x")
        second = None
        if line2:
            second = tk.Label(col, text=line2, bg=bg, fg=line2_color or P["dim"], font=font(9),
                              anchor="w", justify="left", wraplength=wrap)
            second.pack(fill="x")
        return num, second

    def bar_row(self, parent, fly):
        bar = Bar(parent, self.app.scale, P["bg"], width=fly.wrap / self.app.scale, height=4)
        bar.c.pack(fill="x", pady=(self.px(2), 0))
        return bar

    # -------------------------------------------------------- flyout

    def draw(self, now, fly):
        cx, loops = self.app.cx, self.app.loops
        best = loops[0] if loops else None
        expanded = self.cfg["expanded"]
        read_key = self.hk("cx_read")
        book = self.app.book
        run = book.active()

        if book.pending:
            self.draw_confirm(fly, now)
        elif run and run_progress(run):
            self.draw_run(fly, run, now)
        elif best:
            self.draw_best(fly, best, now, expanded)
        elif cx.error:
            if self.rebuild("hero", ("err", cx.error)):
                clear(fly.hero)
                self.big_hero(fly, "!", P["bad"], "No read", cx.error)
            if self.rebuild("sub", ("err", read_key, self.hk("cx_calibrate"))):
                clear(fly.sub)
                self.rule(fly.sub)
                self.text(fly.sub, f"Open the Currency Exchange with a pair loaded, then "
                                   f"press {read_key}. Moved the game window? Press "
                                   f"{self.hk('cx_calibrate')}.", P["dim"], pady=(self.px(6), 0))
        else:
            prog = cx.progress(now)
            if prog:
                self.draw_partial(fly, prog, now, read_key)
            else:
                if self.rebuild("hero", ("idle",)):
                    clear(fly.hero)
                    self.big_hero(fly, "-", P["faint"], "No rates yet",
                                  "Read each pair of a loop to see its margin.")
                if self.rebuild("sub", ("idle", read_key)):
                    clear(fly.sub)
                    self.rule(fly.sub)
                    self.text(fly.sub, f"Load a pair in the Currency Exchange and press "
                                       f"{read_key}.", P["dim"], pady=(self.px(6), 0))

        if expanded:
            self.draw_details(fly, now)
        else:
            self.compact(fly, "cx")

    def draw_best(self, fly, best, now, expanded):
        app, cx = self.app, self.app.cx
        cycle = tuple(best["cycle"])
        m = best["margin"]
        plans = cx.plans(best, now) if m > 0 else []
        plan = plans[0] if plans else None
        route = route_text(best["cycle"])

        if self.rebuild("hero", ("loop", cycle, round(m, 4), expanded)):
            clear(fly.hero)
            if expanded:
                num, _ = self.big_hero(fly, f"{m * 100:+.1f}%", P["text"], route, size=20)
            else:
                legs = len(cycle)
                num, _ = self.big_hero(fly, f"{m * 100:+.1f}%", P["text"],
                                       "Best loop" if m >= 0 else "Best loop, losing",
                                       f"{legs} of {legs} legs read")

            def upd(t, num=num):
                cur = next((l for l in app.loops if tuple(l["cycle"]) == cycle), None)
                color = self.margin_color(m, cur["expires_in"] if cur else 0)
                alert = t < app.alert_until and int(t * 5) % 2 == 0
                num.config(bg=color if alert else P["bg"], fg=P["bg"] if alert else color)
            self.add_live("hero", upd)

        if expanded:
            if self.rebuild("sub", ("loop-x",)):
                clear(fly.sub)
            return

        run_key = plan and (plan["start"], plan["end"], tuple(sorted(plan["leftovers"].items())),
                            round(plan["gold"]))
        if not self.rebuild("sub", ("loop", cycle, round(m, 4), run_key, best["gold"])):
            return
        sub = fly.sub
        clear(sub)
        self.rule(sub)
        self.text(sub, route, weight="bold", pady=(self.px(6), 0))
        self.rule(sub)
        self.label(sub, "Suggested run")
        if plan:
            start = short(plan["steps"][0]["have"])
            self.text(sub, f"Start with {plan['start']:,} {start}. "
                           f"End with {plan['end']:,} {start}.")
            extra = []
            if plan["leftovers"]:
                extra.append("Left over: " + ", ".join(
                    f"{n:,} {short(c)}" for c, n in plan["leftovers"].items()))
            if plan["gold"]:
                extra.append(f"{fmt_num(plan['gold'])} gold")
            if extra:
                self.text(sub, ". ".join(extra) + ".", P["faint"], size=8)
        elif m <= 0:
            self.text(sub, "This loop loses. Wait for better rates.", P["dim"])
        else:
            gold = (f" {fmt_num(best['gold'])} gold per {short(best['cycle'][0])}."
                    if best["gold"] is not None else "")
            self.text(sub, "No whole-item run keeps the margin." + gold, P["dim"])
        self.rule(sub)
        note = self.label(sub, "Freshness")
        bar = self.bar_row(sub, fly)

        def upd(t, note=note, bar=bar):
            cur = next((l for l in app.loops if tuple(l["cycle"]) == cycle), None)
            left = cur["expires_in"] if cur else 0
            bar.set(left / cx.max_age() if cx.max_age() else 0)
            note.config(text=f"oldest rate {clock(left)} left",
                        fg=P["wait"] if left < SOON else P["faint"])
        self.add_live("sub", upd)

    def draw_partial(self, fly, prog, now, read_key):
        cx = self.app.cx
        done, have, want = prog
        if self.rebuild("hero", ("prog", prog)):
            clear(fly.hero)
            self.big_hero(fly, f"{done}/{done + 1}", P["wait"], "Next: read this pair",
                          f"{short(have)} > {short(want)}", P["text"])
        if self.rebuild("sub", ("prog", prog, read_key)):
            sub = fly.sub
            clear(sub)
            self.rule(sub)
            self.text(sub, f"I have {short(have)}, I want {short(want)}, then press {read_key}.",
                      P["dim"], pady=(self.px(6), 0))
            self.rule(sub)
            note = self.label(sub, "Freshness")
            bar = self.bar_row(sub, fly)

            def upd(t, note=note, bar=bar):
                left = self.oldest_left(t) or 0
                bar.set(left / cx.max_age() if cx.max_age() else 0)
                note.config(text=f"oldest rate {clock(left)} left",
                            fg=P["wait"] if left < SOON else P["faint"])
            self.add_live("sub", upd)

    # -------------------------------------------------------- details: one table at a time

    def set_tab(self, tab):
        if tab != self.tab:
            self.tab = tab
            self.app.touch()

    def draw_tabs(self, parent):
        bg = P["bg"]
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(self.px(4), 0))
        for i, (key, word) in enumerate(TABS):
            row.columnconfigure(i, weight=1, uniform="tab")
            on = key == self.tab
            cell = tk.Frame(row, bg=bg, cursor="hand2")
            cell.grid(row=0, column=i, sticky="ew")
            lbl = tk.Label(cell, text=word, bg=bg, fg=P["text"] if on else P["dim"],
                           font=font(9, "bold" if on else "normal"), cursor="hand2",
                           pady=self.px(4))
            lbl.pack(fill="x")
            mark = tk.Frame(cell, bg=P["accent"] if on else P["line"],
                            height=self.px(2) if on else 1)
            mark.pack(fill="x", side="bottom")
            for w in (cell, lbl, mark):
                w.bind("<Button-1>", lambda e, k=key: self.set_tab(k))

    def draw_details(self, fly, now):
        cx, loops = self.app.cx, self.app.loops
        fresh_keys = tuple(sorted(cx.fresh(now)))
        if self.tab == "runs":
            data = tuple((tuple(l["cycle"]), round(l["margin"], 4)) for l in loops[:1]) \
                + fresh_keys
        elif self.tab == "loops":
            data = tuple((tuple(l["cycle"]), round(l["margin"], 4)) for l in loops[:8])
        elif self.tab == "rates":
            data = (tuple(sorted((k, round(e["rate"], 6)) for k, e in cx.edges.items())),
                    fresh_keys)
        else:
            book, hold = self.app.book, self.app.hold
            data = (book.session, len(book.runs), len(book.loose),
                    tuple(bool(l) for r in book.runs for l in r["legs"]),
                    book.gold and book.gold["value"], int(now // 30),
                    tuple(t["time"] for t in hold.tabs), hold.start and hold.start["time"],
                    self.app.prices.data and self.app.prices.data["time"])
        if not self.rebuild("more", ("cx-more", self.tab, data)):
            return
        more = fly.more
        clear(more)
        self.draw_tabs(more)
        body = tk.Frame(more, bg=P["bg"])
        body.pack(fill="x", pady=(self.px(4), 0))
        getattr(self, "table_" + self.tab)(body, fly, now)

    def table_runs(self, parent, fly, now):
        loops = self.app.loops
        best = loops[0] if loops else None
        plans = self.app.cx.plans(best, now) if best and best["margin"] > 0 else []
        if not plans:
            self.text(parent, "No run to suggest. Read a full loop with a positive margin.",
                      P["dim"], pady=(self.px(4), 0))
            return
        bg = P["bg"]
        start = short(plans[0]["steps"][0]["have"])
        for i, r in enumerate(plans):
            if i:
                self.rule(parent, top=6)
            row = tk.Frame(parent, bg=bg)
            row.pack(fill="x", pady=(self.px(4), self.px(2)))
            tk.Label(row, text=r["label"].capitalize(), bg=bg, fg=P["text"],
                     font=font(9, "bold")).pack(side="left")
            tk.Label(row, text=f"+{r['profit']:,} {start} ({r['margin'] * 100:.1f}%)", bg=bg,
                     fg=P["go"], font=font(9, "bold")).pack(side="right")
            go = tk.Label(row, text="Start run", bg=bg, fg=P["accent"], font=font(8, "bold"),
                          cursor="hand2", padx=self.px(8))
            go.pack(side="right")
            go.bind("<Button-1>", lambda e, r=r: self.start_run(r))
            steps = tk.Frame(parent, bg=bg)
            steps.pack(fill="x", padx=(self.px(2), 0))
            tk.Frame(steps, bg=P["line"], width=self.px(2)).pack(side="left", fill="y")
            col = tk.Frame(steps, bg=bg)
            col.pack(side="left", fill="x", expand=True)
            for st in r["steps"]:
                self.text(col, f"Give {st['give']:,} {short(st['have'])}, "
                               f"get {st['get']:,} {short(st['want'])}", indent=8)
            extra = []
            if r["leftovers"]:
                extra.append("Left over: " + ", ".join(
                    f"{n:,} {short(c)}" for c, n in r["leftovers"].items()))
            else:
                extra.append("Nothing left over")
            if r["gold"]:
                extra.append(f"{fmt_num(r['gold'])} gold")
            self.text(parent, ". ".join(extra) + ".", P["faint"], size=8,
                      pady=(self.px(2), 0))

    def start_run(self, plan):
        import time
        cycle = [st["have"] for st in plan["steps"]]
        self.app.book.start_run(plan, cycle, time.time())
        self.app.say_banner(f"Run started. Place the orders, then press "
                            f"{self.hk('cx_log')} when they fill.", "go", 10)
        self.app.touch()

    def table_loops(self, parent, fly, now):
        loops = self.app.loops
        if len(loops) < 2:
            self.text(parent, "No other loops yet. Read more pairs to compare.", P["dim"],
                      pady=(self.px(4), 0))
            return
        bg = P["bg"]
        threshold = self.threshold()
        for lp in loops[1:8]:
            row = tk.Frame(parent, bg=bg)
            row.pack(fill="x", pady=self.px(2))
            losing = lp["margin"] < 0
            color = P["go"] if lp["margin"] >= threshold else (P["faint"] if losing
                                                              else P["text"])
            tk.Label(row, text=f"{lp['margin'] * 100:+.1f}%", bg=bg, fg=color,
                     font=font(9, "bold")).pack(side="right")
            tk.Label(row, text=route_text(lp["cycle"]), bg=bg,
                     fg=P["faint"] if losing else P["text"], font=font(9), anchor="w",
                     justify="left", wraplength=fly.wrap - self.px(70)).pack(side="left")

    def table_rates(self, parent, fly, now):
        cx = self.app.cx
        if not cx.edges:
            self.text(parent, "No rates read yet.", P["dim"], pady=(self.px(4), 0))
            return
        bg = P["bg"]
        fresh = cx.fresh(now)
        for (have, want), e in sorted(cx.edges.items(), key=lambda kv: -kv[1]["time"]):
            row = tk.Frame(parent, bg=bg)
            row.pack(fill="x", pady=(self.px(3), 0))
            expired = (have, want) not in fresh
            tk.Label(row, text=rate_text(have, want, e["rate"]), bg=bg,
                     fg=P["faint"] if expired else P["text"], font=font(9),
                     anchor="w").pack(side="left")
            if expired:
                tk.Label(row, text="expired", bg=bg, fg=P["faint"],
                         font=font(8)).pack(side="right")
            else:
                bar = Bar(row, self.app.scale, bg, width=56, height=4)
                bar.c.pack(side="right", pady=self.px(6))
                lbl = tk.Label(row, text="", bg=bg, fg=P["faint"], font=font(8))
                lbl.pack(side="right", padx=self.px(4))

                def upd(t, b=bar, lbl=lbl, e=e):
                    left = cx.time_left(e, t)
                    b.set(left / cx.max_age() if cx.max_age() else 0)
                    lbl.config(text=clock(left) if left > 0 else "expired")
                self.add_live("more", upd)
            hist = cx.history.range_text(have, want, now) if cx.history else ""
            if hist:
                self.text(parent, hist, P["faint"], size=8, indent=8)
