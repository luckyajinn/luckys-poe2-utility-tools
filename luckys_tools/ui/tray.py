"""Icon in the Windows notification area (the hidden icons by the clock).

Click it to show or hide the window. Right-click for Settings, Check for
updates and Quit. pystray runs its own thread; every menu action is handed to
the Tk thread through app.events, so no Tk call happens on the tray thread.
"""

import threading

from ..core import APP_DIR


class Tray:
    def __init__(self, app):
        self.app = app
        self.icon = None
        try:
            import pystray
            from PIL import Image
        except Exception:
            return                     # no tray: the window and F6 still work
        try:
            image = Image.open(APP_DIR / "icon.ico")
        except Exception:
            image = Image.new("RGB", (64, 64), (99, 208, 138))
        item, menu = pystray.MenuItem, pystray.Menu

        def call(fn):
            return lambda *_: app.events.put(("call", fn))

        self.icon = pystray.Icon(
            "LuckysPOE2UtilityTools", image, "Lucky's POE2 Utility Tools",
            menu(item("Show or hide", call(app.toggle_window), default=True),
                 item("Settings", call(self.settings)),
                 item("Check for updates", call(app.check_updates_now)),
                 item(lambda _i: f"Restart to use {app.updated_version}",
                      call(app.restart_app), visible=lambda _i: bool(app.updated_version)),
                 menu.SEPARATOR,
                 item("Quit", call(app.quit))))
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        try:
            self.icon.run()
        except Exception:
            self.icon = None

    def settings(self):
        self.app.unhide()
        self.app.open_settings()

    def notify(self, text):
        """A Windows notification from the tray icon, when there is one."""
        if self.icon is not None:
            try:
                self.icon.notify(text, "Lucky's POE2 Utility Tools")
            except Exception:
                pass

    def refresh(self):
        if self.icon is not None:
            try:
                self.icon.update_menu()
            except Exception:
                pass

    def stop(self):
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass
            self.icon = None
