"""What every view has in common.

A view never owns widgets that outlive one flyout draw. It draws into the
flyout's three areas (fly.hero, fly.sub, fly.more) and redraws an area only
when that area's signature changes:

    if self.rebuild("hero", sig):      # True when sig differs from last time
        clear(fly.hero)
        ...build widgets...
        self.add_live("hero", fn)      # fn(now) runs every tick while shown

Signatures live in app.sig, so app.sig.clear() (theme switch, settings change,
view switch) forces a full redraw. clear() does not destroy widgets right
away: after the draw, reuse.settle() copies the new widgets into old ones of
the same shape, so a redraw only changes text and colours on screen (see
ui/reuse.py). Live callables update clocks and bars without any redraw.
"""

import tkinter as tk

from ...core import hotkey_label, ocr_ready, tool_on
from ..theme import P, font
from ..widgets import clear


class View:
    key = ""              # "cx", "lb", "rt", "pc"
    title = ""            # flyout heading, e.g. "Exchange"
    short = ""            # tile name, e.g. "EX"
    tile_action = ""      # hotkey action shown on the tile
    keys = ()             # footer: ((action, word), ...)

    def __init__(self, app):
        self.app = app

    # -------------------------------------------------------- shortcuts

    @property
    def cfg(self):
        return self.app.cfg

    def px(self, n):
        return self.app.px(n)

    def hk(self, action):
        return hotkey_label(self.cfg["hotkeys"][action])

    def rebuild(self, area, sig):
        return self.app.rebuild(area, sig)

    def add_live(self, area, fn):
        self.app.add_live(area, fn)

    # -------------------------------------------------------- what a view supplies

    def visible(self, now):
        """False hides the tile (the Price tile only shows while it has news,
        and a tool turned off in Settings, Tools has none)."""
        return tool_on(self.cfg, self.key)

    def tile(self, now):
        """Dock tile summary: dict with
             head   the one-word answer, e.g. "+35.6%", "BUY", "2/3"
             sub    one short line under it
             state  "go", "wait", "bad" or "off" (edge colour)
             grade  optional grade letter drawn as a badge before head
             bar    optional 0..1 freshness bar
        """
        return {"head": "ready", "sub": "", "state": "off"}

    def status(self, now):
        """(word, colour) shown at the top right of the flyout."""
        return "READY", P["dim"]

    def busy_status(self):
        app = self.app
        if app.busy == self.key and app.busy_action not in ("lb_auto_read", "br_read"):
            waiting = f" +{len(app.jobs)}" if app.jobs else ""
            return ("LOADING OCR" if not ocr_ready() else "READING") + waiting, P["wait"]
        return None

    def draw(self, now, fly):
        """Draw this tool's content into fly.hero, fly.sub and fly.more."""

    # -------------------------------------------------------- drawing helpers

    def compact(self, fly, name):
        """Collapsed details: empty the 'more' area once."""
        if self.rebuild("more", (name, "compact")):
            clear(fly.more)

    def section_title(self, parent, left, right=""):
        bg = P["bg"]
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=(self.px(10), self.px(2)))
        tk.Label(row, text=left.upper(), bg=bg, fg=P["faint"],
                 font=font(8, "bold")).pack(side="left")
        if right:
            tk.Label(row, text=right.upper(), bg=bg, fg=P["faint"],
                     font=font(8, "bold")).pack(side="right")
        tk.Frame(parent, bg=P["line"], height=1).pack(fill="x")

    def hero_message(self, fly, sig, symbol, color, title, detail):
        if not self.rebuild("hero", sig):
            return
        clear(fly.hero)
        bg = P["bg"]
        tk.Label(fly.hero, text=symbol, bg=bg, fg=color, font=font(28, "bold"),
                 padx=self.px(4)).pack(side="left", pady=self.px(4))
        col = tk.Frame(fly.hero, bg=bg)
        col.pack(side="left", fill="x", expand=True, pady=self.px(4), padx=(self.px(6), 0))
        tk.Label(col, text=title, bg=bg, fg=P["text"], font=font(11, "bold"), anchor="w",
                 justify="left", wraplength=fly.wrap - self.px(70)).pack(fill="x")
        if detail:
            tk.Label(col, text=detail, bg=bg, fg=P["dim"], font=font(9), anchor="w",
                     justify="left", wraplength=fly.wrap - self.px(70)).pack(fill="x")

    def kv_row(self, parent, label, value, color=None):
        bg = P["bg"]
        row = tk.Frame(parent, bg=bg)
        row.pack(fill="x", pady=self.px(1))
        tk.Label(row, text=label, bg=bg, fg=P["text"], font=font(9)).pack(side="left")
        tk.Label(row, text=value, bg=bg, fg=color or P["text"], font=font(9)).pack(side="right")
