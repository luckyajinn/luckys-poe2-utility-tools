"""Sample data for --demo, so you can see the window without the game.

Flags: --expanded --logbook --ritual --chase --partial --error --seen --auto
--settings --price --paper --folded --welcome
--confirm --run --trades (trade log states)
--debug (debug window with a sample stash report)
--breach (Hiveblood tracking with sample pickups)
--tools cx,br (only these tools turned on, as if picked in Setup)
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

    if "--confirm" in argv or "--run" in argv or "--trades" in argv:
        fill_trades(app, now, argv)
    if "--debug" in argv:
        fill_debug(app, now)
    if "--breach" in argv:
        fill_breach(app, now)
    if "--tools" in argv:
        from .core import tools_from_text
        i = argv.index("--tools")
        picked = tools_from_text(argv[i + 1]) if i + 1 < len(argv) else None
        if picked:
            cfg["tools"] = picked
            app.tools_changed()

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
        cfg["show_ritual"] = True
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


def card(get_qty, give_qty):
    return {"a": None, "a_qty": get_qty, "b": None, "b_qty": give_qty, "a_icons": [],
            "b_icons": [], "y": 0}


def fill_trades(app, now, argv):
    """A run from the demo rates: 3 Divine > 732 Exalted > 18 Reaver > 4 Divine."""
    app.prices.data = {"league": "Demo", "time": now, "prices": {
        "Divine Orb": 1.0, "Exalted Orb": 1 / 244, "Chaos Orb": 1 / 27,
        "Reaver Catalyst": 0.22, "Orb of Annulment": 0.08, "Gemcutter's Prism": 0.02}}
    app.loops = app.cx.loops(now)
    plans = app.trade_plans(now)
    book = app.book
    book.set_gold(8_170_192, now - 300)
    if "--trades" in argv:
        for i, ratio in enumerate((0.97, 0.9)):
            plan, cycle = plans[min(i, len(plans) - 1)]
            run = book.start_run(plan, cycle, now - 3000 + i * 900)
            amount = plan["steps"][0]["give"]
            for k, st in enumerate(plan["steps"]):
                got = int(amount * st["get"] / st["give"] * (ratio if k == 0 else 1))
                run["legs"][k] = {"give": st["have"], "give_qty": amount, "get": st["want"],
                                  "get_qty": got, "gold": plan["gold"] / 3, "time": now}
                amount = got
            run["done"] = now - 2500 + i * 900
        book.save()
        book.found([{"a": "Divine Orb", "a_qty": 11, "b": "Chaos Orb", "b_qty": 290,
                     "a_icons": [], "b_icons": [], "y": 0}], now)
        book.log(now - 100, app.cx.edges, app.prices)
        app.hold.add_tab({"Divine Orb": 412, "Exalted Orb": 3120, "Chaos Orb": 840,
                          "Orb of Annulment": 13, "Gemcutter's Prism": 138}, now - 4000)
        app.hold.mark_start(app.prices, now - 4000)
        app.hold.add_tab({"Divine Orb": 431, "Exalted Orb": 2650, "Chaos Orb": 560,
                          "Orb of Annulment": 13, "Gemcutter's Prism": 138}, now)
        app.views["cx"].tab = "trades"
        app.cfg["expanded"] = True
    elif plans:
        plan, cycle = plans[0]
        first = plan["steps"][0]
        if "--run" in argv:
            book.found([card(first["get"] - 4, first["give"])], now, plans)
            book.log(now - 250, app.cx.edges, app.prices)
        else:
            book.found([card(first["get"] - 4, first["give"]), card(11, 300)], now, plans)


def run_progress(run):
    from .trades import run_progress as rp
    return rp(run)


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


def fill_debug(app, now):
    """Sample stash and orders reports, then open the debug window."""
    from .debuginfo import orders_report, stash_report
    names = ["Divine Orb", "Chaos Orb", "Exalted Orb", "Orb of Annulment", "Gemcutter's Prism",
             "Regal Orb", "Vaal Orb", "Orb of Alchemy"]
    slots = []
    for i, name in enumerate(names):
        top = [(0.97, name), (0.71, "Orb of Chance"), (0.66, "Mirror of Kalandra")]
        slots.append({"slot": (100 + i * 70, 200, 64, 64), "name": name, "guess": name,
                      "score": 0.97, "count": [431, 560, 2650, 13, 138, None, 22, 4][i],
                      "top": top})
    slots.append({"slot": (100, 270, 64, 64), "name": None, "guess": "Greater Chaos Orb",
                  "score": 0.79, "count": 3,
                  "top": [(0.79, "Greater Chaos Orb"), (0.78, "Chaos Orb"), (0.6, "Vaal Orb")]})
    slots.append({"slot": (170, 270, 64, 64), "name": None, "guess": "Perfect Exalted Orb",
                  "score": 0.62, "count": None,
                  "top": [(0.62, "Perfect Exalted Orb"), (0.6, "Exalted Orb")]})
    items = {s["name"]: s["count"] for s in slots if s["name"] and s["count"]}
    res = {"items": items, "slots": slots, "unknown": 2, "no_count": 1}
    app.debug.add(orders_report([{"a": "Breach Splinter", "a_qty": 5, "b": "Exalted Orb",
                                  "b_qty": 2, "a_icons": [(0.91, "Breach Splinter")],
                                  "b_icons": [(0.95, "Exalted Orb")], "y": 400}],
                                2, 8170192, None, now=now - 60))
    try:                                   # pictures need numpy and PIL (always in the installer)
        import numpy as np
        img = (np.indices((400, 900)).sum(axis=0) % 256).astype("uint8")
        img = np.stack([img, img // 2, 255 - img], axis=-1)
    except Exception:
        img = None
    app.debug.add(stash_report(res, img, now=now))
    app.root.after(300, app.toggle_debug)


def fill_breach(app, now):
    """Tracking on for 12 minutes with a few pickups, shown in the flyout."""
    br = app.br
    br.set_auto(True, now - 720)
    for i, v in enumerate((1402, 880, 2215, 640, 1975, 1310)):
        t = now - 700 + i * 110
        br.add([{"value": v, "conf": 0.9, "x": 600, "y": 300, "h": 20}], t,
               ["+" + f"{v:,}", "Hiveblood"])
        br.settle(t + 2)
    br.last_found = now
    br.set_tree(100000, now - 690)
    from .debuginfo import breach_report
    app.debug.add(breach_report(br, now))
    app.show("br")
