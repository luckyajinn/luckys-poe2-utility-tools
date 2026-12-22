"""The window: a dock of tool tiles with a flyout beside it.

Global hotkeys only read the screen. Nothing here clicks, types or sends any
input to the game.

Layout:
  theme.py     colour and font tokens (night, paper)
  widgets.py   small shared widgets and text helpers
  shell.py     App: hotkeys, workers, events, tick loop, updates, price check
  dock.py      the tiles that always stay on screen
  flyout.py    the panel beside the dock for the active tool
  views/       what each tool draws in its tile and its flyout
  settings.py  the Settings window
"""

from .shell import App

__all__ = ["App"]
