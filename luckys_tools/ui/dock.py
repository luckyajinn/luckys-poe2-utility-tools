"""The dock: one tile per tool that always stays on screen.

Each tile shows its tool's one-word answer (view.tile(now)), the key that
reads it, and a thick coloured edge: green go, amber wait, red failed, grey
nothing yet. Clicking a tile opens that tool's flyout; dragging moves the
window. The bottom row holds the show/hide key and the Settings gear.
"""

import tkinter as tk

from ..core import hotkey_label
from .theme import P, font, verdict
from .widgets import Bar, badge

BASE_WIDTH = 98
TILE_HEIGHT = 66


def bind_drag(app, widget, on_click):
    widget.bind("<ButtonPress-1>", app.drag_start)
    widget.bind("<B1-Motion>", app.drag_move)
    widget.bind("<ButtonRelease-1>", lambda e: app.drag_end(e) or on_click())


class Tile:
    def __init__(self, dock, view):
        app = dock.app
        px = app.px
        self.app, self.view = app, view
        self.last = None
        bg = P["tile"]
        self.frame = tk.Frame(dock.frame, bg=bg, width=dock.width, height=px(TILE_HEIGHT),
                              cursor="hand2")
        self.frame.pack_propagate(False)
        self.edge = tk.Frame(self.frame, bg=P["off"], width=px(4))
        self.edge.pack(side="left", fill="y")
        self.body = tk.Frame(self.frame, bg=bg)
        self.body.pack(side="left", fill="both", expand=True, padx=(px(7), px(6)), pady=(px(4), 0))
        top = tk.Frame(self.body, bg=bg)
        top.pack(fill="x")
        self.name = tk.Label(top, text=view.short, bg=bg, fg=P["faint"], font=font(7, "bold"))
        self.name.pack(side="left")
        self.key = tk.Label(top, text="", bg=bg, fg=P["faint"], font=font(7, "bold"))
        self.key.pack(side="right")
        mid = tk.Frame(self.body, bg=bg)
        mid.pack(fill="x")
        self.grade = badge(mid, "?", size=10)
        self.head = tk.Label(mid, text="", bg=bg, fg=P["text"], font=font(14, "bold"),
                             anchor="w")
        self.head.pack(side="left")
        self.sub = tk.Label(self.body, text="", bg=bg, fg=P["dim"], font=font(7), anchor="w")
        self.sub.pack(fill="x")
        self.bar = Bar(self.body, app.scale, bg, width=BASE_WIDTH - 20, height=3)
        self.bg_widgets = [self.frame, self.body, top, mid, self.name, self.key, self.head,
                           self.sub, self.bar.c]
        for w in self.bg_widgets + [self.edge, self.grade]:
            bind_drag(app, w, lambda: app.tile_click(view.key))

    def update(self, now, active):
        app, view = self.app, self.view
        info = view.tile(now)
        flashing = app.is_flashing(view.key, now)
        edge = verdict(info.get("state"))
        head_color = info.get("color") or (edge if info.get("state") in ("go", "wait", "bad")
                                           else P["faint"])
        state = (info.get("head"), info.get("sub"), edge, head_color, info.get("grade"),
                 info.get("dim_grade"), info.get("bar") is not None, active, flashing,
                 hotkey_label(app.cfg["hotkeys"][view.tile_action]))
        if state != self.last:
            self.last = state
            bg = P["bg"] if active else P["tile"]
            for w in self.bg_widgets:
                w.config(bg=bg)
            self.edge.config(bg=P["text"] if flashing else edge)
            self.key.config(text=state[-1])
            head = info.get("head", "")
            size = 14 if len(head) <= 6 else (12 if len(head) <= 8 else 10)
            self.head.config(text=head, fg=head_color, font=font(size, "bold"))
            sub = info.get("sub", "")
            self.sub.config(text=sub if len(sub) <= 16 else sub[:15] + "\u2026")
            if info.get("grade"):
                self.grade.config(text=info["grade"],
                                  bg=P["g_none"] if info.get("dim_grade")
                                  else P.get(f"g{info['grade']}", P["g_none"]))
                if not self.grade.winfo_manager():
                    self.grade.pack(side="left", padx=(0, app.px(5)), before=self.head)
            elif self.grade.winfo_manager():
                self.grade.pack_forget()
            if info.get("bar") is not None:
                if not self.bar.c.winfo_manager():
                    self.bar.c.pack(anchor="w", pady=(app.px(2), 0))
            elif self.bar.c.winfo_manager():
                self.bar.c.pack_forget()
        if info.get("bar") is not None:
            self.bar.set(info["bar"])


class Dock:
    def __init__(self, app, parent):
        self.app = app
        px = app.px
        self.width = px(BASE_WIDTH)
        self.frame = tk.Frame(parent, bg=parent["bg"])
        self.tiles = {}
        util = self.util = tk.Frame(self.frame, bg=P["tile"], width=self.width, height=px(26))
        util.pack_propagate(False)
        tk.Frame(util, bg=P["off"], width=px(4)).pack(side="left", fill="y")
        self.toggle = tk.Label(util, text="", bg=P["tile"], fg=P["faint"], font=font(8),
                               cursor="hand2")
        self.toggle.pack(side="left", expand=True)
        self.toggle.bind("<Button-1>", lambda e: app.hide())
        self.gear = tk.Label(util, text="\u2699", bg=P["tile"], fg=P["faint"], font=font(11),
                             cursor="hand2")
        self.gear.pack(side="left", expand=True)
        self.gear.bind("<Button-1>", lambda e: app.open_settings())
        util.pack(side="bottom", fill="x")
        for view in app.views.values():
            self.tiles[view.key] = Tile(self, view)

    def draw(self, now):
        app = self.app
        for key, tile in self.tiles.items():
            shown = app.views[key].visible(now)
            packed = bool(tile.frame.winfo_manager())
            if shown and not packed:
                tile.frame.pack(side="top", pady=(0, app.px(2)))
                self.repack()
            elif not shown and packed:
                tile.frame.pack_forget()
            if shown:
                tile.update(now, active=app.fly_open and app.active == key)
        self.toggle.config(text=hotkey_label(app.cfg["hotkeys"]["app_toggle"]))
        notice = bool(app.updated_version or app.update or app.whats_new)
        self.gear.config(fg=P["accent"] if notice else P["faint"])

    def repack(self):
        """Keep tiles in view order (Exchange, Logbook, Ritual, Price)."""
        shown = [t for t in self.tiles.values() if t.frame.winfo_manager()]
        for t in shown:
            t.frame.pack_forget()
        for t in shown:
            t.frame.pack(side="top", pady=(0, self.app.px(2)))
