# GTune

<p align="center"><img src="docs/hero.webp" alt="GTune: button assignments, lighting and headset" width="100%"></p>

**Install** on Ubuntu 24.04, Debian 13 or later: download the `.deb` from the [latest release](https://github.com/HighImArtist/gtune/releases/latest) and run

```bash
sudo apt install ./gtune_*_all.deb
```

Any other distribution: see [Install](#install).

A G HUB alternative for Logitech gear on Linux (KDE/Qt). Built and tested on a G502 HERO
mouse and a PRO X Wireless headset. Every other Logitech device that speaks HID++ 2.0 is recognised
too and gets the settings it reports it supports, but those are untested: see
[Other Logitech devices](#other-logitech-devices).

GTune is an independent project, not affiliated with or endorsed by Logitech. Logitech, G HUB and
Blue VO!CE are trademarks of their owner. It works offline: nothing is sent anywhere.

It opens on a home screen with every device it found; click one to set it up, and use the back arrow,
Alt+Left or the mouse's Back button to return. The G502 has two views, flipped with the arrows under it
or Page Up / Page Down: straight from above (the picture at the top) and
[from the left side](docs/assignments-side.png), which is where the sniper button (G6) shows.

<table>
  <tr>
    <td width="50%" align="center"><a href="docs/home.png"><img src="docs/home.png" alt="Home: every device it found"></a><br><sub>Home: every device it found</sub></td>
    <td width="50%" align="center"><a href="docs/lighting.png"><img src="docs/lighting.png" alt="Lighting per zone"></a><br><sub>Lighting per zone</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center"><a href="docs/sensitivity.png"><img src="docs/sensitivity.png" alt="DPI stages and report rate"></a><br><sub>DPI stages and report rate</sub></td>
    <td width="50%" align="center"><a href="docs/macros.png"><img src="docs/macros.png" alt="Macros"></a><br><sub>Macros</sub></td>
  </tr>
  <tr>
    <td width="50%" align="center"><a href="docs/headset-charging.png"><img src="docs/headset-charging.png" alt="Headset battery while charging"></a><br><sub>Headset battery while charging</sub></td>
    <td width="50%" align="center"><a href="docs/voice.png"><img src="docs/voice.png" alt="Microphone chain"></a><br><sub>Microphone chain</sub></td>
  </tr>
</table>

## Mouse (direct HID++ 2.0, no libratbag)

- 5 onboard profiles: rename, include in or drop from the profile cycle, make active
- 5 DPI stages from 100 to 25,600 DPI in steps of 50 (the sensor's full range), default stage, sniper
  (DPI shift) stage, report rate 125–1000 Hz
- Remap every button to mouse buttons, key combos (with Ctrl/Shift/Alt/Super), media keys,
  DPI and profile functions, or disable it; record a shortcut by pressing it
- G-Shift: bind a button to G-Shift and give every button a second action while it is held
- Macros ([list](docs/macros.png), [recorder](docs/macro-dialog.png)): record key presses with their real
  timing, add mouse clicks and waits, set one wait for all steps or none, and choose play once, repeat
  while held, or repeat until pressed again. Ten slots, stored on the mouse (254 bytes each, about 40
  key strokes without waits); names are kept in `~/.config/gtune/macros.json`
- Lighting per zone: off, static colour, colour cycle, breathing; period and brightness
- Factory defaults per profile (copied from the mouse's ROM)
- Every first save in a session backs up the whole onboard memory, macros included, to
  `~/.local/share/gtune/backups/`; "Restore backup…" writes one back

Settings live on the mouse itself, so they keep working on Windows, other PCs and when GTune is closed.
Macros made by another program are kept as they are; one that spans several slots can be assigned but
not edited. The macro format follows [cvuchener/hidpp](https://github.com/cvuchener/hidpp) and the notes in
[jonanthann/reverselogitech](https://github.com/jonanthann/reverselogitech).

## Headset

- Battery, sidetone and auto-off through [HeadsetControl](https://github.com/Sapd/HeadsetControl);
  firmware version read from the headset
- Live charge ([charging](docs/headset-charging.png)): read every 3 s while the headset page is open,
  every 30 s otherwise, with the live voltage and the level over the last 6 hours. The headset only
  reports voltage, and on the cable that voltage is lifted by the charger, so its own percentage is
  wrong while charging (10% reads as 77% a minute after plugging in, and it never says "full").
  GTune counts instead: from the last level seen on battery, plus charge for every minute on the
  cable (slower above 80%), checked against the voltage. Each time you unplug, the count is compared
  with what the battery then reports and the charging rate is corrected
  (`~/.config/gtune/charge-model.json`; samples in `~/.cache/gtune/battery-log.jsonl`). If GTune did
  not see the level before the cable went in, it starts from the charging voltage and says the figure
  is rough. The app, top bar, home tile and tray all show the counted level; the agent notifies when
  the headset is full.
- Coming off the cable the voltage sags for a while (a full battery reads 88%, then 84%, within two
  minutes), so for the first 30 minutes GTune keeps its own count instead of showing that drop. Where
  a full charge settles on the headset's scale is learned and shown as 100%, and the measured use per
  hour gives the time left and the hours per charge (Logitech rates it at 20 h).
- 10-band equalizer (32 Hz–16 kHz, ±12 dB, presets, saved custom presets), in one of two places:
  **In the headset** writes the curve to the headset's own equalizer (HID++ feature 0x8310, whole
  dB), so it applies to every app and with GTune closed; GTune writes it again when it starts.
  **On this PC** is a PipeWire filter-chain sink that feeds the headset, in 0.5 dB steps; a user
  service (`gtune-eq.service`) keeps it running after you close the app and across reboots.

## Other Logitech devices

GTune scans every Logitech HID node: devices on their own cable, over Bluetooth, and the ones behind
a Unifying, Bolt or Lightspeed receiver (all six slots are tried; a sleeping device shows up after you
wake it and click "Look for devices again"). Each one gets a tile on the
[home screen](docs/devices-home.png) and a page, chosen by what the device itself reports:

- **A mouse with onboard profiles** (most G-series mice) gets the full mouse page: profiles, DPI
  stages, button assignments, G-Shift, macros, lighting. Without a drawing of its own it is shown as a
  [plain mouse](docs/device-other-gaming-mouse.png), with each button named and placed after what it
  does in the mouse's factory profile.
- **A headset** gets the headset page (battery, sidetone and auto-off through HeadsetControl, the
  built-in equalizer where the headset has one, the PC equalizer and the microphone chain).
- **Anything else** gets a page built from its feature list
  ([mouse](docs/device-generic-mouse.png), [keyboard](docs/device-generic-keyboard.png)):

  | Device reports | You get |
  |---|---|
  | 0x2201 adjustable DPI, 0x2205 pointer speed | Sensitivity, pointer speed |
  | 0x8060 / 0x8061 report rate | Report rate |
  | 0x2110 / 0x2111 SmartShift | Ratchet or free spin, SmartShift threshold |
  | 0x2121 / 0x2120 hi-res wheel, 0x2150 thumb wheel | Reverse direction, high-resolution scrolling |
  | 0x1B04 reprogrammable controls | Remap buttons and keys to the actions the device allows |
  | 0x40A0 / 0x40A2 / 0x40A3 Fn inversion | Media keys first or F-keys first |
  | 0x1982 backlight | Backlight on/off, automatic or manual, level |
  | 0x8070 colour LED effects | Per zone: off, fixed colour, cycle, breathe |
  | 0x8300 sidetone | Sidetone |
  | 0x1000 / 0x1001 / 0x1004 / 0x1F20 | Battery level and charging state |

  Most of these last only until the device loses power, so your choices are kept in
  `~/.config/gtune/devices.json` and sent again when GTune or its agent next sees the device.

What is and is not verified: discovery, DPI, report rate, the lighting zone list, sidetone, battery
and firmware were read from the G502 and the PRO X. Everything else was written from
[Solaar](https://github.com/pwr-Solaar/Solaar)'s description of each feature and runs against simulated
devices in the tests (the device screenshots above are those simulations). A feature that does not
answer the expected way is left off the page. Not covered: per-key lighting (0x8080/0x8081), the
newer RGB effects feature (0x8071), gestures, and devices that only speak HID++ 1.0.

If a device misbehaves, `python3 -m gtune devices` prints what it reports (read-only).

## Touchpad (any libinput touchpad, through KWin)

![Touchpad](docs/touchpad.png)

- Pointer speed and acceleration (adaptive or flat), scroll speed
- Tap to click, tap-and-drag, drag lock, two-finger tap as right or middle click
- Right click by bottom-right corner or two-finger press; two-finger or edge scrolling, natural scrolling
- Ignore while typing, turn off while a mouse is plugged in, middle-click emulation, left-handed
- Only what the pad reports as supported is shown. Changes go to KWin over D-Bus
  (`org.kde.KWin.InputDevice`), which applies them at once and saves them in `~/.config/kcminputrc`,
  the same place System Settings uses. Needs a Plasma session.

## Voice (Blue VO!CE-style mic chain)

- PipeWire WebRTC stage: noise reduction, keyboard click suppression, automatic level
- Filter-chain stage, in this order: input gain, high-pass filter, expander/gate, three-band voice EQ,
  de-esser, compressor, limiter, output level. Every stage has its own switch; "Advanced controls"
  shows threshold, ratio, attack, hold and release
- Presets: Natural, Broadcaster 1 and 2, AM radio, Crisp and modern, Crisp and warm, Warm and vintage,
  Clear comms, Raw (cleanup only); save and delete your own
- Hardware microphone level, a live meter with the gate threshold marked, and "Record a 6 s test",
  which records through the chain and plays it back to you
- Runs as `gtune-voice.service` and becomes "PRO X Wireless Mic (GTune voice)", your default
  microphone while on
- The gate, de-esser, compressor and limiter are LADSPA plugins (swh-plugins, tap-plugins) from
  Ubuntu's archive; `install.sh` unpacks them into `~/.local/share/gtune/ladspa`, no root needed

## Background agent (`python3 -m gtune agent`)

- Tray icon with headset battery; notifications at 15% and 5%
- Tray menu: open GTune, switch mouse profile, toggle EQ and voice processing
- Per-game mouse profiles: a KWin script reports the focused window over D-Bus
  (`org.gtune.Agent`); rules live in `~/.config/gtune/games.json` and are edited on the Games page
- While per-game profiles are on, the app id and title of the last 25 focused windows are kept in
  `~/.cache/gtune/recent-apps.json`, readable by you only, to fill the "recent window" list on the
  Games page. With per-game profiles off nothing is recorded
- Starts at login through `~/.config/autostart/gtune-agent.desktop` (toggle on the Games page)

## Install

The `.deb` at the top does all of this for you, except HeadsetControl. From source:

Needs Python 3 with PyQt6 (`sudo apt install python3-pyqt6`) and PipeWire; the tray agent, per-game
profiles and the touchpad page need a Plasma session.

```bash
./install.sh
```

This adds the `gtune` launcher and menu entry for your user, switches on the background agent at
login and starts it (turn that off on the Games page), and fetches the microphone plugins with
`apt download`. Nothing in it runs as root.

One-time root steps. The udev rule lets the user sitting at the PC open every Logitech HID device
(mice, keyboards, receivers) without root, which is what GTune needs; it also means any program in
your session can talk to those devices:

```bash
sudo cp udev/70-gtune.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger
```

```bash
sudo apt install cmake libhidapi-dev
```

HeadsetControl is not in Ubuntu's archive; build it from source:

```bash
git clone https://github.com/Sapd/HeadsetControl && cd HeadsetControl
mkdir -p build && cd build && cmake .. && make && sudo make install
```


## Diagnostics and tests

```bash
python3 -m gtune devices
```

lists every Logitech device found, its features, battery and the settings GTune builds for it.

```bash
python3 -m gtune dump
```

prints every feature, profile, binding and LED the first mouse with onboard profiles reports. Both are
read-only.

```bash
python3 -m unittest discover -s tests
```

## Undo

- Mouse: "Restore backup…" in the app, or "Factory defaults for this profile" then Save.
- EQ: untick "Route sound through the equalizer", or `systemctl --user disable --now gtune-eq.service`.
- Voice: untick "Use as my microphone", or `systemctl --user disable --now gtune-voice.service`.
- Agent: untick "Start with my session" on the Games page and choose Quit agent in the tray.

## License

Copyright (C) 2026 HighImArtist

GTune is free software: you can redistribute it and/or modify it under the terms of the GNU General
Public License, version 3, as published by the Free Software Foundation. It is distributed in the
hope that it will be useful, but WITHOUT ANY WARRANTY; without even the implied warranty of
MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE. See [LICENSE](LICENSE) for the full text.

The Barlow fonts in `gtune/fonts/` are under the SIL Open Font License
([OFL.txt](gtune/fonts/OFL.txt)).
