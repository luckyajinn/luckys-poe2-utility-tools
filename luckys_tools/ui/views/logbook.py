"""Logbook: the last book's rumours with grades, and the section tally."""

import tkinter as tk

from ..theme import P, font, grade_color
from ..widgets import badge, clear
from .base import View

GRADE_SOURCE = ("Community grades, December 2026: novatus9 cheatsheet, AOEAH, "
                "poe2mt, ConquestCapped and Exile Codex.")


class LogbookView(View):
    key = "lb"
    title = "Logbook"
    short = "LB"
    tile_action = "lb_read"
    keys = (("lb_read", "read"), ("lb_auto", "auto"), ("lb_reset", "new section"))

    def counts(self):
        counts = {}
        for r in self.app.lb.tally():
            counts[r["grade"]] = counts.get(r["grade"], 0) + 1
        return counts

    # -------------------------------------------------------- tile and status

    def tile(self, now):
        lb = self.app.lb
        counts = self.counts()
        sub = f"{counts.get('S', 0)} S, {counts.get('A', 0)} A"
        if lb.error and not lb.last:
            return {"head": "no panel", "sub": "see details", "state": "bad"}
        if lb.last:
            seen = lb.last["status"] == "seen"
            return {"head": "seen" if seen else "new", "sub": sub, "grade": lb.best_grade(),
                    "state": "wait" if seen else "go", "dim_grade": seen}
        if lb.auto:
            return {"head": "auto", "sub": "waiting for a book", "state": "wait"}
        return {"head": "ready", "sub": "no book yet", "state": "off"}

    def status(self, now):
        busy = self.busy_status()
        if busy:
            return busy
        lb = self.app.lb
        if lb.error:
            if lb.error.startswith("Auto read turned off"):
                return "AUTO OFF", P["wait"]
            return "NO PANEL", P["bad"]
        if lb.last:
            if lb.last["status"] == "seen":
                return "SEEN BEFORE", P["wait"]
            return "NEW BOOK", P["go"]
        return ("AUTO" if lb.auto else "READY"), (P["go"] if lb.auto else P["dim"])

    # -------------------------------------------------------- flyout

    def draw(self, now, fly):
        lb = self.app.lb
        last = lb.last
        bg = P["bg"]
        if lb.error and not last:
            self.hero_message(fly, ("err", lb.error), "?", P["bad"], lb.error,
                              f"Hover or move a logbook so Island Rumours shows, "
                              f"then {self.hk('lb_read')}.")
        elif not last:
            self.hero_message(fly, ("idle", lb.auto), "\u2022", P["faint"], "No logbook read yet",
                              f"Hover a logbook and press {self.hk('lb_read')}, "
                              f"or {self.hk('lb_auto')} to read automatically "
                              f"while you move books around.")
        else:
            expanded = self.cfg["expanded"]
            sig = ("book", last["status"], expanded,
                   tuple((l["name"], l["grade"], l["raw"]) for l in last["lines"]))
            if self.rebuild("hero", sig):
                clear(fly.hero)
                seen = last["status"] == "seen"
                badge(fly.hero, lb.best_grade(), big=True, dim=seen).pack(
                    side="left", padx=(0, self.px(10)), pady=self.px(4), anchor="n")
                col = tk.Frame(fly.hero, bg=bg)
                col.pack(side="left", fill="x", expand=True, pady=self.px(4))
                for line in last["lines"]:
                    row = tk.Frame(col, bg=bg)
                    row.pack(fill="x", pady=self.px(1))
                    badge(row, line["grade"], dim=seen).pack(side="left", anchor="n",
                                                             pady=self.px(2))
                    text = tk.Frame(row, bg=bg)
                    text.pack(side="left", fill="x", padx=(self.px(6), 0))
                    tk.Label(text, text=line["name"], bg=bg, fg=P["dim"] if seen else P["text"],
                             font=font(10, "bold"), anchor="w").pack(side="left")
                    tk.Label(text, text=" " + line["island"], bg=bg,
                             fg=P["faint"] if seen else P["dim"],
                             font=font(9), anchor="w").pack(side="left")
                    if expanded and line["raw"]:
                        tk.Label(col, text=f'      read as "{line["raw"]}"', bg=bg,
                                 fg=P["faint"], font=font(8), anchor="w").pack(fill="x")
                if last["logbook"] and expanded:
                    tk.Label(col, text=last["logbook"], bg=bg, fg=P["faint"], font=font(8),
                             anchor="w").pack(fill="x", pady=(self.px(3), 0))

        books = len(lb.seen_sets)
        counts = self.counts()
        sig = ("lbsub", lb.section, books, lb.auto, lb.error if last else None,
               counts.get("S", 0), counts.get("A", 0))
        if self.rebuild("sub", sig):
            clear(fly.sub)
            row = tk.Frame(fly.sub, bg=bg)
            row.pack(fill="x", pady=(self.px(6), 0))
            tk.Label(row, text=f"Section {lb.section}, {books} book{'s' if books != 1 else ''}.",
                     bg=bg, fg=P["dim"], font=font(9)).pack(side="left")
            tk.Label(row, text=" Auto on" if lb.auto else " Auto off", bg=bg,
                     fg=P["go"] if lb.auto else P["faint"], font=font(9)).pack(side="left")
            for grade in ("A", "S"):           # packed right to left: S then A
                n = counts.get(grade, 0)
                tk.Label(row, text=f"{n} {grade}", bg=grade_color(grade) if n else bg,
                         fg=P["ink"] if n else P["faint"], font=font(8, "bold"),
                         padx=self.px(4)).pack(side="right", padx=(self.px(3), 0))
            if last and lb.error:
                tk.Label(fly.sub, text=lb.error, bg=bg, fg=P["bad"], font=font(8), anchor="w",
                         justify="left", wraplength=fly.wrap).pack(fill="x")

        if not self.cfg["expanded"]:
            self.compact(fly, "lb")
            return
        tally = lb.tally()
        if not self.rebuild("more", ("lb-more", lb.section, tuple(r["name"] for r in tally),
                                     len(lb.seen_sets))):
            return
        more = fly.more
        clear(more)
        self.section_title(more, f"Section {lb.section}, best first")
        if not tally:
            tk.Label(more, text="Nothing yet.", bg=bg, fg=P["faint"], font=font(9),
                     anchor="w").pack(fill="x", pady=self.px(2))
        for r in tally:
            row = tk.Frame(more, bg=bg)
            row.pack(fill="x", pady=self.px(1))
            badge(row, r["grade"]).pack(side="left")
            tk.Label(row, text=r["name"], bg=bg, fg=P["text"], font=font(9)).pack(
                side="left", padx=(self.px(6), 0))
            tk.Label(row, text=" " + r["island"], bg=bg, fg=P["faint"],
                     font=font(8)).pack(side="left")
        hist = lb.history()
        if hist["books"]:
            self.section_title(more, "All time", f"{hist['books']:,} books")
            self.kv_row(more, "Books with an S island",
                        f"{hist['s'] / hist['books'] * 100:.0f}%")
            self.kv_row(more, "Books with an A island or better",
                        f"{hist['a_or_better'] / hist['books'] * 100:.0f}%")
