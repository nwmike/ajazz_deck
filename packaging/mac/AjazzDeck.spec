# PyInstaller recipe for "Ajazz Deck.app". Run it through build.sh.
import os

ROOT = os.path.abspath(os.path.join(SPECPATH, "..", ".."))
VERSION = os.environ.get("AJAZZ_VERSION", "0.0.0")

a = Analysis(
    [os.path.join(SPECPATH, "launch.py")],
    pathex=[ROOT],
    datas=[(os.path.join(ROOT, "ajazz_deck", "editor.html"), "ajazz_deck")],
    hiddenimports=["pynput.keyboard._darwin", "pynput.mouse._darwin"],   # picked at run time
    excludes=["tkinter"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="Ajazz Deck", console=False)
coll = COLLECT(exe, a.binaries, a.datas, name="Ajazz Deck")
app = BUNDLE(
    coll,
    name="Ajazz Deck.app",
    icon=os.environ["AJAZZ_ICON"],
    bundle_identifier="io.github.nwmike.ajazzdeck.app",
    version=VERSION,
    info_plist={
        "LSUIElement": True,                 # menu bar only, no Dock icon
        "LSMinimumSystemVersion": "13.0",    # SMAppService (Start at Login)
        "NSHumanReadableCopyright": "MIT License",
        "NSAppleEventsUsageDescription":
            "Shows the current song, folder, build or browser tab on your deck.",
    },
)
