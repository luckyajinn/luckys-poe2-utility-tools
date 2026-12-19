"""Starts Lucky's POE2 Utility Tools, and undoes a bad update.

After an automatic update the previous version is kept as luckys_tools.prev.
If the new version crashes while starting twice, this launcher puts the
previous version back and remembers not to install the bad one again. It
also makes sure only one copy of the app runs at a time.

Keep this file small and free of imports from the app, so it keeps working
even when the app's own code is broken.
"""

import json
import os
import runpy
import shutil
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
PENDING = DATA / "update_pending.json"
MAX_FAILED_STARTS = 2
_mutex = None


def note(text, name="update.log"):
    try:
        DATA.mkdir(parents=True, exist_ok=True)
        with (DATA / name).open("a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


def single_instance(wait=0.0):
    """True if no other copy is running (Windows only; elsewhere always True).

    After an update restart the old copy may still be closing, so the new one
    can wait a few seconds for it.
    """
    global _mutex
    if not sys.platform.startswith("win"):
        return True
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        kernel32.GetLastError.restype = ctypes.c_ulong
        deadline = time.time() + wait
        while True:
            handle = kernel32.CreateMutexW(None, False, "LuckysPOE2UtilityTools.SingleInstance")
            if kernel32.GetLastError() != 183:          # ERROR_ALREADY_EXISTS
                _mutex = handle
                return True
            kernel32.CloseHandle(handle)
            if time.time() >= deadline:
                return False
            time.sleep(0.5)
    except Exception:
        return True


def read_pending():
    try:
        return json.loads(PENDING.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def rollback(info, reason):
    prev = HERE / "luckys_tools.prev"
    if not prev.exists():
        return False
    pkg, bad = HERE / "luckys_tools", HERE / "luckys_tools.bad"
    shutil.rmtree(bad, ignore_errors=True)
    try:
        if pkg.exists():
            pkg.rename(bad)
        prev.rename(pkg)
    except OSError as exc:
        note(f"Rollback failed: {exc}")
        return False
    try:
        (DATA / "skip_version.txt").write_text(str(info.get("to", "")), encoding="utf-8")
        PENDING.unlink()
    except OSError:
        pass
    note(f"{reason} Went back from {info.get('to')} to {info.get('from')}.")
    return True


def check_pending_update():
    """Before starting: undo an update that broke. Returns True after a rollback."""
    info = read_pending()
    if info is None:
        return False
    if not (HERE / "luckys_tools" / "__init__.py").exists():
        return rollback(info, "The update was interrupted.")
    if info.get("failures", 0) >= MAX_FAILED_STARTS:
        return rollback(info, f"Version {info.get('to')} crashed {MAX_FAILED_STARTS} times "
                              f"while starting.")
    return False


def record_failure(exc_text):
    """The app crashed while starting: count it against a pending update."""
    note(exc_text, "error.log")
    info = read_pending()
    if info is None:
        return
    info["failures"] = info.get("failures", 0) + 1
    try:
        PENDING.write_text(json.dumps(info), encoding="utf-8")
    except OSError:
        pass


def main():
    os.environ["LUCKYS_LAUNCHED"] = "1"
    wait = 15.0 if os.environ.pop("LUCKYS_RESTART", None) else 0.0
    if not single_instance(wait):
        return                                          # already running
    check_pending_update()
    sys.path.insert(0, str(HERE))
    try:
        runpy.run_module("luckys_tools", run_name="__main__", alter_sys=True)
    except SystemExit:
        raise
    except BaseException:
        record_failure(traceback.format_exc())
        raise


if __name__ == "__main__":
    main()
