"""Shared pieces: paths, config, JSON files, screen capture and OCR."""

import ctypes
import json
import re
import sys
from pathlib import Path

APP_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = APP_DIR / "data"
CONFIG_PATH = DATA_DIR / "config.json"
RUMOURS_PATH = DATA_DIR / "rumours.json"
LOG_PATH = DATA_DIR / "rumours_log.csv"

# The two older tools, if they sit next to this folder.
OLD_CX_CONFIG = APP_DIR.parent / "poe2-cx-watch" / "config.json"
OLD_LB_DIR = APP_DIR.parent / "poe2-logbook-watch"

DEFAULT_CONFIG = {
    # general
    "monitor": 0,                # 0 = automatic: the game's monitor, else the main one
    "monitor_auto_migrated": False,
    "breach_key_moved": False,    # 1.6.0 used F12, which is also Steam's screenshot key
    "always_on_top": True,
    "opacity": 0.95,
    "expanded": False,
    "start_hidden": False,
    "tools": {"cx": True, "lb": True, "br": True},   # tools shown; the installer sets these
    "show_ritual": False,         # Ritual tool hidden while it is reworked (no setting for now)
    "hide_from_capture": False,  # True: keep the overlay out of all screenshots and recordings
    "capture_shown_moved": False,  # before 1.6.3 the overlay was hidden from screenshots
    "show_on_read": True,
    "theme": "night",            # "night" or "paper"
    "flyout_fold_seconds": 8,    # fold the flyout after this long; 0 keeps it open
    "open_flyout_on_read": True, # a read key opens that tool's flyout
    "window_x": 40,
    "window_y": 40,
    # exchange
    "max_age_seconds": 180,
    "alert_margin_pct": 2.0,
    "alert_sound": False,
    "max_loop_length": 4,
    "plan_start": "",            # start runs with this currency, e.g. "Divine"
    "plan_max_start": 1000,      # largest starting amount tried for run sizes
    "region": None,
    # logbook
    "auto_interval_seconds": 1.5,
    "auto_off_minutes": 5,
    # breach: Hiveblood popups
    "breach_interval_seconds": 0.5,
    "breach_off_minutes": 10,
    # ritual
    "league": "",                # empty: the current league from poe.ninja
    "buy_min_div": 1.0,          # favours worth at least this are marked BUY
    "chase_min_div": 100,        # favours worth at least this count as chase items
    "ritual_read_cost": True,    # read the Tribute cost from the tooltip with OCR
    # updates
    "check_updates": True,
    "seen_version": "",          # last version whose "what's new" was shown
    "auto_update": True,
    # hotkeys, pynput format: "<f8>", "<ctrl>+<alt>+r"
    "hotkeys": {
        "cx_read": "<f1>",
        "cx_clear": "<f2>",
        "cx_calibrate": "<f3>",
        "lb_read": "<f4>",
        "lb_auto": "<f5>",
        "lb_reset": "<f2>",      # shared with cx_clear: acts on the view on screen
        "app_toggle": "<f6>",
        "rt_screen": "<f7>",
        "rt_map": "<f8>",
        "pc_check": "<f9>",
        "cx_log": "<f10>",
        "cx_stash": "<f11>",
        "br_auto": "<f10>",      # shared with cx_log: acts on the view on screen
        "br_reset": "<f2>",      # shared: acts on the view on screen
        "br_tree": "<f11>",      # shared with cx_stash: acts on the view on screen
    },
}

HOTKEY_LABELS = {
    "cx_read": "Exchange: read pair",
    "cx_clear": "Exchange: clear rates",
    "cx_calibrate": "Exchange: recalibrate",
    "lb_read": "Logbook: read",
    "lb_auto": "Logbook: auto read on/off",
    "lb_reset": "Logbook: new section",
    "app_toggle": "Show or hide the window",
    "rt_screen": "Ritual: new favour screen",
    "rt_map": "Ritual: next map",
    "pc_check": "Price check the next Ctrl+C",
    "cx_log": "Exchange: log filled orders",
    "cx_stash": "Exchange: read a stash tab",
    "br_auto": "Breach: track Hiveblood on/off",
    "br_reset": "Breach: new session",
    "br_tree": "Breach: read Hiveblood on the Genesis Tree",
}


# ---------------------------------------------------------------- files

def load_json(path, default):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
    return default


def save_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)


def migrate_old_config():
    """Pull settings from PoE2 CX Watch and PoE2 Logbook Watch, if present."""
    cfg = {}
    old = load_json(OLD_CX_CONFIG, {})
    for k in ("max_age_seconds", "alert_margin_pct", "max_loop_length", "region"):
        if k in old:
            cfg[k] = old[k]
    old = load_json(OLD_LB_DIR / "config.json", {})
    for k in ("auto_interval_seconds", "monitor"):
        if k in old:
            cfg[k] = old[k]
    if not RUMOURS_PATH.exists() and (OLD_LB_DIR / "rumours.json").exists():
        save_json(RUMOURS_PATH, load_json(OLD_LB_DIR / "rumours.json", {}))
    return cfg


def load_config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))     # deep copy
    first_run = not CONFIG_PATH.exists()
    saved = migrate_old_config() if first_run else load_json(CONFIG_PATH, {})
    if not isinstance(saved, dict):
        saved = {}
    hotkeys = saved.pop("hotkeys", None)
    if not isinstance(hotkeys, dict):
        hotkeys = {}
    for k, v in saved.items():
        # keep a saved value only if it has the same kind as the default
        # (a hand edit like "monitor": null must not crash the app)
        if k in cfg and (cfg[k] is None or v is None and k == "region"
                         or isinstance(v, type(cfg[k]))
                         or isinstance(cfg[k], float) and isinstance(v, int)):
            cfg[k] = v
    cfg["hotkeys"].update({k: v for k, v in hotkeys.items()
                           if k in cfg["hotkeys"] and isinstance(v, str) and v
                           and not is_debug_hotkey(v)})
    tools = cfg.get("tools") if isinstance(cfg.get("tools"), dict) else {}
    cfg["tools"] = {k: bool(tools.get(k, True)) for k in TOOL_KEYS}
    try:                              # tools picked in Setup, applied once
        if INSTALL_TOOLS_PATH.exists():
            picked = tools_from_text(INSTALL_TOOLS_PATH.read_text(encoding="utf-8"))
            if picked:
                cfg["tools"] = picked
            INSTALL_TOOLS_PATH.unlink()
    except OSError:
        pass
    if not any(cfg["tools"].values()):
        cfg["tools"] = {k: True for k in TOOL_KEYS}
    if not cfg.get("capture_shown_moved"):
        cfg["hide_from_capture"] = False   # screenshots of the tool help report problems
        cfg["capture_shown_moved"] = True
    if not cfg.get("breach_key_moved"):
        if cfg["hotkeys"].get("br_auto", "").lower() == "<f12>":
            cfg["hotkeys"]["br_auto"] = "<f10>"
        cfg["breach_key_moved"] = True
    if not cfg.get("monitor_auto_migrated"):
        # 1 was the old default and meant "first monitor in the list", which is
        # not always Windows' main display. Move it to automatic once.
        if cfg.get("monitor") == 1:
            cfg["monitor"] = 0
        cfg["monitor_auto_migrated"] = True
    save_config(cfg)
    return cfg


TOOL_KEYS = ("cx", "lb", "br")
TOOL_NAMES = {"cx": "Exchange", "lb": "Expedition logbook", "br": "Breach"}
INSTALL_TOOLS_PATH = DATA_DIR / "install_tools.txt"    # written by Setup: the tools picked
TOOLS_SELECTED_PATH = DATA_DIR / "tools_selected.txt"  # read by Setup: ticks for a reinstall


def tools_from_text(text):
    """'cx,br' -> {'cx': True, 'lb': False, 'br': True}; None if no tool is named."""
    picked = {k for k in re.split(r"[\s,;]+", text.strip().lower()) if k in TOOL_KEYS}
    return {k: k in picked for k in TOOL_KEYS} if picked else None


def tool_on(cfg, key):
    """Is this tool turned on? Anything that is not one of the three tools is."""
    return key not in TOOL_KEYS or bool(cfg.get("tools", {}).get(key, True))


def save_config(cfg):
    save_json(CONFIG_PATH, cfg)
    try:                              # so a reinstall starts with the same tools ticked
        TOOLS_SELECTED_PATH.write_text(
            ",".join(k for k in TOOL_KEYS if tool_on(cfg, k)), encoding="utf-8")
    except OSError:
        pass


def hotkey_conflicts(hotkeys):
    """Return {key: [actions]} for keys bound twice within the same tool.

    Exchange and Logbook may share keys: a shared key acts on the view that
    is on screen.
    """
    seen = {}
    for action, key in hotkeys.items():
        seen.setdefault((action[:2], key.lower()), []).append(action)
    # The show/hide key works everywhere, so it may not share a key at all.
    for action, key in hotkeys.items():
        if action.startswith("app"):
            others = [a for a, k in hotkeys.items() if a != action and k.lower() == key.lower()]
            if others:
                seen.setdefault(("app", key.lower()), [action]).extend(others)
    out = {}
    for (_tool, key), actions in seen.items():
        if len(actions) > 1:
            out.setdefault(key, []).extend(actions)
    return out


# Opens the debug window. Fixed: it cannot be given to any action, and while it
# is pressed no other bind fires (F5 alone stays the Logbook auto read).
DEBUG_HOTKEY = "<ctrl>+<f5>"
MODIFIERS = ("alt", "cmd", "ctrl", "shift")


def split_hotkey(key):
    """'<ctrl>+<F5>' -> (frozenset({'ctrl'}), 'f5')."""
    parts = [p.strip().strip("<>").lower() for p in key.split("+") if p.strip()]
    mods = frozenset(p for p in parts if p in MODIFIERS)
    rest = [p for p in parts if p not in MODIFIERS]
    return mods, (rest[-1] if rest else "")


def is_debug_hotkey(key):
    return split_hotkey(key) == split_hotkey(DEBUG_HOTKEY)


class KeyMatcher:
    """Turns key presses into hotkeys.

    on_hotkey(bind) gets the bind string as saved in the config. The debug
    combo calls on_debug() and nothing else. Any other press runs the bind with
    exactly the held modifiers, or else the bind for the key alone, so F1 still
    works while Shift is held.
    """

    def __init__(self, binds, on_hotkey, on_debug):
        self.binds = {}
        for b in binds:
            if b and not is_debug_hotkey(b):
                self.binds.setdefault(split_hotkey(b), b)
        self.on_hotkey, self.on_debug = on_hotkey, on_debug
        self.mods = set()
        self.down = set()

    def press(self, name):
        if not name:
            return
        base = name.split("_")[0]
        if base in MODIFIERS:
            self.mods.add(base)
            return
        if name in self.down:          # key repeat while held
            return
        self.down.add(name)
        combo = (frozenset(self.mods), name)
        if combo == split_hotkey(DEBUG_HOTKEY):
            self.on_debug()
            return
        bind = self.binds.get(combo) or self.binds.get((frozenset(), name))
        if bind:
            self.on_hotkey(bind)

    def release(self, name):
        if not name:
            return
        base = name.split("_")[0]
        if base in MODIFIERS:
            self.mods.discard(base)
        self.down.discard(name)


def pynput_key_name(key, keyboard):
    """'f5', 'ctrl_l', 'a' ... for a pynput key, or None."""
    if isinstance(key, keyboard.Key):
        return key.name
    if getattr(key, "char", None) and key.char.isprintable():
        return key.char.lower()
    vk = getattr(key, "vk", None)
    if vk and (48 <= vk <= 57 or 65 <= vk <= 90):
        return chr(vk).lower()
    if vk and 112 <= vk <= 135:        # F1..F24 reported without a Key on some layouts
        return f"f{vk - 111}"
    return None


def resolve_hotkey(hotkeys, key, view):
    """Which action a pressed key runs. Prefers the tool on screen."""
    actions = [a for a, k in hotkeys.items() if split_hotkey(k) == split_hotkey(key)]
    for a in actions:
        if a.startswith(view):
            return a
    return actions[0] if actions else None


def hotkey_label(key):
    """'<ctrl>+<f8>' -> 'Ctrl+F8'."""
    parts = []
    for p in key.split("+"):
        p = p.strip("<>")
        parts.append(p.upper() if len(p) <= 3 else p.capitalize())
    return "+".join(parts)


# ---------------------------------------------------------------- screen

def dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


GAME_TITLES = ("Path of Exile 2", "Path of Exile")


def game_window_center():
    """Centre of the Path of Exile 2 window on Windows, or None."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        for title in GAME_TITLES:
            hwnd = user32.FindWindowW(None, title)
            if hwnd:
                r = wintypes.RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(r)):
                    return (r.left + r.right) // 2, (r.top + r.bottom) // 2
    except Exception:
        pass
    return None


def game_window():
    """The game window on Windows: {"rect": (left, top, width, height) of its
    client area on screen, "front": True when it is the window in front}, or
    None when it cannot be found (not Windows, game not running)."""
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        hwnd = 0
        for title in GAME_TITLES:
            hwnd = user32.FindWindowW(None, title)
            if hwnd:
                break
        if not hwnd or user32.IsIconic(hwnd):
            return None if not hwnd else {"rect": None, "front": False}
        r = wintypes.RECT()
        if not user32.GetClientRect(hwnd, ctypes.byref(r)):
            return None
        pt = wintypes.POINT(0, 0)
        user32.ClientToScreen(hwnd, ctypes.byref(pt))
        fg = user32.GetForegroundWindow()
        GA_ROOTOWNER = 3
        front = bool(fg) and (fg == hwnd or user32.GetAncestor(fg, GA_ROOTOWNER) == hwnd)
        return {"rect": (pt.x, pt.y, r.right - r.left, r.bottom - r.top), "front": front}
    except Exception:
        return None


def pick_monitor(mons, monitor, center=None):
    """The mss monitor to read. 0 means automatic.

    mss lists monitors in its own order, so entry 1 is not always Windows' main
    display. Automatic picks the monitor the game window is on, else the main
    display (the one at 0,0 of the virtual screen), else the first one.
    """
    screens = mons[1:] or mons
    if 0 < monitor < len(mons):
        return mons[monitor]
    if center:
        x, y = center
        for m in screens:
            if m["left"] <= x < m["left"] + m["width"] and m["top"] <= y < m["top"] + m["height"]:
                return m
    for m in screens:
        if m["left"] == 0 and m["top"] == 0:
            return m
    return screens[0]


def capture(monitor=0, region=None):
    """Screenshot a monitor or a region. Returns (RGB array, area dict)."""
    import mss
    import numpy as np
    with mss.mss() as sct:
        mons = sct.monitors
        mon = pick_monitor(mons, monitor, None if region or monitor else game_window_center())
        area = region or {"left": mon["left"], "top": mon["top"],
                          "width": mon["width"], "height": mon["height"]}
        shot = sct.grab(area)
        img = np.array(shot)[:, :, :3][:, :, ::-1]
    return img, area


def mask_rects(img, area, rects):
    """Black out screen rectangles (x, y, w, h) in a capture of `area`.
    Used to leave this app's own windows out of what the readers see."""
    for x, y, w, h in rects:
        x0, y0 = max(0, x - area["left"]), max(0, y - area["top"])
        x1 = min(img.shape[1], x - area["left"] + w)
        y1 = min(img.shape[0], y - area["top"] + h)
        if x1 > x0 and y1 > y0:
            img[y0:y1, x0:x1] = 0
    return img


_ocr_engine = None
_ocr_lock = __import__("threading").Lock()
# Breach tracking reads all the time, so it gets its own engine on one CPU
# thread: the default spreads each read over every core and can cost a
# CPU-heavy game 40 to 50% of its CPU time. Popup crops are small, so one
# thread reads them as fast. Key reads (F1, F10, F11) keep the full engine.
_lean_engine = None
_lean_lock = __import__("threading").Lock()


def ocr_ready():
    return _ocr_engine is not None


def ocr_boxes(img, lean=False):
    """Return a list of dicts: text, x0, y0, x1, y1, xc, yc.
    lean=True uses the one-thread engine (Breach tracking)."""
    with (_lean_lock if lean else _ocr_lock):    # one OCR at a time per engine
        result, _ = _engine(lean)(img)
    boxes = []
    for pts, text, _score in result or []:
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        boxes.append({"text": text.strip(), "x0": x0, "y0": y0, "x1": x1,
                      "y1": y1, "xc": (x0 + x1) / 2, "yc": (y0 + y1) / 2})
    return boxes


def _engine(lean=False):
    global _ocr_engine, _lean_engine
    from rapidocr_onnxruntime import RapidOCR
    if lean:
        if _lean_engine is None:
            try:
                _lean_engine = RapidOCR(intra_op_num_threads=1, inter_op_num_threads=1)
            except TypeError:            # older RapidOCR without the setting
                _lean_engine = _engine()
        return _lean_engine
    if _ocr_engine is None:
        _ocr_engine = RapidOCR()
    return _ocr_engine


def release_lean():
    """Free the tracking engine's memory once tracking is off."""
    global _lean_engine
    with _lean_lock:
        _lean_engine = None


def _recognizer(lean=False):
    """The text recognizer alone (no detection). RapidOCR 1.2 calls it
    text_recognizer, 1.3 and later text_rec; both take a list of images and
    return ([(text, score)], seconds)."""
    eng = _engine(lean)
    rec = getattr(eng, "text_rec", None) or getattr(eng, "text_recognizer", None)
    if rec is None:
        raise RuntimeError("This RapidOCR version has no text recognizer")
    return rec


def glyph_box(crop, light=170):
    """(y0, y1, x0, x1) around the light text in a crop, or None."""
    import numpy as np
    mask = np.asarray(crop).min(axis=2) > light
    cols = np.where(mask.sum(axis=0) > 0)[0]
    rows = np.where(mask.sum(axis=1) > 0)[0]
    if not len(cols) or not len(rows):
        return None
    return rows[0], rows[-1] + 1, cols[0], cols[-1] + 1


def read_number(crop, light=170):
    """A whole number written in light text on a small crop, or None.

    The OCR model rarely reads a lone digit, so the text is set side by side
    three times ("5" becomes "555") and the answer must split into three
    equal parts. That also throws out misreads.
    """
    return read_number_scored(crop, light)[0]


def read_number_scored(crop, light=170, lean=False):
    """(number, confidence 0..1) for light text on a small crop, or (None, 0).

    The crop is read three ways (once, three times and five times side by
    side); each reading that splits evenly is a vote. Confidence is the OCR
    score of the agreeing votes, summed and divided by the three tries, so
    three sure agreeing readings give about 1 and a lone shaky one far less.
    """
    import numpy as np
    crop = np.ascontiguousarray(np.asarray(crop)[..., :3], dtype=np.uint8)
    box = glyph_box(crop, light)
    if box is None:
        return None, 0.0
    y0, y1, x0, x1 = box
    h = y1 - y0
    if h < 4:
        return None, 0.0
    m = max(2, h // 3)
    t = crop[max(0, y0 - m):y1 + m, max(0, x0 - m):x1 + m]
    scale = max(1.0, 48 / t.shape[0])
    if scale > 1:
        import cv2
        t = cv2.resize(t, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC)
    gap = np.repeat(t[:, :1], max(8, t.shape[0] // 2), axis=1)
    pad = np.repeat(t[:, :1], max(8, t.shape[0] // 2), axis=1)
    # Several readings that must agree. A lone digit is only read reliably
    # when repeated, a long number also reads fine on its own.
    tries = (([pad, t, pad], 1), ([t, gap, t, gap, t], 3), ([t] * 5, 5))
    votes, scores = {}, {}
    for copies, parts in tries:
        img = np.ascontiguousarray(np.hstack(copies))
        with (_lean_lock if lean else _ocr_lock):
            out, _ = _recognizer(lean)([img])
        text = re.sub(r"[^0-9]", "", out[0][0] if out else "")
        n = len(text)
        if n and n % parts == 0 and text == text[:n // parts] * parts:
            v = int(text[:n // parts])
            votes[v] = votes.get(v, 0) + 1
            try:
                sc = float(out[0][1])
            except (TypeError, ValueError, IndexError):
                sc = 0.5
            scores[v] = scores.get(v, 0.0) + max(0.0, min(1.0, sc))
    if not votes:
        return None, 0.0
    best = max(votes.values())
    winners = [v for v, c in votes.items() if c == best]
    if len(winners) == 1:
        v = winners[0]
    elif best == 1 and len(votes) > 1 and len(winners) > 2:
        return None, 0.0
    else:
        v = min(winners, key=lambda w: len(str(w)))
    return v, scores[v] / len(tries)


def norm(text):
    """Letters only, lower case. OCR noise in spaces and punctuation drops out."""
    return re.sub(r"[^a-z]", "", text.lower())


def cursor_pos():
    """Mouse position on Windows, or None elsewhere."""
    try:
        import ctypes

        class POINT(ctypes.Structure):
            _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]
        pt = POINT()
        if ctypes.windll.user32.GetCursorPos(ctypes.byref(pt)):
            return pt.x, pt.y
    except Exception:
        pass
    return None


def clipboard_seq():
    """Windows clipboard change counter, or None elsewhere. Every Ctrl+C bumps it."""
    try:
        import ctypes
        return int(ctypes.windll.user32.GetClipboardSequenceNumber())
    except Exception:
        return None


def load_image(path):
    import numpy as np
    from PIL import Image
    return np.array(Image.open(path).convert("RGB"))


def is_windows():
    return sys.platform.startswith("win")
