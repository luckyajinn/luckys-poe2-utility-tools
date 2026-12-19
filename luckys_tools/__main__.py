"""Start Lucky's POE2 Utility Tools.

  python -m luckys_tools                      start the overlay
  python -m luckys_tools --demo               start with sample data, no hotkeys
  python -m luckys_tools --test-exchange IMG  read a Currency Exchange screenshot
  python -m luckys_tools --test-logbook IMG   read an Island Rumours screenshot
"""

import json
import sys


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
