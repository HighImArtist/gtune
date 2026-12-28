A G HUB-style control panel for Logitech G mice and headsets on Linux. Built and tested on a G502 HERO and a PRO X Wireless headset; other Logitech devices that speak HID++ 2.0 are recognised but untested.

**Ubuntu 24.04 or later, Debian 13 or later, and what is based on them:** download the `.deb` and install it:

```sh
sudo apt install ./gtune_VERSION_all.deb
```

That also gives you access to the mouse without the extra udev step and installs the microphone effects. Plug the mouse out and in once if GTune doesn't see it.

**Other distributions:** unpack `gtune-VERSION.tar.gz` somewhere it can stay, install PyQt6 for Python 3.12 or later, and run `./install.sh` in it.

The tray agent, per-game profiles and the touchpad page need KDE Plasma. For the headset's battery, sidetone and auto-off you also need [HeadsetControl](https://github.com/Sapd/HeadsetControl); the readme says how to build it.

`SHA256SUMS` has the checksums of the files.
