"""The Settings window. Changes apply and save as soon as you make them."""

import threading
import tkinter as tk

from .. import __version__
from ..core import DATA_DIR, HOTKEY_LABELS, RUMOURS_PATH, hotkey_conflicts, hotkey_label
from .theme import P, THEMES, current, font, mono
from .views.logbook import GRADE_SOURCE
from .widgets import clear, open_path, set_icon


class Settings:
    """Changes apply and save as soon as you make them."""

    def __init__(self, app):
        self.app = app
        cfg = app.cfg
        w = self.win = tk.Toplevel(app.root)
        app.settings_win = w
        w.title("Settings")
        set_icon(w)
        w.configure(bg=P["bg"])
        w.attributes("-topmost", True)
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
        px = app.px
        self.msg = None
        self.listener = None
        self.closing = False
        # A canvas lets the page scroll when it is taller than the screen.
        self.canvas = tk.Canvas(w, bg=P["bg"], highlightthickness=0, bd=0)
        self.scroll = tk.Scrollbar(w, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(self.canvas, bg=P["bg"], padx=px(14), pady=px(10))
        self.canvas.create_window((0, 0), window=body, anchor="nw")
        self.body = body

        self.group("General")
        self.theme_choice()
        self.number("Fold the flyout away after (seconds, 0 = stay open)",
                    "flyout_fold_seconds", int, 0, 600)
        self.toggle("Open the tool's flyout when a read key is pressed", "open_flyout_on_read")
        self.number("Monitor to read (1 is the main one)", "monitor", int, 1, 16)
        self.toggle("Keep window on top", "always_on_top", app.apply_window_settings)
        self.toggle("Start hidden (show it with the show/hide key)", "start_hidden")
        self.toggle("Show the window when a read key is pressed", "show_on_read")
        self.number("Window opacity (0.3 to 1.0)", "opacity", float, 0.3, 1.0,
                    app.apply_window_settings)

        self.group("Exchange")
        self.number("Rates expire after (seconds)", "max_age_seconds", int, 10, 3600)
        self.number("Highlight loops at or above (%)", "alert_margin_pct", float, -100, 1000)
        self.toggle("Sound when a loop clears it", "alert_sound")
        self.text_field("Start runs with (blank = route start)", "plan_start",
                        after=lambda: app.sig.clear())

        self.group("Logbook")
        self.number("Auto read interval (seconds)", "auto_interval_seconds", float, 0.5, 60)
        self.number("Turn auto read off after idle (minutes, 0 = never)", "auto_off_minutes",
                    float, 0, 600)

        self.group("Ritual")
        self.number("Mark favours worth at least this as BUY (Divine)", "buy_min_div",
                    float, 0, 100000)
        self.number("Count favours worth at least this as chase (Divine)", "chase_min_div",
                    float, 1, 100000)
        self.toggle("Read the Tribute cost from the tooltip (OCR)", "ritual_read_cost")
        self.text_field("League for prices (empty = current)", "league",
                        after=app.prices.refresh_async)

        self.group("Hotkeys")
        tk.Label(body, text="Click a key, then press the new one. Esc cancels. Exchange and "
                            "Logbook can share keys: a shared key acts on the view on screen. "
                            "Keys also reach the game, so pick ones the game does not use.",
                 bg=P["bg"], fg=P["faint"], font=font(8), justify="left", anchor="w",
                 wraplength=px(380)).pack(fill="x", pady=(0, px(4)))
        self.key_buttons = {}
        for action, label in HOTKEY_LABELS.items():
            row = tk.Frame(body, bg=P["bg"])
            row.pack(fill="x", pady=px(1))
            tk.Label(row, text=label, bg=P["bg"], fg=P["text"], font=font(9)).pack(side="left")
            b = tk.Label(row, text=hotkey_label(cfg["hotkeys"][action]), bg=P["panel"], fg=P["text"],
                         font=mono(9), width=12, cursor="hand2",
                         highlightthickness=1, highlightbackground=P["line"])
            b.pack(side="right")
            b.bind("<Button-1>", lambda e, a=action: self.rebind(a))
            self.key_buttons[action] = b

        self.group("Files")
        row = tk.Frame(body, bg=P["bg"])
        row.pack(fill="x", pady=px(2))
        self.button(row, "Open data folder", lambda: open_path(DATA_DIR))
        self.button(row, "Edit grades", lambda: open_path(RUMOURS_PATH))
        self.button(row, "Reset position", self.reset_position)
        self.button(row, "Quit app", self.app.quit)
        tk.Label(body, text=GRADE_SOURCE + " Your changes in rumours.json override them.",
                 bg=P["bg"], fg=P["faint"], font=font(8), justify="left", anchor="w",
                 wraplength=px(380)).pack(fill="x", pady=(px(6), 0))

        self.group("Updates")
        row = tk.Frame(body, bg=P["bg"])
        row.pack(fill="x", pady=px(2))
        self.update_lbl = tk.Label(row, text=self.update_text(), bg=P["bg"], fg=P["text"], font=font(9),
                                   anchor="w", justify="left", wraplength=px(200))
        self.update_lbl.pack(side="left")
        self.update_btns = tk.Frame(row, bg=P["bg"])
        self.update_btns.pack(side="right")
        self.draw_update_buttons()
        self.toggle("Check for updates (at startup and every 6 hours)", "check_updates")
        self.toggle("Install updates automatically", "auto_update")

        self.msg = tk.Label(body, text="", bg=P["bg"], fg=P["wait"], font=font(9), anchor="w",
                            justify="left", wraplength=px(380))
        self.msg.pack(fill="x", pady=(px(8), 0))
        tk.Label(body, text=f"Version {__version__}. Read-only: it never sends input to the game. "
                            "Not affiliated with Grinding Gear Games.",
                 bg=P["bg"], fg=P["faint"], font=font(8), justify="left", anchor="w",
                 wraplength=px(380)).pack(fill="x", pady=(px(4), 0))
        self.fit()
        w.bind("<MouseWheel>", lambda e: self.canvas.yview_scroll(int(-e.delta / 120), "units"))
        w.bind("<Button-4>", lambda e: self.canvas.yview_scroll(-1, "units"))
        w.bind("<Button-5>", lambda e: self.canvas.yview_scroll(1, "units"))

    def fit(self):
        """Size the window to its content, scrolling only if the screen is too short."""
        app, w = self.app, self.win
        w.update_idletasks()
        width, height = self.body.winfo_reqwidth(), self.body.winfo_reqheight()
        room = int(w.winfo_screenheight() * 0.88)
        self.canvas.configure(width=width, height=min(height, room),
                              scrollregion=(0, 0, width, height))
        if height > room:
            self.scroll.pack(side="right", fill="y")
        x = app.root.winfo_x() + app.root.winfo_width() + app.px(12)
        y = max(0, min(app.root.winfo_y(), w.winfo_screenheight() - min(height, room) - 60))
        w.geometry(f"+{x}+{y}")

    def group(self, title):
        tk.Label(self.body, text=title.upper(), bg=P["bg"], fg=P["accent"], font=font(8, "bold"),
                 anchor="w").pack(fill="x", pady=(self.app.px(10), self.app.px(3)))

    def say(self, text, color=None):
        if self.msg:
            self.msg.config(text=text, fg=color or P["wait"])

    def number(self, label, key, kind, lo, hi, after=None):
        row = tk.Frame(self.body, bg=P["bg"])
        row.pack(fill="x", pady=self.app.px(1))
        tk.Label(row, text=label, bg=P["bg"], fg=P["text"], font=font(9)).pack(side="left")
        var = tk.StringVar(value=str(self.app.cfg[key]))
        e = tk.Entry(row, textvariable=var, width=8, bg=P["field"], fg=P["text"],
                     insertbackground=P["text"], relief="flat", font=mono(9),
                     highlightthickness=1, highlightbackground=P["line"], highlightcolor=P["accent"])
        e.pack(side="right")

        def apply(_e=None):
            try:
                val = kind(var.get().strip())
                if not lo <= val <= hi:
                    raise ValueError
            except ValueError:
                self.say(f"{label}: enter a number from {lo} to {hi}.")
                var.set(str(self.app.cfg[key]))
                return
            if val != self.app.cfg[key]:
                self.app.cfg[key] = val
                self.app.save()
                self.app.sig.clear()
                if after:
                    after()
                self.say("Saved.", P["go"])
        e.bind("<Return>", apply)
        e.bind("<FocusOut>", apply)

    def text_field(self, label, key, after=None):
        row = tk.Frame(self.body, bg=P["bg"])
        row.pack(fill="x", pady=self.app.px(1))
        tk.Label(row, text=label, bg=P["bg"], fg=P["text"], font=font(9)).pack(side="left")
        var = tk.StringVar(value=str(self.app.cfg.get(key) or ""))
        e = tk.Entry(row, textvariable=var, width=16, bg=P["field"], fg=P["text"],
                     insertbackground=P["text"], relief="flat", font=mono(9),
                     highlightthickness=1, highlightbackground=P["line"], highlightcolor=P["accent"])
        e.pack(side="right")

        def apply(_e=None):
            val = var.get().strip()
            if val != (self.app.cfg.get(key) or ""):
                self.app.cfg[key] = val
                self.app.save()
                if after:
                    after()
                self.say("Saved.", P["go"])
        e.bind("<Return>", apply)
        e.bind("<FocusOut>", apply)

    def toggle(self, label, key, after=None):
        var = tk.BooleanVar(value=bool(self.app.cfg[key]))

        def apply():
            self.app.cfg[key] = bool(var.get())
            self.app.save()
            if after:
                after()
            self.say("Saved.", P["go"])
        tk.Checkbutton(self.body, text=label, variable=var, command=apply, bg=P["bg"], fg=P["text"],
                       selectcolor=P["field"], activebackground=P["bg"], activeforeground=P["text"],
                       font=font(9), anchor="w", highlightthickness=0, bd=0).pack(fill="x")

    def theme_choice(self):
        """Night or Paper colours. Switching rebuilds the window and this one."""
        row = tk.Frame(self.body, bg=P["bg"])
        row.pack(fill="x", pady=self.app.px(1))
        tk.Label(row, text="Colours", bg=P["bg"], fg=P["text"], font=font(9)).pack(side="left")
        seg = tk.Frame(row, bg=P["faint"], padx=1, pady=1)
        seg.pack(side="right")
        for name in THEMES:
            on = name == current[0]
            b = tk.Label(seg, text=name.capitalize(), bg=P["accent"] if on else P["bg"],
                         fg=P["ink"] if on else P["text"], font=font(9, "bold" if on else "normal"),
                         padx=self.app.px(10), cursor="hand2")
            b.pack(side="left")
            if not on:
                b.bind("<Button-1>", lambda e, n=name: self.win.after(
                    10, lambda: self.app.apply_theme(n)))

    def button(self, parent, text, cmd):
        b = tk.Label(parent, text=text, bg=P["panel"], fg=P["text"], font=font(9),
                     padx=self.app.px(8), pady=self.app.px(3), cursor="hand2",
                     highlightthickness=1, highlightbackground=P["line"])
        b.pack(side="left", padx=(0, self.app.px(6)))
        b.bind("<Button-1>", lambda e: cmd())

    # updates ------------------------------------------------------

    def update_text(self):
        up = self.app.update
        if self.app.updated_version:
            return f"Version {self.app.updated_version} is installed. Restart to use it."
        if up and up.get("error"):
            return f"Version {up['version']} is available. Automatic install failed: {up['error']}"
        if up:
            return f"Version {__version__}. Version {up['version']} is available."
        return f"Version {__version__}."

    def draw_update_buttons(self, installed=False):
        clear(self.update_btns)
        installed = installed or bool(self.app.updated_version)
        if installed:
            self.button(self.update_btns, "Restart now", self.restart)
        elif self.app.update:
            self.button(self.update_btns, "Update now", self.do_update)
        else:
            self.button(self.update_btns, "Check now", self.check_now)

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
        self.update_lbl.config(text="Checking...")

        def done(release, err):
            if not self.win.winfo_exists():
                return
            if err:
                self.update_lbl.config(text=f"Could not check: {err}")
                return
            if updater.is_newer(release):
                self.app.events.put(("update", release))
                self.app.update = release
                self.update_lbl.config(text=self.update_text())
            elif release and release["version"] == updater.skipped_version():
                self.update_lbl.config(text=f"Version {release['version']} failed to start "
                                            f"here and was rolled back, so it is skipped.")
            else:
                self.update_lbl.config(text=f"Version {__version__}. You have the latest.")
            self.draw_update_buttons()
        self.background(updater.latest_release, done)

    def do_update(self):
        from .. import updater
        release = self.app.update
        self.update_lbl.config(text=f"Downloading {release['version']}...")
        clear(self.update_btns)

        def done(msg, err):
            if not self.win.winfo_exists():
                return
            if err:
                self.update_lbl.config(text=f"Update failed: {err}")
                self.draw_update_buttons()
                return
            self.update_lbl.config(text=msg)
            self.draw_update_buttons(installed=True)
        self.background(lambda: updater.install(release), done)

    def restart(self):
        self.app.restart_app()

    def reset_position(self):
        self.app.root.geometry("+40+40")
        self.app.cfg["window_x"], self.app.cfg["window_y"] = 40, 40
        self.app.save()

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
                    if clash:
                        other = [HOTKEY_LABELS[a] for a in clash if a != action]
                        self.say(f"{hotkey_label(new)} is already used by {', '.join(other)}.")
                    else:
                        hk[action] = new
                        app.save()
                        app.sig.clear()
                        self.say(f"{HOTKEY_LABELS[action]} is now {hotkey_label(new)}.", P["go"])
                if self.win.winfo_exists():
                    btn.config(text=hotkey_label(hk[action]), fg=P["text"])
            except tk.TclError:
                pass
            finally:
                app.rebinding = False
                if not app.demo:
                    app.start_hotkeys()

        threading.Thread(target=listen, daemon=True).start()

    def close(self):
        # A rebind still waiting for a key is cancelled, not given the next key.
        self.closing = True
        if self.listener:
            try:
                self.listener.stop()
            except Exception:
                pass
        self.win.focus_set()      # commit a field that is still being edited
        self.win.after(50, self.win.destroy)

