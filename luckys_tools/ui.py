"""The window: a small always-on-top overlay with an Exchange and a Logbook view.

Global hotkeys only read the screen. Nothing here clicks, types or sends any
input to the game.
"""

import os
import queue
from collections import deque
import subprocess
import sys
import threading
import time
import tkinter as tk

from . import __version__
from .core import (DATA_DIR, HOTKEY_LABELS, RUMOURS_PATH, capture, hotkey_conflicts,
                   hotkey_label, is_windows, resolve_hotkey, cursor_pos, clipboard_seq, ocr_boxes, ocr_ready, save_config)
from .exchange import (ExchangeState, RateHistory, clock, fmt_num, parse_exchange, rate_text,
                       region_from_boxes, route_text, run_text, short)
from .logbook import LogbookState, parse_panel
from .ritual import Prices, RitualState, cost_from_boxes, parse_item_text

# ---------------------------------------------------------------- theme

BG = "#121110"
PANEL = "#1b1917"
HEAD = "#17150f"
LINE = "#2e2a26"
TEXT = "#e6dfd3"
DIM = "#9a9184"
FAINT = "#5f5850"
GOLD = "#c8a46a"
GOOD = "#6fbf73"
BAD = "#d06a5f"
AMBER = "#d9a441"
TRACK = "#2a2622"
GRADE_COLORS = {"S": "#e0b44c", "A": "#7fb46a", "B": "#5f9fc9", "C": "#9a8fc4",
                "D": "#a08a6e", "F": "#8a5a55", None: "#4a443e"}

UI_FONT = "Segoe UI" if is_windows() else "DejaVu Sans"
MONO = "Consolas" if is_windows() else "DejaVu Sans Mono"

GRADE_SOURCE = ("Community grades, December 2026: novatus9 cheatsheet, AOEAH, "
                "poe2mt, ConquestCapped and Exile Codex.")

BASE_WIDTH = 380


def font(size, weight="normal"):
    return (UI_FONT, size, weight)


# ---------------------------------------------------------------- small widgets

class Bar:
    """A thin time-left bar on a Canvas."""

    def __init__(self, parent, scale, bg):
        self.w = int(64 * scale)
        self.h = max(3, int(5 * scale))
        self.c = tk.Canvas(parent, width=self.w, height=self.h, bg=bg,
                           highlightthickness=0, bd=0)
        self.c.create_rectangle(0, 0, self.w, self.h, fill=TRACK, width=0)
        self.fill = self.c.create_rectangle(0, 0, 0, self.h, fill=GOOD, width=0)

    def set(self, frac):
        frac = max(0.0, min(1.0, frac))
        color = GOOD if frac > 0.33 else AMBER
        self.c.coords(self.fill, 0, 0, int(self.w * frac), self.h)
        self.c.itemconfig(self.fill, fill=color)


def badge(parent, grade, big=False, dim=False):
    color = GRADE_COLORS.get(grade, GRADE_COLORS[None])
    if dim:
        color = "#4a443e"
    if big:
        return tk.Label(parent, text=grade or "?", bg=color, fg="#141210",
                        font=font(30, "bold"), width=2, pady=2)
    return tk.Label(parent, text=grade or "?", bg=color, fg="#141210",
                    font=font(9, "bold"), width=2)


def clear(frame):
    for w in frame.winfo_children():
        w.destroy()


# ---------------------------------------------------------------- app

class App:
    def __init__(self, cfg, rumours, demo=False):
        self.cfg = cfg
        self.demo = demo
        self.cx = ExchangeState(cfg, None if demo else RateHistory())
        self.lb = LogbookState(cfg, rumours)
        self.prices = Prices(cfg)
        self.rt = RitualState(cfg, self.prices)
        self.last_clip_poll = 0.0
        self.clip_seq = None
        self.last_price_try = 0.0
        self.events = queue.Queue()
        self.busy = None              # "cx" or "lb" while a read runs
        self.busy_action = None
        self.closed = False
        self.jobs = deque()           # reads waiting their turn: (action, image or None)
        self.last_auto = 0.0
        self.view = "cx"
        self.flash_until = 0.0
        self.alert_until = 0.0
        self.hotkeys = None
        self.rebinding = False
        self.settings_win = None
        self.sig = {}                 # last drawn structure per area
        self.live = []                # callables that refresh time-based widgets

        self.root = tk.Tk()
        self.root.title("Lucky's POE2 Utility Tools")
        set_icon(self.root)
        self.root.configure(bg=BG)
        self.root.report_callback_exception = self.report_error
        self.scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        self.width = int(BASE_WIDTH * self.scale)
        self.wrap = self.width - int(40 * self.scale)
        self.apply_window_settings()
        self.root.overrideredirect(True)
        self.root.geometry(f"+{int(cfg['window_x'])}+{int(cfg['window_y'])}")
        self.hidden = False
        self.root.after(50, self.no_activate)
        if cfg.get("start_hidden") and not demo:
            self.root.after(60, self.hide)

        outer = tk.Frame(self.root, bg=LINE, padx=1, pady=1)
        outer.pack(fill="both", expand=True)
        self.shell = tk.Frame(outer, bg=BG)
        self.shell.pack(fill="both", expand=True)
        tk.Frame(self.shell, bg=BG, width=self.width, height=0).pack()   # width strut

        self.build_header()
        self.body = tk.Frame(self.shell, bg=BG)
        self.body.pack(fill="both", expand=True)
        self.banner = tk.Frame(self.body, bg=PANEL, highlightthickness=1,
                               highlightbackground=GOLD)
        self.banner_lbl = tk.Label(self.banner, text="", bg=PANEL, fg=TEXT, font=font(9),
                                   anchor="w", justify="left", wraplength=self.wrap)
        self.banner_lbl.pack(fill="x", padx=self.px(8), pady=self.px(5))
        self.banner_until = 0.0
        self.pc_until = 0.0
        self.hero = tk.Frame(self.body, bg=PANEL)
        self.hero.pack(fill="x", padx=self.px(8), pady=(self.px(8), 0))
        self.sub = tk.Frame(self.body, bg=BG)
        self.sub.pack(fill="x", padx=self.px(8))
        self.more = tk.Frame(self.body, bg=BG)
        self.more.pack(fill="x", padx=self.px(8))
        self.build_footer()

        self.update = None            # newer release, if one was found
        self.updated_version = None   # installed in the background, needs a restart
        seen = cfg.get("seen_version") or ""
        self.whats_new = bool(seen) and seen != __version__ and not demo
        if not seen and not demo:          # first start: show the main keys
            self.root.after(500, self.welcome)
        if seen != __version__ and not demo:
            cfg["seen_version"] = __version__
            self.save()
        self.started = time.time()
        if not demo:
            self.start_hotkeys()
            threading.Thread(target=self.preload_ocr, daemon=True).start()
            self.root.after(30000, self.confirm_update)
            if cfg.get("check_updates", True):
                threading.Thread(target=self.check_updates, daemon=True).start()
        self.root.after(100, self.tick)

    # ------------------------------------------------------------ helpers

    def px(self, n):
        return int(n * self.scale)

    def report_error(self, exc, val, tb):
        import traceback
        text = "".join(traceback.format_exception(exc, val, tb))
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            with (DATA_DIR / "error.log").open("a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
        except OSError:
            pass
        self.set_error(f"Internal error, see data/error.log: {val}")

    def set_error(self, msg):
        {"cx": self.cx, "lb": self.lb, "rt": self.rt}[self.view].error = msg

    def apply_window_settings(self):
        self.root.attributes("-topmost", bool(self.cfg["always_on_top"]))
        try:
            self.root.attributes("-alpha", float(self.cfg["opacity"]))
        except tk.TclError:
            pass

    # ------------------------------------------------------------ header and footer

    def build_header(self):
        h = tk.Frame(self.shell, bg=HEAD)
        h.pack(fill="x")
        tk.Frame(self.shell, bg=LINE, height=1).pack(fill="x")
        self.tabs = {}
        for key, label in (("cx", "Exchange"), ("lb", "Logbook"), ("rt", "Ritual")):
            t = tk.Label(h, text=label, bg=HEAD, fg=DIM, font=font(10),
                         padx=self.px(8), pady=self.px(2), cursor="hand2",
                         highlightthickness=1, highlightbackground=HEAD)
            t.pack(side="left", padx=(self.px(6) if key == "cx" else 0, 0),
                   pady=self.px(5))
            t.bind("<Button-1>", lambda e, k=key: self.show(k))
            self.tabs[key] = t
        close = tk.Label(h, text="\u2715", bg=HEAD, fg=DIM, font=font(10),
                         padx=self.px(6), cursor="hand2")
        close.pack(side="right", padx=(0, self.px(4)))
        close.bind("<Button-1>", lambda e: self.hide())    # Settings has Quit
        gear = tk.Label(h, text="\u2699", bg=HEAD, fg=DIM, font=font(12),
                        padx=self.px(4), cursor="hand2")
        gear.pack(side="right")
        gear.bind("<Button-1>", lambda e: self.open_settings())
        self.caret = tk.Label(h, text="", bg=HEAD, fg=DIM, font=font(9),
                              padx=self.px(4), cursor="hand2")
        self.caret.pack(side="right")
        self.caret.bind("<Button-1>", lambda e: self.toggle_expand())
        self.state_lbl = tk.Label(h, text="", bg=HEAD, fg=DIM,
                                  font=font(9, "bold"), padx=self.px(4))
        self.state_lbl.pack(side="right")
        for w in (h, self.state_lbl):
            w.bind("<ButtonPress-1>", self.drag_start)
            w.bind("<B1-Motion>", self.drag_move)
            w.bind("<ButtonRelease-1>", self.drag_end)

    def build_footer(self):
        tk.Frame(self.shell, bg=LINE, height=1).pack(fill="x", pady=(self.px(8), 0))
        f = tk.Frame(self.shell, bg=HEAD)
        f.pack(fill="x")
        self.footer_keys = tk.Frame(f, bg=HEAD)
        self.footer_keys.pack(side="left", padx=self.px(8), pady=self.px(4))
        self.footer_note = tk.Label(f, text="read-only", bg=HEAD, fg=FAINT, font=font(8))
        self.footer_note.pack(side="right", padx=self.px(8))
        self.footer_note.bind("<Button-1>", self.footer_click)

    # ------------------------------------------------------------ show and hide

    def no_activate(self):
        """Windows: never take keyboard focus from the game, and stay out of Alt+Tab."""
        if not is_windows():
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            self.root.update_idletasks()
            hwnd = user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            GWL_EXSTYLE, WS_EX_NOACTIVATE, WS_EX_TOOLWINDOW = -20, 0x08000000, 0x00000080
            style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
            user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW)
        except Exception:
            pass

    def hide(self):
        self.root.withdraw()
        self.hidden = True

    def unhide(self):
        if self.hidden:
            self.root.deiconify()
            self.root.geometry(f"+{int(self.cfg['window_x'])}+{int(self.cfg['window_y'])}")
            self.apply_window_settings()
            self.no_activate()
            self.hidden = False

    def toggle_window(self):
        if self.hidden:
            self.unhide()
        else:
            self.hide()

    def footer_click(self, _e=None):
        if self.whats_new and not (self.update or self.updated_version):
            import webbrowser
            from .updater import REPO
            webbrowser.open(f"https://github.com/{REPO}/blob/main/CHANGELOG.md")
            self.whats_new = False
            return
        if self.updated_version:
            self.restart_app()
        elif self.update:
            self.open_settings()

    def draw_footer(self):
        hk = self.cfg["hotkeys"]
        items = {"cx": [("cx_read", "read"), ("cx_clear", "clear"), ("cx_calibrate", "recalibrate")],
                 "lb": [("lb_read", "read"), ("lb_auto", "auto"), ("lb_reset", "new section")],
                 "rt": [("rt_screen", "new screen"), ("rt_map", "next map")]}[self.view]
        if self.whats_new and not (self.update or self.updated_version):
            self.footer_note.config(text=f"updated to {__version__}: what's new", fg=GOLD,
                                    cursor="hand2")
        elif not (self.update or self.updated_version):
            self.footer_note.config(text=f"{hotkey_label(hk['app_toggle'])} hide", fg=FAINT,
                                    cursor="")
        sig = ("footer", self.view, tuple(hk[a] for a, _ in items))
        if self.sig.get("footer") == sig:
            return
        self.sig["footer"] = sig
        clear(self.footer_keys)
        for action, word in items:
            tk.Label(self.footer_keys, text=hotkey_label(hk[action]), bg="#221f1b",
                     fg=TEXT, font=(MONO, 8), padx=self.px(4),
                     highlightthickness=1, highlightbackground=LINE).pack(side="left")
            tk.Label(self.footer_keys, text=word, bg=HEAD, fg=DIM,
                     font=font(8)).pack(side="left", padx=(self.px(3), self.px(7)))

    # ------------------------------------------------------------ window moves

    def drag_start(self, e):
        self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y())

    def drag_move(self, e):
        dx, dy = getattr(self, "_drag", (0, 0))
        self.root.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    def drag_end(self, _e):
        self.cfg["window_x"] = self.root.winfo_x()
        self.cfg["window_y"] = self.root.winfo_y()
        self.save()

    def show(self, view):
        if view != self.view:
            self.view = view
            self.sig.clear()

    def toggle_expand(self):
        self.cfg["expanded"] = not self.cfg["expanded"]
        self.sig.clear()
        self.save()

    def save(self):
        if not self.demo:
            try:
                save_config(self.cfg)
            except OSError as exc:       # file locked or read-only: keep going
                self.set_error(f"Could not save settings: {exc}")

    def confirm_update(self):
        from . import updater
        try:
            updater.confirm_update()
        except Exception:
            pass

    def quit(self):
        if not self.demo:
            self.confirm_update()
            self.rt.finish_screen()
            self.rt.save_stats()
        self.save()
        self.closed = True
        self.root.destroy()

    # ------------------------------------------------------------ hotkeys

    def start_hotkeys(self):
        self.stop_hotkeys()
        try:
            from pynput import keyboard
        except Exception as exc:
            self.cx.error = f"Hotkeys unavailable: {exc}"
            return
        hk = self.cfg["hotkeys"]
        mapping = {}
        for key in {k.lower() for k in hk.values()}:
            mapping[key] = lambda k=key: self.on_key(k)
        try:
            self.hotkeys = keyboard.GlobalHotKeys(mapping)
            self.hotkeys.daemon = True
            self.hotkeys.start()
        except Exception as exc:
            self.cx.error = f"Hotkey setup failed: {exc}"

    def on_key(self, key):
        """Runs on the hotkey thread. A logbook read grabs the screen right away,
        so you can move the book while the previous read is still processing."""
        action = resolve_hotkey(self.cfg["hotkeys"], key, self.view)
        if not action or self.rebinding:
            return
        if action != "lb_read":
            self.events.put(action)
            return

        def grab():
            try:
                img = capture(int(self.cfg["monitor"]))[0]
            except Exception as exc:
                img = exc
            self.events.put(("shot", action, img))
        threading.Thread(target=grab, daemon=True).start()

    def stop_hotkeys(self):
        if self.hotkeys:
            try:
                self.hotkeys.stop()
            except Exception:
                pass
            self.hotkeys = None

    # ------------------------------------------------------------ reads

    def preload_ocr(self):
        try:
            import numpy as np
            ocr_boxes(np.zeros((32, 32, 3), dtype=np.uint8))
        except Exception as exc:
            self.events.put(("cx_error", f"OCR failed to load: {exc}"))

    def check_updates(self):
        """Check at startup and every 6 hours. With auto update on, install the
        new version in the background; it takes effect on the next restart."""
        from . import updater
        while True:
            try:
                release = updater.latest_release()
            except Exception:
                release = None         # offline or rate limited: try again later
            if updater.is_newer(release):
                if self.cfg.get("auto_update", True):
                    try:
                        updater.install(release)
                        self.events.put(("updated", release["version"]))
                        return
                    except Exception as exc:
                        release = dict(release, error=str(exc))
                self.events.put(("update", release))
                return
            time.sleep(6 * 3600)

    def restart_app(self):
        from . import updater
        self.save()
        self.rt.finish_screen()
        self.rt.save_stats()
        updater.restart()
        self.closed = True
        self.root.destroy()

    def start_read(self, action, img=None):
        if self.busy:
            if action == "lb_auto_read":
                return
            if img is None and any(a == action for a, _ in self.jobs):
                return                 # already waiting
            if len(self.jobs) < 10:
                self.jobs.append((action, img))
            return
        self.busy = "cx" if action.startswith("cx") else "lb"
        self.busy_action = action
        threading.Thread(target=self.worker, args=(action, img), daemon=True).start()

    def worker(self, action, img=None):
        try:
            if action == "cx_calibrate":
                img, area = capture(int(self.cfg["monitor"]))
                region = region_from_boxes(ocr_boxes(img), area["left"], area["top"])
                if not region:
                    raise ValueError("Exchange window not found. Open it, then recalibrate.")
                self.events.put(("cx_region", region))
            elif action == "cx_read":
                self.events.put(("cx_pair",) + self.read_exchange())
            else:
                if isinstance(img, Exception):
                    raise img
                if img is None:
                    img, _ = capture(int(self.cfg["monitor"]))
                panel = parse_panel(ocr_boxes(img))
                self.events.put(("lb_panel", panel, action == "lb_read"))
        except ValueError as exc:
            kind = "cx_error" if action.startswith("cx") else "lb_none"
            self.events.put((kind, str(exc), action == "lb_read"))
        except Exception as exc:     # shown in the window, never crashes the app
            kind = "cx_error" if action.startswith("cx") else "lb_none"
            self.events.put((kind, f"Read failed: {exc}", True))
        finally:
            self.events.put(("done",))

    def read_exchange(self):
        region = self.cfg.get("region")
        img, area = capture(int(self.cfg["monitor"]), region)
        boxes = ocr_boxes(img)
        try:
            pair = parse_exchange(boxes)
        except ValueError:
            if not region:
                raise
            # The window moved or the region is off: try the whole screen.
            img, area = capture(int(self.cfg["monitor"]))
            boxes = ocr_boxes(img)
            pair = parse_exchange(boxes)
            region = None
        new_region = None if region else region_from_boxes(boxes, area["left"], area["top"])
        return pair, new_region

    # ------------------------------------------------------------ main loop

    def tick(self):
        """Runs every 200 ms. An error is logged and shown; the loop never stops."""
        if self.closed:
            return
        try:
            self.tick_once()
        except Exception:
            import sys as _sys
            self.report_error(*_sys.exc_info())
        if not self.closed:
            try:
                self.root.after(200, self.tick)
            except tk.TclError:
                pass

    def tick_once(self):
        now = time.time()
        while not self.events.empty():
            self.handle(self.events.get(), now)
            if self.closed:
                return

        if self.lb.auto_expired(now):
            self.lb.set_auto(False)
            self.lb.error = "Auto read turned off after no panel was seen for a while."
        if self.lb.auto and not self.busy and not self.demo and \
                now - self.last_auto >= float(self.cfg["auto_interval_seconds"]):
            self.last_auto = now
            self.start_read("lb_auto_read")

        self.poll_price_check(now)
        self.poll_ritual(now)
        loops = self.cx.loops(now)
        if self.cx.new_alerts(loops):
            self.alert_until = now + 1.6
            if self.cfg["alert_sound"]:
                self.beep()
        self.draw(now, loops)

    def handle(self, ev, now):
        if isinstance(ev, str):                       # a hotkey
            if self.rebinding:
                return
            if ev == "app_toggle":
                self.toggle_window()
                return
            if self.cfg.get("show_on_read", True):
                self.unhide()
            if ev == "pc_check":
                self.start_price_check(now)
                return
            self.show(ev[:2])
            if ev == "rt_screen":
                self.rt.new_screen(now)
                # an item copied before the key does not count
                self.clip_seq = clipboard_seq()
                try:
                    self.rt.last_clip = self.root.clipboard_get()
                except tk.TclError:
                    pass
                self.flash_until = now + 0.3
            elif ev == "rt_map":
                self.rt.next_map(now)
                self.flash_until = now + 0.3
            elif ev == "cx_clear":
                self.cx.clear()
            elif ev == "lb_reset":
                self.lb.reset()
            elif ev == "lb_auto":
                self.lb.set_auto(not self.lb.auto)
                self.lb.error = None
            else:
                self.start_read(ev)
            return
        kind = ev[0]
        if kind == "call":                            # work handed over by a thread
            ev[1]()
            return
        if kind == "shot":                            # logbook read with its screenshot
            if not self.rebinding:
                if self.cfg.get("show_on_read", True):
                    self.unhide()
                self.show("lb")
                self.start_read(ev[1], ev[2])
            return
        if kind == "rt_cost":
            self.rt.set_cost(ev[1], ev[2])
            self.sig.pop("hero", None)
            self.sig.pop("more", None)
            return
        if kind == "updated":
            self.updated_version = ev[1]
            idle = (not self.busy and self.cx.last is None and self.lb.last is None
                    and not self.cx.edges and not self.lb.auto and not self.rt.items
                    and not self.rt.armed(now))
            if idle and now - self.started < 60:
                self.restart_app()     # nothing in use yet: restart straight away
                return
            self.footer_note.config(text=f"updated to {ev[1]}, click to restart",
                                    fg=GOLD, cursor="hand2")
            return
        if kind == "update":
            self.update = ev[1]
            self.footer_note.config(text=f"update {self.update['version']} available",
                                    fg=GOLD, cursor="hand2")
            return
        if kind == "done":
            self.busy = None
            if self.jobs:
                action, img = self.jobs.popleft()
                self.start_read(action, img)
        elif kind == "cx_pair":
            pair, region = ev[1], ev[2]
            if region:
                self.cfg["region"] = region
                self.save()
            self.cx.add(pair, now)
            self.flash_until = now + 0.3
        elif kind == "cx_region":
            self.cfg["region"] = ev[1]
            self.save()
            self.cx.error = None
            self.flash_until = now + 0.3
        elif kind == "cx_error":
            self.cx.error = ev[1]
        elif kind == "lb_panel":
            result = self.lb.handle(ev[1], ev[2], now)
            if result:
                self.show("lb")
                self.flash_until = now + 0.3
        elif kind == "lb_none":
            self.lb.no_panel(ev[1], ev[2])

    # ------------------------------------------------------------ ritual

    def poll_ritual(self, now):
        # prices: on first use, then hourly; retry a failure after 5 minutes
        wanted = self.view == "rt" or self.rt.armed(now)
        if wanted and not self.demo and self.prices.stale(now) and not self.prices.busy \
                and now - self.last_price_try > 300:
            self.last_price_try = now
            self.prices.refresh_async()
        stamp = self.prices.data and self.prices.data["time"]
        if stamp != getattr(self, "price_stamp", None):
            self.price_stamp = stamp
            self.rt.reprice()
        if not self.rt.armed(now) or now - self.last_clip_poll < 0.3:
            return
        self.last_clip_poll = now
        seq = clipboard_seq()
        if seq is not None:
            if seq == self.clip_seq:
                return                 # nothing copied since the last look
            self.clip_seq = seq
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            return
        item = self.rt.add_text(text, now, fresh_copy=seq is not None)
        if not item:
            return
        if self.cfg.get("show_on_read", True):
            self.unhide()
        self.show("rt")
        self.flash_until = now + 0.3
        if item["tag"] == "CHASE":
            self.alert_until = now + 3.0
            self.beep()
        if self.cfg.get("ritual_read_cost", True) and not item.get("cost") and not self.demo:
            pos = cursor_pos()
            if pos:
                threading.Thread(target=self.read_cost, args=(item, pos), daemon=True).start()

    # ------------------------------------------------------------ price check

    def say_banner(self, text, color=TEXT, seconds=20):
        self.banner_lbl.config(text=text, fg=color)
        self.banner_until = time.time() + seconds

    def welcome(self):
        hk = self.cfg["hotkeys"]
        k = lambda a: hotkey_label(hk[a])
        self.say_banner(f"Welcome. {k('app_toggle')} shows or hides this window. "
                        f"{k('cx_read')} reads a Currency Exchange pair, {k('lb_read')} a "
                        f"logbook, {k('rt_screen')} starts a Ritual screen, {k('pc_check')} "
                        f"price checks your next Ctrl+C. The gear opens Settings.", GOLD, 90)

    def start_price_check(self, now):
        self.pc_until = now + 30
        self.clip_seq = clipboard_seq()
        try:
            self.pc_clip = self.root.clipboard_get()
        except tk.TclError:
            self.pc_clip = None
        if self.prices.stale(now) and not self.prices.busy and not self.demo:
            self.last_price_try = now
            self.prices.refresh_async()
        self.say_banner("Price check: hover an item and press Ctrl+C.", GOLD, 30)

    def poll_price_check(self, now):
        if now >= self.pc_until:
            return
        seq = clipboard_seq()
        if seq is not None and seq == self.clip_seq:
            return
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            return
        if seq is None and text == self.pc_clip:
            return
        self.clip_seq, self.pc_clip = seq, text
        info = parse_item_text(text)
        if not info:
            return
        self.pc_until = 0.0
        self.rt.last_clip = text              # the Ritual reader skips this copy
        name = info["name"] + (f" x{info['stack']}" if info["stack"] > 1 else "")
        if not self.prices.data:
            self.say_banner(f"{name}: prices are still loading, try again in a moment.", AMBER)
            return
        value = self.prices.value(info["name"], info["stack"])
        if value is None:
            why = ("rare items are not priced" if info["rarity"] == "Rare"
                   else "no poe.ninja price")
            self.say_banner(f"{name}: {why}.", DIM)
        else:
            each = (f" ({div_text(value / info['stack'], short=True)} each)"
                    if info["stack"] > 1 else "")
            self.say_banner(f"{name}: {div_text(value)}{each}.",
                            GRADE_COLORS["S"] if value >= 100 else GOOD)

    def read_cost(self, item, pos):
        """OCR the tooltip around the mouse for a Tribute cost."""
        try:
            half = int(600 * self.scale)
            region = {"left": max(0, pos[0] - half), "top": max(0, pos[1] - half),
                      "width": 2 * half, "height": 2 * half}
            img, _ = capture(int(self.cfg["monitor"]), region)
            cost = cost_from_boxes(ocr_boxes(img))
            if cost:
                self.events.put(("rt_cost", item, cost))
        except Exception:
            pass

    def beep(self):
        try:
            import winsound
            winsound.Beep(880, 160)
            winsound.Beep(1320, 160)
        except Exception:
            self.root.bell()

    # ------------------------------------------------------------ drawing

    def draw(self, now, loops):
        for key, t in self.tabs.items():
            on = key == self.view
            t.config(fg=TEXT if on else DIM,
                     highlightbackground=GOLD if on else HEAD)
        self.caret.config(text="\u25B2" if self.cfg["expanded"] else "\u25BC")
        word, color = self.state_word(now, loops)
        flashing = now < self.flash_until or (now < self.alert_until and int(now * 5) % 2 == 0)
        self.state_lbl.config(text=word, fg=HEAD if flashing else color,
                              bg=color if flashing else HEAD)
        self.draw_footer()
        if now < self.banner_until:
            if not self.banner.winfo_manager():
                self.banner.pack(fill="x", padx=self.px(8), pady=(self.px(8), 0),
                                 before=self.hero)
        elif self.banner.winfo_manager():
            self.banner.pack_forget()
        if self.view == "cx":
            self.draw_exchange(now, loops)
        elif self.view == "rt":
            self.draw_ritual(now)
        else:
            self.draw_logbook(now)
        for fn in self.live:
            fn(now)

    def state_word(self, now, loops):
        if self.busy == self.view and self.busy_action != "lb_auto_read":
            waiting = f" +{len(self.jobs)}" if self.jobs else ""
            return ("LOADING OCR" if not ocr_ready() else "READING") + waiting, GOLD
        if self.view == "rt":
            best = self.rt.best()
            if best and best["tag"] == "CHASE":
                return best["name"].upper()[:18], GRADE_COLORS["S"]
            if self.rt.items:
                return f"{len(self.rt.items)} FAVOUR{'S' if len(self.rt.items) != 1 else ''}", GOOD
            if self.rt.armed(now):
                return "COPY FAVOURS", GOLD
            if self.prices.busy:
                return "PRICES", GOLD
            return "READY", DIM
        if self.view == "cx":
            if self.cx.error:
                return "NO READ", BAD
            if self.cx.last:
                return f"READ {clock(now - self.cx.last['time'])}", GOOD
            return "READY", DIM
        if self.lb.error:
            if self.lb.error.startswith("Auto read turned off"):
                return "AUTO OFF", AMBER
            return "NO PANEL", BAD
        if self.lb.last:
            if self.lb.last["status"] == "seen":
                return "SEEN BEFORE", AMBER
            return "NEW BOOK", GOOD
        return ("AUTO" if self.lb.auto else "READY"), (GOOD if self.lb.auto else DIM)

    def rebuild(self, area, sig):
        """True when an area's structure changed and it must be redrawn."""
        if self.sig.get(area) == sig:
            return False
        self.sig[area] = sig
        self.live = [fn for fn in self.live if getattr(fn, "area", None) != area]
        return True

    def add_live(self, area, fn):
        fn.area = area
        self.live.append(fn)

    def section_title(self, parent, left, right=""):
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=(self.px(10), self.px(2)))
        tk.Label(row, text=left.upper(), bg=BG, fg=DIM, font=font(8, "bold")).pack(side="left")
        if right:
            tk.Label(row, text=right.upper(), bg=BG, fg=DIM, font=font(8, "bold")).pack(side="right")
        tk.Frame(parent, bg=LINE, height=1).pack(fill="x")

    def hero_message(self, sig, symbol, color, title, detail):
        if not self.rebuild("hero", sig):
            return
        clear(self.hero)
        tk.Label(self.hero, text=symbol, bg=PANEL, fg=color, font=font(28, "bold"),
                 padx=self.px(10)).pack(side="left", pady=self.px(8))
        col = tk.Frame(self.hero, bg=PANEL)
        col.pack(side="left", fill="x", expand=True, pady=self.px(8), padx=(0, self.px(10)))
        tk.Label(col, text=title, bg=PANEL, fg=TEXT, font=font(11, "bold"), anchor="w",
                 justify="left", wraplength=self.wrap - self.px(70)).pack(fill="x")
        if detail:
            tk.Label(col, text=detail, bg=PANEL, fg=DIM, font=font(9), anchor="w",
                     justify="left", wraplength=self.wrap - self.px(70)).pack(fill="x")

    # ------------------------------------------------------------ exchange view

    def draw_exchange(self, now, loops):
        cx = self.cx
        keys = self.cfg["hotkeys"]
        read_key = hotkey_label(keys["cx_read"])
        threshold = float(self.cfg["alert_margin_pct"]) / 100
        best = loops[0] if loops else None

        if cx.error and not best:
            self.hero_message(("err", cx.error), "?", BAD, cx.error,
                              f"Open the Currency Exchange with a pair loaded, then {read_key}. "
                              f"Moved the game window? {hotkey_label(keys['cx_calibrate'])}.")
        elif best:
            self.draw_best_loop(best, threshold, now)
        else:
            prog = cx.progress(now)
            if prog:
                done, have, want = prog
                self.hero_message(("prog", prog), f"{done}/{done + 1}", DIM,
                                  f"Next: read {short(have)} > {short(want)}",
                                  f"I have {short(have)}, I want {short(want)}, then {read_key}.")
            else:
                self.hero_message(("idle",), "\u2022", FAINT, "No rates yet",
                                  f"Load a pair in the Currency Exchange and press {read_key}. "
                                  f"Read each pair of a loop to see its margin.")

        # last read line
        last = cx.last
        edge_key = (last["have"], last["want"]) if last else None
        if self.rebuild("sub", ("cx", edge_key, last and last["rate"])):
            clear(self.sub)
            if last:
                row = tk.Frame(self.sub, bg=BG)
                row.pack(fill="x", pady=(self.px(6), 0))
                tk.Label(row, text="Last: " + rate_text(last["have"], last["want"], last["rate"]),
                         bg=BG, fg=DIM, font=font(9), anchor="w").pack(side="left")
                bar = Bar(row, self.scale, BG)
                bar.c.pack(side="right", pady=self.px(6))
                lbl = tk.Label(row, text="", bg=BG, fg=FAINT, font=font(8))
                lbl.pack(side="right", padx=self.px(4))

                def upd(t, bar=bar, lbl=lbl, e=last):
                    left = cx.time_left(e, t)
                    bar.set(left / cx.max_age())
                    lbl.config(text=clock(left) if left > 0 else "expired")
                self.add_live("sub", upd)

        if not self.cfg["expanded"]:
            if self.rebuild("more", ("cx-compact",)):
                clear(self.more)
            return

        fresh_keys = tuple(sorted(cx.fresh(now)))
        sig = ("cx-more", tuple((tuple(l["cycle"]), round(l["margin"], 4)) for l in loops[:8]),
               tuple(sorted((k, round(e["rate"], 6)) for k, e in cx.edges.items())), fresh_keys)
        if not self.rebuild("more", sig):
            return
        clear(self.more)
        plans = self.cx.plans(loops[0], now) if loops and loops[0]["margin"] > 0 else []
        if plans:
            start = short(plans[0]["steps"][0]["have"])
            self.section_title(self.more, "Run sizes", "Profit")
            for r in plans:
                row = tk.Frame(self.more, bg=BG)
                row.pack(fill="x", pady=(self.px(2), 0))
                tk.Label(row, text=r["label"].capitalize(), bg=BG, fg=GOLD,
                         font=font(8, "bold")).pack(side="left")
                tk.Label(row, text=f"+{r['profit']:,} {start} ({r['margin'] * 100:+.1f}%)", bg=BG,
                         fg=GOOD, font=font(9, "bold")).pack(side="right")
                for st in r["steps"]:
                    tk.Label(self.more, text=f"  Give {st['give']:,} {short(st['have'])}, "
                                             f"get {st['get']:,} {short(st['want'])}",
                             bg=BG, fg=TEXT, font=font(9), anchor="w").pack(fill="x")
                extra = []
                if r["leftovers"]:
                    extra.append("Left over: " + ", ".join(
                        f"{n:,} {short(c)}" for c, n in r["leftovers"].items()))
                if r["gold"]:
                    extra.append(f"{fmt_num(r['gold'])} gold")
                if extra:
                    tk.Label(self.more, text="  " + ". ".join(extra) + ".", bg=BG, fg=FAINT,
                             font=font(8), anchor="w").pack(fill="x")
        if len(loops) > 1:
            self.section_title(self.more, "Other loops", "Margin")
            for lp in loops[1:8]:
                row = tk.Frame(self.more, bg=BG)
                row.pack(fill="x", pady=self.px(1))
                losing = lp["margin"] < 0
                tk.Label(row, text=route_text(lp["cycle"]), bg=BG, fg=FAINT if losing else TEXT,
                         font=font(9), anchor="w").pack(side="left")
                color = GOOD if lp["margin"] >= threshold else (BAD if losing else DIM)
                tk.Label(row, text=f"{lp['margin'] * 100:+.1f}%", bg=BG, fg=color,
                         font=font(9, "bold")).pack(side="right")
        if cx.edges:
            self.section_title(self.more, "Rates", "Time left")
            for (have, want), e in sorted(cx.edges.items(), key=lambda kv: -kv[1]["time"]):
                row = tk.Frame(self.more, bg=BG)
                row.pack(fill="x", pady=self.px(1))
                expired = (have, want) not in fresh_keys
                tk.Label(row, text=rate_text(have, want, e["rate"]), bg=BG,
                         fg=FAINT if expired else TEXT, font=font(9), anchor="w").pack(side="left")
                if expired:
                    tk.Label(row, text="expired", bg=BG, fg=FAINT, font=font(8)).pack(side="right")
                else:
                    bar = Bar(row, self.scale, BG)
                    bar.c.pack(side="right", pady=self.px(6))
                    self.add_live("more", lambda t, b=bar, e=e: b.set(cx.time_left(e, t) / cx.max_age()))
                hist = cx.history.range_text(have, want, now) if cx.history else ""
                if hist:
                    tk.Label(self.more, text="  " + hist, bg=BG, fg=FAINT, font=font(8),
                             anchor="w").pack(fill="x")

    def draw_best_loop(self, best, threshold, now):
        plans = self.cx.plans(best, now) if best["margin"] > 0 else []
        plan = plans[0] if plans else None
        sig = ("loop", tuple(best["cycle"]), round(best["margin"], 4), best["gold"],
               plan and run_text(plan))
        if self.rebuild("hero", sig):
            clear(self.hero)
            m = best["margin"]
            color = GOOD if m >= threshold else (BAD if m < 0 else DIM)
            self.hero_margin = tk.Label(self.hero, text=f"{m * 100:+.1f}%", bg=PANEL, fg=color,
                                        font=font(26, "bold"), padx=self.px(10))
            self.hero_margin.pack(side="left", pady=self.px(8))
            col = tk.Frame(self.hero, bg=PANEL)
            col.pack(side="left", fill="x", expand=True, pady=self.px(8), padx=(0, self.px(10)))
            wrap = self.wrap - self.px(120)
            tk.Label(col, text=route_text(best["cycle"]), bg=PANEL, fg=TEXT,
                     font=font(10, "bold"), anchor="w", justify="left",
                     wraplength=wrap).pack(fill="x")
            if plan:
                start = short(plan["steps"][0]["have"])
                tk.Label(col, text=f"Run: {run_text(plan)} (+{plan['profit']:,} {start})",
                         bg=PANEL, fg=TEXT, font=font(9), anchor="w", justify="left",
                         wraplength=wrap).pack(fill="x")
            else:
                gold = (f"{fmt_num(best['gold'])} gold per {short(best['cycle'][0])}. "
                        if best["gold"] is not None else "")
                tk.Label(col, text=f"Best loop. {gold}", bg=PANEL, fg=DIM, font=font(9),
                         anchor="w", justify="left", wraplength=wrap).pack(fill="x")
            exp = tk.Label(col, text="", bg=PANEL, fg=DIM, font=font(9), anchor="w")
            exp.pack(fill="x")
            self.hero_color = color

            def upd(t, exp=exp, lbl=self.hero_margin, color=color, cycle=tuple(best["cycle"])):
                cur = next((l for l in self.cx.loops(t) if tuple(l["cycle"]) == cycle), None)
                if cur:
                    exp.config(text=f"Oldest leg expires in {clock(cur['expires_in'])}",
                               fg=AMBER if cur["expires_in"] < 30 else DIM)
                alert = t < self.alert_until and int(t * 5) % 2 == 0
                lbl.config(bg=color if alert else PANEL, fg=PANEL if alert else color)
            self.add_live("hero", upd)

    # ------------------------------------------------------------ ritual view

    def draw_ritual(self, now):
        rt = self.rt
        keys = self.cfg["hotkeys"]
        k_screen = hotkey_label(keys["rt_screen"])
        best = rt.best()
        if not best:
            if rt.armed(now):
                self.hero_message(("rt-armed",), "\u2022", GOLD, "Copy each favour",
                                  "Hover a favour and press Ctrl+C. Do it for every favour "
                                  "worth checking. Copies are read for 5 minutes.")
            else:
                self.hero_message(("rt-idle", self.prices.error), "\u2022", FAINT,
                                  "Open a Ritual altar",
                                  f"Press {k_screen} when the favours show (and after each "
                                  f"reroll), then hover each favour and press Ctrl+C.")
        else:
            sig = ("rt", best["name"], best["tag"], best.get("cost"), best["value"])
            if self.rebuild("hero", sig):
                clear(self.hero)
                if best["tag"] == "CHASE":
                    big, color = "\u2605", GRADE_COLORS["S"]
                    title = f"{best['name']} is on offer"
                    detail = div_text(best["value"])
                elif best["tag"] == "BUY":
                    big, color = "BUY", GOOD
                    title = best["name"]
                    detail = div_text(best["value"])
                else:
                    big, color = "SKIP", DIM
                    title = "Nothing worth buying"
                    detail = "Reroll if you have a reroll left."
                if best["tag"] != "SKIP" and best.get("cost") and best["value"]:
                    detail += (f". {best['cost']:,} Tribute, "
                               f"{best['value'] / best['cost'] * 100:.2f} div per 100")
                if best["tag"] == "CHASE":
                    detail += ". If you cannot afford it, defer it"
                if best["tag"] != "SKIP":
                    detail += "."
                tk.Label(self.hero, text=big, bg=PANEL, fg=color, font=font(24, "bold"),
                         padx=self.px(10)).pack(side="left", pady=self.px(8))
                col = tk.Frame(self.hero, bg=PANEL)
                col.pack(side="left", fill="x", expand=True, pady=self.px(8),
                         padx=(0, self.px(10)))
                wrap = self.wrap - self.px(110)
                tk.Label(col, text=title, bg=PANEL, fg=TEXT, font=font(10, "bold"), anchor="w",
                         justify="left", wraplength=wrap).pack(fill="x")
                tk.Label(col, text=detail, bg=PANEL, fg=DIM, font=font(9), anchor="w",
                         justify="left", wraplength=wrap).pack(fill="x")

        # favours on this screen, then the session line
        ranked = rt.ranked()
        sig = ("rt-sub", tuple((i["name"], i["tag"], i.get("cost"), i["value"]) for i in ranked),
               rt.reroll_advice(),
               rt.map, rt.session["screens"], self.prices.data and int(self.prices.data["time"]),
               self.prices.error)
        if self.rebuild("sub", sig):
            clear(self.sub)
            tag_colors = {"CHASE": GRADE_COLORS["S"], "BUY": GOOD, "SKIP": "#4a443e"}
            for i in ranked:
                row = tk.Frame(self.sub, bg=BG)
                row.pack(fill="x", pady=(self.px(3), 0))
                tk.Label(row, text=i["tag"], bg=tag_colors[i["tag"]],
                         fg=DIM if i["tag"] == "SKIP" else "#141210", font=font(7, "bold"),
                         width=6).pack(side="left")
                stack = f" x{i['stack']}" if i["stack"] > 1 else ""
                tk.Label(row, text=i["name"] + stack, bg=BG,
                         fg=DIM if i["tag"] == "SKIP" else TEXT,
                         font=font(9)).pack(side="left", padx=(self.px(6), 0))
                if i.get("cost"):
                    tk.Label(row, text=f"{i['cost']:,}", bg=BG, fg=FAINT, font=font(8),
                             width=6, anchor="e").pack(side="right")
                tk.Label(row, text=div_text(i["value"], short=True), bg=BG, fg=DIM,
                         font=font(9)).pack(side="right")
            advice = rt.reroll_advice()
            if advice:
                avg = rt.average_best()
                text = (f"Below your average screen ({div_text(avg, short=True)}). "
                        f"Reroll if you can." if advice == "reroll" else
                        f"At or above your average screen ({div_text(avg, short=True)}). "
                        f"Buy before rerolling.")
                tk.Label(self.sub, text=text, bg=BG, fg=AMBER if advice == "reroll" else GOOD,
                         font=font(9), anchor="w", justify="left",
                         wraplength=self.wrap).pack(fill="x", pady=(self.px(4), 0))
            line = tk.Frame(self.sub, bg=BG)
            line.pack(fill="x", pady=(self.px(6), 0))
            tk.Label(line, text=f"Map {rt.map}, screen {rt.session['screens']}.", bg=BG, fg=DIM,
                     font=font(9)).pack(side="left")
            if self.prices.error:
                note, color = "No prices", BAD
            elif self.prices.data:
                note, color = f"Prices {int(self.prices.age(now) // 60)} min old", FAINT
            else:
                note, color = "Loading prices", FAINT
            tk.Label(line, text=note, bg=BG, fg=color, font=font(8)).pack(side="right")

        if not self.cfg["expanded"]:
            if self.rebuild("more", ("rt-compact",)):
                clear(self.more)
            return
        record = rt.chase_record()
        sig = ("rt-more", tuple(rt.session.items()), tuple(record), rt.stats["screens"],
               round(rt.hours(), 1))
        if not self.rebuild("more", sig):
            return
        clear(self.more)
        self.section_title(self.more, "This session", f"{rt.session['maps']} maps")
        for label, value in (("Favour screens (with rerolls)", f"{rt.session['screens']:,}"),
                             ("Favours copied", f"{rt.session['items']:,}"),
                             ("Best favour seen", div_text(rt.session["best"] or None)),
                             ("Active time", f"{rt.session.get('seconds', 0) / 3600:.1f} h"),
                             ("Screens per hour",
                              f"{rt.session_rates()[0]:.0f}" if rt.session_rates() else "-"),
                             ("Best BUY offered per hour",
                              div_text(rt.session_rates()[1]) if rt.session_rates() else "-"),
                             ("Your average screen (all time)",
                              div_text(rt.average_best()) if rt.average_best() else "after 5 screens")):
            self.kv_row(self.more, label, value)
        self.section_title(self.more, "Chase items seen", "All time")
        for name, count in record:
            self.kv_row(self.more, name, rt.chase_eta(count),
                        GRADE_COLORS["S"] if count else TEXT)
            odds = rt.chase_odds(name, count)
            if odds:
                tk.Label(self.more, text="  " + odds, bg=BG, fg=FAINT, font=font(8), anchor="w",
                         justify="left", wraplength=self.wrap).pack(fill="x")
        tk.Label(self.more, text=f"{rt.stats['items']:,} favours logged to data/ritual_log.csv.",
                 bg=BG, fg=FAINT, font=font(8), anchor="w").pack(fill="x", pady=(self.px(4), 0))

    def kv_row(self, parent, label, value, color=TEXT):
        row = tk.Frame(parent, bg=BG)
        row.pack(fill="x", pady=self.px(1))
        tk.Label(row, text=label, bg=BG, fg=TEXT, font=font(9)).pack(side="left")
        tk.Label(row, text=value, bg=BG, fg=color, font=font(9)).pack(side="right")

    # ------------------------------------------------------------ logbook view

    def draw_logbook(self, now):
        lb = self.lb
        keys = self.cfg["hotkeys"]
        last = lb.last
        if lb.error and not last:
            self.hero_message(("err", lb.error), "?", BAD, lb.error,
                              f"Hover or move a logbook so Island Rumours shows, "
                              f"then {hotkey_label(keys['lb_read'])}.")
        elif not last:
            self.hero_message(("idle", lb.auto), "\u2022", FAINT, "No logbook read yet",
                              f"Hover a logbook and press {hotkey_label(keys['lb_read'])}, "
                              f"or {hotkey_label(keys['lb_auto'])} to read automatically "
                              f"while you move books around.")
        else:
            expanded = self.cfg["expanded"]
            sig = ("book", last["status"], expanded,
                   tuple((l["name"], l["grade"], l["raw"]) for l in last["lines"]))
            if self.rebuild("hero", sig):
                clear(self.hero)
                seen = last["status"] == "seen"
                badge(self.hero, lb.best_grade(), big=True, dim=seen).pack(
                    side="left", padx=self.px(10), pady=self.px(10), anchor="n")
                col = tk.Frame(self.hero, bg=PANEL)
                col.pack(side="left", fill="x", expand=True, pady=self.px(8), padx=(0, self.px(8)))
                for line in last["lines"]:
                    row = tk.Frame(col, bg=PANEL)
                    row.pack(fill="x", pady=self.px(1))
                    badge(row, line["grade"], dim=seen).pack(side="left", anchor="n",
                                                             pady=self.px(2))
                    text = tk.Frame(row, bg=PANEL)
                    text.pack(side="left", fill="x", padx=(self.px(6), 0))
                    tk.Label(text, text=line["name"], bg=PANEL, fg=DIM if seen else TEXT,
                             font=font(10), anchor="w").pack(side="left")
                    tk.Label(text, text=" " + line["island"], bg=PANEL, fg=FAINT if seen else DIM,
                             font=font(9), anchor="w").pack(side="left")
                    if expanded and line["raw"]:
                        tk.Label(col, text=f'      read as "{line["raw"]}"', bg=PANEL, fg=FAINT,
                                 font=font(8), anchor="w").pack(fill="x")
                if last["logbook"] and expanded:
                    tk.Label(col, text=last["logbook"], bg=PANEL, fg=FAINT, font=font(8),
                             anchor="w").pack(fill="x", pady=(self.px(3), 0))

        books = len(lb.seen_sets)
        counts = {}
        for r in lb.tally():
            counts[r["grade"]] = counts.get(r["grade"], 0) + 1
        sig = ("lbsub", lb.section, books, lb.auto, lb.error if last else None,
               counts.get("S", 0), counts.get("A", 0))
        if self.rebuild("sub", sig):
            clear(self.sub)
            row = tk.Frame(self.sub, bg=BG)
            row.pack(fill="x", pady=(self.px(6), 0))
            tk.Label(row, text=f"Section {lb.section}, {books} book{'s' if books != 1 else ''}.",
                     bg=BG, fg=DIM, font=font(9)).pack(side="left")
            tk.Label(row, text=" Auto on" if lb.auto else " Auto off", bg=BG,
                     fg=GOOD if lb.auto else FAINT, font=font(9)).pack(side="left")
            for grade in ("A", "S"):           # packed right to left: S then A
                n = counts.get(grade, 0)
                tk.Label(row, text=f"{n} {grade}", bg=GRADE_COLORS[grade] if n else BG,
                         fg="#141210" if n else FAINT, font=font(8, "bold"),
                         padx=self.px(4)).pack(side="right", padx=(self.px(3), 0))
            if last and lb.error:
                tk.Label(self.sub, text=lb.error, bg=BG, fg=BAD, font=font(8), anchor="w",
                         justify="left", wraplength=self.wrap).pack(fill="x")

        if not self.cfg["expanded"]:
            if self.rebuild("more", ("lb-compact",)):
                clear(self.more)
            return
        tally = lb.tally()
        if not self.rebuild("more", ("lb-more", lb.section, tuple(r["name"] for r in tally),
                                     len(lb.seen_sets))):
            return
        clear(self.more)
        self.section_title(self.more, f"Section {lb.section}, best first")
        if not tally:
            tk.Label(self.more, text="Nothing yet.", bg=BG, fg=FAINT, font=font(9),
                     anchor="w").pack(fill="x", pady=self.px(2))
        for r in tally:
            row = tk.Frame(self.more, bg=BG)
            row.pack(fill="x", pady=self.px(1))
            badge(row, r["grade"]).pack(side="left")
            tk.Label(row, text=r["name"], bg=BG, fg=TEXT, font=font(9)).pack(
                side="left", padx=(self.px(6), 0))
            tk.Label(row, text=" " + r["island"], bg=BG, fg=FAINT, font=font(8)).pack(side="left")
        hist = lb.history()
        if hist["books"]:
            self.section_title(self.more, "All time", f"{hist['books']:,} books")
            self.kv_row(self.more, "Books with an S island",
                        f"{hist['s'] / hist['books'] * 100:.0f}%")
            self.kv_row(self.more, "Books with an A island or better",
                        f"{hist['a_or_better'] / hist['books'] * 100:.0f}%")

    # ------------------------------------------------------------ settings

    def open_settings(self):
        if self.settings_win and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return
        Settings(self)

    def run(self):
        self.root.mainloop()
        self.stop_hotkeys()


class Settings:
    """Changes apply and save as soon as you make them."""

    def __init__(self, app):
        self.app = app
        cfg = app.cfg
        w = self.win = tk.Toplevel(app.root)
        app.settings_win = w
        w.title("Settings")
        set_icon(w)
        w.configure(bg=BG)
        w.attributes("-topmost", True)
        w.resizable(False, False)
        w.protocol("WM_DELETE_WINDOW", self.close)
        px = app.px
        self.msg = None
        self.listener = None
        self.closing = False
        # A canvas lets the page scroll when it is taller than the screen.
        self.canvas = tk.Canvas(w, bg=BG, highlightthickness=0, bd=0)
        self.scroll = tk.Scrollbar(w, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        body = tk.Frame(self.canvas, bg=BG, padx=px(14), pady=px(10))
        self.canvas.create_window((0, 0), window=body, anchor="nw")
        self.body = body

        self.group("General")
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
                 bg=BG, fg=FAINT, font=font(8), justify="left", anchor="w",
                 wraplength=px(380)).pack(fill="x", pady=(0, px(4)))
        self.key_buttons = {}
        for action, label in HOTKEY_LABELS.items():
            row = tk.Frame(body, bg=BG)
            row.pack(fill="x", pady=px(1))
            tk.Label(row, text=label, bg=BG, fg=TEXT, font=font(9)).pack(side="left")
            b = tk.Label(row, text=hotkey_label(cfg["hotkeys"][action]), bg="#221f1b", fg=TEXT,
                         font=(MONO, 9), width=12, cursor="hand2",
                         highlightthickness=1, highlightbackground=LINE)
            b.pack(side="right")
            b.bind("<Button-1>", lambda e, a=action: self.rebind(a))
            self.key_buttons[action] = b

        self.group("Files")
        row = tk.Frame(body, bg=BG)
        row.pack(fill="x", pady=px(2))
        self.button(row, "Open data folder", lambda: open_path(DATA_DIR))
        self.button(row, "Edit grades", lambda: open_path(RUMOURS_PATH))
        self.button(row, "Reset position", self.reset_position)
        self.button(row, "Quit app", self.app.quit)
        tk.Label(body, text=GRADE_SOURCE + " Your changes in rumours.json override them.",
                 bg=BG, fg=FAINT, font=font(8), justify="left", anchor="w",
                 wraplength=px(380)).pack(fill="x", pady=(px(6), 0))

        self.group("Updates")
        row = tk.Frame(body, bg=BG)
        row.pack(fill="x", pady=px(2))
        self.update_lbl = tk.Label(row, text=self.update_text(), bg=BG, fg=TEXT, font=font(9),
                                   anchor="w", justify="left", wraplength=px(200))
        self.update_lbl.pack(side="left")
        self.update_btns = tk.Frame(row, bg=BG)
        self.update_btns.pack(side="right")
        self.draw_update_buttons()
        self.toggle("Check for updates (at startup and every 6 hours)", "check_updates")
        self.toggle("Install updates automatically", "auto_update")

        self.msg = tk.Label(body, text="", bg=BG, fg=AMBER, font=font(9), anchor="w",
                            justify="left", wraplength=px(380))
        self.msg.pack(fill="x", pady=(px(8), 0))
        tk.Label(body, text=f"Version {__version__}. Read-only: it never sends input to the game. "
                            "Not affiliated with Grinding Gear Games.",
                 bg=BG, fg=FAINT, font=font(8), justify="left", anchor="w",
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
        tk.Label(self.body, text=title.upper(), bg=BG, fg=GOLD, font=font(8, "bold"),
                 anchor="w").pack(fill="x", pady=(self.app.px(10), self.app.px(3)))

    def say(self, text, color=AMBER):
        if self.msg:
            self.msg.config(text=text, fg=color)

    def number(self, label, key, kind, lo, hi, after=None):
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", pady=self.app.px(1))
        tk.Label(row, text=label, bg=BG, fg=TEXT, font=font(9)).pack(side="left")
        var = tk.StringVar(value=str(self.app.cfg[key]))
        e = tk.Entry(row, textvariable=var, width=8, bg="#0f0e0d", fg=TEXT,
                     insertbackground=TEXT, relief="flat", font=(MONO, 9),
                     highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD)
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
                self.say("Saved.", GOOD)
        e.bind("<Return>", apply)
        e.bind("<FocusOut>", apply)

    def text_field(self, label, key, after=None):
        row = tk.Frame(self.body, bg=BG)
        row.pack(fill="x", pady=self.app.px(1))
        tk.Label(row, text=label, bg=BG, fg=TEXT, font=font(9)).pack(side="left")
        var = tk.StringVar(value=str(self.app.cfg.get(key) or ""))
        e = tk.Entry(row, textvariable=var, width=16, bg="#0f0e0d", fg=TEXT,
                     insertbackground=TEXT, relief="flat", font=(MONO, 9),
                     highlightthickness=1, highlightbackground=LINE, highlightcolor=GOLD)
        e.pack(side="right")

        def apply(_e=None):
            val = var.get().strip()
            if val != (self.app.cfg.get(key) or ""):
                self.app.cfg[key] = val
                self.app.save()
                if after:
                    after()
                self.say("Saved.", GOOD)
        e.bind("<Return>", apply)
        e.bind("<FocusOut>", apply)

    def toggle(self, label, key, after=None):
        var = tk.BooleanVar(value=bool(self.app.cfg[key]))

        def apply():
            self.app.cfg[key] = bool(var.get())
            self.app.save()
            if after:
                after()
            self.say("Saved.", GOOD)
        tk.Checkbutton(self.body, text=label, variable=var, command=apply, bg=BG, fg=TEXT,
                       selectcolor="#0f0e0d", activebackground=BG, activeforeground=TEXT,
                       font=font(9), anchor="w", highlightthickness=0, bd=0).pack(fill="x")

    def button(self, parent, text, cmd):
        b = tk.Label(parent, text=text, bg="#221f1b", fg=TEXT, font=font(9),
                     padx=self.app.px(8), pady=self.app.px(3), cursor="hand2",
                     highlightthickness=1, highlightbackground=LINE)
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
        from . import updater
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
        from . import updater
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
        btn.config(text="press a key", fg=GOLD)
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
                        self.say(f"{HOTKEY_LABELS[action]} is now {hotkey_label(new)}.", GOOD)
                if self.win.winfo_exists():
                    btn.config(text=hotkey_label(hk[action]), fg=TEXT)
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


def div_text(value, short=False):
    if value is None:
        return "no price"
    if value < 0.1:
        return "<0.1 div"
    text = f"{value:,.0f}" if value >= 100 else f"{value:.1f}"
    return f"{text} div" if short else f"About {text} Divine"


def set_icon(window):
    try:
        from .core import APP_DIR
        if is_windows() and (APP_DIR / "icon.ico").exists():
            window.iconbitmap(str(APP_DIR / "icon.ico"))
    except tk.TclError:
        pass


def open_path(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() and path.suffix == ".json":
        path.write_text("{}", encoding="utf-8")
    try:
        if is_windows():
            os.startfile(str(path))
        else:
            subprocess.Popen(["xdg-open", str(path)])
    except Exception:
        pass
