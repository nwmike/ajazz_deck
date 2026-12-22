# ajazz_deck

An open-source driver and browser-based editor for the **Ajazz AKP153E** stream deck
(15 LCD keys plus a side LCD strip). It talks to the deck directly over USB HID, so you
don't need the vendor's closed-source app.

![The AKP153E running ajazz_deck: Home page with app, clipboard and media keys, and the current track on the side strip](docs/img/deck_home_classic.jpg)

> **Status:** used daily on macOS (Apple silicon, Python 3.12). **Windows 11 is untested**
> (the code paths exist; reports welcome). Linux is untested but probably close (needs a
> udev rule, see below). Only the AKP153**E** has been measured. Other Ajazz/Mirabox
> models may need changes: please [open an issue](../../issues/new/choose).

## Features

- **Browser editor** at `http://localhost:8765`: pages, drag keys to swap them, upload
  icons or use app icons, a searchable library of 7,000+ Material Design Icons, and a
  shortcut recorder.
- **Actions:** open an app, file or URL; send a keyboard shortcut or media key; type
  text; run a shell command; switch pages.
- **Pages that follow the app in front.** Give a page a list of apps (names or bundle IDs)
  and it appears when one of them is in front. Browsing, Music, Coding and (on macOS)
  Finder and Xcode presets are included; edit or delete them.
- **Live keys:** now playing (Apple Music, Spotify), weather (Open-Meteo, no API key),
  CPU, memory, battery, clock, the folder open in Finder, Xcode build status
  (building, OK, warnings, errors, failed tests), and the browser's current tab (Safari,
  Chrome, Arc, Brave, Edge; private windows stay hidden).
- **Side strip:** the current folder, Xcode build or browser tab while that app is in front, the current track while
  music plays, system status otherwise; or a fixed clock, weather, text or image.
- **Two themes:** *Future* (dark HUD) and *Classic* (solid-color keys).
- Starts at login on macOS (`install_mac.sh`). Reconnects by itself if the deck is unplugged.

| Future theme | Browsing page | Music page |
|---|---|---|
| ![Home page in the Future theme](docs/img/deck_home_future.jpg) | ![Browsing page: back, forward, tabs, zoom](docs/img/deck_browsing.jpg) | ![Music page: now playing, transport and volume keys](docs/img/deck_music.jpg) |

## Quick start

Requires Python 3.9+.

```bash
git clone https://github.com/nwmike/ajazz_deck.git
cd ajazz_deck
pip3 install -r requirements.txt     # hidapi pillow pynput psutil
python3 ajazz_deck.py --open         # starts the driver and opens the editor
```

Close the vendor app first: only one program can own the deck at a time.

### macOS app (menu bar)

For Apple silicon Macs, macOS 13 or later. No Python needed:

1. Download the zip from the [latest release](../../releases/latest) and open it.
2. Move **Ajazz Deck** to **Applications** and open it.

It lives in the menu bar: deck status, **Open Editor**, **Start at Login**, **Show Log** and
**Quit**. It uses the same settings folder as the script, and offers to replace the
start-at-login script if you installed that. Grant the permissions below to **Ajazz Deck**
instead of Python. The released app is signed and notarized by Apple.

To build it yourself, for the kind of Mac you build it on:

```bash
bash packaging/mac/build.sh      # makes dist/Ajazz Deck.app and a zip
```

After a rebuild, macOS may ask for permissions again; set `SIGN_ID` to your own signing
certificate to avoid that (the build then contains the certificate's name).

### macOS: start at login (script)

```bash
bash install_mac.sh              # install (and start now)
bash install_mac.sh uninstall    # remove
tail -f ~/Library/Logs/ajazz_deck.log
```

### Windows 11 (untested)

```powershell
py -m pip install -r requirements.txt
py ajazz_deck.py --open
```

Now playing isn't implemented on Windows yet, and there is no start-at-login script yet.
See [the roadmap](docs/ROADMAP.md).

#### Microsoft Flight Simulator (not yet tried with the real simulator)

A **Flight** page for small propeller planes appears while the simulator is in front: flaps,
trim, lights, parking brake, fuel pump, pitot heat and fuel, with speed, altitude, heading and
climb on the side strip. It needs `SimConnect.dll` from the simulator's free SDK: install the
SDK, or copy the DLL to `%APPDATA%\AjazzDeck\`.

### Linux (untested)

Give your user access to the deck with a udev rule, then replug it:

```bash
echo 'SUBSYSTEM=="hidraw", ATTRS{idVendor}=="0300", ATTRS{idProduct}=="3010", MODE="0660", TAG+="uaccess"' \
  | sudo tee /etc/udev/rules.d/70-ajazz-akp153e.rules
sudo udevadm control --reload-rules
```

Automatic page switching isn't supported on Linux.

## Permissions (macOS)

macOS asks for these the first time each one is needed. If it doesn't, add them by hand
in **System Settings → Privacy & Security**:

| Permission | Why | What to allow |
|---|---|---|
| **Allow accessories to connect** | The deck doesn't show up until this is allowed. | Approve the deck when prompted. |
| **Accessibility** | Shortcut and "type text" keys. | The Python app that runs the driver. Under launchd that's `…/Python.framework/Versions/3.x/Resources/Python.app`: press **+**, then **Cmd+Shift+G** to paste the path. `install_mac.sh` prints the exact path. |
| **Automation** | Now playing, the Finder folder, and a fallback for detecting the app in front. | Python → Music, Spotify, Finder, Xcode, Safari/Chrome, System Events. |

## Settings

Everything you change in the editor is saved to one folder, wherever the script lives:

- macOS: `~/Library/Application Support/AjazzDeck/`
- Windows: `%APPDATA%\AjazzDeck\`

`config.json` is plain JSON. The driver notices hand edits and applies them. Icons you
upload go in `icons/` beside it.

Options: `--open` opens the editor in your browser; `--verbose` logs every app switch and
automatic page change. The environment variables `AJAZZ_PORT` (default `8765`),
`AJAZZ_DATA` (settings folder) and `AJAZZ_VERBOSE=1` do the same without flags.

The editor only listens on `127.0.0.1` and rejects requests from other sites, because
keys can run shell commands.

## Troubleshooting

| Symptom | Fix |
|---|---|
| "Waiting for deck" / deck not detected | macOS: allow it under **Allow accessories to connect**, then replug. Close the vendor app. Run `python3 tools/ajazz_probe.py list` (with the driver stopped) to see what the OS reports. |
| Keys stay blank or show garbage | Probably a different hardware revision (packet size or image format). Open a [device report](../../issues/new/choose) with the `list` output. |
| Shortcut / text keys do nothing | Grant **Accessibility** to the exact Python the driver runs with (see above), then restart the driver. |
| Shortcut keys stop working after replacing the Mac app | Quit the app, remove **Ajazz Deck** from the **Accessibility** list with **–** (switching it off and on isn't enough), add it again with **+**, then reopen it. |
| Now playing is empty | Grant **Automation** for Music/Spotify. It only asks apps that are already running. |
| "Port 8765 is busy" | The driver is already running (maybe at login). Use that one, or set `AJAZZ_PORT`. |
| The deck leaves the page I picked | After 15 s without a key press it returns to the front app's page. Change or turn that off with **Return after** at the top of the editor. |
| Pages don't switch with the app | Check the page's app list in the editor against the name or bundle ID in the `Front app:` lines that `python3 ajazz_deck.py --verbose` prints. |

## Development

```bash
pip3 install pytest
python3 -m pytest tests                 # config migration, page switching, rendering, key presses
python3 tests/render_pages.py out/      # renders every page in both themes to PNGs
```

Both use the fake `hid` module in `tests/fakehid/`, so no hardware is needed. The code is in
`ajazz_deck/`, one module per concern (`device`, `render`, `live`, `server`, …);
`ajazz_deck.py` only launches it. Everything
known about the hardware is in **[docs/PROTOCOL.md](docs/PROTOCOL.md)**, and
`tools/ajazz_probe.py` reproduces each measurement. Planned work is in
[docs/ROADMAP.md](docs/ROADMAP.md).

## Credits

This project builds on earlier work on the original AKP153:

- [OpenDeck](https://github.com/nekename/OpenDeck) and its AKP153 plugin
- the [`mirajazz`](https://crates.io/crates/mirajazz) Rust crate
- `pyajazz`
- ZCube's AKP153 protocol notes

The E revision differs (1024-byte packets, 100 px keys, a different HID usage), which is
why this driver exists. Icons are from [Material Design Icons](https://pictogrammers.com/library/mdi/);
weather data from [Open-Meteo](https://open-meteo.com/).

Not affiliated with Ajazz or Mirabox.

## License

[MIT](LICENSE)
