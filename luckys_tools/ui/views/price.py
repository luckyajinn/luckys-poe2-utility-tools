"""Price check: the value of the next item you copy with Ctrl+C.

The shell arms it (start) and fills it (show); the tile only shows while a
check is waiting for a copy or its result is still on screen.
"""

import tkinter as tk

from ..theme import P, font
from ..widgets import clear
from .base import View

RESULT_SECONDS = 30


class PriceView(View):
    key = "pc"
    title = "Price check"
    short = "PRICE"
    tile_action = "pc_check"
    keys = (("pc_check", "price check"),)

    def __init__(self, app):
        super().__init__(app)
        self.armed_until = 0.0
        self.result = None       # {"head", "name", "detail", "tone", "state", "until"}

    # -------------------------------------------------------- state, set by the shell

    def start(self, now, seconds=30):
        self.armed_until = now + seconds
        self.result = None

    def stop(self):
        self.armed_until = 0.0

    def show(self, now, head, name, detail="", tone="go", state="go"):
        """tone is a palette key (go, gS, dim, wait) so a theme switch keeps it right."""
        self.armed_until = 0.0
        self.result = {"head": head, "name": name, "detail": detail, "tone": tone,
                       "state": state, "until": now + RESULT_SECONDS}

    def armed(self, now):
        return now < self.armed_until

    def visible(self, now):
        return self.armed(now) or bool(self.result and now < self.result["until"])

    # -------------------------------------------------------- tile and status

    def tile(self, now):
        if self.result and now < self.result["until"]:
            r = self.result
            return {"head": r["head"], "sub": r["name"], "state": r["state"],
                    "color": P.get(r["tone"])}
        return {"head": "Ctrl+C", "sub": "copy an item", "state": "wait"}

    def status(self, now):
        if self.armed(now):
            return f"CLOSES IN {int(self.armed_until - now)} S", P["wait"]
        if self.result and now < self.result["until"]:
            return f"CLOSES IN {int(self.result['until'] - now)} S", P["faint"]
        return "DONE", P["faint"]

    # -------------------------------------------------------- flyout

    def draw(self, now, fly):
        bg = P["bg"]
        r = self.result if self.result and now < self.result["until"] else None
        if not r:
            self.hero_message(fly, ("pc-armed",), "\u2022", P["wait"],
                              "Hover an item and press Ctrl+C",
                              "The next item you copy is priced from poe.ninja.")
        elif self.rebuild("hero", ("pc", tuple(sorted(r.items())))):
            clear(fly.hero)
            tk.Label(fly.hero, text=r["head"], bg=bg, fg=P.get(r["tone"], P["text"]),
                     font=font(24, "bold"), padx=self.px(4)).pack(side="left", pady=self.px(4))
            col = tk.Frame(fly.hero, bg=bg)
            col.pack(side="left", fill="x", expand=True, pady=self.px(4), padx=(self.px(8), 0))
            wrap = fly.wrap - self.px(140)
            tk.Label(col, text=r["name"], bg=bg, fg=P["text"], font=font(10, "bold"),
                     anchor="w", justify="left", wraplength=wrap).pack(fill="x")
            if r["detail"]:
                tk.Label(col, text=r["detail"], bg=bg, fg=P["dim"], font=font(9), anchor="w",
                         justify="left", wraplength=wrap).pack(fill="x")
        if self.rebuild("sub", ("pc-sub",)):
            clear(fly.sub)
        self.compact(fly, "pc")
