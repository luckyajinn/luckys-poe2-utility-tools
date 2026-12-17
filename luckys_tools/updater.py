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
from .core import APP_DIR, is_windows

REPO = "luckyajinn/luckys-poe2-utility-tools"
BRANCH = "main"
API = f"https://api.github.com/repos/{REPO}/contents/luckys_tools/__init__.py?ref={BRANCH}"
RELEASES_PAGE = f"https://github.com/{REPO}"
KEEP = {"data", ".git"}       # never replaced or removed by an update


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


def is_newer(release):
    return bool(release) and parse_version(release["version"]) > parse_version(__version__)


def install(release, timeout=60):
    """Download the release and copy it over this folder. Returns a status message."""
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
                target = (tmp / name).resolve()
                if not str(target).startswith(str(tmp.resolve())):
                    raise ValueError("Update archive has an unsafe path.")
            z.extractall(tmp)
        roots = [p for p in tmp.iterdir() if p.is_dir()]
        if len(roots) != 1 or not (roots[0] / "luckys_tools" / "__init__.py").exists():
            raise ValueError("Update archive does not look like this app.")
        src = roots[0]

        # Replace the code package as a whole, so removed files go away too.
        pkg = APP_DIR / "luckys_tools"
        backup = APP_DIR / "luckys_tools.old"
        if backup.exists():
            shutil.rmtree(backup)
        pkg.rename(backup)
        try:
            shutil.copytree(src / "luckys_tools", pkg)
        except Exception:
            if pkg.exists():
                shutil.rmtree(pkg)
            backup.rename(pkg)
            raise
        shutil.rmtree(backup, ignore_errors=True)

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

    new_reqs = (APP_DIR / "requirements.txt").read_text(encoding="utf-8") \
        if (APP_DIR / "requirements.txt").exists() else ""
    if new_reqs != old_reqs:
        install_requirements()
    return f"Updated to {release['version']}. Restart to use it."


def python_console_exe():
    """python.exe next to pythonw.exe, so pip runs normally."""
    exe = Path(sys.executable)
    if exe.name.lower() == "pythonw.exe":
        alt = exe.with_name("python.exe")
        if alt.exists():
            return str(alt)
    return str(exe)


def install_requirements():
    flags = 0x08000000 if is_windows() else 0      # CREATE_NO_WINDOW
    subprocess.run([python_console_exe(), "-m", "pip", "install", "-r",
                    str(APP_DIR / "requirements.txt")],
                   cwd=APP_DIR, check=True, creationflags=flags)


def restart():
    """Start a fresh copy of the app. The caller closes this one."""
    subprocess.Popen([sys.executable, "-m", "luckys_tools"], cwd=APP_DIR)
