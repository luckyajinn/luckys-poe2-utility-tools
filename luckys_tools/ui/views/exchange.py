"""Exchange: the best currency loop, run sizes, other loops and rates."""

import tkinter as tk

from ...exchange import clock, fmt_num, rate_text, route_text, run_text, short
from ..theme import P, font
from ..widgets import Bar, clear
from .base import View


class ExchangeView(View):
    key = "cx"
    title = "Exchange"
    short = "EX"
    tile_action = "cx_read"
    keys = (("cx_read", "read"), ("cx_clear", "clear"), ("cx_calibrate", "recalibrate"))

    def threshold(self):
        return float(self.cfg["alert_margin_pct"]) / 100

    # -------------------------------------------------------- tile and status

    def tile(self, now):
        cx, loops = self.app.cx, self.app.loops
        best = loops[0] if loops else None
        if best:
            m = best["margin"]
            frac = best["expires_in"] / cx.max_age() if cx.max_age() else 0
            state = "go" if m >= self.threshold() else "off"
            return {"head": f"{m * 100:+.1f}%", "sub": "", "state": state, "bar": frac}
        if cx.error:
            return {"head": "no read", "sub": "see details", "state": "bad"}
        prog = cx.progress(now)
        if prog:
            done = prog[0]
            return {"head": f"{done}/{done + 1}", "sub": "read next pair", "state": "wait"}
        return {"head": "ready", "sub": "no rates yet", "state": "off"}

    def status(self, now):
        busy = self.busy_status()
        if busy:
            return busy
        cx = self.app.cx
        if cx.error:
            return "NO READ", P["bad"]
        if cx.last:
            return f"READ {clock(now - cx.last['time'])}", P["go"]
        return "READY", P["dim"]

    # -------------------------------------------------------- flyout

    def draw(self, now, fly):
        app, cx, loops = self.app, self.app.cx, self.app.loops
        keys = self.cfg["hotkeys"]
        read_key = self.hk("cx_read")
        threshold = self.threshold()
        best = loops[0] if loops else None
        bg = P["bg"]

        if cx.error and not best:
            self.hero_message(fly, ("err", cx.error), "?", P["bad"], cx.error,
                              f"Open the Currency Exchange with a pair loaded, then {read_key}. "
                              f"Moved the game window? {self.hk('cx_calibrate')}.")
        elif best:
            self.draw_best_loop(fly, best, threshold, now)
        else:
            prog = cx.progress(now)
            if prog:
                done, have, want = prog
                self.hero_message(fly, ("prog", prog), f"{done}/{done + 1}", P["wait"],
                                  f"Next: read {short(have)} > {short(want)}",
                                  f"I have {short(have)}, I want {short(want)}, then {read_key}.")
            else:
                self.hero_message(fly, ("idle",), "\u2022", P["faint"], "No rates yet",
                                  f"Load a pair in the Currency Exchange and press {read_key}. "
                                  f"Read each pair of a loop to see its margin.")

        # last read line
        last = cx.last
        edge_key = (last["have"], last["want"]) if last else None
        if self.rebuild("sub", ("cx", edge_key, last and last["rate"])):
            clear(fly.sub)
            if last:
                row = tk.Frame(fly.sub, bg=bg)
                row.pack(fill="x", pady=(self.px(6), 0))
                tk.Label(row, text="Last: " + rate_text(last["have"], last["want"], last["rate"]),
                         bg=bg, fg=P["dim"], font=font(9), anchor="w").pack(side="left")
                bar = Bar(row, app.scale, bg)
                bar.c.pack(side="right", pady=self.px(6))
                lbl = tk.Label(row, text="", bg=bg, fg=P["faint"], font=font(8))
                lbl.pack(side="right", padx=self.px(4))

                def upd(t, bar=bar, lbl=lbl, e=last):
                    left = cx.time_left(e, t)
                    bar.set(left / cx.max_age())
                    lbl.config(text=clock(left) if left > 0 else "expired")
                self.add_live("sub", upd)

        if not self.cfg["expanded"]:
            self.compact(fly, "cx")
            return

        fresh_keys = tuple(sorted(cx.fresh(now)))
        sig = ("cx-more", tuple((tuple(l["cycle"]), round(l["margin"], 4)) for l in loops[:8]),
               tuple(sorted((k, round(e["rate"], 6)) for k, e in cx.edges.items())), fresh_keys)
        if not self.rebuild("more", sig):
            return
        more = fly.more
        clear(more)
        plans = cx.plans(loops[0], now) if loops and loops[0]["margin"] > 0 else []
        if plans:
            start = short(plans[0]["steps"][0]["have"])
            self.section_title(more, "Run sizes", "Profit")
            for r in plans:
                row = tk.Frame(more, bg=bg)
                row.pack(fill="x", pady=(self.px(2), 0))
                tk.Label(row, text=r["label"].capitalize(), bg=bg, fg=P["text"],
                         font=font(9, "bold")).pack(side="left")
                tk.Label(row, text=f"+{r['profit']:,} {start} ({r['margin'] * 100:+.1f}%)", bg=bg,
                         fg=P["go"], font=font(9, "bold")).pack(side="right")
                for st in r["steps"]:
                    tk.Label(more, text=f"  Give {st['give']:,} {short(st['have'])}, "
                                        f"get {st['get']:,} {short(st['want'])}",
                             bg=bg, fg=P["text"], font=font(9), anchor="w").pack(fill="x")
                extra = []
                if r["leftovers"]:
                    extra.append("Left over: " + ", ".join(
                        f"{n:,} {short(c)}" for c, n in r["leftovers"].items()))
                if r["gold"]:
                    extra.append(f"{fmt_num(r['gold'])} gold")
                if extra:
                    tk.Label(more, text="  " + ". ".join(extra) + ".", bg=bg, fg=P["faint"],
                             font=font(8), anchor="w").pack(fill="x")
        if len(loops) > 1:
            self.section_title(more, "Other loops", "Margin")
            for lp in loops[1:8]:
                row = tk.Frame(more, bg=bg)
                row.pack(fill="x", pady=self.px(1))
                losing = lp["margin"] < 0
                tk.Label(row, text=route_text(lp["cycle"]), bg=bg,
                         fg=P["faint"] if losing else P["text"],
                         font=font(9), anchor="w").pack(side="left")
                color = P["go"] if lp["margin"] >= threshold else (P["bad"] if losing else P["dim"])
                tk.Label(row, text=f"{lp['margin'] * 100:+.1f}%", bg=bg, fg=color,
                         font=font(9, "bold")).pack(side="right")
        if cx.edges:
            self.section_title(more, "Rates", "Time left")
            for (have, want), e in sorted(cx.edges.items(), key=lambda kv: -kv[1]["time"]):
                row = tk.Frame(more, bg=bg)
                row.pack(fill="x", pady=self.px(1))
                expired = (have, want) not in fresh_keys
                tk.Label(row, text=rate_text(have, want, e["rate"]), bg=bg,
                         fg=P["faint"] if expired else P["text"], font=font(9),
                         anchor="w").pack(side="left")
                if expired:
                    tk.Label(row, text="expired", bg=bg, fg=P["faint"],
                             font=font(8)).pack(side="right")
                else:
                    bar = Bar(row, app.scale, bg)
                    bar.c.pack(side="right", pady=self.px(6))
                    self.add_live("more", lambda t, b=bar, e=e:
                                  b.set(cx.time_left(e, t) / cx.max_age()))
                hist = cx.history.range_text(have, want, now) if cx.history else ""
                if hist:
                    tk.Label(more, text="  " + hist, bg=bg, fg=P["faint"], font=font(8),
                             anchor="w").pack(fill="x")

    def draw_best_loop(self, fly, best, threshold, now):
        app = self.app
        plans = app.cx.plans(best, now) if best["margin"] > 0 else []
        plan = plans[0] if plans else None
        sig = ("loop", tuple(best["cycle"]), round(best["margin"], 4), best["gold"],
               plan and run_text(plan))
        if not self.rebuild("hero", sig):
            return
        clear(fly.hero)
        bg = P["bg"]
        m = best["margin"]
        color = P["go"] if m >= threshold else (P["bad"] if m < 0 else P["dim"])
        margin = tk.Label(fly.hero, text=f"{m * 100:+.1f}%", bg=bg, fg=color,
                          font=font(26, "bold"), padx=self.px(4))
        margin.pack(side="left", pady=self.px(4))
        col = tk.Frame(fly.hero, bg=bg)
        col.pack(side="left", fill="x", expand=True, pady=self.px(4), padx=(self.px(8), 0))
        wrap = fly.wrap - self.px(130)
        tk.Label(col, text=route_text(best["cycle"]), bg=bg, fg=P["text"],
                 font=font(10, "bold"), anchor="w", justify="left",
                 wraplength=wrap).pack(fill="x")
        if plan:
            start = short(plan["steps"][0]["have"])
            tk.Label(col, text=f"Run: {run_text(plan)} (+{plan['profit']:,} {start})",
                     bg=bg, fg=P["text"], font=font(9), anchor="w", justify="left",
                     wraplength=wrap).pack(fill="x")
        else:
            gold = (f"{fmt_num(best['gold'])} gold per {short(best['cycle'][0])}. "
                    if best["gold"] is not None else "")
            tk.Label(col, text=f"Best loop. {gold}", bg=bg, fg=P["dim"], font=font(9),
                     anchor="w", justify="left", wraplength=wrap).pack(fill="x")
        exp = tk.Label(col, text="", bg=bg, fg=P["dim"], font=font(9), anchor="w")
        exp.pack(fill="x")

        def upd(t, exp=exp, lbl=margin, color=color, cycle=tuple(best["cycle"])):
            cur = next((l for l in app.loops if tuple(l["cycle"]) == cycle), None)
            if cur:
                exp.config(text=f"Oldest leg expires in {clock(cur['expires_in'])}",
                           fg=P["wait"] if cur["expires_in"] < 30 else P["dim"])
            alert = t < app.alert_until and int(t * 5) % 2 == 0
            lbl.config(bg=color if alert else bg, fg=bg if alert else color)
        self.add_live("hero", upd)
