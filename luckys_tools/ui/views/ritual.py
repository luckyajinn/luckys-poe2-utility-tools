"""Ritual: favours on this screen, reroll advice, session and chase record."""

import tkinter as tk
import tkinter.font as tkfont

from ..theme import P, font, grade_color
from ..widgets import clear, div_text
from .base import View

NAME_MAX = 28        # favour names longer than this are cut in the compact list


def short_name(name, limit=NAME_MAX):
    return name if len(name) <= limit else name[:limit - 3].rstrip() + "..."


class RitualView(View):
    key = "rt"
    title = "Ritual"
    short = "RT"
    tile_action = "rt_screen"
    keys = (("rt_screen", "new screen"), ("rt_map", "next map"))

    def visible(self, now):
        """Hidden unless Settings, General, Show the Ritual tool is on."""
        return bool(self.cfg.get("show_ritual"))

    # -------------------------------------------------------- tile and status

    def tile(self, now):
        rt = self.app.rt
        best = rt.best()
        if best:
            value = div_text(best["value"], short=True)
            if best["tag"] == "CHASE":
                return {"head": "CHASE", "sub": value, "state": "go",
                        "color": grade_color("S")}
            if best["tag"] == "BUY":
                return {"head": "BUY", "sub": value, "state": "go"}
            return {"head": "SKIP", "sub": value, "state": "off"}
        if rt.armed(now):
            return {"head": "copy", "sub": "Ctrl+C favours", "state": "wait"}
        return {"head": "ready", "sub": "no screen yet", "state": "off"}

    def status(self, now):
        rt, prices = self.app.rt, self.app.prices
        if rt.items:
            color = grade_color("S") if rt.best()["tag"] == "CHASE" else P["dim"]
            return f"MAP {rt.map}, SCREEN {rt.session['screens']}", color
        if rt.armed(now):
            return "COPY FAVOURS", P["wait"]
        if prices.busy:
            return "PRICES", P["wait"]
        return "READY", P["dim"]

    # -------------------------------------------------------- drawing helpers

    def rule(self, parent, top=6, bottom=6):
        tk.Frame(parent, bg=P["line"], height=1).pack(
            fill="x", pady=(self.px(top), self.px(bottom)))

    def head(self, parent, left, right="", right_color=None):
        bg = P["bg"]
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(0, self.px(2)))
        tk.Label(row, text=left.upper(), bg=bg, fg=P["faint"],
                 font=font(8, "bold")).pack(side="left")
        if right:
            tk.Label(row, text=right, bg=bg, fg=right_color or P["faint"],
                     font=font(8)).pack(side="right")

    def rich(self, parent, parts, wrap):
        """Wrapped text whose parts can differ in weight: [(text, bold), ...]."""
        bg = P["bg"]
        fonts = {True: font(9, "bold"), False: font(9)}
        measure = {k: tkfont.Font(font=f) for k, f in fonts.items()}
        space = measure[False].measure(" ")
        row, used = None, wrap + 1
        for text, bold in parts:
            for word in text.split():
                w = measure[bold].measure(word)
                if row is None or used + space + w > wrap:
                    row = tk.Frame(parent, bg=bg)
                    row.pack(fill="x")
                    used = -space
                tk.Label(row, text=word, bg=bg, fg=P["text"], font=fonts[bold], bd=0,
                         padx=0, pady=0).pack(side="left", padx=(0 if used < 0 else space, 0))
                used += space + w

    def message(self, fly, sig, color, title, detail):
        """Idle and armed states: a coloured mark, a title and one plain sentence."""
        if not self.rebuild("hero", sig):
            return
        clear(fly.hero)
        bg = P["bg"]
        row = tk.Frame(fly.hero, bg=bg)
        row.pack(fill="x", pady=(self.px(4), self.px(2)))
        tk.Frame(row, bg=color, width=self.px(3)).pack(side="left", fill="y")
        col = tk.Frame(row, bg=bg)
        col.pack(side="left", fill="x", expand=True, padx=(self.px(10), 0))
        wrap = fly.wrap - self.px(16)
        tk.Label(col, text=title, bg=bg, fg=P["text"], font=font(11, "bold"), anchor="w",
                 justify="left", wraplength=wrap).pack(fill="x")
        tk.Label(col, text=detail, bg=bg, fg=P["dim"], font=font(9), anchor="w",
                 justify="left", wraplength=wrap).pack(fill="x", pady=(self.px(2), 0))

    def price_note(self, now):
        prices = self.app.prices
        if prices.error:
            return "No prices", P["bad"]
        if prices.data:
            return f"Prices {int(prices.age(now) // 60)} min old", P["faint"]
        return "Loading prices", P["faint"]

    # -------------------------------------------------------- flyout

    def draw(self, now, fly):
        app = self.app
        rt, prices = app.rt, app.prices
        bg = P["bg"]
        best = rt.best()
        if not best:
            if rt.armed(now):
                self.message(fly, ("rt-armed",), P["wait"], "Copy each favour",
                             "Hover a favour and press Ctrl+C. Do it for every favour "
                             "worth checking. Copies are read for 5 minutes.")
            else:
                self.message(fly, ("rt-idle", prices.error), P["faint"],
                             "Open a Ritual altar",
                             f"Press {self.hk('rt_screen')} when the favours show (and "
                             f"after each reroll), then hover each favour and press Ctrl+C.")
        else:
            sig = ("rt", best["name"], best["tag"], best.get("cost"), best["value"])
            if self.rebuild("hero", sig):
                clear(fly.hero)
                self.draw_verdict(fly, best)

        # favours on this screen, reroll advice, price age
        ranked = rt.ranked()
        note = self.price_note(now)
        sig = ("rt-sub", tuple((i["name"], i["tag"], i.get("cost"), i["value"], i["stack"])
                               for i in ranked),
               rt.reroll_advice(), rt.average_best() and round(rt.average_best(), 1), note)
        if self.rebuild("sub", sig):
            clear(fly.sub)
            if ranked:
                self.draw_favours(fly, ranked)
                self.draw_reroll(fly, best, note)
            else:
                row = tk.Frame(fly.sub, bg=bg)
                row.pack(fill="x", pady=(self.px(6), 0))
                tk.Label(row, text=f"Map {rt.map}, screen {rt.session['screens']}", bg=bg,
                         fg=P["faint"], font=font(8)).pack(side="left")
                tk.Label(row, text=note[0], bg=bg, fg=note[1], font=font(8)).pack(side="right")

        if not self.cfg["expanded"]:
            self.compact(fly, "rt")
            return
        record = rt.chase_record()
        sig = ("rt-more", tuple(rt.session.items()), tuple(record), rt.stats["screens"],
               round(rt.hours(), 1))
        if not self.rebuild("more", sig):
            return
        clear(fly.more)
        self.draw_details(fly, record)

    def draw_verdict(self, fly, best):
        bg = P["bg"]
        tag = best["tag"]
        if tag == "CHASE":
            big, color, size = "\u2605CHASE", grade_color("S"), 20
            title = best["name"]
        elif tag == "BUY":
            big, color, size = "BUY", P["go"], 28
            title = best["name"]
        else:
            big, color, size = "SKIP", P["dim"], 28
            title = "Nothing worth buying"
        value = div_text(best["value"], short=True)
        if tag == "SKIP":
            detail = f"Best is {short_name(best['name'], 22)}, {value}"
        elif best.get("cost"):
            detail = f"{value} for {best['cost']:,} Tribute"
        else:
            detail = value
        if tag == "CHASE":
            detail += ". Defer it if you cannot afford it."
        row = tk.Frame(fly.hero, bg=bg)
        row.pack(fill="x", pady=(self.px(2), 0))
        tk.Label(row, text=big, bg=bg, fg=color, font=font(size, "bold"), bd=0,
                 padx=0).pack(side="left")
        col = tk.Frame(row, bg=bg)
        col.pack(side="left", fill="x", expand=True, padx=(self.px(12), 0))
        wrap = fly.wrap - tkfont.Font(font=font(size, "bold")).measure(big) - self.px(16)
        tk.Label(col, text=title, bg=bg, fg=P["text"], font=font(11, "bold"), anchor="w",
                 justify="left", wraplength=wrap).pack(fill="x")
        tk.Label(col, text=detail, bg=bg, fg=P["dim"], font=font(9), anchor="w",
                 justify="left", wraplength=wrap).pack(fill="x")

    def draw_favours(self, fly, ranked):
        bg = P["bg"]
        self.rule(fly.sub, top=6, bottom=4)
        tag_colors = {"CHASE": grade_color("S"), "BUY": P["go"], "SKIP": P["off"]}
        for i in ranked:
            skip = i["tag"] == "SKIP"
            row = tk.Frame(fly.sub, bg=bg)
            row.pack(fill="x", pady=self.px(1))
            tk.Label(row, text=i["tag"], bg=tag_colors[i["tag"]],
                     fg=P["dim"] if skip else P["ink"], font=font(7, "bold"),
                     width=6).pack(side="left")
            stack = f" x{i['stack']}" if i["stack"] > 1 else ""
            tk.Label(row, text=short_name(i["name"]) + stack, bg=bg,
                     fg=P["faint"] if skip else P["text"],
                     font=font(9) if skip else font(9, "bold")).pack(
                side="left", padx=(self.px(7), 0))
            tk.Label(row, text=f"{i['cost']:,}" if i.get("cost") else "", bg=bg,
                     fg=P["faint"], font=font(8), width=6, anchor="e").pack(side="right")
            tk.Label(row, text=div_text(i["value"], short=True), bg=bg,
                     fg=P["faint"] if skip else P["text"], font=font(9)).pack(side="right")

    def draw_reroll(self, fly, best, note):
        rt = self.app.rt
        advice = rt.reroll_advice()
        avg = rt.average_best()
        avg_text = div_text(avg, short=True) if avg else ""
        if advice == "keep" and best["tag"] == "CHASE":
            parts = [("Buy first, then reroll.", True),
                     ("A chase item beats any average screen.", False)]
        elif advice == "keep":
            parts = [("Buy first, then reroll.", True),
                     (f"This screen beats your {avg_text} average.", False)]
        elif advice == "reroll":
            parts = [(f"Below your average screen ({avg_text}).", False),
                     ("Reroll if you can.", True)]
        elif best["tag"] == "SKIP":
            parts = [("Reroll if you can.", True),
                     ("Your average screen shows after 5 screens.", False)]
        else:
            parts = [("Buy first, then reroll.", True),
                     ("Your average screen shows after 5 screens.", False)]
        self.rule(fly.sub, top=6, bottom=4)
        self.head(fly.sub, "Reroll", note[0], note[1])
        self.rich(fly.sub, parts, fly.wrap)

    def draw_details(self, fly, record):
        rt = self.app.rt
        bg = P["bg"]
        more = fly.more
        rates = rt.session_rates()
        hours = rt.session.get("seconds", 0) / 3600
        maps = rt.session["maps"]
        self.rule(more, top=8, bottom=6)
        self.head(more, "This session", f"{maps} map{'s' if maps != 1 else ''}, {hours:.1f} h")
        avg = rt.average_best()
        for label, value in (("Favour screens (with rerolls)", f"{rt.session['screens']:,}"),
                             ("Favours copied", f"{rt.session['items']:,}"),
                             ("Best favour seen", div_text(rt.session["best"] or None,
                                                           short=True)),
                             ("Active time", f"{hours:.1f} h"),
                             ("Screens per hour", f"{rates[0]:.0f}" if rates else "-"),
                             ("Best BUY offered per hour",
                              div_text(rates[1], short=True) if rates else "-"),
                             ("Your average screen (all time)",
                              div_text(avg, short=True) if avg else "after 5 screens")):
            self.kv_row(more, label, value)

        self.rule(more, top=8, bottom=6)
        self.head(more, "Chase odds", f"{rt.stats['screens']:,} screens, all time")
        for name, count in record:
            eta = rt.chase_eta(count)
            eta_font = font(9, "bold") if count else font(9)
            row = tk.Frame(more, bg=bg)
            row.pack(fill="x", pady=(self.px(2), 0))
            tk.Label(row, text=name, bg=bg, fg=P["text"], font=font(9)).pack(side="left")
            fits = (tkfont.Font(font=font(9)).measure(name) + self.px(16)
                    + tkfont.Font(font=eta_font).measure(eta)) <= fly.wrap
            if not fits:                       # long name: the rate goes on its own line
                row = tk.Frame(more, bg=bg)
                row.pack(fill="x")
            tk.Label(row, text=eta, bg=bg, fg=grade_color("S") if count else P["dim"],
                     font=eta_font).pack(side="right" if fits else "left")
            odds = rt.chase_odds(name, count)
            if odds:
                tk.Label(more, text=odds[0].upper() + odds[1:] + ".", bg=bg, fg=P["faint"],
                         font=font(8), anchor="w", justify="left",
                         wraplength=fly.wrap).pack(fill="x")
        tk.Label(more, text=f"{rt.stats['items']:,} favours logged to data/ritual_log.csv.",
                 bg=bg, fg=P["faint"], font=font(8), anchor="w").pack(fill="x",
                                                                      pady=(self.px(6), 0))
