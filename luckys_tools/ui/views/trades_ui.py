"""Exchange view, trade log parts: the confirm list after F10, a run in
progress, and the Trades tab (expected vs realized, gold, starting point).

Mixed into ExchangeView; uses its helpers (rule, label, text, big_hero).
"""

import time
import tkinter as tk

from ...core import DATA_DIR
from ...exchange import clock, fmt_num, short
from ...trades import (run_currency, run_expected, run_expected_gold, run_progress,
                       run_projection, run_result, run_start, to_div, trade_text)
from ..theme import P, font
from ..widgets import clear, open_path

DONE_SHOW = 300          # a finished run stays on the tile this long (seconds)


def signed(n):
    return f"{n:+,.0f}" if abs(n) >= 10 or n == int(n) else f"{n:+.1f}"


def div(n):
    if n is None:
        return "no price"
    return f"{n:+.1f} div" if abs(n) < 100 else f"{n:+,.0f} div"


class TradesMixin:
    # -------------------------------------------------------- state

    def recent_done(self, now):
        last = self.app.book.last_done
        if last and now - last[0] < DONE_SHOW:
            return last[1]
        return None

    def run_profit_text(self, run, profit):
        cur = run_currency(run)
        unit = to_div(cur, self.app.prices)
        if unit is not None and cur != "Divine Orb":
            return f"{signed(profit)} {short(cur)} ({div(profit * unit)})"
        return f"{signed(profit)} {short(cur)}"

    def trades_tile(self, now):
        """Tile override while trades need attention, else None."""
        book = self.app.book
        if book.pending:
            n = len(book.pending)
            return {"head": f"{n} new", "sub": f"{self.hk('cx_log')} to log", "state": "wait"}
        run = book.active()
        if run and run_progress(run):
            done, legs = run_progress(run), len(run["steps"])
            return {"head": f"{done}/{legs}", "sub": f"run, leg {done + 1} next",
                    "state": "wait"}
        run = self.recent_done(now)
        if run:
            res = run_result(run)
            if res and res["profit"] is not None:
                cur = run_currency(run)
                unit = to_div(cur, self.app.prices)
                head = div(res["profit"] * unit) if unit else \
                    f"{signed(res['profit'])} {short(cur)}"
                exp = run_expected(run)
                sub = f"run done, {fmt_num(res['profit'])}" + \
                    (f" of {fmt_num(exp)}" if exp is not None else "")
                return {"head": head.replace(" div", ""), "sub": sub,
                        "state": "go" if res["profit"] > 0 else "bad"}
        return None

    def trades_status(self, now):
        book = self.app.book
        if book.pending:
            return f"{len(book.pending)} filled orders found", P["go"]
        run = book.active()
        if run and run_progress(run):
            return f"Run started {clock(now - run['time'])} ago", P["wait"]
        return None

    # -------------------------------------------------------- flyout: confirm

    def draw_confirm(self, fly, now):
        book = self.app.book
        pend = book.pending
        run = book.active()
        starts = next((p["start"] for p in pend if p["start"]), None)
        matched = sum(1 for p in pend if p["leg"] is not None)
        if starts:
            where = f'Starts your "{starts[0].get("label", "")}" run'
        elif matched and run:
            where = f'Matched to your "{run.get("label", "")}" run'
        else:
            where = "Not part of a run"
        sig = ("confirm", tuple((p["row"]["a_qty"], p["row"]["b_qty"], p["on"],
                                 p["trade"]["give"], p["trade"]["get"]) for p in pend))
        if self.rebuild("hero", sig):
            clear(fly.hero)
            self.big_hero(fly, str(len(pend)), P["go"], "New trades to log", where)
        if not self.rebuild("sub", sig):
            return
        sub = fly.sub
        clear(sub)
        self.rule(sub)
        bg = P["bg"]
        for i, p in enumerate(pend):
            row = tk.Frame(sub, bg=bg, cursor="hand2")
            row.pack(fill="x", pady=(self.px(3), 0))
            box = tk.Label(row, text="\u2713" if p["on"] else " ", width=2,
                           bg=P["go"] if p["on"] else bg, fg=P["ink"], font=font(8, "bold"),
                           highlightthickness=1, highlightbackground=P["go"] if p["on"]
                           else P["faint"])
            box.pack(side="left")
            t = p["trade"]
            text = trade_text(t) + (" ?" if t.get("guess") else "")
            lbl = tk.Label(row, text=text, bg=bg, fg=P["text"] if p["on"] else P["faint"],
                           font=font(9), anchor="w")
            lbl.pack(side="left", fill="x", expand=True, padx=(self.px(8), 0))
            note = f"leg {p['leg'] + 1}" if p["leg"] is not None else ""
            tk.Label(row, text=note, bg=bg, fg=P["faint"], font=font(8)).pack(side="right")
            for w in (row, box, lbl):
                w.bind("<Button-1>", lambda e, i=i: self.toggle_pending(i))
        btns = tk.Frame(sub, bg=bg)
        btns.pack(fill="x", pady=(self.px(8), 0))
        n = sum(1 for p in pend if p["on"])
        self.flat_button(btns, f"Log {n}", lambda: self.app.log_trades(time.time()), primary=True)
        self.flat_button(btns, "Edit", self.edit_pending)
        self.flat_button(btns, "Skip", self.skip_pending)
        self.rule(sub)
        guess = any(p["trade"].get("guess") for p in pend)
        tip = (f"Click a row to untick a wrong read, or Edit to fix a number. Press "
               f"{self.hk('cx_log')} again to log the ticked rows.")
        if guess:
            tip += " Names with ? are a guess from the icon."
        self.text(sub, tip, P["dim"], size=8, pady=(self.px(6), 0))

    def flat_button(self, parent, text, cmd, primary=False):
        b = tk.Label(parent, text=text, bg=P["accent"] if primary else P["bg"],
                     fg=P["ink"] if primary else P["text"], font=font(9, "bold" if primary
                                                                      else "normal"),
                     padx=self.px(10), pady=self.px(3), cursor="hand2", highlightthickness=1,
                     highlightbackground=P["accent"] if primary else P["faint"])
        b.pack(side="left", padx=(0, self.px(8)))
        b.bind("<Button-1>", lambda e: cmd())
        return b

    def toggle_pending(self, i):
        p = self.app.book.pending[i]
        p["on"] = not p["on"]
        self.app.touch()

    def skip_pending(self):
        self.app.book.skip()
        self.app.touch()

    def edit_pending(self):
        """A small window to fix numbers and names the reader got wrong."""
        from ...exchange import KNOWN_CURRENCIES
        app = self.app
        pend = app.book.pending
        if not pend:
            return
        win = tk.Toplevel(app.root)
        win.title("Edit trades")
        win.configure(bg=P["bg"])
        win.attributes("-topmost", True)
        names = sorted(set(KNOWN_CURRENCIES) | set(getattr(app.icon_lib, "names", []) or []))
        fields = []
        for i, p in enumerate(pend):
            t = p["trade"]
            row = tk.Frame(win, bg=P["bg"])
            row.pack(fill="x", padx=12, pady=4)
            vals = []
            for label, key, width in (("Gave", "give_qty", 8), ("", "give", 22),
                                      ("Got", "get_qty", 8), ("", "get", 22)):
                if label:
                    tk.Label(row, text=label, bg=P["bg"], fg=P["dim"],
                             font=font(9)).pack(side="left", padx=(6, 4))
                var = tk.StringVar(value=str(t.get(key) or ""))
                if key in ("give", "get"):
                    from tkinter import ttk
                    w = ttk.Combobox(row, textvariable=var, values=names, width=width)
                else:
                    w = tk.Entry(row, textvariable=var, width=width)
                w.pack(side="left")
                vals.append((key, var))
            fields.append((p, vals))

        def save():
            for p, vals in fields:
                t = p["trade"]
                for key, var in vals:
                    v = var.get().strip()
                    if key.endswith("qty"):
                        try:
                            n = int(v.replace(",", ""))
                        except ValueError:
                            continue
                        if n > 0:
                            t[key] = n
                    else:
                        t[key] = v or None
                t.pop("guess", None)
            app.touch()
            win.destroy()
        bar = tk.Frame(win, bg=P["bg"])
        bar.pack(fill="x", padx=12, pady=(6, 12))
        tk.Button(bar, text="Save", command=save).pack(side="right")
        tk.Button(bar, text="Cancel", command=win.destroy).pack(side="right", padx=6)

    # -------------------------------------------------------- flyout: run in progress

    def draw_run(self, fly, run, now):
        done, legs = run_progress(run), len(run["steps"])
        cur = run_currency(run)
        exp = run_expected(run) or 0.0
        sig = ("run", run["id"], tuple(bool(l) for l in run["legs"]))
        if self.rebuild("hero", sig):
            clear(fly.hero)
            self.big_hero(fly, f"{done}/{legs}", P["wait"],
                          f"{(run.get('label') or 'Suggested').capitalize()} run",
                          f"Expected {signed(exp)} {short(cur)} "
                          f"({exp / run_start(run) * 100:.1f}%)")
        if not self.rebuild("sub", sig + (self.app.book.gold and self.app.book.gold["value"],)):
            return
        sub = fly.sub
        clear(sub)
        self.rule(sub)
        self.label(sub, "Legs", "expected, got")
        bg = P["bg"]
        prev = None
        for i, (st, leg) in enumerate(zip(run["steps"], run["legs"])):
            row = tk.Frame(sub, bg=bg)
            row.pack(fill="x", pady=self.px(1))
            if leg:
                tk.Label(row, text="\u2713", bg=bg, fg=P["go"], font=font(9, "bold"),
                         width=2).pack(side="left")
                expect = (prev["get_qty"] if prev else st["give"]) * st["get"] / st["give"]
                diff = leg["get_qty"] - expect
                txt = f"{leg['give_qty']:,} {short(st['have'])} > {leg['get_qty']:,} " \
                      f"{short(st['want'])}"
                tk.Label(row, text=txt, bg=bg, fg=P["text"], font=font(9)).pack(side="left")
                color = P["go"] if diff >= -0.5 else P["wait"]
                tk.Label(row, text=f"{signed(diff)} {short(st['want'])}", bg=bg, fg=color,
                         font=font(8)).pack(side="right")
                prev = leg
            else:
                tk.Label(row, text=str(i + 1), bg=bg, fg=P["faint"], font=font(9),
                         width=2).pack(side="left")
                give = prev["get_qty"] if prev else st["give"]
                tk.Label(row, text=f"{give:,.0f} {short(st['have'])} > {short(st['want'])}",
                         bg=bg, fg=P["dim"], font=font(9)).pack(side="left")
                tk.Label(row, text="waiting", bg=bg, fg=P["faint"],
                         font=font(8)).pack(side="right")
                prev = None if not prev else {"get_qty": give * st["get"] / st["give"]}
        self.rule(sub)
        self.label(sub, "On track for")
        proj = run_projection(run) - run_start(run)
        self.text(sub, f"{self.run_profit_text(run, proj)} at the rates you read.", weight="bold")
        gold = self.app.book.gold
        self.text(sub, f"Gold: expected {fmt_num(run_expected_gold(run))}"
                       + (f". In your inventory: {gold['value']:,}." if gold else "."),
                  P["faint"], size=8)

    # -------------------------------------------------------- details: trades tab

    def table_trades(self, parent, fly, now):
        app = self.app
        book, prices = app.book, app.prices
        s = book.summary(prices)
        bg = P["bg"]
        if s["runs"]:
            pct = f" You kept {s['real'] / s['exp'] * 100:.0f}%." if s["exp"] > 0 else ""
            self.text(parent, f"Realized {div(s['real'])}, expected {div(s['exp'])}.{pct}",
                      weight="bold", pady=(self.px(4), 0))
            self.compare(parent, fly, "Expected", s["exp"], max(s["exp"], s["real"], 1e-9),
                         div(s["exp"]), P["faint"])
            self.compare(parent, fly, "Realized", s["real"], max(s["exp"], s["real"], 1e-9),
                         div(s["real"]), P["go"] if s["real"] >= 0 else P["bad"])
            self.kv_row(parent, "Gold expected", f"{s['gold_exp']:,.0f}", P["dim"])
            self.kv_row(parent, "Gold spent", f"{s['gold_real']:,.0f}", P["dim"])
            if s["unpriced"]:
                self.text(parent, "Some runs start in a currency with no price yet, so they "
                                  "are left out of the Divine totals.", P["faint"], size=8)
            self.label(parent, "Runs", "expected, realized")
            for r in s["runs"][-8:]:
                run, res = r["run"], r["result"]
                row = tk.Frame(parent, bg=bg)
                row.pack(fill="x", pady=self.px(1))
                route = " > ".join(short(n) for n in run["cycle"] + run["cycle"][:1])
                tk.Label(row, text=route + ("  (no rate)" if run_expected(run) is None else ""),
                         bg=bg, fg=P["text"], font=font(9), anchor="w").pack(side="left")
                color = P["go"] if res["profit"] >= r["exp"] * 0.9 else P["wait"]
                tk.Label(row, text=signed(res["profit"]), bg=bg, fg=color, width=6,
                         font=font(9, "bold"), anchor="e").pack(side="right")
                tk.Label(row, text=signed(r["exp"]), bg=bg, fg=P["dim"], width=6,
                         font=font(9), anchor="e").pack(side="right")
        else:
            self.text(parent, f"No finished runs this session. Press {self.hk('cx_log')} "
                              f"with your filled orders showing to log them.", P["dim"],
                      pady=(self.px(4), 0))
        if book.loose:
            self.label(parent, "Not in a run", "at poe.ninja prices")
            for t in book.loose[-6:]:
                v = t.get("value")
                self.kv_row(parent, trade_text(t), div(v) if v is not None else "no price",
                            P["go"] if (v or 0) >= 0 else P["bad"])
        if book.gold:
            self.kv_row(parent, "Inventory gold",
                        f"{book.gold['value']:,} ({clock(now - book.gold['time'])} ago)"
                        if now - book.gold["time"] < 3600 else f"{book.gold['value']:,}",
                        P["dim"])
        self.draw_holdings(parent, fly, now)
        btns = tk.Frame(parent, bg=bg)
        btns.pack(fill="x", pady=(self.px(8), 0))
        self.flat_button(btns, "New session", self.new_session)
        self.flat_button(btns, "Open CSV", lambda: open_path(DATA_DIR / "trades.csv"))

    def compare(self, parent, fly, label, value, top, text, color):
        bg = P["bg"]
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=self.px(1))
        tk.Label(row, text=label, bg=bg, fg=P["dim"], font=font(9), width=9,
                 anchor="w").pack(side="left")
        tk.Label(row, text=text, bg=bg, fg=color, font=font(9, "bold"), width=10,
                 anchor="e").pack(side="right")
        w = int(fly.wrap - self.px(170))
        c = tk.Canvas(row, width=w, height=self.px(8), bg=bg, highlightthickness=0)
        c.pack(side="left", padx=self.px(6))
        c.create_rectangle(0, 0, w, self.px(8), fill=P["line"], width=0)
        c.create_rectangle(0, 0, int(w * max(0.0, min(1.0, value / top))), self.px(8),
                           fill=color, width=0)

    def draw_holdings(self, parent, fly, now):
        hold, prices = self.app.hold, self.app.prices
        self.label(parent, "Starting point", "stash tabs read")
        if not hold.tabs:
            self.text(parent, f"Open a currency stash tab and press {self.hk('cx_stash')} to "
                              f"see what you hold. Read each tab you trade from.", P["dim"],
                      size=8)
            return
        total, rows, unpriced = hold.value(prices)
        if not prices.data:
            self.text(parent, "Waiting for poe.ninja prices.", P["dim"], size=8)
        start = hold.start
        if start:
            change = total - start["value"]
            when = time.strftime("%b %d %H:%M", time.localtime(start["time"]))
            self.kv_row(parent, f"Start ({when})", f"{start['value']:,.1f} div", P["dim"])
            self.kv_row(parent, "Now", f"{total:,.1f} div ({change:+,.1f})",
                        P["go"] if change >= 0 else P["bad"])
        else:
            self.kv_row(parent, "Now", f"{total:,.1f} div")
        for name, count, value in rows[:5]:
            self.kv_row(parent, f"{count:,} {short(name)}", f"{value:,.1f} div", P["faint"])
        if unpriced:
            self.text(parent, f"{len(unpriced)} kinds with no price are left out.",
                      P["faint"], size=8)
        btns = tk.Frame(parent, bg=P["bg"])
        btns.pack(fill="x", pady=(self.px(4), 0))
        self.flat_button(btns, "Set as start", self.mark_start)
        self.flat_button(btns, "Clear tabs", self.clear_holdings)

    def new_session(self):
        self.app.book.new_session()
        self.app.touch()

    def mark_start(self):
        self.app.hold.mark_start(self.app.prices, time.time())
        self.app.touch()

    def clear_holdings(self):
        self.app.hold.clear()
        self.app.touch()
