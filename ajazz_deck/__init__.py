"""ajazz_deck - open-source, context-aware driver + browser editor for the Ajazz AKP153E.
Tested on macOS; Windows 11 support is written but untested. No vendor software needed.

Run:     python3 ajazz_deck.py          (or: python3 -m ajazz_deck)
Edit:    open http://localhost:8765

Modules, in dependency order:
    common   platform flags, settings paths, debug(), http_get()
    device   key numbering + the Deck class (USB HID)       see docs/PROTOCOL.md
    config   presets, DEFAULT_CONFIG, migrate(), load/save
    live     front app, now playing, stats, weather, live_loop thread
    render   fonts, MDI icons, render_key(), render_side()
    sim      Microsoft Flight Simulator over SimConnect (Windows)
    apps     installed apps + app icons (editor)
    actions  run_action(): open, keys, text, shell, page, editor
    state    State + snapshot()
    server   localhost-only editor (editor.html) + JSON API + previews
    runner   device_loop(): paint, key presses, reconnect, config.json watch
    __main__ main()

Settings live in one folder, independent of where this code is:
    macOS:   ~/Library/Application Support/AjazzDeck/
    Windows: %APPDATA%\\AjazzDeck\\
"""
