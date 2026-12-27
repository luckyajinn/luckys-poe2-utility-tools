"""Start Lucky's POE2 Utility Tools.

  python -m luckys_tools                      start the overlay
  python -m luckys_tools --demo               start with sample data, no hotkeys
  python -m luckys_tools --test-exchange IMG  read a Currency Exchange screenshot
  python -m luckys_tools --test-logbook IMG   read an Island Rumours screenshot
  python -m luckys_tools --test-digits DIR    read the number samples in DIR
"""

import json
import sys


def test_digits(folder):
    """Read card_<n>.png (an order quantity) and slot_<n>_*.png (a stash slot)
    with this install's OCR. Fails on any wrong number, or if under 3 in 4
    read at all: a missing number is shown as such, a wrong one misleads."""
    from pathlib import Path
    import numpy as np
    from .core import load_image, read_number
    from .stash import read_count
    files = sorted(Path(folder).glob("*.png"))
    wrong = read = 0
    for f in files:
        want = int(f.stem.split("_")[1])
        img = np.asarray(load_image(str(f)))[..., :3]
        if f.stem.startswith("card"):
            got = read_number(img)
        else:
            got = read_count(img, (0, 0, img.shape[1], img.shape[0]), [], read_number)
        read += got is not None
        wrong += got is not None and got != want
        print(f"{f.name}: want {want}, got {got}")
    print(f"{read} of {len(files)} read, {wrong} wrong")
    return 1 if wrong or read < 0.75 * len(files) else 0


def test_breach(folder):
    """Read hiveblood_<n>.png (a Hiveblood popup, loot labels and all) with
    this install's OCR. Fails on any wrong amount, or if none is read. A
    popup whose word the OCR joined to a label is missed by design."""
    from pathlib import Path
    import numpy as np
    from .breach import read_popups
    from .core import load_image, ocr_boxes, read_number_scored
    bad = read = 0
    files = sorted(Path(folder).glob("hiveblood_*.png"))
    for f in files:
        want = int(f.stem.split("_")[1])
        img = np.asarray(load_image(str(f)))[..., :3]
        got = sorted({r["value"] for r in read_popups(img, ocr_boxes(img), read_number_scored)})
        bad += bool(got) and got != [want]
        read += got == [want]
        print(f"{f.name}: want {want}, got {got or 'nothing (missed)'}")
    from .breach import parse_tree
    for f in sorted(Path(folder).glob("tree_*.png")):
        want = int(f.stem.split("_")[1])
        got = parse_tree(ocr_boxes(np.asarray(load_image(str(f)))[..., :3]))
        bad += got != want
        print(f"{f.name}: want tree {want}, got {got}")
    print(f"{read} of {len(files)} popups read, {bad} wrong")
    return 1 if bad or not read else 0


def load_launcher():
    """launch.py next to the package, loaded without running it."""
    import importlib.util
    from pathlib import Path
    launcher = Path(__file__).resolve().parent.parent / "launch.py"
    if not launcher.exists():
        return None
    spec = importlib.util.spec_from_file_location("luckys_launch", launcher)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def guard_start():
    """Started without launch.py (older shortcuts): do its checks here.

    Returns the launcher module, or exits when another copy is running or an
    update was just rolled back (then the old version is started fresh).
    """
    import os
    import subprocess
    if os.environ.get("LUCKYS_LAUNCHED"):
        return None
    try:
        mod = load_launcher()
    except Exception:
        return None
    if mod is None:
        return None
    wait = 15.0 if os.environ.pop("LUCKYS_RESTART", None) else 0.0
    if not mod.single_instance(wait):
        sys.exit(0)
    if mod.check_pending_update():
        subprocess.Popen([sys.executable, "-m", "luckys_tools"], cwd=str(mod.HERE))
        sys.exit(0)
    return mod


def main(argv):
    if len(argv) == 2 and argv[0] == "--test-digits":
        sys.exit(test_digits(argv[1]))
    if len(argv) == 2 and argv[0] == "--test-breach":
        sys.exit(test_breach(argv[1]))
    if argv == ["--test-redraw"]:
        from .ui.redraw_check import run
        sys.exit(run())
    if len(argv) == 2 and argv[0] in ("--test-exchange", "--test-logbook"):
        from .core import load_image, ocr_boxes
        boxes = ocr_boxes(load_image(argv[1]))
        if argv[0] == "--test-exchange":
            from .exchange import parse_exchange, region_from_boxes
            print(json.dumps(parse_exchange(boxes), indent=2))
            print("region:", region_from_boxes(boxes))
        else:
            from .logbook import load_rumours, match_rumour, parse_panel
            panel = parse_panel(boxes)
            rumours = load_rumours()
            panel["matched"] = [match_rumour(r, rumours) for r in panel["rumours"]]
            print(json.dumps(panel, indent=2))
        return 0

    launcher = None if "--demo" in argv else guard_start()
    from .core import dpi_aware, load_config
    from .logbook import load_rumours
    from .ui import App
    dpi_aware()
    demo = "--demo" in argv
    cfg = load_config()
    try:
        app = App(cfg, load_rumours(), demo=demo)
    except Exception:
        if launcher:                     # launch.py records this itself otherwise
            import traceback
            launcher.record_failure(traceback.format_exc())
        raise
    if demo:
        from .demo import fill
        fill(app, argv)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
