"""The Settings window. Changes apply and save as soon as you make them.

One row per topic shows the topic and a one-line summary of its current
values. Clicking a row opens it; one topic is open at a time. Each field has
a short helper line under its label.
"""

import re
import threading
import tkinter as tk

from .. import __version__
from ..core import (DATA_DIR, HOTKEY_LABELS, RUMOURS_PATH, TOOL_KEYS, TOOL_NAMES,
                    hotkey_conflicts, hotkey_label, is_debug_hotkey, tool_on)
from .theme import P, THEMES, current, font, mono
from .views.logbook import GRADE_SOURCE
from .widgets import clear, open_path, set_icon

WIDTH = 520           # content width before scaling
SUMMARY_CHARS = 60    # longer summaries are cut with "..."


def num(value):
    """2.0 -> '2', 1.5 -> '1.5'."""
    return f"{value:g}" if isinstance(value, float) else str(value)


class ThinScroll:
    """A narrow scrollbar drawn in theme colours (tk.Scrollbar is native on Windows)."""

    def __init__(self, parent, canvas, width):
        self.canvas = canvas
        self.w = width
        self.c = tk.Canvas(parent, width=width, bg=P["bg"], highlightthickness=0, bd=0,
                           cursor="hand2")
        self.thumb = self.c.create_rectangle(0, 0, width, 0, fill=P["line"], width=0)
        self.first, self.last = 0.0, 1.0
        self.grab = None
        self.c.bind("<Configure>", lambda e: self.redraw())
        self.c.bind("<ButtonPress-1>", self.press)
        self.c.bind("<B1-Motion>", self.motion)
        self.c.bind("<ButtonRelease-1>", lambda e: self.c.itemconfig(self.thumb, fill=P["line"]))

    def set(self, first, last):
        self.first, self.last = float(first), float(last)
        self.redraw()

    def redraw(self):
        h = self.c.winfo_height()
        self.c.coords(self.thumb, 1, int(self.first * h), self.w - 1, int(self.last * h))

    def press(self, e):
        h = max(1, self.c.winfo_height())
        frac = e.y / h
        if not self.first <= frac <= self.last:       # click on the track: jump there
            self.canvas.yview_moveto(max(0.0, frac - (self.last - self.first) / 2))
        self.grab = (e.y, self.first)
        self.c.itemconfig(self.thumb, fill=P["faint"])

    def motion(self, e):
        if self.grab:
            y0, first0 = self.grab
            self.canvas.yview_moveto(first0 + (e.y - y0) / max(1, self.c.winfo_height()))


class Settings:
    """Changes apply and save as soon as you make them."""

    TOPICS = ("General", "Tools", "Exchange", "Logbook", "Breach", "Ritual", "Hotkeys",
              "Files", "Updates")
    TOPIC_TOOL = {"Exchange": "cx", "Logbook": "lb", "Breach": "br"}

    def __init__(self, app):
        self.app = app
        w = self.win = tk.Toplevel(app.root)
        app.settings_win = w
        w.title("Settings")
        set_icon(w)
        w.configure(bg=P["bg"])
        w.attributes("-topmost", True)
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
        px = app.px
        self.width = px(WIDTH)
        self.wrap = self.width - px(150)
        self.msg = None
        self.listener = None
        self.closing = False
        app.settings_obj = self   # lets a theme switch cancel a pending rebind
        self.key_buttons = {}
        self.rows = {}          # topic -> dict of row widgets
        self.panels = {}        # topic -> frame with its fields
        self.saved_job = None

        # A canvas lets the page scroll when it is taller than the screen.
        self.canvas = tk.Canvas(w, bg=P["bg"], highlightthickness=0, bd=0)
        self.scroll = ThinScroll(w, self.canvas, px(6))
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        body = self.body = tk.Frame(self.canvas, bg=P["bg"])
        self.canvas.create_window((0, 0), window=body, anchor="nw")
        tk.Frame(body, bg=P["bg"], width=self.width, height=0).pack()      # width strut

        self.header()
        self.rule(body)
        builders = {"General": self.build_general, "Exchange": self.build_exchange,
                    "Logbook": self.build_logbook, "Breach": self.build_breach,
                    "Tools": self.build_tools,
                    "Ritual": self.build_ritual,
                    "Hotkeys": self.build_hotkeys, "Files": self.build_files,
                    "Updates": self.build_updates}
        topics = [t for t in self.TOPICS if (t != "Ritual" or self.app.cfg.get("show_ritual"))
                  and tool_on(self.app.cfg, self.TOPIC_TOOL.get(t, ""))]
        for topic in topics:
            self.topic_row(topic)
            panel = self.panels[topic] = tk.Frame(body, bg=P["panel"])
            tk.Frame(panel, bg=P["accent"], width=px(3)).pack(side="left", fill="y")
            self.panel = tk.Frame(panel, bg=P["panel"])
            self.panel.pack(side="left", fill="both", expand=True, pady=(0, px(4)))
            builders[topic]()
            self.rows[topic]["rule"] = self.rule(body)

        self.msg = tk.Label(body, text="", bg=P["bg"], fg=P["wait"], font=font(9), anchor="w",
                            justify="left", wraplength=self.width - px(28))
        self.foot = tk.Label(body, text=f"Version {__version__}. Read-only: it never sends "
                                        "input to the game. Not affiliated with Grinding "
                                        "Gear Games.",
                             bg=P["bg"], fg=P["faint"], font=font(8), justify="left",
                             anchor="w", wraplength=self.width - px(28))
        self.foot.pack(fill="x", padx=px(14), pady=(px(8), px(10)))

        self.open_topic = None
        self.open(getattr(app, "settings_topic", None) or "General", place=True)
        self.refresh()
        w.bind("<MouseWheel>", lambda e: self.wheel(int(-e.delta / 120)))
        w.bind("<Button-4>", lambda e: self.wheel(-1))
        w.bind("<Button-5>", lambda e: self.wheel(1))

    # ---------------------------------------------------------- layout

    def header(self):
        px = self.app.px
        head = tk.Frame(self.body, bg=P["bg"])
        head.pack(fill="x", padx=px(14), pady=(px(10), px(8)))
        tk.Label(head, text="Settings", bg=P["bg"], fg=P["text"],
                 font=font(11, "bold")).pack(side="left")
        self.tagline = tk.Label(head, text="", bg=P["bg"], fg=P["faint"], font=font(9))
        self.tagline.pack(side="right")
        self.show_tagline()

    def show_tagline(self):
        self.saved_job = None
        if self.tagline.winfo_exists():
            self.tagline.config(text="Saved as you change them", fg=P["faint"])

    def rule(self, parent):
        r = tk.Frame(parent, bg=P["line"], height=1)
        r.pack(fill="x")
        return r

    def topic_row(self, topic):
        px = self.app.px
        bg = P["bg"]
        row = tk.Frame(self.body, bg=bg, cursor="hand2")
        row.pack(fill="x")
        edge = tk.Frame(row, bg=bg, width=px(3))
        edge.pack(side="left", fill="y")
        name = tk.Label(row, text=topic, bg=bg, fg=P["text"], font=font(10, "bold"),
                        width=9, anchor="w")
        name.pack(side="left", padx=(px(11), px(6)), pady=px(8))
        arrow = tk.Label(row, text="\u25BE", bg=bg, fg=P["faint"], font=font(9))
        arrow.pack(side="right", padx=(px(6), px(14)))
        summary = tk.Label(row, text="", bg=bg, fg=P["dim"], font=font(9), anchor="w")
        summary.pack(side="left", fill="x", expand=True)
        for wdg in (row, edge, name, arrow, summary):
            wdg.bind("<Button-1>", lambda e, t=topic: self.open(t))
        self.rows[topic] = {"row": row, "edge": edge, "name": name, "arrow": arrow,
                            "summary": summary}

    def open(self, topic, place=False):
        """Open one topic and close the one that was open. Clicking the open one closes it."""
        self.win.focus_set()                 # commit a field that is still being edited
        old = self.open_topic
        if old:
            self.panels[old].pack_forget()
            self.paint_row(old, False)
        if topic == old and not place:
            topic = None
        self.open_topic = topic
        self.app.settings_topic = topic or old
        if topic:
            self.panels[topic].pack(fill="x", after=self.rows[topic]["row"])
            self.paint_row(topic, True)
        self.fit(place)
        self.canvas.yview_moveto(0)
        if topic:
            self.win.update_idletasks()
            row_y = self.rows[topic]["row"].winfo_y()
            total = max(1, self.body.winfo_reqheight())
            if row_y + self.panels[topic].winfo_reqheight() > self.canvas.winfo_height():
                self.canvas.yview_moveto(row_y / total)

    def paint_row(self, topic, on):
        r = self.rows[topic]
        bg = P["panel"] if on else P["bg"]
        for key in ("row", "name", "arrow", "summary"):
            r[key].config(bg=bg)
        r["edge"].config(bg=P["accent"] if on else bg)
        r["arrow"].config(text="\u25B4" if on else "\u25BE")

    def fit(self, place=False):
        """Size the window to its content, scrolling only if the screen is too short."""
        app, w = self.app, self.win
        w.update_idletasks()
        width, height = self.width, self.body.winfo_reqheight()
        room = int(w.winfo_screenheight() * 0.88)
        self.scrollable = height > room
        self.canvas.configure(width=width, height=min(height, room),
                              scrollregion=(0, 0, width, height))
        if self.scrollable and not self.scroll.c.winfo_manager():
            self.scroll.c.pack(side="right", fill="y")
        elif not self.scrollable and self.scroll.c.winfo_manager():
            self.scroll.c.pack_forget()
        if place:
            x = app.root.winfo_x() + app.root.winfo_width() + app.px(12)
            if x + width + app.px(20) > w.winfo_screenwidth():
                x = max(0, app.root.winfo_x() - width - app.px(32))
            y = max(0, min(app.root.winfo_y(), w.winfo_screenheight() - min(height, room) - 60))
            w.geometry(f"+{x}+{y}")
        else:
            # an opened topic would run off the bottom of the screen: move up
            m = re.match(r"\d+x\d+([+-]-?\d+)([+-]-?\d+)", w.geometry())
            if m and int(m.group(2)) + min(height, room) + 60 > w.winfo_screenheight():
                y = max(0, w.winfo_screenheight() - min(height, room) - 60)
                w.geometry(f"{m.group(1)}+{y}")

    def wheel(self, units):
        if getattr(self, "scrollable", False):
            self.canvas.yview_scroll(units, "units")

    # ---------------------------------------------------------- summaries

    def summaries(self):
        cfg = self.app.cfg
        hk = cfg["hotkeys"]
        on_top = "on top" if cfg["always_on_top"] else "not on top"
        general = (f"{current[0].capitalize()} colours, {on_top}, "
                   f"{round(float(cfg['opacity']) * 100)}% opacity, "
                   f"{'game monitor' if not cfg['monitor'] else 'monitor ' + str(cfg['monitor'])}")
        start = f"start with {cfg['plan_start']}" if cfg.get("plan_start") else "start of route"
        exchange = (f"Fresh {num(cfg['max_age_seconds'])} s, highlight at "
                    f"{num(cfg['alert_margin_pct'])}%, {start}")
        if cfg.get("alert_sound"):
            exchange += ", sound on"
        if cfg.get("league"):
            exchange += f", {cfg['league']}"
        off = (f"off after {num(cfg['auto_off_minutes'])} idle minutes"
               if cfg["auto_off_minutes"] else "never turns off")
        logbook = f"Auto read every {num(cfg['auto_interval_seconds'])} s, {off}"
        ritual = (f"BUY from {num(cfg['buy_min_div'])} div, chase from "
                  f"{num(cfg['chase_min_div'])} div, Tribute OCR "
                  f"{'on' if cfg['ritual_read_cost'] else 'off'}")
        boff = (f"off after {num(cfg['breach_off_minutes'])} quiet minutes"
                if cfg["breach_off_minutes"] else "never turns off")
        breach = f"Read every {num(cfg['breach_interval_seconds'])} s, {boff}"
        tools = ", ".join(TOOL_NAMES[k] for k in TOOL_KEYS if tool_on(cfg, k))
        return {"General": general, "Tools": tools, "Exchange": exchange, "Logbook": logbook,
                "Breach": breach,
                "Ritual": ritual, "Hotkeys": self.hotkey_summary(hk),
                "Files": "Edit grades, open data folder, reset position",
                "Updates": self.update_summary()}

    @staticmethod
    def hotkey_summary(hk):
        labels = [hotkey_label(k) for k in hk.values()]
        nums = [int(m.group(1)) for m in (re.fullmatch(r"F(\d+)", x) for x in labels) if m]
        if len(nums) == len(labels):
            keys = f"F{min(nums)} to F{max(nums)}"
        else:
            seen = list(dict.fromkeys(labels))
            keys = ", ".join(seen[:4]) + (" and more" if len(seen) > 4 else "")
        return f"{keys}, {hotkey_label(hk['app_toggle'])} shows or hides"

    def update_summary(self):
        app, cfg = self.app, self.app.cfg
        if app.updated_version:
            state = f"{app.updated_version} installed, restart to use it"
        elif app.update:
            state = f"{app.update['version']} available"
        elif cfg.get("check_updates", True):
            state = "up to date"
        else:
            state = "checks off"
        how = "installs automatically" if cfg.get("auto_update", True) else "you install them"
        return f"{__version__}, {state}, {how}"

    def refresh(self):
        """Redraw the summaries. Runs after each change and every 2 s (updates can arrive)."""
        if self.closing or not self.win.winfo_exists():
            return
        for topic, text in self.summaries().items():
            if topic not in self.rows:          # a hidden topic (Ritual)
                continue
            if len(text) > SUMMARY_CHARS:
                text = text[:SUMMARY_CHARS - 3].rstrip(" ,") + "..."
            lbl = self.rows[topic]["summary"]
            if lbl.cget("text") != text:
                lbl.config(text=text)
        if hasattr(self, "update_lbl") and not self.busy_update:
            self.draw_update_state()
        if getattr(self, "refresh_job", None):
            self.win.after_cancel(self.refresh_job)
        self.refresh_job = self.win.after(2000, self.refresh)

    def say(self, text, color=None):
        """'Saved.' flashes in the header; anything else shows under the topics."""
        if not self.msg:
            return
        if color == P["go"]:
            self.tagline.config(text=text, fg=P["go"])
            if self.saved_job:
                self.win.after_cancel(self.saved_job)
            self.saved_job = self.win.after(2500, self.show_tagline)
            if self.msg.winfo_manager():
                self.msg.pack_forget()
                self.fit()
            return
        self.msg.config(text=text, fg=color or P["wait"])
        if not self.msg.winfo_manager():
            self.msg.pack(fill="x", padx=self.app.px(14), pady=(self.app.px(8), 0),
                          before=self.foot)
            self.fit()

    def changed(self):
        self.say("Saved.", P["go"])
        self.refresh()

    # ---------------------------------------------------------- field rows

    def field(self, label, helper):
        """A row in the open topic: label and helper on the left. Returns the row."""
        px = self.app.px
        bg = P["panel"]
        if self.panel.winfo_children():
            tk.Frame(self.panel, bg=P["line"], height=1).pack(fill="x", padx=(px(11), 0))
        row = tk.Frame(self.panel, bg=bg)
        row.pack(fill="x", padx=(px(11), px(14)), pady=px(6))
        left = tk.Frame(row, bg=bg)
        left.pack(side="left", fill="x", expand=True)
        tk.Label(left, text=label, bg=bg, fg=P["text"], font=font(9), anchor="w",
                 justify="left").pack(fill="x")
        if helper:
            tk.Label(left, text=helper, bg=bg, fg=P["faint"], font=font(8), anchor="w",
                     justify="left", wraplength=self.wrap).pack(fill="x")
        row.left = left
        return row

    def entry(self, row, var, width, justify="right"):
        e = tk.Entry(row, textvariable=var, width=width, bg=P["field"], fg=P["text"],
                     insertbackground=P["text"], relief="flat", font=mono(9), justify=justify,
                     highlightthickness=1, highlightbackground=P["line"],
                     highlightcolor=P["accent"])
        e.pack(side="right", ipady=self.app.px(2))
        return e

    def number(self, label, helper, key, kind, lo, hi, after=None):
        row = self.field(label, helper)
        var = tk.StringVar(value=num(self.app.cfg[key]))
        e = self.entry(row, var, 8)

        def apply(_e=None):
            try:
                val = kind(var.get().strip())
                if not lo <= val <= hi:
                    raise ValueError
            except ValueError:
                self.say(f"{label}: enter a number from {num(lo)} to {num(hi)}.")
                var.set(num(self.app.cfg[key]))
                return
            if val != self.app.cfg[key]:
                self.app.cfg[key] = val
                self.app.save()
                self.app.sig.clear()
                if after:
                    after()
                self.changed()
        e.bind("<Return>", apply)
        e.bind("<FocusOut>", apply)

    def text_field(self, label, helper, key, after=None):
        row = self.field(label, helper)
        var = tk.StringVar(value=str(self.app.cfg.get(key) or ""))
        e = self.entry(row, var, 14, justify="left")

        def apply(_e=None):
            val = var.get().strip()
            if val != (self.app.cfg.get(key) or ""):
                self.app.cfg[key] = val
                self.app.save()
                if after:
                    after()
                self.changed()
        e.bind("<Return>", apply)
        e.bind("<FocusOut>", apply)

    def toggle(self, label, helper, key, after=None, get=None, put=None):
        """A check box on the right. Clicking anywhere on the row flips it.
        get() and put(value) replace reading and writing cfg[key]; put may
        return False to refuse the change."""
        row = self.field(label, helper)
        box = tk.Label(row, text="", width=2, font=font(8, "bold"), cursor="hand2",
                       highlightthickness=1)
        box.pack(side="right")
        get = get or (lambda: bool(self.app.cfg[key]))

        def paint():
            on = bool(get())
            box.config(text="\u2713" if on else "", bg=P["accent"] if on else P["field"],
                       fg=P["ink"], highlightbackground=P["accent"] if on else P["faint"])

        def flip(_e=None):
            if put:
                if put(not get()) is False:
                    return
            else:
                self.app.cfg[key] = not bool(self.app.cfg[key])
            self.app.save()
            paint()
            if after:
                after()
            self.changed()
        paint()
        for wdg in [row, row.left, box] + list(row.left.winfo_children()):
            wdg.bind("<Button-1>", flip)
            wdg.config(cursor="hand2")

    def button(self, parent, text, cmd, kind="plain", side="left"):
        px = self.app.px
        colors = {"plain": (P["bg"], P["text"], P["line"]),
                  "primary": (P["accent"], P["ink"], P["accent"]),
                  "danger": (P["bg"], P["bad"], P["line"])}
        bg, fg, edge = colors[kind]
        b = tk.Label(parent, text=text, bg=bg, fg=fg, font=font(9, "bold" if kind == "primary"
                                                               else "normal"),
                     padx=px(9), pady=px(3), cursor="hand2",
                     highlightthickness=1, highlightbackground=edge)
        b.pack(side=side, padx=(0, px(6)) if side == "left" else (px(6), 0))
        b.bind("<Button-1>", lambda e: cmd())
        return b

    def note(self, text):
        px = self.app.px
        tk.Label(self.panel, text=text, bg=P["panel"], fg=P["faint"], font=font(8),
                 justify="left", anchor="w", wraplength=self.width - px(40)).pack(
            fill="x", padx=(px(11), px(14)), pady=(px(6), px(2)))

    # ---------------------------------------------------------- topics

    def build_general(self):
        app = self.app
        self.theme_choice()
        self.number("Fold the flyout away after", "Seconds. 0 keeps it open.",
                    "flyout_fold_seconds", int, 0, 600)
        self.toggle("Open the flyout when a read key is pressed",
                    "Shows the tool's full answer after each read.", "open_flyout_on_read")
        self.toggle("Start hidden",
                    f"Show it with {hotkey_label(app.cfg['hotkeys']['app_toggle'])}.",
                    "start_hidden")
        self.toggle("Keep the window on top", "Stays above the game window.",
                    "always_on_top", app.apply_window_settings)
        self.toggle("Hide this window from screenshots",
                    "Keeps it out of screenshots, OBS and recordings. Off lets you "
                    "screenshot it to report a problem; reads leave it out either way.",
                    "hide_from_capture", app.no_activate)
        self.number("Opacity", "0.3 to 1.0.", "opacity", float, 0.3, 1.0,
                    app.apply_window_settings)
        self.number("Monitor to read", "0 is automatic: the monitor the game is on.",
                    "monitor", int, 0, 16)
        row = self.field("Close the app", "Stops the overlay and its keys.")
        self.button(row, "Quit app", app.quit, kind="danger", side="right")

    def theme_choice(self):
        """Night or Paper colours. Switching rebuilds the window and this one."""
        row = self.field("Colours", "Night for dark scenes, Paper for bright rooms.")
        seg = tk.Frame(row, bg=P["faint"], padx=1, pady=1)
        seg.pack(side="right")
        for name in THEMES:
            on = name == current[0]
            b = tk.Label(seg, text=name.capitalize(), bg=P["accent"] if on else P["field"],
                         fg=P["ink"] if on else P["text"], font=font(9, "bold" if on else "normal"),
                         padx=self.app.px(10), pady=self.app.px(1),
                         cursor="arrow" if on else "hand2")
            b.pack(side="left")
            if not on:
                b.bind("<Button-1>", lambda e, n=name: self.win.after(
                    10, lambda: self.app.apply_theme(n)))

    def build_tools(self):
        app = self.app
        about = {"cx": "Loop rates, trade log, stash value.",
                 "lb": "Logbook rumour grades and auto read.",
                 "br": "Hiveblood tracking and the Genesis Tree balance."}

        def put(key):
            def set_on(on):
                tools = app.cfg["tools"]
                if not on and sum(tools.values()) <= 1:
                    self.say("At least one tool stays on.", P["wait"])
                    return False
                tools[key] = on
                return True
            return set_on

        for key in TOOL_KEYS:
            self.toggle(TOOL_NAMES[key], about[key], None, after=app.tools_changed,
                        get=lambda k=key: app.cfg["tools"][k], put=put(key))
        self.note("A tool you turn off loses its tile, its Settings topic and its keys, and "
                  "does nothing in the background. Its data is kept, so turning it back on "
                  "picks up where you left off.")

    def build_exchange(self):
        self.number("Rates stay fresh for", "Seconds before a rate you read expires.",
                    "max_age_seconds", int, 10, 3600)
        self.number("Highlight loops at or above", "Margin in percent.",
                    "alert_margin_pct", float, -100, 1000)
        self.text_field("Start runs with", "Blank uses the start of the route.",
                        "plan_start", after=lambda: self.app.sig.clear())
        self.toggle("Sound when a loop clears the highlight", "A short beep.", "alert_sound")
        self.text_field("League for prices", "Blank uses the current league. Prices value "
                        "your trades and stash.", "league", after=self.app.prices.refresh_async)

    def build_logbook(self):
        self.number("Auto read every", "Seconds between reads while auto read is on.",
                    "auto_interval_seconds", float, 0.5, 60)
        self.number("Turn auto read off after", "Idle minutes. 0 never turns it off.",
                    "auto_off_minutes", float, 0, 600)

    def build_breach(self):
        self.number("Look for Hiveblood every", "Seconds between reads while tracking. "
                    "Raise it if the game slows down.", "breach_interval_seconds", float,
                    0.3, 5)
        self.number("Turn tracking off after", "Minutes with no Hiveblood. 0 never turns "
                    "it off.", "breach_off_minutes", float, 0, 600)

    def build_ritual(self):
        self.number("Mark favours as BUY from", "Divine. Favours worth at least this.",
                    "buy_min_div", float, 0, 100000)
        self.number("Count favours as chase from", "Divine. Used for the chase odds.",
                    "chase_min_div", float, 1, 100000)
        self.toggle("Read the Tribute cost", "OCR on the favour tooltip.", "ritual_read_cost")

    def build_hotkeys(self):
        self.note("Click a key, then press the new one. Esc cancels. Exchange and Logbook "
                  "can share keys: a shared key acts on the view on screen. Keys also reach "
                  "the game, so pick ones the game does not use.")
        px = self.app.px
        for action, label in HOTKEY_LABELS.items():
            if action.startswith("rt_") and not self.app.cfg.get("show_ritual"):
                continue
            if not tool_on(self.app.cfg, action[:2]):
                continue
            row = tk.Frame(self.panel, bg=P["panel"])
            row.pack(fill="x", padx=(px(11), px(14)), pady=px(2))
            tk.Label(row, text=label, bg=P["panel"], fg=P["text"], font=font(9)).pack(side="left")
            b = tk.Label(row, text=hotkey_label(self.app.cfg["hotkeys"][action]),
                         bg=P["field"], fg=P["text"], font=mono(9), width=12, cursor="hand2",
                         highlightthickness=1, highlightbackground=P["line"])
            b.pack(side="right")
            b.bind("<Button-1>", lambda e, a=action: self.rebind(a))
            self.key_buttons[action] = b
        tk.Frame(self.panel, bg=P["panel"], height=px(6)).pack()

    def build_files(self):
        px = self.app.px
        row = tk.Frame(self.panel, bg=P["panel"])
        row.pack(fill="x", padx=(px(11), px(14)), pady=(px(8), px(2)))
        self.button(row, "Open data folder", lambda: open_path(DATA_DIR))
        self.button(row, "Edit grades", lambda: open_path(RUMOURS_PATH))
        self.button(row, "Reset position", self.reset_position)
        row = self.field("Test screen capture",
                         "Saves and opens exactly what the readers see. Send it if reads fail.")
        self.button(row, "Test capture", self.app.test_capture, side="right")
        self.note("Edit grades opens rumours.json. " + GRADE_SOURCE +
                  " Your changes in rumours.json override them. Reset position moves the "
                  "dock back to the top left corner.")
        tk.Frame(self.panel, bg=P["panel"], height=px(4)).pack()

    def build_updates(self):
        row = self.field("", "")
        row.left.winfo_children()[0].destroy()
        self.update_lbl = tk.Label(row.left, text="", bg=P["panel"], fg=P["text"], font=font(9),
                                   anchor="w", justify="left", wraplength=self.wrap)
        self.update_lbl.pack(fill="x")
        self.update_btns = tk.Frame(row, bg=P["panel"])
        self.update_btns.pack(side="right")
        self.busy_update = False
        self.update_state = None
        self.draw_update_state()
        self.toggle("Check for updates", "At startup and every 6 hours.", "check_updates")
        self.toggle("Install updates automatically",
                    "Installs in the background. Restart to use the new version.",
                    "auto_update")

    # ---------------------------------------------------------- updates

    def update_text(self):
        up = self.app.update
        if self.app.updated_version:
            return f"Version {self.app.updated_version} is installed. Restart to use it."
        if up and up.get("error"):
            return f"Version {up['version']} is available. Automatic install failed: {up['error']}"
        if up:
            return f"Version {__version__}. Version {up['version']} is available."
        return f"Version {__version__}."

    def draw_update_state(self):
        """Status text and button from the app's update state, redrawn when it changes."""
        state = (self.app.updated_version, bool(self.app.update))
        if state == self.update_state:
            return
        self.update_state = state
        self.update_lbl.config(text=self.update_text())
        self.draw_update_buttons()

    def draw_update_buttons(self, installed=False):
        clear(self.update_btns)
        installed = installed or bool(self.app.updated_version)
        if installed:
            self.button(self.update_btns, "Restart now", self.restart, kind="primary",
                        side="right")
        elif self.app.update:
            self.button(self.update_btns, "Update now", self.do_update, kind="primary",
                        side="right")
        else:
            self.button(self.update_btns, "Check now", self.check_now, side="right")

    def background(self, work, done):
        def run():
            try:
                result = work()
                self.app.events.put(("call", lambda: done(result, None)))
            except Exception as exc:
                self.app.events.put(("call", lambda exc=exc: done(None, exc)))
        threading.Thread(target=run, daemon=True).start()

    def check_now(self):
        from .. import updater
        self.busy_update = True
        self.update_lbl.config(text="Checking...")
        clear(self.update_btns)

        def done(release, err):
            self.busy_update = False
            if not self.win.winfo_exists():
                return
            if err:
                self.update_lbl.config(text=f"Could not check: {err}")
            elif updater.is_newer(release):
                self.app.events.put(("update", release))
                self.app.update = release
                self.update_lbl.config(text=self.update_text())
            elif release and release["version"] == updater.skipped_version():
                self.update_lbl.config(text=f"Version {release['version']} failed to start "
                                            f"here and was rolled back, so it is skipped.")
            else:
                self.update_lbl.config(text=f"Version {__version__}. You have the latest.")
            self.update_state = (self.app.updated_version, bool(self.app.update))
            self.draw_update_buttons()
            self.refresh()
        self.background(updater.latest_release, done)

    def do_update(self):
        from .. import updater
        release = self.app.update
        if self.app.installing:
            self.update_lbl.config(text="An update is already being installed.")
            return
        self.app.installing = True
        self.busy_update = True
        self.update_lbl.config(text=f"Downloading {release['version']}...")
        clear(self.update_btns)

        def done(msg, err):
            self.app.installing = False
            if not err:
                self.app.updated_version = release["version"]
                self.app.tray.refresh()
            self.busy_update = False
            if not self.win.winfo_exists():
                return
            if err:
                self.update_lbl.config(text=f"Update failed: {err}")
                self.draw_update_buttons()
                return
            self.update_lbl.config(text=msg)
            self.draw_update_buttons(installed=True)
            self.busy_update = True          # keep this message until the restart
        self.background(lambda: updater.install(release), done)

    def restart(self):
        self.app.restart_app()

    def reset_position(self):
        self.app.root.geometry("+40+40")
        self.app.cfg["window_x"], self.app.cfg["window_y"] = 40, 40
        self.app.save()
        self.app.place()
        self.say("Position reset.", P["go"])

    # ---------------------------------------------------------- hotkeys

    def rebind(self, action):
        if self.app.rebinding:
            return
        try:
            from pynput import keyboard
        except Exception as exc:
            self.say(f"Hotkeys unavailable: {exc}")
            return
        app = self.app
        app.rebinding = True
        app.stop_hotkeys()
        btn = self.key_buttons[action]
        btn.config(text="press a key", fg=P["accent"])
        mods = set()
        result = {}

        def name_of(key):
            if isinstance(key, keyboard.Key):
                return key.name
            if getattr(key, "char", None) and key.char.isprintable():
                return key.char.lower()
            vk = getattr(key, "vk", None)
            if vk and (48 <= vk <= 57 or 65 <= vk <= 90):
                return chr(vk).lower()
            return None

        def on_press(key):
            n = name_of(key)
            if n is None:
                return True
            base = n.split("_")[0]
            if base in ("ctrl", "alt", "shift", "cmd"):
                mods.add(base)
                return True
            if n == "esc":
                result["key"] = None
                return False
            token = f"<{n}>" if len(n) > 1 else n
            result["key"] = "+".join([f"<{m}>" for m in sorted(mods)] + [token])
            return False

        def on_release(key):
            n = name_of(key)
            if n:
                mods.discard(n.split("_")[0])

        def listen():
            with keyboard.Listener(on_press=on_press, on_release=on_release) as lst:
                self.listener = lst
                lst.join()
            self.listener = None
            app.events.put(("call", finish))

        def finish():
            try:
                new = result.get("key")
                hk = app.cfg["hotkeys"]
                if new and not self.closing:
                    trial = dict(hk)
                    trial[action] = new
                    clash = hotkey_conflicts(trial).get(new.lower())
                    if is_debug_hotkey(new):
                        self.say(f"{hotkey_label(new)} is kept for the debug window "
                                 f"and cannot be used for anything else.")
                    elif clash:
                        other = [HOTKEY_LABELS[a] for a in clash if a != action]
                        self.say(f"{hotkey_label(new)} is already used by {', '.join(other)}.")
                    else:
                        hk[action] = new
                        app.save()
                        app.sig.clear()
                        self.say(f"{HOTKEY_LABELS[action]} is now {hotkey_label(new)}.", P["go"])
                        self.refresh()
                if self.win.winfo_exists():
                    btn.config(text=hotkey_label(hk[action]), fg=P["text"])
            except tk.TclError:
                pass
            finally:
                app.rebinding = False
                if not app.demo:
                    app.start_hotkeys()

        threading.Thread(target=listen, daemon=True).start()

    def cancel_rebind(self):
        """A rebind still waiting for a key is cancelled, not given the next key."""
        self.closing = True
        if self.listener:
            try:
                self.listener.stop()
            except Exception:
                pass

    def close(self):
        self.cancel_rebind()
        self.win.focus_set()      # commit a field that is still being edited
        self.win.after(50, self.win.destroy)
