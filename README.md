# GTune

<p align="center"><img src="docs/hero.webp" alt="GTune: button assignments, lighting and headset" width="100%"></p>

**Install** on Ubuntu, Debian, Fedora, openSUSE or Arch:

```bash
curl -fsSL https://github.com/HighImArtist/gtune/releases/latest/download/install.sh | sh
```

Run it again to update. Rather download the package yourself, or on something else? See [Install](#install).

A G HUB alternative for gaming gear on Linux (KDE/Qt), made for Logitech first. Built and tested on a G502 HERO
mouse and a PRO X Wireless headset. Every other Logitech device that speaks HID++ 2.0 is recognised
too and gets the settings it reports it supports, but those are untested: see
[Other Logitech devices](#other-logitech-devices).

GTune is an independent project, not affiliated with or endorsed by Logitech. Logitech, G HUB and
Blue VO!CE are trademarks of their owner. It works offline: nothing is sent anywhere.

It opens on a home screen with every device it found; click one to set it up, and use the back arrow,
Alt+Left or the mouse's Back button to return. The G502 has two views, flipped with the arrows under it
or Page Up / Page Down: straight from above (the picture at the top) and
[from the left side](docs/assignments-side.png), which is where the sniper button (G6) shows.

<p align="center"><img src="docs/demo.webp" alt="Picking buttons, lighting colours, DPI and equalizer presets in GTune" width="100%"></p>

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

## Other brands

Mice, keyboards and controllers from other makers get a tile and a page too, and headsets
[HeadsetControl](https://github.com/Sapd/HeadsetControl) knows get the headset page with whatever that
headset can do. **None of this has been tested on real non-Logitech hardware**: the controls come from
drivers other people maintain, and GTune only shows what the driver reports for your model.

| Device | What you can set | Needs |
|---|---|---|
| Mice libratbag knows (SteelSeries, ASUS, Roccat, Glorious, ...) | profiles, DPI stages, report rate, buttons and recorded shortcuts, lights | `ratbagd` |
| SteelSeries mice | DPI presets, report rate, colours, buttons | [rivalcfg](https://github.com/flozz/rivalcfg) importable by Python, used when libratbag does not know the mouse |
| Razer mice, keyboards and more | DPI, report rate, lighting, idle time | [OpenRazer](https://openrazer.github.io/) |
| SteelSeries, Corsair, HyperX, Roccat and other headsets | battery, sidetone, auto-off, lights, voice prompts, mute options and more | HeadsetControl |
| Any mouse | Plasma's pointer speed, acceleration, scroll direction and left-handed mode | KDE Plasma |
| Any USB headset | the equalizer and microphone chain that run on the PC | PipeWire |

Keyboards with their own protocol (Wooting, for one) are listed, with a note on where to set them up.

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

If a device misbehaves, `gtune devices` prints what it reports (read-only). Send that along with an
[issue](https://github.com/HighImArtist/gtune/issues/new/choose): it is what is needed to add or fix a model.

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
  your distribution, installed along with the package

## Background agent (`gtune agent`)

- Tray icon with headset battery; notifications at 15% and 5%
- Tray menu: open GTune, switch mouse profile, toggle EQ and voice processing
- Per-game mouse profiles: a KWin script reports the focused window over D-Bus
  (`org.gtune.Agent`); rules live in `~/.config/gtune/games.json` and are edited on the Games page
- While per-game profiles are on, the app id and title of the last 25 focused windows are kept in
  `~/.cache/gtune/recent-apps.json`, readable by you only, to fill the "recent window" list on the
  Games page. With per-game profiles off nothing is recorded
- Starts at login through `~/.config/autostart/gtune-agent.desktop` (toggle on the Games page)

## Install

The packages are for 64-bit Intel and AMD PCs. Each release is installed, started and removed again on
these systems before it goes online:

| Tested on | Package | Should work too |
|---|---|---|
| Ubuntu 24.04 and 26.04, Debian 13 | `.deb` | Kubuntu, Linux Mint 22, Pop!_OS 24.04 |
| Fedora, openSUSE Tumbleweed | `.rpm` | Nobara |
| Arch | `.pkg.tar.zst` | CachyOS, EndeavourOS, Manjaro |

[install.sh](install.sh) picks the right one from the
[latest release](https://github.com/HighImArtist/gtune/releases/latest), checks it against `SHA256SUMS` and
hands it to your package manager, which asks for your password. By hand it is one of:

```bash
sudo apt install ./gtune_*_amd64.deb
sudo dnf install ./gtune-*.x86_64.rpm
sudo zypper install --allow-unsigned-rpm ./gtune-*.x86_64.rpm
sudo pacman -U ./gtune-*-x86_64.pkg.tar.zst
```

The package brings HeadsetControl, the access rules for your devices and the microphone effects. On Arch the
limiter is the one effect left out until you install `tap-plugins` from the AUR. Bazzite and
other Fedora Atomic systems should work through `install.sh` too (it uses `rpm-ostree` and needs a restart),
but that is untested. The tray icon with battery alerts starts at login once you turn it on, on the mouse's
Games page. The tray agent, per-game profiles and the touchpad page need a Plasma session.

To remove GTune, with its background services:

```bash
curl -fsSL https://github.com/HighImArtist/gtune/releases/latest/download/install.sh | sh -s -- --remove
```

### From source

Needs Python 3.12 or later with PyQt6, and PipeWire. In a folder it can stay in:

```bash
git clone https://github.com/HighImArtist/gtune && cd gtune
./run-from-source.sh
```

This adds the `gtune` launcher and menu entry for your user, switches on the background agent at
login and starts it (turn that off on the Games page), and fetches the microphone plugins with
`apt download` where there is apt. Nothing in it runs as root.

The udev rule is one step as root. It lets the user sitting at the PC open every Logitech HID device
(mice, keyboards, receivers) without root, which is what GTune needs; it also means any program in
your session can talk to those devices:

```bash
sudo cp udev/70-gtune.rules /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger
```

For the headset's battery, sidetone and auto-off, install
[HeadsetControl](https://github.com/Sapd/HeadsetControl) as well.

## Diagnostics and tests

```bash
gtune devices
```

lists every Logitech device found, its features, battery and the settings GTune builds for it.

```bash
gtune dump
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
