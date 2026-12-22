"""Check GitHub for a newer version and install it in place.

The version on the main branch (luckys_tools/__init__.py) is compared with
yours. Only public files of this repository are requested from api.github.com. Your data folder (settings, grades, logs) is never touched by
an update.
"""

import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from . import __version__
from .core import APP_DIR, DATA_DIR, is_windows

REPO = "luckyajinn/luckys-poe2-utility-tools"
BRANCH = "main"
API = f"https://api.github.com/repos/{REPO}/contents/luckys_tools/__init__.py?ref={BRANCH}"
RELEASES_PAGE = f"https://github.com/{REPO}"
KEEP = {"data", ".git", "luckys_tools.prev", "luckys_tools.bad", "python",
        "unins000.exe", "unins000.dat"}   # never touched by an update
PENDING = DATA_DIR / "update_pending.json"     # removed once the new version runs fine
SKIP = DATA_DIR / "skip_version.txt"           # a version that was rolled back


def parse_version(text):
    nums = re.findall(r"\d+", text or "")
    return tuple(int(n) for n in nums[:3]) or (0,)


def latest_release(timeout=10):
    """Return {"version", "zip", "notes", "page"} for the main branch, or None."""
    req = urllib.request.Request(API, headers={
        "Accept": "application/vnd.github.raw+json",
        "User-Agent": "luckys-poe2-utility-tools-updater"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        text = r.read().decode("utf-8", "replace")
    m = re.search(r"__version__\s*=\s*[\"']([^\"']+)", text)
    if not m:
        return None
    return {"version": m.group(1),
            "zip": f"https://api.github.com/repos/{REPO}/zipball/{BRANCH}",
            "notes": "",
            "page": RELEASES_PAGE}


def skipped_version():
    try:
        return SKIP.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def is_newer(release):
    """True for a higher version that was not rolled back before."""
    if not release or release["version"] == skipped_version():
        return False
    return parse_version(release["version"]) > parse_version(__version__)


def install(release, timeout=60):
    """Download the release and copy it over this folder. Returns a status message."""
    if PENDING.exists() and (APP_DIR / "luckys_tools.prev").exists():
        info = {}
        try:
            info = json.loads(PENDING.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass
        if info.get("to") != __version__:
            # An earlier update has not been started yet; installing over it
            # would replace the only known good copy in luckys_tools.prev.
            raise RuntimeError("An update is already installed. Restart the app first.")
        confirm_update()             # this version runs: the backup can go
    req = urllib.request.Request(release["zip"], headers={
        "User-Agent": "luckys-poe2-utility-tools-updater"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        blob = r.read()
    old_reqs = (APP_DIR / "requirements.txt").read_text(encoding="utf-8") \
        if (APP_DIR / "requirements.txt").exists() else ""

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        with zipfile.ZipFile(io.BytesIO(blob)) as z:
            for name in z.namelist():                  # refuse paths that escape
                if not (tmp / name).resolve().is_relative_to(tmp.resolve()):
                    raise ValueError("Update archive has an unsafe path.")
            z.extractall(tmp)
        roots = [p for p in tmp.iterdir() if p.is_dir()]
        if len(roots) != 1 or not (roots[0] / "luckys_tools" / "__init__.py").exists():
            raise ValueError("Update archive does not look like this app.")
        src = roots[0]

        # New Python packages first, so a pip failure leaves the old version
        # untouched and still working.
        new_reqs = src / "requirements.txt"
        if new_reqs.exists() and new_reqs.read_text(encoding="utf-8") != old_reqs:
            install_requirements(new_reqs)

        # Replace the code package as a whole, so removed files go away too.
        # The old package is kept as luckys_tools.prev until the new version
        # has run for a while; launch.py rolls back to it after failed starts.
        pkg = APP_DIR / "luckys_tools"
        backup = APP_DIR / "luckys_tools.prev"
        if backup.exists():
            shutil.rmtree(backup)
        # Written before the swap: if the PC dies mid-copy, launch.py sees the
        # marker and a missing package, and restores luckys_tools.prev.
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        PENDING.write_text(json.dumps({"from": __version__, "to": release["version"],
                                       "failures": 0}), encoding="utf-8")
        pkg.rename(backup)
        try:
            shutil.copytree(src / "luckys_tools", pkg)
        except Exception:
            if pkg.exists():
                shutil.rmtree(pkg)
            backup.rename(pkg)
            PENDING.unlink()
            raise

        for item in src.iterdir():
            if item.name in KEEP or item.name == "luckys_tools":
                continue
            dest = APP_DIR / item.name
            if item.is_dir():
                if dest.exists():
                    shutil.rmtree(dest)
                shutil.copytree(item, dest)
            else:
                shutil.copy2(item, dest)

    return f"Updated to {release['version']}. Restart to use it."


def python_console_exe():
    """python.exe next to pythonw.exe, so pip runs normally."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        alt = exe.with_name("python.exe")
        if alt.exists():
            return str(alt)
    return str(exe)


def install_requirements(path=None):
    flags = 0x08000000 if is_windows() else 0      # CREATE_NO_WINDOW
    subprocess.run([python_console_exe(), "-m", "pip", "install", "-r",
                    str(path or APP_DIR / "requirements.txt")],
                   cwd=APP_DIR, check=True, creationflags=flags, timeout=600)


def confirm_update():
    """The running version started and ran fine: forget the backup."""
    if PENDING.exists():
        try:
            info = json.loads(PENDING.read_text(encoding="utf-8"))
            if info.get("to") != __version__:
                return               # the pending update is not the one running
            PENDING.unlink()
        except (OSError, ValueError):
            return
        shutil.rmtree(APP_DIR / "luckys_tools.prev", ignore_errors=True)


def launch_command():
    launcher = APP_DIR / "launch.py"
    if launcher.exists():
        return [sys.executable, str(launcher)]
    return [sys.executable, "-m", "luckys_tools"]


def restart():
    """Start a fresh copy of the app. The caller closes this one."""
    import os
    env = dict(os.environ)
    env.pop("LUCKYS_LAUNCHED", None)
    env["LUCKYS_RESTART"] = "1"          # wait for this copy to close
    subprocess.Popen(launch_command(), cwd=APP_DIR, env=env)
