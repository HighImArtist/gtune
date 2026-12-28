#!/usr/bin/env bash
# Makes out/gtune_<version>_all.deb and out/gtune-<version>.tar.gz. Needs dpkg-deb, nothing else.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
v="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' gtune/__init__.py)"
r="$(mktemp -d)"; trap 'rm -rf "$r"' EXIT
chmod 755 "$r"
umask 022
mkdir -p out "$r"/{DEBIAN,usr/bin,usr/share/gtune,usr/share/applications,usr/share/doc/gtune,usr/lib/udev/rules.d}
git archive HEAD gtune udev | tar x -C "$r/usr/share/gtune"
cp udev/70-gtune.rules "$r/usr/lib/udev/rules.d/"
printf '#!/bin/sh\ncd /usr/share/gtune && exec python3 -m gtune "$@"\n' > "$r/usr/bin/gtune"
chmod 755 "$r/usr/bin/gtune"
cat > "$r/usr/share/applications/gtune.desktop" <<'X'
[Desktop Entry]
Type=Application
Name=GTune
GenericName=Mouse and headset settings
Comment=DPI, buttons, lighting, sidetone and EQ for Logitech gear
Exec=gtune
Icon=input-mouse
Categories=Settings;HardwareSettings;
Keywords=logitech;mouse;headset;dpi;equalizer;g502;
X
cat > "$r/usr/share/doc/gtune/copyright" <<'X'
GTune, Copyright (C) 2026 HighImArtist. https://github.com/HighImArtist/gtune
License: GPL-3.0, see /usr/share/common-licenses/GPL-3.
The Barlow fonts in /usr/share/gtune/gtune/fonts are under the SIL Open Font License, see OFL.txt there.
X
cat > "$r/DEBIAN/control" <<X
Package: gtune
Version: $v
Architecture: all
Maintainer: HighImArtist <291060461+HighImArtist@users.noreply.github.com>
Section: utils
Priority: optional
Homepage: https://github.com/HighImArtist/gtune
Depends: python3 (>= 3.12), python3-pyqt6
Recommends: pipewire, swh-plugins, tap-plugins
Description: Control panel for Logitech G mice and headsets
 Buttons, DPI, lighting, macros, equalizer and microphone of Logitech G
 devices that speak HID++ 2.0. Not affiliated with or endorsed by Logitech.
X
# Give the user at the PC access to Logitech devices that are already plugged in.
for when in postinst postrm; do
  printf '#!/bin/sh\nif command -v udevadm >/dev/null; then udevadm control --reload-rules && udevadm trigger --subsystem-match=hidraw || true; fi\n' > "$r/DEBIAN/$when"
  chmod 755 "$r/DEBIAN/$when"
done
# Python writes these next to the program when root starts it once.
printf '#!/bin/sh\nfind /usr/share/gtune -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true\n' > "$r/DEBIAN/prerm"
chmod 755 "$r/DEBIAN/prerm"
dpkg-deb --root-owner-group -Zxz --build "$r" "out/gtune_${v}_all.deb"
git archive --prefix="gtune-$v/" -o "out/gtune-$v.tar.gz" HEAD
