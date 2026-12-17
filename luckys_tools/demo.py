"""Sample data for --demo, so you can see the window without the game."""

import time


def pair(have, want, have_qty, want_qty, fee=None):
    return {"have": have, "want": want, "have_qty": have_qty, "want_qty": want_qty,
            "rate": want_qty / have_qty, "fee": fee,
            "fee_per_have": fee / have_qty if fee else None}


def fill(app, argv):
    import tempfile
    from pathlib import Path
    now = time.time()
    cfg = app.cfg
    app.lb.log_path = Path(tempfile.gettempdir()) / "luckys_demo_log.csv"
    if "--expanded" in argv:
        cfg["expanded"] = True
    if "--partial" in argv:
        app.cx.add(pair("Divine Orb", "Exalted Orb", 1, 244, 500), now - 20)
        app.cx.add(pair("Exalted Orb", "Reaver Catalyst", 40, 1, 60), now - 4)
    elif "--error" in argv:
        app.cx.error = "Exchange window not found. Is it open and unobstructed?"
    else:
        app.cx.add(pair("Divine Orb", "Reaver Catalyst", 1, 4.4, 520), now - 140)
        app.cx.add(pair("Reaver Catalyst", "Exalted Orb", 1, 36, 90), now - 75)
        app.cx.add(pair("Reaver Catalyst", "Divine Orb", 4.5, 1, 480), now - 70)
        app.cx.add(pair("Exalted Orb", "Divine Orb", 245, 1, 500), now - 30)
        app.cx.add(pair("Exalted Orb", "Reaver Catalyst", 40, 1, 60), now - 12)
        app.cx.add(pair("Divine Orb", "Exalted Orb", 1, 244, 500), now - 4)

    lb = app.lb
    books = [
        (["Fallen stars", "Warm but risky", "Almost paradise"], "Rhoa's Logbook"),
        (["Cold as ice", "Sulphite", "A gpod fellow"], "Olroth's Logbook"),
    ]
    for i, (rumours, name) in enumerate(books):
        lb.handle({"rumours": rumours, "logbook": name, "pos": (900 + i * 300, 400)},
                  True, now - 30 + i)
    if "--seen" in argv:
        lb.handle({"rumours": ["Cold as ice", "Sulphite", "A good fellow"],
                   "logbook": "Olroth's Logbook", "pos": (400, 300)}, True, now)
    lb.set_auto("--auto" in argv)
    if "--settings" in argv:
        app.root.after(300, app.open_settings)
    if "--logbook" in argv:
        app.view = "lb"
