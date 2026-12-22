"""Logbook: the last book's rumours with grades, and the section tally."""

import tkinter as tk

from ..theme import P, font, grade_color
from ..widgets import badge, clear
from .base import View

GRADE_SOURCE = ("Community grades, December 2026: novatus9 cheatsheet, AOEAH, "
                "poe2mt, ConquestCapped and Exile Codex.")


def short_island(island):
    """'Frigid Bluffs (Old Expedition)' -> 'Frigid Bluffs' for the compact list."""
    return island.split(" (", 1)[0] if island else island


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

    # -------------------------------------------------------- drawing helpers

    def rule(self, parent, top=6, bottom=6):
        tk.Frame(parent, bg=P["line"], height=1).pack(
            fill="x", pady=(self.px(top), self.px(bottom)))

    def message(self, fly, sig, color, title, detail):
        """Empty and error states: a coloured mark, a title and one plain sentence."""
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

    # -------------------------------------------------------- flyout

    def draw(self, now, fly):
        lb = self.app.lb
        last = lb.last
        bg = P["bg"]
        expanded = self.cfg["expanded"]
        if lb.error and not last:
            self.message(fly, ("err", lb.error), P["bad"], lb.error,
                         f"Hover or move a logbook so Island Rumours shows, "
                         f"then press {self.hk('lb_read')}.")
        elif not last:
            self.message(fly, ("idle", lb.auto), P["go"] if lb.auto else P["faint"],
                         "Waiting for a logbook" if lb.auto else "No logbook read yet",
                         f"Hover a logbook and press {self.hk('lb_read')}, "
                         f"or {self.hk('lb_auto')} to read automatically "
                         f"while you move books around.")
        else:
            sig = ("book", last["status"], expanded, last["logbook"],
                   tuple((l["name"], l["grade"], l["raw"]) for l in last["lines"]))
            if self.rebuild("hero", sig):
                clear(fly.hero)
                self.draw_book(fly, last, expanded)

        books = len(lb.seen_sets)
        counts = self.counts()
        sig = ("lbsub", lb.section, books, lb.auto, lb.error if last else None,
               counts.get("S", 0), counts.get("A", 0))
        if self.rebuild("sub", sig):
            clear(fly.sub)
            self.rule(fly.sub, top=8, bottom=6)
            head = tk.Frame(fly.sub, bg=bg)
            head.pack(fill="x")
            tk.Label(head, text=f"SECTION {lb.section}", bg=bg, fg=P["faint"],
                     font=font(8, "bold")).pack(side="left")
            tk.Label(head, text=f"{books} book{'s' if books != 1 else ''}", bg=bg,
                     fg=P["faint"], font=font(8)).pack(side="right")
            row = tk.Frame(fly.sub, bg=bg)
            row.pack(fill="x", pady=(self.px(3), 0))
            for grade in ("S", "A"):
                n = counts.get(grade, 0)
                tk.Label(row, text=grade, bg=grade_color(grade) if n else P["g_none"],
                         fg=P["ink"], font=font(8, "bold"), width=2).pack(side="left")
                tk.Label(row, text=str(n), bg=bg, fg=P["text"] if n else P["faint"],
                         font=font(9)).pack(side="left", padx=(self.px(4), self.px(10)))
            tk.Label(row, text="Auto read on" if lb.auto else "Auto read off", bg=bg,
                     fg=P["go"] if lb.auto else P["dim"], font=font(9)).pack(
                side="left", padx=(self.px(4), 0))
            if last and lb.error:
                tk.Label(fly.sub, text=lb.error, bg=bg, fg=P["bad"], font=font(8), anchor="w",
                         justify="left", wraplength=fly.wrap).pack(fill="x",
                                                                   pady=(self.px(4), 0))

        if not expanded:
            self.compact(fly, "lb")
            return
        tally = lb.tally()
        if not self.rebuild("more", ("lb-more", lb.section, tuple(r["name"] for r in tally),
                                     len(lb.seen_sets))):
            return
        more = fly.more
        clear(more)
        self.draw_details(more, lb, tally)

    def draw_book(self, fly, last, expanded):
        lb = self.app.lb
        bg = P["bg"]
        seen = last["status"] == "seen"
        best = lb.best_grade()

        top = tk.Frame(fly.hero, bg=bg)
        top.pack(fill="x", pady=(self.px(4), 0))
        badge(top, best, big=True, dim=seen, size=24).pack(side="left")
        col = tk.Frame(top, bg=bg)
        col.pack(side="left", fill="x", expand=True, padx=(self.px(12), 0))
        if seen:
            title = "Already logged in this section"
        else:
            graded = [l for l in last["lines"] if l["grade"] == best and best]
            title = f"Best rumour: {graded[0]['name']}" if graded else "No graded rumour"
        wrap = fly.wrap - self.px(80)
        tk.Label(col, text=title, bg=bg, fg=P["dim"] if seen else P["text"],
                 font=font(11, "bold"), anchor="w", justify="left",
                 wraplength=wrap).pack(fill="x")
        if last["logbook"]:
            tk.Label(col, text=last["logbook"], bg=bg, fg=P["dim"], font=font(9),
                     anchor="w").pack(fill="x")

        self.rule(fly.hero, top=8, bottom=4)
        for line in last["lines"]:
            row = tk.Frame(fly.hero, bg=bg)
            row.pack(fill="x", pady=self.px(2))
            badge(row, line["grade"], dim=seen).pack(side="left")
            tk.Label(row, text=line["name"], bg=bg, fg=P["dim"] if seen else P["text"],
                     font=font(10, "bold"), anchor="w").pack(side="left",
                                                             padx=(self.px(7), 0))
            island = line["island"] if expanded else short_island(line["island"])
            tk.Label(row, text=" " + island, bg=bg, fg=P["faint"] if seen else P["dim"],
                     font=font(9), anchor="w").pack(side="left")
            if expanded and line["raw"]:
                tk.Label(fly.hero, text=f'read as "{line["raw"]}"', bg=bg, fg=P["faint"],
                         font=font(8), anchor="w").pack(fill="x", padx=(self.px(27), 0))

    def draw_details(self, more, lb, tally):
        bg = P["bg"]
        self.rule(more, top=8, bottom=6)
        tk.Label(more, text=f"SECTION {lb.section}, BEST FIRST", bg=bg, fg=P["faint"],
                 font=font(8, "bold"), anchor="w").pack(fill="x", pady=(0, self.px(2)))
        if not tally:
            tk.Label(more, text="Nothing yet.", bg=bg, fg=P["faint"], font=font(9),
                     anchor="w").pack(fill="x", pady=self.px(2))
        for r in tally:
            row = tk.Frame(more, bg=bg)
            row.pack(fill="x", pady=self.px(1))
            badge(row, r["grade"]).pack(side="left")
            tk.Label(row, text=r["name"], bg=bg, fg=P["text"], font=font(9)).pack(
                side="left", padx=(self.px(7), 0))
            tk.Label(row, text=" " + r["island"], bg=bg, fg=P["faint"],
                     font=font(8)).pack(side="left")
        hist = lb.history()
        if hist["books"]:
            self.rule(more, top=8, bottom=6)
            head = tk.Frame(more, bg=bg)
            head.pack(fill="x", pady=(0, self.px(2)))
            tk.Label(head, text="ALL TIME", bg=bg, fg=P["faint"],
                     font=font(8, "bold")).pack(side="left")
            tk.Label(head, text=f"{hist['books']:,} books", bg=bg, fg=P["faint"],
                     font=font(8)).pack(side="right")
            self.kv_row(more, "Books with an S island",
                        f"{hist['s'] / hist['books'] * 100:.0f}%")
            self.kv_row(more, "Books with an A island or better",
                        f"{hist['a_or_better'] / hist['books'] * 100:.0f}%")
