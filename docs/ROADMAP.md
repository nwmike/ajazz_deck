# Roadmap

Ordered by what the owner wants next. Tick items off here as they land.

## 1. Windows 11 testing (owner has a PC)

The code paths exist but have never run on Windows.
- [ ] `hid.enumerate(0x0300, 0x3010)`: confirm interface/usage_page values and that
      the `ffa0/0001` interface opens. Windows hidapi may need the report ID handled
      differently; check that writes still land and reads still return `ACK…`.
- [ ] Fonts: `segoeuib.ttf` / `bahnschrift.ttf` paths, used by `font()`.
- [ ] Shortcuts: `_parse_combo` maps `cmd` → `ctrl` on Windows. Review the preset
      pages for combos that make no sense there (e.g. `ctrl+cmd+q`, `cmd+[` for Back is
      `alt+left` on Windows). Consider per-platform presets.
- [ ] Front app via `GetForegroundWindow` + psutil process name (`chrome`, `Code`,
      `spotify`, `msedge`). Check the preset `apps` lists match real process names.
- [ ] Now playing: not implemented on Windows. Use the `winsdk` package's
      `GlobalSystemMediaTransportControlsSessionManager` (covers Spotify, browsers,
      Media Player). Keep it optional.
- [ ] App icons: `list_apps` uses Start Menu `.lnk` files and `app_icon` uses
      PowerShell `ExtractAssociatedIcon`. Verify both.
- [ ] Start at login: add `install_windows.ps1` (Task Scheduler "At log on", run
      `pythonw.exe ajazz_deck.py` so no console window), with an uninstall switch.

### Flight Simulator 2024 (`ajazz_deck/sim.py`, config v10; built against a fake DLL only)

Check on the PC, with a Cessna-type plane:
- [ ] Process name in the `Front app:` log line (assumed `FlightSimulator2024`).
- [ ] Where the 2024 SDK puts `SimConnect.dll` (assumed `C:\MSFS 2024 SDK\SimConnect SDK\lib`).
- [ ] Connects, and reconnects after the simulator is restarted.
- [ ] Every key shows a value (not `--`) and every press works. `--verbose` logs names the
      simulator rejects. Not confirmed in Microsoft's docs: `INDICATED ALTITUDE`, `STALL WARNING`,
      `SIM ON GROUND`, `LIGHT *`, `PITOT HEAT`, and the event `TOGGLE_ELECT_FUEL_PUMP1` (newer
      planes may need `FUELSYSTEM_PUMP_TOGGLE` with a pump number).
- [ ] Trim: is 4 steps per press a useful amount?
- [ ] Works in career mode.

## 2. GitHub release prep

- [x] Repo: `nwmike/ajazz_deck`, description and topics set. Repo name suggestion: `ajazz-deck` (or `akp153e-deck`). Add topics: ajazz,
      akp153e, stream-deck, mirabox, hid.
- [x] `README.md` (with photos of the deck; a GIF of auto page switching would still be nice): what it is and who it's for (AKP153E owners stuck with the vendor app),
      a photo/GIF of the deck, feature list, quick start per OS, permissions section
     , troubleshooting (deck not detected → accessory permission;
      blank keys → packet size; shortcuts do nothing → Accessibility), credits to prior
      art, and a link to `docs/PROTOCOL.md`.
- [x] `LICENSE`: MIT (owner confirmed).
- [x] Remove personal bits (now `io.github.nwmike.ajazzdeck`; old label is removed on install/uninstall): `install_mac.sh` uses `LABEL="com.mike.ajazzdeck"`. Change it to
      something generic like `io.github.<owner>.ajazzdeck`, and make the installer
      remove the old label if present so existing installs migrate cleanly.
- [x] `.gitignore` (`__pycache__/`, `*.pyc`, `.DS_Store`, `out/`).
- [x] Issue templates (`bug_report.yml`, `new_device.yml`) asking for: OS, `python3 tools/ajazz_probe.py list` output,
      device label photo. Other Ajazz/Mirabox variants will show up; the probe tool is
      how they'll report.
- [x] GitHub Actions (`.github/workflows/tests.yml`, passing on all three OSes; actions at v7/Node 24) running `tests/` on macOS/Windows/Linux runners with
      the fake hid (no hardware needed).

## 3. Code health (do before or alongside the release)

- [x] Split `ajazz_deck.py` into a package (`ajazz_deck/{common,device,config,live,render,
      apps,actions,state,server,runner}.py` + `editor.html` as a real file) with a thin
      `ajazz_deck.py`/`python -m ajazz_deck` entry point. Single-command startup kept.
- [x] Turn `tests/` into pytest (132 tests, ~1 s; turned up and fixed a driver crash on invalid key colors): migration (v1→v5 additive, Spotify→Apple Music swap
      only for preset key), `pos_to_hw` round trip, `page_for_app` name/bundle-id
      matching, render smoke tests for every live type × theme, release-redraw regression.
- [x] Quieter logs (`--verbose`; "Waiting for deck" now logged once per reason, not every 3 s): the `Front app:` lines are useful for debugging but noisy. Put them
      behind a `--verbose` flag or env var.
- [x] macOS menu-bar app (`ajazz_deck/mac_app.py`, `packaging/mac/build.sh`, PyInstaller).
- [x] Mac app built in CI; pushing a `v*` tag publishes a release (`.github/workflows/mac-app.yml`).
- [ ] Mac app: Intel build; notarization
      (needs a paid Apple Developer account) so downloads open without a warning.
- [ ] `pyproject.toml` so `pipx install .` works.

## 4. Features the owner asked about

- [ ] **App-specific pages/info** (owner's main interest): e.g. Xcode/VS Code build
      status, browser current tab title, Finder current folder, Zoom/Meet/Teams
      meeting controls with mic/camera state, Photoshop/Final Cut tool palettes.
      Pattern: a live key type + a fetcher in `live_loop` + preset page with `apps`.
      Order agreed with the owner: **Finder (done, v6)** → **Xcode (done, v7)** → **browser (done, v8)** → games later.
- [ ] Optional: show the Music page while music plays even if the app isn't in front
      (offered; owner said the side strip already covers it, so low priority).
- [ ] Full-deck artwork spanning keys (skeuomorphic consoles etc.): needs the window-gap
      calibration from PROTOCOL.md "Not yet known".
- [ ] Animation: measure refresh rate first (time N `set_image`+`STP` cycles on one key).
- [ ] Linux: udev rule for `0300:3010` (`MODE="0660", TAG+="uaccess"`), front app via
      X11/Wayland is messy, so skip context switching there at first.

## Done (for context)

- Reverse-engineered the E revision (see PROTOCOL.md) with `tools/ajazz_probe.py`.
- v1 config-file driver → v2 browser editor (pages, icon upload, app icons, drag-to-swap,
  shortcut recorder) → icon library (MDI) + weather (Open-Meteo) → v3 context-aware pages,
  live keys (now playing, CPU, mem, battery, clock), smart side strip, Future theme →
  Apple Music support, release-redraw fix, sturdier front-app detection (bundle IDs +
  System Events fallback).
