"""Platform flags, settings paths, logging and network helpers shared by every module."""
import os
import subprocess
import sys

try:
    import hid  # noqa: F401  (checked here so a missing package gives one clear message)
    import PIL  # noqa: F401
except ImportError:
    sys.exit("Missing dependencies: pip3 install hidapi pillow pynput psutil")
try:
    import psutil
except ImportError:
    psutil = None
    print("Tip: pip3 install psutil  (needed for CPU / memory / battery keys)")



IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")
PORT = int(os.environ.get("AJAZZ_PORT", "8765"))
# --verbose (or AJAZZ_VERBOSE=1) logs every front-app change and automatic page switch.
VERBOSE = "--verbose" in sys.argv or os.environ.get("AJAZZ_VERBOSE", "") not in ("", "0")


def debug(msg):
    if VERBOSE:
        print(msg)


if IS_WIN:
    DATA_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "AjazzDeck")
elif IS_MAC:
    DATA_DIR = os.path.expanduser("~/Library/Application Support/AjazzDeck")
else:
    DATA_DIR = os.path.expanduser("~/.config/AjazzDeck")
DATA_DIR = os.environ.get("AJAZZ_DATA", DATA_DIR)
ICON_DIR = os.path.join(DATA_DIR, "icons")
CONFIG_PATH = os.path.join(DATA_DIR, "config.json")


def icon_path(name):
    return os.path.join(ICON_DIR, os.path.basename(name)) if name else ""



def http_get(url, timeout=15) -> bytes:
    """GET a URL; falls back to system curl (python.org Python on macOS often
    lacks SSL certificates until 'Install Certificates' is run)."""
    import urllib.request
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ajazz-deck/3"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception as first:
        try:
            out = subprocess.run(["curl", "-fsSL", "--max-time", str(timeout), url],
                                 capture_output=True, timeout=timeout + 5)
            if out.returncode == 0:
                return out.stdout
        except Exception:
            pass
        raise first
