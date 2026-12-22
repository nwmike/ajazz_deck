"""Entry point: python3 ajazz_deck.py, or python3 -m ajazz_deck."""
import os
import sys
import threading
import webbrowser

from .common import DATA_DIR, PORT
from .config import load_config
from .live import front_loop, live_loop
from .render import mdi_names
from .runner import device_loop
from .sim import sim_loop
from .server import start_server
from .state import State

def main():
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # repo root
    legacy = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1].endswith(".json") else \
        os.path.join(here, "deck_config.json")
    state = State(load_config(legacy))
    print(f"Settings folder: {DATA_DIR}")
    try:
        start_server(state)
    except OSError as e:
        sys.exit(f"Port {PORT} is busy - is the driver already running? ({e})")
    threading.Thread(target=mdi_names, daemon=True).start()
    threading.Thread(target=front_loop, args=(state,), daemon=True).start()
    threading.Thread(target=live_loop, args=(state,), daemon=True).start()
    threading.Thread(target=sim_loop, args=(state,), daemon=True).start()
    if "--open" in sys.argv:
        webbrowser.open(f"http://localhost:{PORT}")
    try:
        device_loop(state)
    except KeyboardInterrupt:
        print("Bye.")


if __name__ == "__main__":
    main()
