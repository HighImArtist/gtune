A control panel for gaming mice and headsets on Linux, in the style of G HUB.

```sh
curl -fsSL https://github.com/HighImArtist/gtune/releases/latest/download/install.sh | sh
```

That installs or updates GTune on Ubuntu 24.04 or later, Debian 13, Fedora, openSUSE Tumbleweed and Arch. Or download the package for your system below: `.deb`, `.rpm` or `.pkg.tar.zst`.

**New since 0.1.1**

- Real packages for Fedora, openSUSE and Arch, next to the one for Ubuntu and Debian, and one command that picks the right one.
- HeadsetControl comes with the packages, so the battery, sidetone and auto-off of a headset work without building anything.
- Other brands: mice through libratbag (SteelSeries, ASUS, Roccat, Glorious and more), Razer through OpenRazer, and every headset HeadsetControl knows. These have not been tested on real hardware yet; [tell how yours does](https://github.com/HighImArtist/gtune/issues/new?template=device.yml).
- The window is up at once and looks for devices while you watch. It writes to the disk less.

Built and tested on a G502 HERO and a PRO X Wireless. Other Logitech devices that speak HID++ 2.0 get the settings they report, but are untested. The tray agent, per-game profiles and the touchpad page need KDE Plasma.

`SHA256SUMS` has the checksums of the files.
