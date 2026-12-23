"""--test-redraw: check that redrawing reuses widgets and looks like a fresh build.

Runs the demo window through several states with the clock frozen. After each
state it forces every flyout area to redraw, records what is on screen, then
throws the widgets away, builds from scratch and records again. The two must
match, no widget may be shown before it is dropped, clicks must still work and
Tcl commands must not pile up. Exit code 0 means all passed.
"""

import time


def run():
    from ..core import load_config
    from ..logbook import load_rumours
    from .. import demo
    from . import reuse
    from .shell import App

    frozen = time.time()
    time.time = lambda: frozen
    app = App(load_config(), load_rumours(), demo=True)
    demo.fill(app, ["--demo", "--trades"])
    app.hold_open = True
    app.is_flashing = lambda *a: False
    app.open_flyout()
    shown_before_drop = [0]
    copy_tree = reuse._copy_tree

    def spy(src, dst):
        stack = [src]
        while stack:
            w = stack.pop()
            shown_before_drop[0] += bool(w.winfo_ismapped())
            stack.extend(w.winfo_children())
        return copy_tree(src, dst)
    reuse._copy_tree = spy

    def pump(force=True):
        if force:
            app.sig.clear()
            app.live = []
        for _ in range(3):
            app.tick_once()
            app.root.update()

    def dump(w):
        out = []
        for c in w.winfo_children():
            if not c.winfo_ismapped():
                continue
            rec = [c.winfo_class(), c.winfo_x(), c.winfo_y(), c.winfo_width(), c.winfo_height()]
            for opt in ("text", "fg", "bg", "font"):
                try:
                    rec.append(str(c.cget(opt)))
                except Exception:
                    pass
            if c.winfo_class() == "Canvas":
                rec.append([(c.type(i), [round(v) for v in c.coords(i)]) for i in c.find_all()])
            out.append((rec, dump(c)))
        return sorted(out, key=lambda r: (r[0][2], r[0][1], str(r)))

    def paths():
        found, stack = set(), [app.flyout.body]
        while stack:
            w = stack.pop()
            for c in w.winfo_children():
                found.add(str(c))
                stack.append(c)
        return found

    failures = []
    steps = [
        ("same state", lambda: None),
        ("new read", lambda: app.cx.add(demo.pair("Divine Orb", "Exalted Orb", 1, 251, 500),
                                        frozen)),
        ("expand", app.toggle_expand),
        ("new read expanded", lambda: app.cx.add(demo.pair("Exalted Orb", "Divine Orb", 240, 1,
                                                           500), frozen)),
        ("collapse", app.toggle_expand),
        ("logbook", lambda: app.show("lb")),
        ("ritual", lambda: app.show("rt")),
        ("exchange", lambda: app.show("cx")),
    ]
    pump()
    for name, step in steps:
        before = paths()
        step()
        pump()
        reused = len(before & paths())
        got = dump(app.flyout.body)
        for area in (app.flyout.hero, app.flyout.sub, app.flyout.more):
            reuse.clear_now(area)
        pump()
        fresh = dump(app.flyout.body)
        ok = got == fresh
        print(f"{name:20s} {'ok' if ok else 'DIFFERENT'}  reused {reused} widgets")
        if not ok:
            failures.append(name)

    reuse._copy_tree = copy_tree
    for _ in range(3):
        pump()
    count = len(app.root.tk.call("info", "commands"))
    for _ in range(100):
        pump()
    grew = len(app.root.tk.call("info", "commands")) - count
    print(f"tcl commands after 100 redraws: {grew:+d}")
    if grew > 0:
        failures.append("commands pile up")
    if shown_before_drop[0]:
        print(f"{shown_before_drop[0]} dropped widgets were shown first")
        failures.append("shown before drop")

    # a reused row must still respond to a click
    demo.fill_trades(app, frozen, ["--confirm"])
    pump()
    pump()
    states = []
    for _ in range(2):
        rows = [c for c in app.flyout.sub.winfo_children()
                if c.winfo_class() == "Frame" and str(c.cget("cursor")) == "hand2"]
        if not rows:
            failures.append("no confirm rows")
            break
        rows[0].winfo_children()[0].event_generate("<Button-1>", x=2, y=2)
        pump(force=False)
        states.append(app.book.pending[0]["on"])
    print("click toggles:", states)
    if len(states) == 2 and states[0] == states[1]:
        failures.append("click on a reused row did nothing")
    app.root.destroy()
    print("FAILED: " + ", ".join(failures) if failures else "redraw check passed")
    return 1 if failures else 0
