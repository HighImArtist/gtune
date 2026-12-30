#!/bin/sh
# dpkg says "upgrade", rpm says 1 when a newer version stays behind.
case "$1" in upgrade | 1) exit 0 ;; esac
find /usr/share/gtune -name __pycache__ -prune -exec rm -rf {} + 2>/dev/null || true
