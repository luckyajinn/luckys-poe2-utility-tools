"""Breach: Hiveblood picked up this run and this session, from the popups."""

import time
import tkinter as tk

from ..theme import P, font
from ..widgets import clear
from .base import View


def short_num(n):
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f}m"
    if n >= 10_000:
        return f"{n / 1000:.0f}k"
    if n >= 1000:
        return f"{n / 1000:.1f}k"
    return str(n)


class BreachView(View):
    key = "br"
    title = "Breach"
    short = "BR"
    tile_action = "br_auto"
    keys = (("br_auto", "track"), ("br_tree", "read tree"), ("br_reset", "new session"))

    # -------------------------------------------------------- tile and status

    def tile(self, now):
        br = self.app.br
        if br.auto:
            rate = br.per_hour(now)
            sub = f"{short_num(int(rate))}/h" if rate else f"{br.run_count} pickups"
            if br.paused:
                sub = "paused"
            return {"head": f"+{short_num(br.run_total)}", "sub": sub, "state": "go"}
        if br.session_total:
            return {"head": short_num(br.session_total), "sub": "session, off", "state": "off"}
        return {"head": "off", "sub": f"{self.hk('br_auto')} to track", "state": "off"}

    def status(self, now):
        br = self.app.br
        if br.error:
            return "TRACKING OFF", P["wait"]
        if br.auto and br.paused:
            return "PAUSED: GAME NOT IN FRONT", P["wait"]
        return ("TRACKING" if br.auto else "OFF"), (P["go"] if br.auto else P["dim"])

    # -------------------------------------------------------- flyout

    def draw(self, now, fly):
        br = self.app.br
        bg = P["bg"]
        key = self.hk("br_auto")
        rate = br.per_hour(now)
        if br.auto or br.run_start:
            since = time.strftime("%H:%M", time.localtime(br.run_start)) if br.run_start else ""
            line2 = f"{br.run_count} pickups since {since}" + \
                (f", {int(rate):,} per hour" if rate else "")
            sig = ("run", br.auto, br.run_total, br.run_count, int(rate or 0) // 100, since)
            if self.rebuild("hero", sig):
                clear(fly.hero)
                tk.Label(fly.hero, text=f"+{br.run_total:,}", bg=bg,
                         fg=P["go"] if br.auto else P["text"], font=font(24, "bold"),
                         padx=self.px(2)).pack(side="left", pady=(self.px(2), self.px(4)))
                col = tk.Frame(fly.hero, bg=bg)
                col.pack(side="left", fill="x", expand=True, padx=(self.px(10), 0))
                wrap = fly.wrap - self.px(150)
                tk.Label(col, text="Hiveblood this run" if br.auto else "Last run",
                         bg=bg, fg=P["text"], font=font(10, "bold"), anchor="w").pack(fill="x")
                tk.Label(col, text=line2, bg=bg, fg=P["dim"], font=font(9), anchor="w",
                         justify="left", wraplength=wrap).pack(fill="x")
        elif self.rebuild("hero", ("idle", key, br.error)):
            clear(fly.hero)
            tk.Label(fly.hero, text=br.error or f"Press {key} when you start a Breach",
                     bg=bg, fg=P["text"], font=font(11, "bold"), anchor="w", justify="left",
                     wraplength=fly.wrap).pack(fill="x", pady=(self.px(4), 0))
            tk.Label(fly.hero, text="The +1,402 Hiveblood popups above your character are "
                                    "read and added up. Close, not exact.",
                     bg=bg, fg=P["dim"], font=font(9), anchor="w", justify="left",
                     wraplength=fly.wrap).pack(fill="x", pady=(0, self.px(4)))

        last = tuple(tuple(p) for p in br.pickups[-5:])
        bal = br.balance()
        tree_sig = (bal, br.tree and br.tree["time"], self.hk("br_tree"))
        if self.rebuild("sub", ("br-sub", br.session_total, last, self.hk("br_reset"), tree_sig)):
            sub = fly.sub
            clear(sub)
            tk.Frame(sub, bg=P["line"], height=1).pack(fill="x", pady=(self.px(6), 0))
            row = tk.Frame(sub, bg=bg)
            row.pack(fill="x", pady=(self.px(4), 0))
            tk.Label(row, text="Hiveblood now", bg=bg, fg=P["dim"],
                     font=font(9)).pack(side="left")
            if bal:
                when = time.strftime("%H:%M", time.localtime(br.tree["time"]))
                tk.Label(row, text=f"about {bal[0]:,}", bg=bg, fg=P["go"],
                         font=font(9, "bold")).pack(side="right")
                tk.Label(sub, text=f"Tree showed {br.tree['value']:,} at {when}, "
                                   f"+{bal[1]:,} picked up since.", bg=bg, fg=P["faint"],
                         font=font(8), anchor="w").pack(fill="x")
            else:
                tk.Label(row, text=f"open the Genesis Tree, press {self.hk('br_tree')}",
                         bg=bg, fg=P["faint"], font=font(8)).pack(side="right")
            row = tk.Frame(sub, bg=bg)
            row.pack(fill="x", pady=(self.px(4), 0))
            tk.Label(row, text="Session", bg=bg, fg=P["dim"], font=font(9)).pack(side="left")
            since = time.strftime("%b %d %H:%M", time.localtime(br.session_start))
            tk.Label(row, text=f"{br.session_total:,}  (since {since})", bg=bg, fg=P["text"],
                     font=font(9, "bold")).pack(side="right")
            if last:
                tk.Label(sub, text="LAST PICKUPS", bg=bg, fg=P["faint"],
                         font=font(8, "bold"), anchor="w").pack(fill="x", pady=(self.px(6), 0))
                for t, v in reversed(last):
                    r = tk.Frame(sub, bg=bg)
                    r.pack(fill="x")
                    tk.Label(r, text=time.strftime("%H:%M:%S", time.localtime(t)), bg=bg,
                             fg=P["faint"], font=font(8)).pack(side="left")
                    tk.Label(r, text=f"+{v:,}", bg=bg, fg=P["text"],
                             font=font(9)).pack(side="right")
            tk.Label(sub, text=f"{self.hk('br_reset')} starts a new session.", bg=bg,
                     fg=P["faint"], font=font(8), anchor="w").pack(fill="x",
                                                                   pady=(self.px(6), 0))
        self.compact(fly, "br")
