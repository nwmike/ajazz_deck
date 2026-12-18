"""Installed-app discovery and app-icon extraction for the editor."""
import glob
import os
import plistlib
import re
import shutil
import subprocess
import tempfile

from .common import ICON_DIR, IS_MAC, IS_WIN

def list_apps():
    apps = []
    if IS_MAC:
        pats = ["/Applications/*.app", "/Applications/*/*.app",
                "/System/Applications/*.app", "/System/Applications/Utilities/*.app",
                os.path.expanduser("~/Applications/*.app")]
        for pat in pats:
            for p in glob.glob(pat):
                apps.append({"name": os.path.basename(p)[:-4], "path": p})
    elif IS_WIN:
        roots = [os.path.join(os.environ.get("ProgramData", ""), r"Microsoft\Windows\Start Menu\Programs"),
                 os.path.join(os.environ.get("APPDATA", ""), r"Microsoft\Windows\Start Menu\Programs")]
        for r in roots:
            for p in glob.glob(os.path.join(r, "**", "*.lnk"), recursive=True):
                n = os.path.basename(p)[:-4]
                if "uninstall" not in n.lower():
                    apps.append({"name": n, "path": p})
    seen, out = set(), []
    for a in sorted(apps, key=lambda a: a["name"].lower()):
        if a["name"].lower() not in seen:
            seen.add(a["name"].lower())
            out.append(a)
    return out


def safe_name(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s).strip("_") or "icon"


def app_icon(app_path: str):
    """Extract an app's icon to ICON_DIR. Returns file name or None."""
    out_name = safe_name(os.path.basename(app_path).rsplit(".", 1)[0]) + ".png"
    out = os.path.join(ICON_DIR, out_name)
    if IS_MAC and app_path.endswith(".app"):
        try:
            with open(os.path.join(app_path, "Contents", "Info.plist"), "rb") as f:
                info = plistlib.load(f)
            name = info.get("CFBundleIconFile") or ""
            if name:
                if not name.endswith(".icns"):
                    name += ".icns"
                icns = os.path.join(app_path, "Contents", "Resources", name)
                if os.path.exists(icns):
                    subprocess.run(["sips", "-s", "format", "png", "-Z", "256", icns, "--out", out],
                                   capture_output=True, timeout=15)
        except Exception:
            pass
        if not os.path.exists(out):
            tmp = tempfile.mkdtemp()
            try:
                subprocess.run(["qlmanage", "-t", "-s", "256", "-o", tmp, app_path],
                               capture_output=True, timeout=15)
                pngs = glob.glob(os.path.join(tmp, "*.png"))
                if pngs:
                    shutil.move(pngs[0], out)
            except Exception:
                pass
            finally:
                shutil.rmtree(tmp, ignore_errors=True)
    elif IS_WIN:
        try:
            q = app_path.replace("'", "''")
            o = out.replace("'", "''")
            ps = ("Add-Type -AssemblyName System.Drawing;"
                  f"$i=[System.Drawing.Icon]::ExtractAssociatedIcon('{q}');"
                  f"$i.ToBitmap().Save('{o}',[System.Drawing.Imaging.ImageFormat]::Png)")
            subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, timeout=15)
        except Exception:
            pass
    return out_name if os.path.exists(out) else None
