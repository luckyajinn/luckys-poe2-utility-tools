"""Sample data for --demo, so you can see the window without the game.

Flags: --expanded --logbook --ritual --chase --partial --error --seen --auto
--settings --price --paper --folded --welcome
"""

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
    if "--ritual" in argv:
        fill_ritual(app, now, chase="--chase" in argv)
    if "--logbook" in argv:
        app.show("lb")
    if "--price" in argv:
        app.price.show(now, "31.5 div", "Omen of Light x3", "10.5 div each")
        app.set_active("pc")
    if "--paper" in argv:
        app.apply_theme("paper")
    # Demo shows the flyout and keeps it open, so screenshots are steady.
    # --folded shows the dock alone.
    if "--folded" not in argv:
        app.hold_open = True
        app.open_flyout()
    if "--welcome" in argv:
        app.welcome()
    if "--settings" in argv:
        app.root.after(300, app.open_settings)


def item_text(cls, rarity, name, base=None, stack=None):
    lines = [f"Item Class: {cls}", f"Rarity: {rarity}", name]
    if base:
        lines.append(base)
    lines.append("--------")
    if stack:
        lines.append(f"Stack Size: {stack}/10")
    return "\n".join(lines)


def fill_ritual(app, now, chase=False):
    import tempfile
    from pathlib import Path
    from . import ritual
    tmp = Path(tempfile.gettempdir())
    ritual.LOG_PATH = tmp / "luckys_demo_ritual.csv"
    ritual.STATS_PATH = tmp / "luckys_demo_stats.json"
    app.prices.data = {"league": "Demo", "time": now - 720, "prices": {
        "Omen of Dextral Exaltation": 6.5, "Astramentis": 9.0, "Omen of Amelioration": 0.2,
        "Mageblood": 404.0, "Divine Orb": 1.0, "Headhunter": 400.0}}
    rt = app.rt
    rt.stats = {"screens": 1903, "items": 6120, "seen": {"Mageblood": 1, "Astramentis": 9},
                "best_sum": 1903 * 2.4, "best_n": 1903, "active_seconds": 31 * 3600,
                "last_screen": {"Mageblood": 1500}, "timed_screens": 1903}
    rt.map, rt.session = 12, {"screens": 130, "items": 410, "maps": 12, "best": 38.5,
                              "seconds": 2.6 * 3600, "buy_value": 160.0}
    rt.new_screen(now)
    texts = [item_text("Stackable Currency", "Currency", "Omen of Dextral Exaltation", stack=1),
             item_text("Amulets", "Unique", "Astramentis", "Onyx Amulet"),
             item_text("Stackable Currency", "Currency", "Omen of Amelioration", stack=1),
             item_text("Belts", "Rare", "Doom Cord", "Heavy Belt")]
    costs = [1400, 3800, 600, 200]
    if chase:
        texts = [item_text("Belts", "Unique", "Mageblood", "Utility Belt"),
                 item_text("Stackable Currency", "Currency", "Divine Orb", stack=3)]
        costs = [9500, 2100]
    for t, c in zip(texts, costs):
        item = rt.add_text(t, now)
        if item:
            item["cost"] = c
    app.show("rt")
