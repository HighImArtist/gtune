#!/usr/bin/env bash
# Installs the GTune launcher for the current user. The udev rule and HeadsetControl
# need root and are printed at the end instead of run here.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

mkdir -p "$HOME/.local/bin" "$HOME/.local/share/applications"
# %q quotes the folder for the shell, whatever characters its path holds.
printf '#!/usr/bin/env bash\ncd %q && exec python3 -m gtune "$@"\n' "$here" > "$HOME/.local/bin/gtune"
chmod +x "$HOME/.local/bin/gtune"

cat > "$HOME/.local/share/applications/gtune.desktop" <<DESK
[Desktop Entry]
Type=Application
Name=GTune
GenericName=Mouse and headset settings
Comment=DPI, buttons, lighting, sidetone and EQ for Logitech gear
Exec="$HOME/.local/bin/gtune"
Icon=input-mouse
Categories=Settings;HardwareSettings;
Keywords=logitech;mouse;headset;dpi;equalizer;g502;
DESK
update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true

# Background agent (tray, battery alerts, per-game profiles), started at login like G HUB.
(cd "$here" && python3 -c "from gtune.agent import set_autostart; set_autostart(True)")
if ! (cd "$here" && python3 -c "import sys; from PyQt6.QtDBus import QDBusConnection as B; sys.exit(0 if B.sessionBus().interface().isServiceRegistered('org.gtune.Agent').value() else 1)"); then
  (cd "$here" && setsid python3 -m gtune agent >/dev/null 2>&1 &)
fi

# Microphone effects (gate, de-esser, compressor, limiter) are LADSPA plugins from Ubuntu's own archive,
# unpacked into the home folder so no root is needed.
ladspa="$HOME/.local/share/gtune/ladspa"
need="gate_1410.so sc2_1426.so sc4m_1916.so tap_limiter.so"
missing=""
for so in $need; do [ -e "$ladspa/$so" ] || missing="$missing $so"; done
if [ -n "$missing" ]; then
  if command -v apt >/dev/null && command -v dpkg-deb >/dev/null; then
    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' EXIT
    if (cd "$tmp" && apt download swh-plugins tap-plugins >/dev/null 2>&1); then
      mkdir -p "$ladspa"
      for deb in "$tmp"/*.deb; do dpkg-deb -x "$deb" "$tmp/x"; done
      for so in $need; do find "$tmp/x" -name "$so" -exec cp {} "$ladspa/" \;; done
      for pkg in swh-plugins tap-plugins; do
        cp "$tmp/x/usr/share/doc/$pkg/copyright" "$ladspa/$pkg.copyright" 2>/dev/null || true
      done
      echo "Microphone effects installed in $ladspa"
    else
      echo "Could not download swh-plugins and tap-plugins; the Voice page will say which effects are missing."
    fi
  else
    echo "Microphone effects need the LADSPA plugins swh-plugins and tap-plugins in $ladspa (no apt found here)."
  fi
fi

echo "Launcher installed: run 'gtune' or find GTune in the app menu. Agent starts at login (turn off in Games)."
if [ ! -e /etc/udev/rules.d/70-gtune.rules ]; then
  echo
  echo "One-time root step for mouse access:"
  echo "  sudo cp '$here/udev/70-gtune.rules' /etc/udev/rules.d/ && sudo udevadm control --reload-rules && sudo udevadm trigger"
fi
