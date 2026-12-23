"""Small shared widgets and text helpers. Colours come from theme.P."""

import os
import subprocess
import tkinter as tk

from ..core import hotkey_label, is_windows
from .reuse import clear, clear_now, settle  # noqa: F401  (clear reuses widgets)
from .theme import P, font, grade_color, mono


class Bar:
    """A thin time-left bar on a Canvas."""

    def __init__(self, parent, scale, bg, width=64, height=5):
        self.w = int(width * scale)
        self.h = max(3, int(height * scale))
        self.c = tk.Canvas(parent, width=self.w, height=self.h, bg=bg,
                           highlightthickness=0, bd=0)
        self.c.create_rectangle(0, 0, self.w, self.h, fill=P["line"], width=0)
        self.fill = self.c.create_rectangle(0, 0, 0, self.h, fill=P["go"], width=0)
        self.last = None

    def set(self, frac):
        frac = max(0.0, min(1.0, frac))
        color = P["go"] if frac > 0.33 else P["wait"]
        state = (int(self.w * frac), color)
        if state == self.last:
            return
        self.last = state
        self.c.coords(self.fill, 0, 0, state[0], self.h)
        self.c.itemconfig(self.fill, fill=color)


def badge(parent, grade, big=False, dim=False, size=None):
    color = P["g_none"] if dim else grade_color(grade)
    if big:
        return tk.Label(parent, text=grade or "?", bg=color, fg=P["ink"],
                        font=font(size or 30, "bold"), width=2, pady=2)
    return tk.Label(parent, text=grade or "?", bg=color, fg=P["ink"],
                    font=font(size or 9, "bold"), width=2)


def key_chip(parent, hotkey, bg=None, size=8):
    """A key cap such as [F1]."""
    return tk.Label(parent, text=hotkey_label(hotkey), bg=bg or P["panel"], fg=P["text"],
                    font=mono(size, "bold"), padx=4, highlightthickness=1,
                    highlightbackground=P["faint"])




def div_text(value, short=False):
    if value is None:
        return "no price"
    if value < 0.1:
        return "<0.1 div"
    text = f"{value:,.0f}" if value >= 100 else f"{value:.1f}"
    return f"{text} div" if short else f"About {text} Divine"


def set_icon(window):
    try:
        from ..core import APP_DIR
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
