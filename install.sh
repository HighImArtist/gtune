#!/bin/sh
# Installs or updates GTune on Ubuntu, Debian, Fedora, openSUSE, Arch and what is based on them:
#   curl -fsSL https://github.com/HighImArtist/gtune/releases/latest/download/install.sh | sh
# Takes the package for this system from the latest release, checks it against SHA256SUMS and hands it to
# the package manager. To remove GTune again: ... | sh -s -- --remove
set -eu

url="https://github.com/HighImArtist/gtune/releases/latest/download"
source_help="https://github.com/HighImArtist/gtune#from-source"

say() { printf '%s\n' "$*"; }
die() { printf 'GTune: %s\n' "$*" >&2; exit 1; }
has() { command -v "$1" >/dev/null 2>&1; }
root() { if [ "$(id -u)" = 0 ]; then "$@"; else sudo "$@"; fi; }

get() { # file name, to where
  if [ -n "${GTUNE_FILES:-}" ]; then cp "$GTUNE_FILES/$1" "$2" # packages built here, for the tests
  elif has curl; then curl -fsSL --retry 3 -o "$2" "$url/$1"
  elif has wget; then wget -qO "$2" "$url/$1"
  else die "needs curl or wget"; fi
}

package_manager() {
  if [ "${ID:-}" = steamos ]; then die "SteamOS wipes installed packages with every update. Run it from source: $source_help"
  elif [ -e /run/ostree-booted ] && has rpm-ostree; then echo rpm-ostree
  elif has apt-get; then echo apt
  elif has dnf; then echo dnf
  elif has zypper; then echo zypper
  elif has pacman; then echo pacman
  else die "no apt, dnf, zypper or pacman here. Run it from source: $source_help"; fi
}

install_gtune() {
  [ "$(uname -m)" = x86_64 ] || die "the packages are for x86_64 only. Run it from source: $source_help"
  case "$pm" in apt) kind='\.deb' ;; pacman) kind='\.pkg\.tar\.zst' ;; *) kind='\.rpm' ;; esac
  tmp="$(mktemp -d)"
  trap 'rm -rf "$tmp"' EXIT
  chmod 755 "$tmp" # apt reads the package as its own user
  get SHA256SUMS "$tmp/SHA256SUMS"
  file="$(sed -n "s/^[0-9a-f]\{64\}  \(gtune[A-Za-z0-9._~+-]*$kind\)\$/\1/p" "$tmp/SHA256SUMS" | head -n 1)"
  [ -n "$file" ] || die "the latest release has no package for this system"
  say "Downloading $file"
  get "$file" "$tmp/$file"
  (cd "$tmp" && grep "  $file\$" SHA256SUMS | sha256sum -c - >/dev/null) || die "$file is damaged, nothing was installed"
  say "Installing it with $pm"
  case "$pm" in
    apt) root apt-get install -y "$tmp/$file" ;;
    dnf) root dnf install -y "$tmp/$file" ;;
    zypper) root zypper --non-interactive install --recommends --allow-unsigned-rpm "$tmp/$file" ;;
    pacman) root pacman -U --noconfirm "$tmp/$file" ;;
    rpm-ostree) root rpm-ostree install -y "$tmp/$file" ;;
  esac || die "$pm could not install it, see above. GTune needs Python 3.12 or later and PyQt6 (Ubuntu 24.04, Debian 13 or later)."
  say
  if [ "$pm" = rpm-ostree ]; then say "Restart the PC to finish. GTune is in the app menu after that."
  else say "GTune is installed: open it from the app menu or run 'gtune'."; fi
}

remove_gtune() {
  # The equalizer, microphone and tray agent run as this user, the package manager doesn't know them.
  if has systemctl; then systemctl --user disable --now gtune-eq.service gtune-voice.service 2>/dev/null || true; fi
  config="${HOME:?}/.config"
  rm -f "$config/systemd/user/gtune-eq.service" "$config/systemd/user/gtune-voice.service" "$config/autostart/gtune-agent.desktop"
  case "$pm" in
    apt) root apt-get remove -y gtune ;;
    dnf) root dnf remove -y gtune ;;
    zypper) root zypper --non-interactive remove gtune ;;
    pacman) root pacman -R --noconfirm gtune ;;
    rpm-ostree) root rpm-ostree uninstall gtune ;;
  esac
  say "GTune is removed. Your settings are still in ~/.config/gtune, mouse backups in ~/.local/share/gtune."
}

main() {
  [ "$(uname -s)" = Linux ] || die "this is a Linux program"
  if [ -r /etc/os-release ]; then ID="$(. /etc/os-release && echo "${ID:-}")"; fi
  pm="$(package_manager)"
  case "${1:-}" in
    '') install_gtune ;;
    --remove) remove_gtune ;;
    *) die "unknown option $1 (only --remove)" ;;
  esac
}

main "$@" # at the very end, so half a download does nothing
