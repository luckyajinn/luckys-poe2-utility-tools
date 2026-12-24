"""The debug window (Ctrl+F5): what the last read of each kind saw.

One tab per kind of read (stash, orders, exchange pair, logbook). Each shows
the report from luckys_tools.debuginfo: sections headed by their code and
label, with a picture of each slot or card where there is one. Copy puts the
report on the clipboard as plain text. The window follows new reads while it
is open.
"""

import base64
import time
import tkinter as tk

from ..core import DATA_DIR, DEBUG_HOTKEY, hotkey_label
from ..debuginfo import TITLES, report_text
from .theme import P, font, mono
from .widgets import open_path, set_icon

WIDTH, HEIGHT = 600, 720


class DebugWindow:
    def __init__(self, app):
        self.app = app
        px = app.px
        w = self.win = tk.Toplevel(app.root)
        w.title(f"Debug ({hotkey_label(DEBUG_HOTKEY)})")
        set_icon(w)
        w.configure(bg=P["bg"])
        w.attributes("-topmost", True)
        w.protocol("WM_DELETE_WINDOW", self.close)
        w.bind("<Escape>", lambda e: self.close())
        self.kind = self.newest() or "stash"
        self.seen = None
        self.closed_secs = set()       # (kind, code) the user folded
        self.opened_secs = set()       # (kind, code) the user unfolded
        self.images = []               # PhotoImages shown, kept alive

        head = tk.Frame(w, bg=P["bg"])
        head.pack(fill="x", padx=px(12), pady=(px(10), px(4)))
        tk.Label(head, text="DEBUG", bg=P["bg"], fg=P["faint"],
                 font=font(8, "bold")).pack(side="left")
        tk.Label(head, text=f"{hotkey_label(DEBUG_HOTKEY)} opens and closes this window",
                 bg=P["bg"], fg=P["faint"], font=font(8)).pack(side="right")
        self.tabs = tk.Frame(w, bg=P["bg"])
        self.tabs.pack(fill="x", padx=px(12))
        self.tab_lbls = {}
        for kind, title in TITLES.items():
            lbl = tk.Label(self.tabs, text=title.split(" (")[0], bg=P["bg"], fg=P["dim"],
                           font=font(9, "bold"), padx=px(8), pady=px(4), cursor="hand2")
            lbl.pack(side="left")
            lbl.bind("<Button-1>", lambda e, k=kind: self.show(k))
            self.tab_lbls[kind] = lbl
        tk.Frame(w, bg=P["line"], height=1).pack(fill="x", padx=px(12))

        foot = tk.Frame(w, bg=P["panel"])
        foot.pack(side="bottom", fill="x")
        for text, cmd in (("Close", self.close),
                          ("Open debug folder", self.open_folder),
                          ("Copy report", self.copy)):
            b = tk.Label(foot, text=text, bg=P["panel"], fg=P["text"], font=font(9),
                         padx=px(10), pady=px(4), cursor="hand2", highlightthickness=1,
                         highlightbackground=P["faint"])
            b.pack(side="right", padx=(0, px(8)), pady=px(6))
            b.bind("<Button-1>", lambda e, c=cmd: c())
        self.note = tk.Label(foot, text="", bg=P["panel"], fg=P["go"], font=font(8))
        self.note.pack(side="left", padx=px(10))

        body = tk.Frame(w, bg=P["bg"])
        body.pack(fill="both", expand=True, padx=(px(12), 0), pady=px(6))
        bar = tk.Scrollbar(body, orient="vertical")
        bar.pack(side="right", fill="y")
        t = self.text = tk.Text(body, bg=P["bg"], fg=P["text"], font=font(9), wrap="word",
                                relief="flat", bd=0, highlightthickness=0, padx=px(2),
                                pady=px(2), cursor="arrow", yscrollcommand=bar.set,
                                insertwidth=0, spacing1=px(1), spacing3=px(1))
        t.pack(side="left", fill="both", expand=True)
        bar.config(command=t.yview)
        t.tag_configure("summary", font=font(10, "bold"), spacing3=px(6))
        t.tag_configure("time", foreground=P["faint"], font=font(8))
        t.tag_configure("head", font=font(9, "bold"), foreground=P["text"], spacing1=px(10))
        t.tag_configure("code", font=mono(8, "bold"), foreground=P["accent"])
        t.tag_configure("why", foreground=P["dim"], font=font(8), spacing3=px(3))
        t.tag_configure("none", foreground=P["faint"], font=font(8))
        t.tag_configure("pic", lmargin2=px(60), spacing1=px(3), spacing3=px(3))
        for tone in ("wait", "bad", "go", "dim"):
            t.tag_configure(tone, foreground=P[tone])
        t.tag_configure("link", foreground=P["faint"], font=font(8))
        t.tag_bind("link", "<Enter>", lambda e: t.config(cursor="hand2"))
        t.tag_bind("link", "<Leave>", lambda e: t.config(cursor="arrow"))

        w.geometry(f"{px(WIDTH)}x{px(HEIGHT)}")
        self.place()
        self.render()
        self.poll()

    # -------------------------------------------------------- window

    def alive(self):
        try:
            return bool(self.win.winfo_exists())
        except tk.TclError:
            return False

    def close(self):
        try:
            self.win.destroy()
        except tk.TclError:
            pass
        if self.app.debug_win is self:
            self.app.debug_win = None

    def open_folder(self):
        folder = DATA_DIR / "debug"
        folder.mkdir(parents=True, exist_ok=True)
        open_path(folder)

    def place(self):
        app, w = self.app, self.win
        root = app.root
        width = app.px(WIDTH)
        x = root.winfo_x() + root.winfo_width() + app.px(12)
        if x + width + app.px(20) > w.winfo_screenwidth():
            x = max(0, root.winfo_x() - width - app.px(32))
        y = max(0, min(root.winfo_y(), w.winfo_screenheight() - app.px(HEIGHT) - 60))
        w.geometry(f"+{x}+{y}")

    def newest(self):
        reps = [self.app.debug.get(k) for k in TITLES]
        reps = [r for r in reps if r]
        return max(reps, key=lambda r: r["time"])["kind"] if reps else None

    def poll(self):
        if not self.alive():
            return
        if self.app.debug.version != self.seen:
            self.kind = self.newest() or self.kind   # follow the read just made
            self.render()
        self.win.after(500, self.poll)

    def show(self, kind):
        self.kind = kind
        self.render()

    # -------------------------------------------------------- content

    def render(self):
        self.seen = self.app.debug.version
        for kind, lbl in self.tab_lbls.items():
            has = self.app.debug.get(kind) is not None
            on = kind == self.kind
            lbl.config(fg=P["accent"] if on else (P["text"] if has else P["faint"]),
                       bg=P["panel"] if on else P["bg"])
        t = self.text
        t.config(state="normal")
        t.delete("1.0", "end")
        self.images = []
        rep = self.app.debug.get(self.kind)
        if not rep:
            key = {"stash": "cx_stash", "orders": "cx_log", "exchange": "cx_read",
                   "logbook": "lb_read", "trades": "cx_log", "breach": "br_auto"}[self.kind]
            t.insert("end", "Nothing read yet.\n", "summary")
            t.insert("end", f"Press {hotkey_label(self.app.cfg['hotkeys'][key])} in game to "
                            f"make this read. The details show up here.", "why")
            t.config(state="disabled")
            return
        when = time.strftime("%H:%M:%S", time.localtime(rep["time"]))
        t.insert("end", f"{rep['title']}, read at {when}\n", "time")
        t.insert("end", rep["summary"] + "\n", "summary")
        for sec in rep["sections"]:
            key = (self.kind, sec["code"])
            is_open = (sec["open"] or key in self.opened_secs) and key not in self.closed_secs
            tag = f"sec_{sec['code']}"
            t.insert("end", "\n")
            t.insert("end", f"{sec['code']}  ", ("code", tag))
            t.insert("end", sec["label"], ("head", tag))
            t.insert("end", "   hide\n" if is_open else "   show\n", ("link", tag))
            t.tag_bind(tag, "<Button-1>", lambda e, k=key, o=is_open: self.fold(k, o))
            if not is_open:
                continue
            t.insert("end", sec["why"] + "\n", "why")
            if not sec["rows"]:
                t.insert("end", "None.\n", "none")
            for r in sec["rows"]:
                img = self.photo(r.get("thumb"))
                tags = ((r["tone"],) if r.get("tone") else ()) + (("pic",) if img else ())
                if img:
                    t.image_create("end", image=img, align="center", padx=self.app.px(4))
                    t.insert("end", " ", tags)
                t.insert("end", r["text"] + "\n", tags)
        t.config(state="disabled")

    def fold(self, key, was_open):
        if was_open:
            self.closed_secs.add(key)
            self.opened_secs.discard(key)
        else:
            self.opened_secs.add(key)
            self.closed_secs.discard(key)
        top = self.text.yview()[0]
        self.render()
        self.text.yview_moveto(top)

    def photo(self, data):
        if not data:
            return None
        try:
            img = tk.PhotoImage(master=self.win, data=base64.b64encode(data).decode("ascii"))
        except tk.TclError:
            return None
        self.images.append(img)
        return img

    def copy(self):
        rep = self.app.debug.get(self.kind)
        if not rep:
            return
        try:
            self.win.clipboard_clear()
            self.win.clipboard_append(report_text(rep))
            self.note.config(text="Copied. Paste it into a message.")
            self.win.after(3000, lambda: self.alive() and self.note.config(text=""))
        except tk.TclError:
            pass
