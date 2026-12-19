"""Starts Lucky's POE2 Utility Tools, and undoes a bad update.

After an automatic update the previous version is kept as luckys_tools.prev.
If the new version fails to start twice in a row, this launcher puts the
previous version back and remembers not to install the bad one again.
Keep this file small and free of imports from the app, so it keeps working
even when the app's own code is broken.
"""

import json
import runpy
import shutil
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
PENDING = DATA / "update_pending.json"
MAX_FAILED_STARTS = 2


def note(text):
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        with (DATA / "update.log").open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


def check_pending_update():
    if not PENDING.exists():
        return
    try:
        info = json.loads(PENDING.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = {}
    prev = HERE / "luckys_tools.prev"
    if info.get("boots", 0) >= MAX_FAILED_STARTS and prev.exists():
        bad = HERE / "luckys_tools.bad"
        shutil.rmtree(bad, ignore_errors=True)
        try:
            (HERE / "luckys_tools").rename(bad)
            prev.rename(HERE / "luckys_tools")
        except OSError as exc:
            note(f"Rollback failed: {exc}")
            return
        (DATA / "skip_version.txt").write_text(str(info.get("to", "")), encoding="utf-8")
        PENDING.unlink()
        note(f"Version {info.get('to')} failed to start {MAX_FAILED_STARTS} times; "
             f"went back to {info.get('from')}.")
        return
    info["boots"] = info.get("boots", 0) + 1
    try:
        PENDING.write_text(json.dumps(info), encoding="utf-8")
    except OSError:
        pass


def main():
    import os
    os.environ["LUCKYS_LAUNCHED"] = "1"
    check_pending_update()
    sys.path.insert(0, str(HERE))
    runpy.run_module("luckys_tools", run_name="__main__", alter_sys=True)


if __name__ == "__main__":
    main()
