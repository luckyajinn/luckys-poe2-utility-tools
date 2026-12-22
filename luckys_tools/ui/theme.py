"""Colour and font tokens.

Widgets read colours from the live palette `P` when they are built, never
from module constants, so a theme switch only has to rebuild the widgets.
`set_theme` changes `P` in place; anything that imported `P` sees the change.
"""

from ..core import is_windows

PALETTES = {
    # dark, for dark scenes (default)
    "night": {
        "bg": "#0f1311",        # flyout and window background
        "panel": "#181d1a",     # footers, chips, raised strips
        "tile": "#151a17",      # dock tiles
        "line": "#2a332d",      # borders and rules; also the bar track
        "text": "#e7eae5",
        "dim": "#9ea79f",
        "faint": "#6b756d",
        "accent": "#63d08a",    # clover green: headings, focus, primary buttons
        "go": "#63d08a",        # verdict edges
        "wait": "#e8b44c",
        "bad": "#e26d60",
        "off": "#3a443d",
        "ink": "#0f1311",       # text on a coloured fill
        "field": "#0b0e0c",     # entry boxes
        "gS": "#eab64a", "gA": "#7ec97a", "gB": "#62a4e0", "gC": "#a493e0",
        "gD": "#b39a78", "gF": "#b0706a", "g_none": "#3a443d",
    },
    # light parchment, for bright rooms
    "paper": {
        "bg": "#f3eee2",
        "panel": "#e9e2d2",
        "tile": "#ece6d8",
        "line": "#d3c9b4",
        "text": "#26221b",
        "dim": "#6a6252",
        "faint": "#948a76",
        "accent": "#2c7a47",
        "go": "#2c7a47",
        "wait": "#a86a08",
        "bad": "#b23b2e",
        "off": "#c4b99f",
        "ink": "#f3eee2",
        "field": "#fbf8f1",
        "gS": "#d99a1c", "gA": "#3f9a55", "gB": "#3a7fc4", "gC": "#7d68c9",
        "gD": "#9a7d55", "gF": "#9a5048", "g_none": "#c4b99f",
    },
}
THEMES = tuple(PALETTES)

P = dict(PALETTES["night"])
current = ["night"]

UI_FONT = "Segoe UI" if is_windows() else "DejaVu Sans"
MONO = "Consolas" if is_windows() else "DejaVu Sans Mono"

# Windows only: this colour is made see-through, so the empty corner below a
# short dock shows the game instead of a block of background colour.
TRANSPARENT = "#010203"


def set_theme(name):
    """Switch the live palette. Returns the name actually used."""
    name = name if name in PALETTES else "night"
    P.clear()
    P.update(PALETTES[name])
    current[0] = name
    return name


def font(size, weight="normal"):
    return (UI_FONT, size, weight)


def mono(size, weight="normal"):
    return (MONO, size, weight)


def grade_color(grade):
    return P.get(f"g{grade}", P["g_none"]) if grade else P["g_none"]


def verdict(state):
    """Edge colour for a tile state: go, wait, bad or off."""
    return P.get(state, P["off"]) if state in ("go", "wait", "bad") else P["off"]
