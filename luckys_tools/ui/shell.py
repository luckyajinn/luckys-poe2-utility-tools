"""App: the single overlay window and everything that drives it.

Owns hotkeys, read workers, the event queue, the 200 ms tick loop, updates,
the price check and the welcome note. The window is one borderless Tk root
holding the dock and, when open, the flyout beside it; the window grows and
shrinks with its content. Nothing here sends input to the game.
"""

import queue
import threading
import time
import tkinter as tk
from collections import deque

from .. import __version__
from ..core import (DATA_DIR, DEBUG_HOTKEY, TOOL_KEYS, capture, mask_rects, tool_on, clipboard_seq, cursor_pos, hotkey_label, is_windows,
                    ocr_boxes, resolve_hotkey, save_config)
from ..exchange import ExchangeState, RateHistory, parse_exchange, region_from_boxes
from ..breach import BreachState
from ..logbook import LogbookState, parse_panel
from ..ritual import Prices, RitualState, cost_from_boxes, parse_item_text
from ..stash import Holdings
from ..trades import TradeBook
from . import theme
from .dock import Dock
from .flyout import Flyout
from .theme import P
from .views import BreachView, ExchangeView, LogbookView, PriceView, RitualView
from .widgets import div_text, set_icon

TOOLS = ("cx", "lb", "br", "rt")
AUTO_READS = ("lb_auto_read", "br_read")      # repeat on their own; never queued


def exclude_from_capture(window, on=True):
    """Windows 10 2004+: leave this window out of screenshots (ours included), so
    the overlay never covers or adds text to what the OCR reads."""
    if not is_windows():
        return
    try:
        import ctypes
        user32 = ctypes.windll.user32
        window.update_idletasks()
        hwnd = user32.GetParent(window.winfo_id()) or window.winfo_id()
        WDA_NONE, WDA_EXCLUDEFROMCAPTURE = 0x0, 0x11
        user32.SetWindowDisplayAffinity(hwnd, WDA_EXCLUDEFROMCAPTURE if on else WDA_NONE)
    except Exception:
        pass


def save_debug(name, img, boxes, result):
    """Keep the last manual read (half-size image and OCR text) in data/debug."""
    try:
        from PIL import Image
        folder = DATA_DIR / "debug"
        folder.mkdir(parents=True, exist_ok=True)
        im = Image.fromarray(img)
        im.thumbnail((im.width // 2, im.height // 2))
        im.save(folder / f"{name}_last.jpg", quality=80)
        lines = [time.strftime("%Y-%m-%d %H:%M:%S"), result, ""]
        lines += [f"{int(b['xc'])},{int(b['yc'])}  {b['text']}" for b in boxes]
        (folder / f"{name}_last.txt").write_text("\n".join(lines), encoding="utf-8")
    except Exception:
        pass


class App:
    def __init__(self, cfg, rumours, demo=False):
        self.cfg = cfg
        self.demo = demo
        self.cx = ExchangeState(cfg, None if demo else RateHistory())
        self.lb = LogbookState(cfg, rumours)
        self.br = BreachState(cfg, None if not demo else __import__("pathlib").Path(
            __import__("tempfile").mkdtemp(prefix="luckys_demo_")) / "breach.json")
        self.last_breach = 0.0
        self.lean_loaded = False
        self.prices = Prices(cfg)
        self.rt = RitualState(cfg, self.prices)
        if demo:
            import tempfile
            from pathlib import Path
            tmp = Path(tempfile.mkdtemp(prefix="luckys_demo_"))
            self.book = TradeBook(tmp / "trades.csv", tmp / "trades_state.json")
            self.hold = Holdings(tmp / "holdings.json")
        else:
            self.book = TradeBook()
            self.hold = Holdings()
        from ..debuginfo import DebugLog
        self.debug = DebugLog()       # what the last read of each kind saw (Ctrl+F5)
        self.debug_win = None
        self.icon_lib = None          # stash.IconLibrary, loaded on first F10 or F11
        self.icon_lock = threading.Lock()
        self.last_clip_poll = 0.0
        self.clip_seq = None
        self.pc_clip = None
        self.last_price_try = 0.0
        self.events = queue.Queue()
        self.busy = None              # "cx" or "lb" while a read runs
        self.busy_action = None
        self.installing = False       # one update install at a time
        self.settings_obj = None
        self.closed = False
        self.jobs = deque()           # reads waiting their turn: (action, image or None)
        self.last_auto = 0.0
        self.view = "cx"              # last tool used: shared keys act on it
        self.active = "cx"            # what the flyout shows (a tool, or "pc")
        self.fly_open = False
        self.fold_at = 0.0
        self.hold_open = False        # demo: never fold
        self.flipped = False          # flyout drawn left of the dock (dock near the right edge)
        self.flash_until = 0.0
        self.flash_view = None
        self.alert_until = 0.0
        self.alert_view = None
        self.hotkeys = None
        self.rebinding = False
        self.settings_win = None
        self.own_rects = []           # this app's windows on screen, left out of reads
        self.sig = {}                 # last drawn structure per flyout area
        self.live = []                # callables that refresh time-based widgets
        self.loops = []
        self.banner_text, self.banner_tone, self.banner_until = "", "text", 0.0
        self.update = None            # newer release, if one was found
        self.updated_version = None   # installed in the background, needs a restart
        self._drag = None
        self.drag_moved = False

        self.views = {"cx": ExchangeView(self), "lb": LogbookView(self), "br": BreachView(self),
                      "rt": RitualView(self), "pc": PriceView(self)}
        self.price = self.views["pc"]
        if not tool_on(cfg, self.view):    # start on a tool that is turned on
            self.view = self.active = self.first_tool()

        self.root = tk.Tk()
        self.root.title("Lucky's POE2 Utility Tools")
        set_icon(self.root)
        self.root.report_callback_exception = self.report_error
        self.scale = max(1.0, self.root.winfo_fpixels("1i") / 96.0)
        theme.set_theme(cfg.get("theme", "night"))
        self.apply_window_settings()
        self.root.overrideredirect(True)
        self.hidden = False
        self.build_ui()
        self.place()
        self.root.after(50, self.no_activate)
        if cfg.get("start_hidden") and not demo:
            self.root.after(60, self.hide)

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
        from .tray import Tray
        self.tray = Tray(self)
        self.root.after(100, self.tick)

    # ------------------------------------------------------------ building

    def window_bg(self):
        return theme.TRANSPARENT if is_windows() else "#000000"   # outside dock and flyout

    def build_ui(self):
        bg = self.window_bg()
        self.root.configure(bg=bg)
        self.outer = tk.Frame(self.root, bg=bg)
        self.outer.pack(fill="both", expand=True)
        self.dock = Dock(self, self.outer)
        self.flyout = Flyout(self, self.outer)
        self.dock.frame.pack(side="left", anchor="n")
        self.dock_w = self.dock.width
        self.gap = self.px(2)
        self.fly_w = self.flyout.width + 2 + self.gap

    def apply_theme(self, name):
        """Switch palettes and rebuild the window (and Settings, if open)."""
        self.cfg["theme"] = theme.set_theme(name)
        self.save()
        reopen = bool(self.settings_win and self.settings_win.winfo_exists())
        if reopen:
            obj = getattr(self, "settings_obj", None)
            if obj:
                obj.cancel_rebind()
            self.settings_win.destroy()
            self.settings_win = None
        self.outer.destroy()
        self.sig.clear()
        self.live = []
        self.build_ui()
        self.place()
        self.draw(time.time())
        if reopen:
            self.root.after(20, self.open_settings)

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
        {"cx": self.cx, "lb": self.lb, "br": self.br, "rt": self.rt}.get(
            self.view, self.cx).error = msg

    def apply_window_settings(self):
        self.root.attributes("-topmost", bool(self.cfg["always_on_top"]))
        try:
            self.root.attributes("-alpha", float(self.cfg["opacity"]))
        except tk.TclError:
            pass
        if is_windows():
            try:
                self.root.attributes("-transparentcolor", theme.TRANSPARENT)
            except tk.TclError:
                pass

    def is_flashing(self, key, now):
        return (key == self.flash_view and now < self.flash_until) or \
            (key == self.alert_view and now < self.alert_until and int(now * 5) % 2 == 0)

    def flash(self, key, now, seconds=0.3):
        self.flash_view, self.flash_until = key, now + seconds
        self.touch(key, now)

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
        exclude_from_capture(self.root, bool(self.cfg.get("hide_from_capture", False)))

    def hide(self):
        self.root.withdraw()
        self.hidden = True

    def unhide(self):
        if self.hidden:
            self.root.deiconify()
            self.place()
            self.apply_window_settings()
            self.no_activate()
            self.hidden = False

    def toggle_window(self):
        if self.hidden:
            self.unhide()
        else:
            self.hide()

    # ------------------------------------------------------------ dock and flyout

    def screen_right(self, x, y):
        """Right edge of the work area of the monitor the dock is on."""
        if is_windows():
            try:
                import ctypes
                from ctypes import wintypes

                class MONITORINFO(ctypes.Structure):
                    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", wintypes.RECT),
                                ("rcWork", wintypes.RECT), ("dwFlags", wintypes.DWORD)]
                user32 = ctypes.windll.user32
                mon = user32.MonitorFromPoint(wintypes.POINT(x + 1, y + 1), 2)
                info = MONITORINFO()
                info.cbSize = ctypes.sizeof(info)
                if user32.GetMonitorInfoW(mon, ctypes.byref(info)):
                    return info.rcWork.right
            except Exception:
                pass
        return self.root.winfo_screenwidth()

    def place(self):
        """Put the dock at its saved spot, with the flyout on whichever side fits."""
        x, y = int(self.cfg["window_x"]), int(self.cfg["window_y"])
        flip = self.fly_open and x + self.dock_w + self.fly_w > self.screen_right(x, y)
        fly = self.flyout.frame
        if self.fly_open:
            if flip != self.flipped or not fly.winfo_manager():
                fly.pack_forget()
                if flip:
                    fly.pack(side="left", anchor="n", padx=(0, self.gap), before=self.dock.frame)
                else:
                    fly.pack(side="left", anchor="n", padx=(self.gap, 0))
        elif fly.winfo_manager():
            fly.pack_forget()
        self.flipped = flip
        self.root.geometry(f"+{x - self.fly_w if flip else x}+{y}")

    def fold_seconds(self):
        try:
            return max(0.0, float(self.cfg.get("flyout_fold_seconds", 8)))
        except (TypeError, ValueError):
            return 8.0

    def touch(self, key=None, now=None):
        """Restart the fold timer when the open flyout gets news."""
        if self.fly_open and (key is None or key == self.active):
            self.fold_at = (now or time.time()) + self.fold_seconds()

    def set_active(self, key):
        if key != self.active:
            self.active = key
            self.sig.clear()
            self.live = []

    def open_flyout(self, key=None):
        if key:
            self.set_active(key)
        was_open = self.fly_open
        self.fly_open = True
        self.touch()
        if not was_open:
            self.sig.clear()
            self.live = []
            self.place()

    def fold(self):
        if self.fly_open:
            self.fly_open = False
            self.live = []
            self.place()

    def tile_click(self, key):
        if self.fly_open and self.active == key:
            self.fold()
            return
        if key in TOOLS:
            self.show(key)
        self.open_flyout(key)

    def maybe_fold(self, now):
        if self.active == "pc" and not self.price.visible(now):
            self.set_active(self.view)
            self.fold()
        secs = self.fold_seconds()
        if not self.fly_open or self.hold_open or secs <= 0 or now < self.fold_at:
            return
        busy = (self.busy == self.active and self.busy_action not in AUTO_READS) \
            or any(action[:2] == self.active for action, _ in self.jobs)
        if busy or now < self.banner_until or self.pointer_inside() or self.price.armed(now):
            self.fold_at = now + 1.0         # look again in a second
            return
        self.fold()

    def pointer_inside(self):
        try:
            x, y = self.root.winfo_pointerxy()
            rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
            return rx <= x < rx + self.root.winfo_width() and ry <= y < ry + self.root.winfo_height()
        except tk.TclError:
            return False

    def notice_click(self):
        if self.whats_new and not (self.update or self.updated_version):
            import webbrowser
            from ..updater import REPO
            webbrowser.open(f"https://github.com/{REPO}/blob/main/CHANGELOG.md")
            self.whats_new = False
            return
        if self.updated_version:
            self.restart_app()
        elif self.update:
            self.open_settings()

    footer_click = notice_click

    # ------------------------------------------------------------ window moves

    def drag_start(self, e):
        self._drag = (e.x_root - self.root.winfo_x(), e.y_root - self.root.winfo_y(),
                      e.x_root, e.y_root)
        self.drag_moved = False

    def drag_move(self, e):
        if not self._drag:
            return
        dx, dy, sx, sy = self._drag
        if not self.drag_moved and abs(e.x_root - sx) + abs(e.y_root - sy) < self.px(4):
            return                        # a click, not a drag (yet)
        self.drag_moved = True
        self.root.geometry(f"+{e.x_root - dx}+{e.y_root - dy}")

    def drag_end(self, _e=None):
        """Saves the new spot. Returns True if the window moved (so it was no click)."""
        self._drag = None
        if not self.drag_moved:
            return False
        self.drag_moved = False
        self.cfg["window_x"] = self.root.winfo_x() + (self.fly_w if self.flipped else 0)
        self.cfg["window_y"] = self.root.winfo_y()
        self.save()
        self.place()
        return True

    def show(self, view):
        """Make a tool the current one (shared keys act on it)."""
        self.view = view
        self.set_active(view)

    def toggle_expand(self):
        self.cfg["expanded"] = not self.cfg["expanded"]
        self.sig.clear()
        self.live = []
        self.touch()
        self.save()

    def save(self):
        if not self.demo:
            try:
                save_config(self.cfg)
            except OSError as exc:       # file locked or read-only: keep going
                self.set_error(f"Could not save settings: {exc}")

    def confirm_update(self):
        from .. import updater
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
        self.tray.stop()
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
        from ..core import KeyMatcher, pynput_key_name
        matcher = KeyMatcher(self.live_hotkeys().values(), self.on_key,
                             lambda: self.events.put("debug"))

        def press(key):
            matcher.press(pynput_key_name(key, keyboard))

        def release(key):
            matcher.release(pynput_key_name(key, keyboard))
        try:
            self.hotkeys = keyboard.Listener(on_press=press, on_release=release)
            self.hotkeys.daemon = True
            self.hotkeys.start()
        except Exception as exc:
            self.cx.error = f"Hotkey setup failed: {exc}"

    def on_key(self, key):
        """Runs on the hotkey thread. A logbook read grabs the screen right away,
        so you can move the book while the previous read is still processing."""
        action = resolve_hotkey(self.live_hotkeys(), key, self.view)
        if not action or self.rebinding:
            return
        if not self.key_allowed(action):
            if not self.hidden:
                self.events.put(("key_blocked", action))
            return
        if action != "lb_read":
            self.events.put(action)
            return

        def grab():
            try:
                img = self.grab(int(self.cfg["monitor"]))[0]
            except Exception as exc:
                img = exc
            self.events.put(("shot", action, img))
        threading.Thread(target=grab, daemon=True).start()

    def grab(self, monitor, region=None):
        """A screenshot with this app's own windows blacked out, so a read never
        sees the overlay's text (its Breach total, its rates) even when the
        overlay is not hidden from screenshots. Safe from any thread: the window
        places come from own_rects, refreshed on the main thread."""
        img, area = capture(monitor, region)
        if self.cfg.get("hide_from_capture") and is_windows():
            return img, area       # Windows already leaves the window out of captures
        return mask_rects(img, area, list(self.own_rects)), area

    def update_own_rects(self):
        """Where this app's windows are on screen (main thread only)."""
        rects = []
        wins = [self.root] + [w for w in self.root.winfo_children()
                              if isinstance(w, tk.Toplevel)]
        for w in wins:
            try:
                if w.winfo_exists() and w.winfo_viewable():
                    rects.append((w.winfo_rootx(), w.winfo_rooty(),
                                  w.winfo_width(), w.winfo_height()))
            except tk.TclError:
                pass
        self.own_rects = rects

    def key_allowed(self, action):
        """Keys act only while the window is on screen, and a tool's keys only
        while its tab is the selected one. Show/hide always works, and the
        price check (no tab of its own) works whenever the window is shown."""
        if action == "app_toggle":
            return True
        if self.hidden:
            return False
        if action == "pc_check":
            return True
        return action[:2] == self.view

    def live_hotkeys(self):
        """Binds in use: none for a tool turned off in Settings, Tools, and the
        Ritual keys only while the Ritual tool is shown."""
        hk = self.cfg["hotkeys"]
        return {a: k for a, k in hk.items() if tool_on(self.cfg, a[:2])
                and (self.cfg.get("show_ritual") or not a.startswith("rt_"))}

    def first_tool(self):
        return next((k for k in TOOL_KEYS if tool_on(self.cfg, k)), "cx")

    def tools_changed(self):
        """Settings, Tools changed: stop what a turned-off tool was doing, move
        off its tile, and rebuild the window and Settings with the new set."""
        if not tool_on(self.cfg, "lb") and self.lb.auto:
            self.lb.set_auto(False)
        if not tool_on(self.cfg, "br") and self.br.auto:
            self.br.set_auto(False)
        if not tool_on(self.cfg, self.view):
            self.show(self.first_tool())
        if self.active in TOOL_KEYS and not tool_on(self.cfg, self.active):
            self.set_active(self.view)
        self.sig.clear()
        self.live = []
        if not self.demo:
            self.start_hotkeys()
        if self.settings_win and self.settings_win.winfo_exists():
            self.root.after(10, self.reopen_settings)   # after the click that got here

    def reopen_settings(self, topic="Tools"):
        """Build Settings again (its topics follow the tools turned on)."""
        if not (self.settings_win and self.settings_win.winfo_exists()):
            return
        obj = getattr(self, "settings_obj", None)
        if obj:
            obj.cancel_rebind()
        self.settings_win.destroy()
        self.settings_win = None
        self.open_settings()
        obj = getattr(self, "settings_obj", None)
        if obj and topic in obj.rows:
            obj.open(topic)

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
        from .. import updater
        while True:
            try:
                release = updater.latest_release()
            except Exception:
                release = None         # offline or rate limited: try again later
            if updater.is_newer(release):
                if self.cfg.get("auto_update", True) and not self.installing:
                    self.installing = True       # Settings' Update now waits for this
                    try:
                        updater.install(release)
                        self.events.put(("updated", release["version"]))
                        return
                    except Exception as exc:
                        release = dict(release, error=str(exc))
                    finally:
                        self.installing = False
                self.events.put(("update", release))
                return
            time.sleep(6 * 3600)

    def check_updates_now(self):
        """Tray menu: check now and, if there is a newer version, install it."""
        from .. import updater
        if self.updated_version:
            self.say_banner(f"{self.updated_version} is installed. Restart to use it: "
                            f"click the notice, or Restart in the tray menu.", "go")
            return
        if self.installing:
            self.say_banner("An update is already being installed.", "wait")
            return
        self.unhide()
        self.open_flyout()
        self.say_banner("Checking for updates...", "dim")

        def work():
            msg, tone = "", "text"
            try:
                release = updater.latest_release()
                if not updater.is_newer(release):
                    msg, tone = f"Version {__version__}. You have the latest.", "go"
                elif self.installing:
                    msg, tone = "An update is already being installed.", "wait"
                else:
                    self.installing = True
                    try:
                        updater.install(release)
                    finally:
                        self.installing = False
                    self.events.put(("updated", release["version"]))
                    msg, tone = (f"Updated to {release['version']}. Click the notice or "
                                 f"Restart in the tray menu to use it."), "go"
            except Exception as exc:
                msg, tone = f"Update check failed: {exc}", "bad"
            def show():
                self.open_flyout()
                self.say_banner(msg, tone)
            self.events.put(("call", show))
            self.tray.notify(msg)
        threading.Thread(target=work, daemon=True).start()

    def restart_app(self):
        from .. import updater
        self.save()
        self.rt.finish_screen()
        self.rt.save_stats()
        self.tray.stop()
        updater.restart()
        self.closed = True
        self.root.destroy()

    def start_read(self, action, img=None):
        if self.busy:
            if action in AUTO_READS:
                return
            if img is None and any(a == action for a, _ in self.jobs):
                return                 # already waiting
            if len(self.jobs) < 10:
                self.jobs.append((action, img))
            return
        self.busy = action[:2] if action[:2] in ("cx", "br") else "lb"
        self.busy_action = action
        threading.Thread(target=self.worker, args=(action, img), daemon=True).start()

    def worker(self, action, img=None):
        started = time.time()
        try:
            if action == "cx_calibrate":
                img, area = self.grab(int(self.cfg["monitor"]))
                boxes = ocr_boxes(img)
                region = region_from_boxes(boxes, area["left"], area["top"])
                if not region:
                    save_debug("exchange", img, boxes, "recalibrate: window not found")
                    raise ValueError("Exchange window not found. Open it, then recalibrate.")
                self.events.put(("cx_region", region))
            elif action == "cx_read":
                self.events.put(("cx_pair",) + self.read_exchange())
            elif action == "cx_log":
                self.events.put(("cx_orders",) + self.read_orders())
            elif action == "cx_stash":
                self.events.put(("cx_stash", self.read_stash_tab()))
            elif action == "br_read":
                self.events.put(("br_found",) + self.read_breach())
            elif action == "br_tree":
                self.events.put(("br_tree", self.read_tree()))
            else:
                if isinstance(img, Exception):
                    raise img
                if img is None:
                    img, _ = self.grab(int(self.cfg["monitor"]))
                boxes = ocr_boxes(img)
                try:
                    panel = parse_panel(boxes)
                except ValueError as exc:
                    if action == "lb_read":
                        save_debug("logbook", img, boxes, f"no panel: {exc}")
                    raise
                if action == "lb_read":
                    save_debug("logbook", img, boxes, f"read: {panel['rumours']}")
                    from ..debuginfo import logbook_report
                    self.debug.add(logbook_report(panel, boxes=boxes))
                self.events.put(("lb_panel", panel, action == "lb_read"))
        except ValueError as exc:
            if action.startswith("br"):
                if action == "br_tree":
                    self.events.put(("br_error", str(exc)))
                return
            kind = "cx_error" if action.startswith("cx") else "lb_none"
            self.debug.failed(action, str(exc), started)
            self.events.put((kind, str(exc), action == "lb_read"))
        except Exception as exc:     # shown in the window, never crashes the app
            if action.startswith("br"):
                if action == "br_tree":                 # a tracking read just tries again
                    self.events.put(("br_error", f"Read failed: {exc}"))
                return
            kind = "cx_error" if action.startswith("cx") else "lb_none"
            self.debug.failed(action, f"Read failed: {exc}", started)
            self.events.put((kind, f"Read failed: {exc}", True))
        finally:
            self.events.put(("done",))

    def test_capture(self):
        """Settings, Files: save exactly what the readers see, then open it."""
        def work():
            from PIL import Image
            import mss
            img, area = self.grab(int(self.cfg["monitor"]))
            folder = DATA_DIR / "debug"
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / "capture_test.png"
            Image.fromarray(img).save(path)
            with mss.mss() as sct:
                mons = sct.monitors
            info = [f"monitor setting: {self.cfg['monitor']}", f"captured area: {area}",
                    f"image size: {img.shape[1]} x {img.shape[0]}",
                    f"mean brightness: {float(img.mean()):.1f} (near 0 means a black capture)",
                    "monitors seen (0 is all of them together):"]
            info += [f"  {i}: {m}" for i, m in enumerate(mons)]
            (folder / "capture_test.txt").write_text("\n".join(info), encoding="utf-8")
            return path

        def run():
            try:
                path = work()
                from .widgets import open_path
                self.events.put(("call", lambda: open_path(path)))
            except Exception as exc:
                self.events.put(("call", lambda exc=exc: self.set_error(f"Capture test failed: {exc}")))
        threading.Thread(target=run, daemon=True).start()

    def icons(self):
        """The icon library for names in order cards and stash tabs.

        Icons come from poe.ninja once (about 700 small pictures) and are
        refreshed weekly in the background.
        """
        from .. import stash
        from ..ritual import current_league
        with self.icon_lock:
            age = stash.icons_age()
            if age is None or (self.icon_lib is None and age > 7 * 86400):
                if age is None:
                    self.events.put(("call", lambda: self.say_banner(
                        "Downloading item icons from poe.ninja (first time only, about a "
                        "minute)...", "dim", 90)))
                league = self.cfg.get("league") or (self.prices.data or {}).get("league") \
                    or current_league()
                try:
                    stash.fetch_icons(league, stash.http_get)
                except Exception:
                    if age is None:
                        raise
            elif not stash.extras_current():
                try:                       # league items poe.ninja does not list
                    stash.fetch_extra(stash.http_get)
                    self.icon_lib = None
                except Exception:
                    pass
            if self.icon_lib is None:
                self.icon_lib = stash.IconLibrary()
            return self.icon_lib

    def read_orders(self):
        """F10: filled order cards and the inventory gold, from the whole screen."""
        from ..core import read_number
        from ..trades import parse_gold, parse_orders
        img, _area = self.grab(int(self.cfg["monitor"]))
        boxes = ocr_boxes(img)
        gold = parse_gold(boxes)
        marks = [b for b in boxes if "order" in b["text"].lower()]
        if not marks and gold is None:
            save_debug("orders", img, boxes, "no order cards found")
            raise ValueError("No exchange orders found. Open the Currency Exchange with "
                             "your orders showing, then press the key again.")
        try:
            lib = self.icons()
        except Exception:
            lib = None                 # names then come from the run or your reads
        rows, listed = parse_orders(boxes, img, read_number, lib)
        try:                           # the pair on screen also gives names
            pair = parse_exchange(boxes)
        except ValueError:
            pair = None
        save_debug("orders", img, boxes, f"filled {rows}, listed {listed}, gold {gold}")
        from ..debuginfo import orders_report
        self.debug.add(orders_report(rows, listed, gold, pair, img, boxes))
        return rows, listed, gold, pair

    def read_stash_tab(self):
        """F11: the open stash tab's currency, matched by icon."""
        from ..core import read_number
        from ..stash import read_stash
        img, _area = self.grab(int(self.cfg["monitor"]))
        lib = self.icons()
        boxes = ocr_boxes(img)
        res = read_stash(img, boxes, lib, read_number)
        from ..trades import parse_gold
        res["gold"] = parse_gold(boxes)        # inventory gold, when it is open too
        save_debug("stash", img, boxes, f"{res['items']}, unknown {res['unknown']}")
        from ..debuginfo import save_slots, stash_report
        self.debug.add(stash_report(res, img, boxes))
        save_slots(res, img, DATA_DIR / "debug" / "stash_slots")
        if not res["items"]:
            raise ValueError("No stash items found. Open a stash tab with currency in it, "
                             "then press the key again.")
        return res

    def read_breach(self):
        """One look at the area above the character for Hiveblood popups.
        Returns ([readings], [texts seen near them])."""
        from ..breach import area_box, hiveblood_boxes, parse_tree, read_popups
        from ..core import game_window, read_number_scored
        gw = game_window()
        if gw is not None and not (gw["front"] and gw["rect"]):
            return [], [], None            # the game is not in front: read nothing
        if gw:                             # the game window only, never the rest of the screen
            gx, gy, gw_, gh = gw["rect"]
            img, _area = self.grab(0, {"left": gx, "top": gy, "width": gw_, "height": gh})
        else:
            img, _area = self.grab(int(self.cfg["monitor"]))
        x0, y0, x1, y1 = area_box(img.shape[1], img.shape[0])
        part = img[y0:y1, x0:x1]
        boxes = ocr_boxes(part, lean=True)
        found = read_popups(part, boxes, lambda c: read_number_scored(c, lean=True))
        words = hiveblood_boxes(boxes)
        texts = [b["text"] for b in boxes if words and any(
            abs(b["yc"] - w["yc"]) < 2 * (w["y1"] - w["y0"]) for w in words)]
        return found, texts, parse_tree(boxes)

    def read_tree(self):
        """The Genesis Tree's Hiveblood balance, from the game window."""
        from ..breach import parse_tree
        from ..core import game_window
        gw = game_window()
        if gw and gw["rect"]:
            gx, gy, w, h = gw["rect"]
            img, _area = self.grab(0, {"left": gx, "top": gy, "width": w, "height": h})
        else:
            img, _area = self.grab(int(self.cfg["monitor"]))
        boxes = ocr_boxes(img)
        value = parse_tree(boxes)
        if value is None:
            save_debug("tree", img, boxes, "no Hiveblood balance found")
            raise ValueError("Genesis Tree not found. Open the tree so its Hiveblood total "
                             "shows, then press the key again.")
        return value

    def debug_breach(self, now):
        from ..debuginfo import breach_report
        self.debug.add(breach_report(self.br, now))

    def trade_plans(self, now):
        """[(plan, cycle)] for the suggested runs of the best few loops."""
        out = []
        for lp in self.loops[:4]:
            if lp["margin"] <= 0:
                continue
            for plan in self.cx.plans(lp, now):
                out.append((plan, [st["have"] for st in plan["steps"]]))
        return out

    def log_trades(self, now):
        from ..debuginfo import trades_report
        from ..trades import run_expected, run_result, short_name
        before = self.book.last_done
        plans = self.trade_plans(now)
        n = self.book.log(now, self.cx.edges, self.prices)
        self.views["cx"].tab = "trades"
        msg, tone = (f"Logged {n} trade{'s' if n != 1 else ''}.", "go") if n else \
            ("Nothing ticked, nothing logged.", "dim")
        done = self.book.last_done
        if n and done and done is not before:
            run = done[1]
            res, exp = run_result(run), run_expected(run)
            cur = short_name(run["cycle"][0])
            if res and res["profit"] is not None:
                msg += f" Run done: {res['profit']:+,.1f} {cur}" + \
                    (f", expected {exp:+,.1f}." if exp is not None else ".")
        elif n and not self.book.active():
            msg += (" Not part of a run yet. Finish the loop, or press Start run on the "
                    f"Runs tab first. {hotkey_label(DEBUG_HOTKEY)} shows why.")
        self.say_banner(msg, tone, 10)
        self.debug.add(trades_report(self.book, self.prices, plans, now))
        self.flash("cx", now)

    def read_exchange(self):
        region = self.cfg.get("region")
        img, area = self.grab(int(self.cfg["monitor"]), region)
        boxes = ocr_boxes(img)
        try:
            pair = parse_exchange(boxes)
        except ValueError as exc:
            if not region:
                save_debug("exchange", img, boxes, f"no read: {exc}")
                raise
            # The window moved or the region is off: try the whole screen.
            img, area = self.grab(int(self.cfg["monitor"]))
            boxes = ocr_boxes(img)
            try:
                pair = parse_exchange(boxes)
            except ValueError as exc2:
                save_debug("exchange", img, boxes, f"no read: {exc2}")
                raise
            region = None
        new_region = None if region else region_from_boxes(boxes, area["left"], area["top"])
        from ..debuginfo import exchange_report
        self.debug.add(exchange_report(pair, new_region or region, boxes))
        return pair, new_region

    # ------------------------------------------------------------ main loop

    def tick(self):
        """Runs every 200 ms. An error is logged and shown; the loop never stops."""
        if self.closed:
            return
        try:
            self.tick_once()
        except Exception:
            import sys
            self.report_error(*sys.exc_info())
        if not self.closed:
            try:
                self.root.after(200, self.tick)
            except tk.TclError:
                pass

    def tick_once(self):
        now = time.time()
        self.update_own_rects()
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

        if not self.br.auto and self.lean_loaded and not self.busy:
            from ..core import release_lean
            release_lean()                     # tracking is off: free its OCR engine
            self.lean_loaded = False
        if self.br.auto_expired(now):
            self.br.set_auto(False)
            self.br.error = "Tracking turned off after no Hiveblood for a while."
        if self.br.open and self.br.settle(now):      # popups that faded: count them
            self.touch("br", now)
            self.debug_breach(now)
        if self.br.auto and not self.busy and not self.demo and \
                now - self.last_breach >= float(self.cfg.get("breach_interval_seconds") or 0.5):
            self.last_breach = now
            from ..core import game_window
            gw = game_window()
            self.br.paused = gw is not None and not gw["front"]
            if not self.br.paused:             # only while the game is the window in front
                self.lean_loaded = True
                self.start_read("br_read")

        self.poll_price_check(now)
        self.poll_ritual(now)
        self.loops = self.cx.loops(now)
        if self.cx.new_alerts(self.loops):
            self.alert_until, self.alert_view = now + 1.6, "cx"
            if self.cfg["alert_sound"]:
                self.beep()
        self.maybe_fold(now)
        self.draw(now)

    def read_key_pressed(self, view):
        """A read key was pressed: show the window and, if wanted, the tool's flyout."""
        if view in TOOLS:
            self.show(view)
        if self.cfg.get("open_flyout_on_read", True):
            self.open_flyout(view)

    def handle(self, ev, now):
        if isinstance(ev, str):                       # a hotkey
            if self.rebinding:
                return
            if ev != "debug" and not self.key_allowed(ev):
                return
            if ev == "debug":
                self.toggle_debug()
                return
            if ev == "app_toggle":
                self.toggle_window()
                return
            if ev == "pc_check":
                self.read_key_pressed("pc")
                self.start_price_check(now)
                return
            self.read_key_pressed(ev[:2])
            if ev == "rt_screen":
                self.rt.new_screen(now)
                # an item copied before the key does not count
                self.clip_seq = clipboard_seq()
                try:
                    self.rt.last_clip = self.root.clipboard_get()
                except tk.TclError:
                    pass
                self.flash("rt", now)
            elif ev == "rt_map":
                self.rt.next_map(now)
                self.flash("rt", now)
            elif ev == "cx_clear":
                self.cx.clear()
            elif ev == "cx_log" and self.book.pending and now - self.book.pending_time < 300:
                self.log_trades(now)      # second press: log what is ticked
            elif ev == "lb_reset":
                self.lb.reset()
            elif ev == "lb_auto":
                self.lb.set_auto(not self.lb.auto)
                self.lb.error = None
            elif ev == "br_auto":
                self.br.set_auto(not self.br.auto, now)
                self.say_banner("Breach tracking on: Hiveblood popups are counted." if
                                self.br.auto else f"Breach tracking off. This run: "
                                f"{self.br.run_total:,} Hiveblood.", "go" if self.br.auto
                                else "dim", 5)
                self.flash("br", now)
                self.debug_breach(now)
            elif ev == "br_reset":
                self.br.reset(now)
                self.say_banner("New Breach session.", "dim", 4)
                self.debug_breach(now)
            else:
                self.start_read(ev)
            return
        kind = ev[0]
        if kind == "key_blocked":                     # a key for a tab that is not selected
            view = self.views.get(ev[1][:2])
            here = self.views.get(self.view)
            if view and here:
                key = hotkey_label(self.cfg["hotkeys"][ev[1]])
                self.say_banner(f"{key} is for {view.title}, and {here.title} is selected. "
                                f"Click the {view.short} tile to use it.", "dim", 5)
                self.open_flyout(self.view)
            return
        if kind == "call":                            # work handed over by a thread
            ev[1]()
            return
        if kind == "shot":                            # logbook read with its screenshot
            if not self.rebinding:
                self.read_key_pressed("lb")
                self.start_read(ev[1], ev[2])
            return
        if kind == "rt_cost":
            self.rt.set_cost(ev[1], ev[2])
            self.sig.pop("hero", None)
            self.sig.pop("more", None)
            return
        if kind == "updated":
            self.updated_version = ev[1]
            self.tray.refresh()
            idle = (not self.busy and self.cx.last is None and self.lb.last is None
                    and not self.cx.edges and not self.lb.auto and not self.rt.items
                    and not self.rt.armed(now))
            if idle and now - self.started < 60:
                self.restart_app()     # nothing in use yet: restart straight away
            return
        if kind == "update":
            self.update = ev[1]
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
            self.flash("cx", now)
        elif kind == "cx_orders":
            rows, listed, gold, pair = ev[1:]
            if pair:
                self.cx.add(pair, now)
            self.book.set_gold(gold, now)
            plans = self.trade_plans(now)
            new = self.book.found(rows, now, plans, edges=self.cx.edges)
            from ..debuginfo import trades_report
            self.debug.add(trades_report(self.book, self.prices, plans, now))
            self.cx.error = None
            if not new:
                waiting = f" {listed} still listed." if listed else ""
                self.say_banner(f"No new filled orders.{waiting}", "dim", 8)
            self.flash("cx", now)
        elif kind == "cx_stash":
            res = ev[1]
            self.book.set_gold(res.get("gold"), now)
            self.hold.add_tab(res["items"], now)
            if not self.hold.start and self.prices.data:
                self.hold.mark_start(self.prices, now)
            extra = []
            if res["unknown"]:
                extra.append(f"{res['unknown']} not known")
            if res["no_count"]:
                extra.append(f"{res['no_count']} without a count")
            gold = f" Gold {res['gold']:,}." if res.get("gold") is not None else ""
            self.say_banner(f"Read {len(res['items'])} kinds of currency"
                            + (f" ({', '.join(extra)})" if extra else "") + "." + gold
                            + (f" {hotkey_label(DEBUG_HOTKEY)} shows which." if extra else ""),
                            "go", 8)
            self.views["cx"].tab = "trades"
            self.flash("cx", now)
        elif kind == "br_error":
            self.say_banner(ev[1], "bad", 8)
            self.open_flyout("br")
        elif kind == "br_tree":
            self.br.set_tree(ev[1], now)
            self.say_banner(f"Genesis Tree: {ev[1]:,} Hiveblood. Pickups are added from now.",
                            "go", 6)
            self.flash("br", now)
            self.debug_breach(now)
        elif kind == "br_found":
            readings, texts, tree = ev[1], ev[2], ev[3]
            if tree is not None and (not self.br.tree or self.br.tree["value"] != tree):
                self.br.set_tree(tree, now)    # the tree was open while tracking
            if self.br.auto:
                counted = self.br.add(readings, now, texts)
                if counted:
                    self.touch("br", now)
                if counted or texts or readings:
                    self.debug_breach(now)
                if self.br.waiting():
                    self.last_breach = 0.0     # a popup is up: read it again right away
        elif kind == "cx_region":
            self.cfg["region"] = ev[1]
            self.save()
            self.cx.error = None
            self.flash("cx", now)
        elif kind == "cx_error":
            self.cx.error = ev[1]
            self.touch("cx", now)
        elif kind == "lb_panel":
            result = self.lb.handle(ev[1], ev[2], now)
            if result:
                self.show("lb")
                if self.cfg.get("open_flyout_on_read", True):
                    self.open_flyout("lb")
                self.flash("lb", now)
        elif kind == "lb_none":
            self.lb.no_panel(ev[1], ev[2])
            self.touch("lb", now)

    # ------------------------------------------------------------ ritual

    def poll_ritual(self, now):
        # prices: on first use, then hourly; retry a failure after 5 minutes
        wanted = self.view == "rt" or self.rt.armed(now) or \
            self.view == "cx" and bool(self.book.runs or self.book.loose or self.hold.tabs)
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
        self.read_key_pressed("rt")
        self.flash("rt", now)
        if item["tag"] == "CHASE":
            self.alert_until, self.alert_view = now + 3.0, "rt"
            self.beep()
        if self.cfg.get("ritual_read_cost", True) and not item.get("cost") and not self.demo:
            pos = cursor_pos()
            if pos:
                threading.Thread(target=self.read_cost, args=(item, pos), daemon=True).start()

    # ------------------------------------------------------------ banner and price check

    def say_banner(self, text, tone="text", seconds=20):
        """A note at the top of the flyout. tone is a palette key."""
        self.banner_text, self.banner_tone = text, tone
        self.banner_until = time.time() + seconds

    def welcome(self):
        hk = self.cfg["hotkeys"]
        k = lambda a: hotkey_label(hk[a])
        self.say_banner(f"Welcome. Each tile is one tool: click a tile to select it. Keys "
                        f"work only for the selected tool and while this window is shown; "
                        f"{k('app_toggle')} shows or hides it. {k('cx_read')} reads a Currency "
                        f"Exchange pair, {k('lb_read')} a logbook, {k('br_auto')} with Breach "
                        f"selected tracks Hiveblood. The gear opens Settings.", "accent", 90)
        self.open_flyout()

    def start_price_check(self, now):
        self.price.start(now, 30)
        self.clip_seq = clipboard_seq()
        try:
            self.pc_clip = self.root.clipboard_get()
        except tk.TclError:
            self.pc_clip = None
        if self.prices.stale(now) and not self.prices.busy and not self.demo:
            self.last_price_try = now
            self.prices.refresh_async()

    def poll_price_check(self, now):
        if not self.price.armed(now):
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
        self.price.stop()
        self.rt.last_clip = text              # the Ritual reader skips this copy
        name = info["name"] + (f" x{info['stack']}" if info["stack"] > 1 else "")
        if not self.prices.data:
            self.price.show(now, "loading", name, "Prices are still loading, try again "
                            "in a moment.", tone="wait", state="wait")
        else:
            value = self.prices.value(info["name"], info["stack"])
            if value is None:
                why = ("Rare items are not priced." if info["rarity"] == "Rare"
                       else "No poe.ninja price.")
                self.price.show(now, "no price", name, why, tone="dim", state="off")
            else:
                each = (f"{div_text(value / info['stack'], short=True)} each"
                        if info["stack"] > 1 else div_text(value))
                self.price.show(now, div_text(value, short=True), name, each,
                                tone="gS" if value >= 100 else "go")
        if self.active == "pc":
            self.touch("pc", now)
        self.flash("pc", now)

    def read_cost(self, item, pos):
        """OCR the tooltip around the mouse for a Tribute cost."""
        try:
            half = int(600 * self.scale)
            region = {"left": max(0, pos[0] - half), "top": max(0, pos[1] - half),
                      "width": 2 * half, "height": 2 * half}
            img, _ = self.grab(int(self.cfg["monitor"]), region)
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

    def draw(self, now):
        self.dock.draw(now)
        if self.fly_open:
            self.flyout.draw(now)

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

    # ------------------------------------------------------------ settings

    def toggle_debug(self):
        """Ctrl+F5: the debug window with what the last reads saw."""
        win = self.debug_win
        if win and win.alive():
            win.close()
            return
        from .debug import DebugWindow
        self.debug_win = DebugWindow(self)

    def open_settings(self):
        if self.settings_win and self.settings_win.winfo_exists():
            self.settings_win.lift()
            return
        from .settings import Settings
        Settings(self)

    def run(self):
        self.root.mainloop()
        self.stop_hotkeys()
