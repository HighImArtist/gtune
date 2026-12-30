"""D-Bus through busctl, which every systemd desktop has, so no Python D-Bus binding is needed."""

import json
import subprocess


class BusError(OSError):
    pass


def busctl(bus, *args, timeout=3):
    """Run busctl on "--user" or "--system" and return what it printed."""
    try:
        r = subprocess.run(["busctl", bus, *args], capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise BusError(f"busctl failed: {e}") from e
    if r.returncode != 0:
        raise BusError(r.stderr.strip() or "busctl failed")
    return r.stdout


def _plain(value):
    """busctl wraps variants as {"type": ..., "data": ...}; keep only the data."""
    if isinstance(value, dict):
        if set(value) == {"type", "data"}:
            return _plain(value["data"])
        return {k: _plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_plain(v) for v in value]
    return value


def call(bus, service, path, interface, method, *signature_and_args):
    """Call a method; returns its first return value, or None when there is none."""
    out = busctl(bus, "--json=short", "call", service, path, interface, method, *map(str, signature_and_args))
    data = _plain(json.loads(out).get("data")) if out.strip() else None
    return data[0] if data else None


def properties(bus, service, path, interface):
    return call(bus, service, path, "org.freedesktop.DBus.Properties", "GetAll", "s", interface) or {}


def set_property(bus, service, path, interface, name, signature, *args):
    busctl(bus, "set-property", service, path, interface, name, signature, *map(str, args))
