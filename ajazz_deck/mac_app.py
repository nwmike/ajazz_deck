"""Menu-bar app for macOS (what packaging/mac/build.sh bundles as "Ajazz Deck.app").

AppKit owns the main thread; the device loop runs on its own thread. Run it unbundled with
`python3 -m ajazz_deck.mac_app` ("Start at Login" only works from the bundled app).
"""
import os
import subprocess
import sys
import threading
import time
import traceback

LOG_PATH = os.path.expanduser("~/Library/Logs/ajazz_deck.log")
AGENT = "io.github.nwmike.ajazzdeck"   # LaunchAgent label used by install_mac.sh
AGENT_PLIST = os.path.expanduser(f"~/Library/LaunchAgents/{AGENT}.plist")
BUNDLED = bool(getattr(sys, "frozen", False))
MAX_LOG = 2_000_000

if BUNDLED:
    # A windowed app has no terminal: log to the same file install_mac.sh uses.
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    _big = os.path.exists(LOG_PATH) and os.path.getsize(LOG_PATH) > MAX_LOG
    sys.stdout = sys.stderr = open(LOG_PATH, "w" if _big else "a", buffering=1, encoding="utf-8")
    # Apps opened from Finder get a bare PATH; "Run command" keys expect Homebrew's tools.
    os.environ["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")

import objc  # noqa: E402
from AppKit import (NSAlert, NSAlertFirstButtonReturn, NSApplication,  # noqa: E402
                    NSApplicationActivationPolicyAccessory, NSImage, NSMenu, NSMenuItem,
                    NSStatusBar, NSVariableStatusItemLength, NSWorkspace)
from Foundation import NSURL, NSBundle, NSObject, NSTimer  # noqa: E402

from . import actions  # noqa: E402
from .common import DATA_DIR, PORT  # noqa: E402
from .config import load_config  # noqa: E402
from .live import front_loop, live_loop  # noqa: E402
from .render import mdi_names  # noqa: E402
from .runner import device_loop  # noqa: E402
from .server import start_server  # noqa: E402
from .state import State  # noqa: E402

EDITOR_URL = f"http://localhost:{PORT}"


def open_url(url):
    NSWorkspace.sharedWorkspace().openURL_(NSURL.URLWithString_(url))


def ask(title, text, *buttons):
    """Show an alert; True if the first button was clicked."""
    NSApplication.sharedApplication().activateIgnoringOtherApps_(True)
    a = NSAlert.alloc().init()
    a.setMessageText_(title)
    a.setInformativeText_(text)
    for b in buttons:
        a.addButtonWithTitle_(b)
    return a.runModal() == NSAlertFirstButtonReturn


def login_service():
    """macOS's login-item object for this app (macOS 13+), or None."""
    if not BUNDLED:
        return None
    try:
        # Not objc.loadBundle: it wraps every class in the process (~200 MB).
        NSBundle.bundleWithPath_("/System/Library/Frameworks/ServiceManagement.framework").load()
        for sel in (b"registerAndReturnError:", b"unregisterAndReturnError:"):
            objc.registerMetaDataForSelector(b"SMAppService", sel, {
                "retval": {"type": objc._C_NSBOOL}, "arguments": {2: {"type_modifier": objc._C_OUT}}})
        return objc.lookUpClass("SMAppService").mainAppService()
    except Exception as e:
        print(f"Start at Login unavailable: {e}")
        return None


def set_login(service, on):
    fn = service.registerAndReturnError_ if on else service.unregisterAndReturnError_
    ok, err = fn(None)
    if not ok:
        print(f"Start at Login: {err}")
    return ok


def replace_script_install():
    """The start-at-login script (install_mac.sh) would fight over the deck: offer to replace
    it. True if the app may go on."""
    if not os.path.exists(AGENT_PLIST):
        return True
    if not ask("Replace the start-at-login script?",
               "The deck is already run by install_mac.sh at login. Only one can use the deck, so "
               "the app needs to remove that. Your pages and settings are kept.", "Replace", "Quit"):
        return False
    subprocess.run(["launchctl", "bootout", f"gui/{os.getuid()}/{AGENT}"], capture_output=True, timeout=20)
    os.remove(AGENT_PLIST)
    print("Removed the start-at-login script (replaced by the app).")
    return True


def serve(state):
    """Start the editor; retries briefly while a driver that just quit lets go of the port."""
    for left in range(10, -1, -1):
        try:
            start_server(state)
            return True
        except OSError as e:
            if not left:
                print(f"Port {PORT} is busy ({e})")
                return False
            time.sleep(0.3)


def run_forever(name, fn, *args):
    """A daemon thread that restarts fn if it crashes (launchd isn't watching the app)."""
    def loop():
        while True:
            try:
                fn(*args)
            except Exception:
                traceback.print_exc()
            time.sleep(5)
    threading.Thread(target=loop, name=name, daemon=True).start()


class AppDelegate(NSObject):
    def applicationDidFinishLaunching_(self, _):
        if not replace_script_install():
            return NSApplication.sharedApplication().terminate_(None)
        self.state = State(load_config())
        print(f"Settings folder: {DATA_DIR}")
        if not serve(self.state):
            ask("Ajazz Deck is already running",
                f"Something else is using port {PORT}, most likely another copy of the driver.", "OK")
            return NSApplication.sharedApplication().terminate_(None)
        self.build_menu()
        try:
            from ApplicationServices import AXIsProcessTrustedWithOptions, kAXTrustedCheckOptionPrompt
            AXIsProcessTrustedWithOptions({kAXTrustedCheckOptionPrompt: True})   # shortcut keys
            # Its keyboard-layout lookup must happen on the main thread of an app.
            actions._keyboard()
        except Exception as e:
            print(f"Shortcut keys unavailable: {e}")
        threading.Thread(target=mdi_names, daemon=True).start()
        run_forever("front", front_loop, self.state)
        run_forever("live", live_loop, self.state)
        run_forever("device", device_loop, self.state)

    @objc.python_method
    def item(self, title, action=None, key=""):
        it = self.menu.addItemWithTitle_action_keyEquivalent_(title, action, key)
        if action:
            it.setTarget_(self)
        return it

    @objc.python_method
    def build_menu(self):
        self.menu = NSMenu.alloc().init()
        self.menu.setAutoenablesItems_(False)
        self.status = self.item("Looking for the deck…")
        self.status.setEnabled_(False)
        self.menu.addItem_(NSMenuItem.separatorItem())
        self.item("Open Editor", "openEditor:", "e")
        self.login = self.item("Start at Login", "toggleLogin:")
        self.service = login_service()
        self.login.setEnabled_(self.service is not None)
        self.item("Show Log", "showLog:")
        self.menu.addItem_(NSMenuItem.separatorItem())
        self.item("Quit Ajazz Deck", "quit:", "q")
        self.menu.setDelegate_(self)
        self.bar = NSStatusBar.systemStatusBar().statusItemWithLength_(NSVariableStatusItemLength)
        img = NSImage.imageWithSystemSymbolName_accessibilityDescription_("square.grid.3x2.fill", "Ajazz Deck")
        if img:
            self.bar.button().setImage_(img)
        else:
            self.bar.button().setTitle_("Deck")
        self.bar.setMenu_(self.menu)
        self.timer = NSTimer.scheduledTimerWithTimeInterval_target_selector_userInfo_repeats_(
            2.0, self, "refresh:", None, True)

    def refresh_(self, _):
        on = self.state.connected
        self.status.setTitle_("Deck connected" if on else "Deck not connected")
        self.bar.button().setAppearsDisabled_(not on)

    def menuWillOpen_(self, _):
        self.refresh_(None)
        if self.service is not None:
            self.login.setState_(1 if self.service.status() == 1 else 0)   # 1 = enabled

    def openEditor_(self, _):
        open_url(EDITOR_URL)

    def toggleLogin_(self, _):
        if not set_login(self.service, self.service.status() != 1):
            ask("Couldn't change Start at Login",
                "Move Ajazz Deck to your Applications folder and try again.", "OK")

    def showLog_(self, _):
        subprocess.Popen(["open", LOG_PATH])

    def quit_(self, _):
        NSApplication.sharedApplication().terminate_(None)

    def applicationShouldHandleReopen_hasVisibleWindows_(self, _app, _visible):
        open_url(EDITOR_URL)   # opening the app again while it runs
        return False


def main():
    app = NSApplication.sharedApplication()
    app.setActivationPolicy_(NSApplicationActivationPolicyAccessory)
    delegate = AppDelegate.alloc().init()   # kept alive by this frame
    app.setDelegate_(delegate)
    app.run()


if __name__ == "__main__":
    main()
