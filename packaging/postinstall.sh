#!/bin/sh
# Byte code made here once, so the first start is as fast as the next ones.
python3 -m compileall -q /usr/share/gtune/gtune || true
# Give the user at the PC access to devices that are already plugged in.
if command -v udevadm >/dev/null 2>&1; then
  udevadm control --reload-rules && udevadm trigger --subsystem-match=hidraw || true
fi
