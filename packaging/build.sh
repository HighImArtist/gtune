#!/usr/bin/env bash
# Makes the packages in out/: .deb, .rpm, .pkg.tar.zst and the source .tar.gz.
# Needs curl, dpkg-deb and nfpm (https://nfpm.goreleaser.com). HeadsetControl's own release goes into the
# packages, because hardly any distribution has it.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/.."
VERSION="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' gtune/__init__.py)"
export VERSION
root=out/root
rm -rf out && mkdir -p "$root"
git archive HEAD gtune udev | tar x -C "$root"

hc=4.4.0
hc_sha=07e7be7cddefeb24130b008e8d2e204dedea50c3f9048582bb8a071708d01707
curl -fsSL --retry 3 -o out/hc.deb "https://github.com/Sapd/HeadsetControl/releases/download/$hc/headsetcontrol_${hc}_amd64.deb"
echo "$hc_sha  out/hc.deb" | sha256sum -c --quiet
dpkg-deb -x out/hc.deb out/hc
cp out/hc/usr/bin/headsetcontrol out/hc/usr/lib/udev/rules.d/70-headsets.rules "$root/"

for kind in deb rpm archlinux; do
  nfpm package -f packaging/nfpm.yaml -p "$kind" -t out/
done
git archive --prefix="gtune-$VERSION/" -o "out/gtune-$VERSION.tar.gz" HEAD
cp install.sh out/
rm -rf "$root" out/hc out/hc.deb
(cd out && sha256sum gtune* install.sh > SHA256SUMS && cat SHA256SUMS)
