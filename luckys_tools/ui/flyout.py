"""The flyout: the panel beside the dock that shows the active tool.

It has a fixed frame (heading, status word, banner, update notice, footer with
keys and Details) around three areas that the active view fills:
hero, sub and more. The shell decides when it opens and folds; this module
only builds and draws it.
"""

import tkinter as tk

from .. import __version__
from .theme import P, font
from .widgets import clear, key_chip, settle

BASE_WIDTH = 360


class Flyout:
    def __init__(self, app, parent):
        self.app = app
        px = app.px
        self.width = px(BASE_WIDTH)
        self.wrap = self.width - px(28)
        bg = P["bg"]
        self.frame = tk.Frame(parent, bg=P["line"], padx=1, pady=1)
        inner = tk.Frame(self.frame, bg=bg)
        inner.pack(fill="both", expand=True)
        tk.Frame(inner, bg=bg, width=self.width, height=0).pack()     # width strut

        head = tk.Frame(inner, bg=bg)
        head.pack(fill="x", padx=px(14), pady=(px(8), px(2)))
        self.title = tk.Label(head, text="", bg=bg, fg=P["faint"], font=font(8, "bold"))
        self.title.pack(side="left")
        self.status = tk.Label(head, text="", bg=bg, fg=P["dim"], font=font(8, "bold"),
                               padx=px(3))
        self.status.pack(side="right")
        for w in (head, self.title, self.status):
            w.bind("<ButtonPress-1>", app.drag_start)
            w.bind("<B1-Motion>", app.drag_move)
            w.bind("<ButtonRelease-1>", app.drag_end)

        self.banner = tk.Frame(inner, bg=P["panel"], highlightthickness=1,
                               highlightbackground=P["accent"])
        self.banner_lbl = tk.Label(self.banner, text="", bg=P["panel"], fg=P["text"],
                                   font=font(9), anchor="w", justify="left",
                                   wraplength=self.wrap - px(16))
        self.banner_lbl.pack(fill="x", padx=px(8), pady=px(5))

        self.notice = tk.Label(inner, text="", bg=P["panel"], fg=P["accent"], font=font(9),
                               anchor="w", cursor="hand2", padx=px(14), pady=px(4))
        self.notice.bind("<Button-1>", lambda e: app.notice_click())

        self.body = tk.Frame(inner, bg=bg)
        self.body.pack(fill="x")
        self.hero = tk.Frame(self.body, bg=bg)
        self.hero.pack(fill="x", padx=px(14), pady=(px(2), 0))
        self.sub = tk.Frame(self.body, bg=bg)
        self.sub.pack(fill="x", padx=px(14))
        self.more = tk.Frame(self.body, bg=bg)
        self.more.pack(fill="x", padx=px(14))

        foot = tk.Frame(inner, bg=P["panel"])
        foot.pack(fill="x", pady=(px(10), 0))
        self.keys = tk.Frame(foot, bg=P["panel"])
        self.keys.pack(side="left", padx=px(12), pady=px(5))
        self.details = tk.Label(foot, text="", bg=P["panel"], fg=P["dim"], font=font(8),
                                cursor="hand2", padx=px(12))
        self.details.pack(side="right")
        self.details.bind("<Button-1>", lambda e: app.toggle_expand())
        self.anchor = self.body
        # Covers the flyout's border beside the active dock tile (see Dock.join).
        self.notch = tk.Frame(self.frame, bg=bg)
        self.notch_at = None

    def open_edge(self, x, y=0, height=0):
        """Open the border at x from y down for height pixels; None closes it."""
        at = None if x is None else (x, y, height)
        if at == self.notch_at:
            return
        self.notch_at = at
        if at is None:
            self.notch.place_forget()
        else:
            # place() counts from inside the 1 px padding that draws the border
            self.notch.place(x=x - 1, y=y - 1, width=1, height=height)

    # -------------------------------------------------------- drawing

    def draw(self, now):
        app = self.app
        view = app.views[app.active]
        self.title.config(text=view.title.upper())
        word, color = view.status(now)
        flashing = app.is_flashing(view.key, now)
        self.status.config(text=word, fg=P["bg"] if flashing else color,
                           bg=color if flashing else P["bg"])
        self.draw_banner(now)
        self.draw_notice()
        self.draw_footer(view)
        view.draw(now, self)
        settle()                 # reuse old widgets before Tk paints (no black flash)
        for fn in app.live:
            fn(now)

    def draw_banner(self, now):
        app = self.app
        if now < app.banner_until:
            self.banner_lbl.config(text=app.banner_text, fg=P.get(app.banner_tone, P["text"]))
            if not self.banner.winfo_manager():
                self.banner.pack(fill="x", padx=self.app.px(14), pady=(self.app.px(4), 0),
                                 before=self.body)
        elif self.banner.winfo_manager():
            self.banner.pack_forget()

    def notice_text(self):
        app = self.app
        if app.updated_version:
            return f"Updated to {app.updated_version}. Click to restart."
        if app.update:
            return f"Update {app.update['version']} available. Click for details."
        if app.whats_new:
            return f"Updated to {__version__}. Click to see what is new."
        return ""

    def draw_notice(self):
        text = self.notice_text()
        if text:
            self.notice.config(text=text)
            if not self.notice.winfo_manager():
                self.notice.pack(fill="x", pady=(self.app.px(4), 0), before=self.body)
        elif self.notice.winfo_manager():
            self.notice.pack_forget()

    def draw_footer(self, view):
        app = self.app
        self.details.config(text="Less \u25B4" if app.cfg["expanded"] else "Details \u25BE")
        hk = app.cfg["hotkeys"]
        sig = ("footer", view.key, tuple(hk[a] for a, _ in view.keys))
        if app.sig.get("footer") == sig:
            return
        app.sig["footer"] = sig
        clear(self.keys)
        for action, word in view.keys:
            key_chip(self.keys, hk[action]).pack(side="left")
            tk.Label(self.keys, text=word, bg=P["panel"], fg=P["dim"],
                     font=font(8)).pack(side="left", padx=(app.px(4), app.px(9)))
