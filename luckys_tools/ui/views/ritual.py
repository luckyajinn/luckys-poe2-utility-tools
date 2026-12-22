"""Ritual: favours on this screen, reroll advice, session and chase record."""

import tkinter as tk

from ..theme import P, font, grade_color
from ..widgets import clear, div_text
from .base import View


class RitualView(View):
    key = "rt"
    title = "Ritual"
    short = "RT"
    tile_action = "rt_screen"
    keys = (("rt_screen", "new screen"), ("rt_map", "next map"))

    # -------------------------------------------------------- tile and status

    def tile(self, now):
        rt = self.app.rt
        best = rt.best()
        if best:
            if best["tag"] == "CHASE":
                return {"head": "CHASE", "sub": best["name"], "state": "go",
                        "color": grade_color("S")}
            if best["tag"] == "BUY":
                return {"head": "BUY", "sub": div_text(best["value"], short=True), "state": "go"}
            return {"head": "SKIP", "sub": "reroll", "state": "off"}
        if rt.armed(now):
            return {"head": "copy", "sub": "Ctrl+C favours", "state": "wait"}
        return {"head": "ready", "sub": "no screen yet", "state": "off"}

    def status(self, now):
        rt, prices = self.app.rt, self.app.prices
        best = rt.best()
        if best and best["tag"] == "CHASE":
            return best["name"].upper()[:18], grade_color("S")
        if rt.items:
            return f"{len(rt.items)} FAVOUR{'S' if len(rt.items) != 1 else ''}", P["go"]
        if rt.armed(now):
            return "COPY FAVOURS", P["wait"]
        if prices.busy:
            return "PRICES", P["wait"]
        return "READY", P["dim"]

    # -------------------------------------------------------- flyout

    def draw(self, now, fly):
        app = self.app
        rt, prices = app.rt, app.prices
        bg = P["bg"]
        best = rt.best()
        if not best:
            if rt.armed(now):
                self.hero_message(fly, ("rt-armed",), "\u2022", P["wait"], "Copy each favour",
                                  "Hover a favour and press Ctrl+C. Do it for every favour "
                                  "worth checking. Copies are read for 5 minutes.")
            else:
                self.hero_message(fly, ("rt-idle", prices.error), "\u2022", P["faint"],
                                  "Open a Ritual altar",
                                  f"Press {self.hk('rt_screen')} when the favours show (and "
                                  f"after each reroll), then hover each favour and press Ctrl+C.")
        else:
            sig = ("rt", best["name"], best["tag"], best.get("cost"), best["value"])
            if self.rebuild("hero", sig):
                clear(fly.hero)
                if best["tag"] == "CHASE":
                    big, color = "\u2605", grade_color("S")
                    title = f"{best['name']} is on offer"
                    detail = div_text(best["value"])
                elif best["tag"] == "BUY":
                    big, color = "BUY", P["go"]
                    title = best["name"]
                    detail = div_text(best["value"])
                else:
                    big, color = "SKIP", P["dim"]
                    title = "Nothing worth buying"
                    detail = "Reroll if you have a reroll left."
                if best["tag"] != "SKIP" and best.get("cost") and best["value"]:
                    detail += (f". {best['cost']:,} Tribute, "
                               f"{best['value'] / best['cost'] * 100:.2f} div per 100")
                if best["tag"] == "CHASE":
                    detail += ". If you cannot afford it, defer it"
                if best["tag"] != "SKIP":
                    detail += "."
                tk.Label(fly.hero, text=big, bg=bg, fg=color, font=font(24, "bold"),
                         padx=self.px(4)).pack(side="left", pady=self.px(4))
                col = tk.Frame(fly.hero, bg=bg)
                col.pack(side="left", fill="x", expand=True, pady=self.px(4),
                         padx=(self.px(8), 0))
                wrap = fly.wrap - self.px(110)
                tk.Label(col, text=title, bg=bg, fg=P["text"], font=font(10, "bold"), anchor="w",
                         justify="left", wraplength=wrap).pack(fill="x")
                tk.Label(col, text=detail, bg=bg, fg=P["dim"], font=font(9), anchor="w",
                         justify="left", wraplength=wrap).pack(fill="x")

        # favours on this screen, then the session line
        ranked = rt.ranked()
        sig = ("rt-sub", tuple((i["name"], i["tag"], i.get("cost"), i["value"]) for i in ranked),
               rt.reroll_advice(),
               rt.map, rt.session["screens"], prices.data and int(prices.data["time"]),
               prices.error)
        if self.rebuild("sub", sig):
            clear(fly.sub)
            tag_colors = {"CHASE": grade_color("S"), "BUY": P["go"], "SKIP": P["line"]}
            for i in ranked:
                skip = i["tag"] == "SKIP"
                row = tk.Frame(fly.sub, bg=bg)
                row.pack(fill="x", pady=(self.px(3), 0))
                tk.Label(row, text=i["tag"], bg=tag_colors[i["tag"]],
                         fg=P["dim"] if skip else P["ink"], font=font(7, "bold"),
                         width=6).pack(side="left")
                stack = f" x{i['stack']}" if i["stack"] > 1 else ""
                tk.Label(row, text=i["name"] + stack, bg=bg,
                         fg=P["faint"] if skip else P["text"],
                         font=font(9) if skip else font(9, "bold")).pack(
                    side="left", padx=(self.px(6), 0))
                if i.get("cost"):
                    tk.Label(row, text=f"{i['cost']:,}", bg=bg, fg=P["faint"], font=font(8),
                             width=6, anchor="e").pack(side="right")
                tk.Label(row, text=div_text(i["value"], short=True), bg=bg,
                         fg=P["faint"] if skip else P["text"], font=font(9)).pack(side="right")
            advice = rt.reroll_advice()
            if advice:
                avg = rt.average_best()
                text = (f"Below your average screen ({div_text(avg, short=True)}). "
                        f"Reroll if you can." if advice == "reroll" else
                        f"At or above your average screen ({div_text(avg, short=True)}). "
                        f"Buy before rerolling.")
                tk.Label(fly.sub, text=text, bg=bg,
                         fg=P["wait"] if advice == "reroll" else P["go"],
                         font=font(9), anchor="w", justify="left",
                         wraplength=fly.wrap).pack(fill="x", pady=(self.px(4), 0))
            line = tk.Frame(fly.sub, bg=bg)
            line.pack(fill="x", pady=(self.px(6), 0))
            tk.Label(line, text=f"Map {rt.map}, screen {rt.session['screens']}.", bg=bg,
                     fg=P["dim"], font=font(9)).pack(side="left")
            if prices.error:
                note, color = "No prices", P["bad"]
            elif prices.data:
                note, color = f"Prices {int(prices.age(now) // 60)} min old", P["faint"]
            else:
                note, color = "Loading prices", P["faint"]
            tk.Label(line, text=note, bg=bg, fg=color, font=font(8)).pack(side="right")

        if not self.cfg["expanded"]:
            self.compact(fly, "rt")
            return
        record = rt.chase_record()
        sig = ("rt-more", tuple(rt.session.items()), tuple(record), rt.stats["screens"],
               round(rt.hours(), 1))
        if not self.rebuild("more", sig):
            return
        more = fly.more
        clear(more)
        rates = rt.session_rates()
        self.section_title(more, "This session", f"{rt.session['maps']} maps")
        for label, value in (("Favour screens (with rerolls)", f"{rt.session['screens']:,}"),
                             ("Favours copied", f"{rt.session['items']:,}"),
                             ("Best favour seen", div_text(rt.session["best"] or None)),
                             ("Active time", f"{rt.session.get('seconds', 0) / 3600:.1f} h"),
                             ("Screens per hour", f"{rates[0]:.0f}" if rates else "-"),
                             ("Best BUY offered per hour", div_text(rates[1]) if rates else "-"),
                             ("Your average screen (all time)",
                              div_text(rt.average_best()) if rt.average_best()
                              else "after 5 screens")):
            self.kv_row(more, label, value)
        self.section_title(more, "Chase items seen", "All time")
        for name, count in record:
            self.kv_row(more, name, rt.chase_eta(count), grade_color("S") if count else None)
            odds = rt.chase_odds(name, count)
            if odds:
                tk.Label(more, text="  " + odds, bg=bg, fg=P["faint"], font=font(8), anchor="w",
                         justify="left", wraplength=fly.wrap).pack(fill="x")
        tk.Label(more, text=f"{rt.stats['items']:,} favours logged to data/ritual_log.csv.",
                 bg=bg, fg=P["faint"], font=font(8), anchor="w").pack(fill="x",
                                                                      pady=(self.px(4), 0))
