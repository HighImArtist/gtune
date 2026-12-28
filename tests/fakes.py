"""Simulated Logitech devices for the tests and for looking at the UI without the hardware.

They answer HID++ 2.0 requests the way Solaar's sources describe each feature, which is the same
reading gtune/features.py is written from. So they prove the plumbing (discovery, encoding, the
settings round trip, the pages), not that a real device of that model agrees."""

import struct

from gtune import profiles as P
from gtune.devices import Device
from gtune.hidpp import Hidpp10Error, Hidpp20, HidppError


class FakeHidpp(Hidpp20):
    """A device made of feature handlers: {feature id: handler(function, params) -> reply bytes}."""

    def __init__(self, name, kind, handlers, firmware=b"\x00RBM\x12\x03\x00\x10"):
        self.devnode, self.device_index, self.timeout, self.fd = "/dev/fake", 0xFF, 1.0, None
        self._features = {}
        self.label, self.kind, self.handlers, self.fw = name, kind, dict(handlers), firmware
        self.table = [0x0000, 0x0001, 0x0003, 0x0005] + list(self.handlers)
        self.log = []  # (feature id, function, params) of every non-housekeeping request

    def close(self):
        pass

    def request(self, index, function, params=b""):
        params = bytes(params)
        fid = self.table[index]
        if fid == 0x0000:
            if function == 0:
                wanted = struct.unpack(">H", params[:2])[0]
                return bytes([self.table.index(wanted) if wanted in self.table else 0]).ljust(16, b"\x00")
            return bytes([4, 2]).ljust(16, b"\x00")
        if fid == 0x0001:
            if function == 0:
                return bytes([len(self.table) - 1]).ljust(16, b"\x00")
            return struct.pack(">H", self.table[params[0]]).ljust(16, b"\x00")
        if fid == 0x0003:
            return self.fw.ljust(16, b"\x00")
        if fid == 0x0005:
            raw = self.label.encode()
            if function == 0:
                return bytes([len(raw)]).ljust(16, b"\x00")
            if function == 1:
                return raw[params[0] : params[0] + 16].ljust(16, b"\x00")
            return bytes([self.kind]).ljust(16, b"\x00")
        self.log.append((fid, function, params))
        return bytes(self.handlers[fid](function, params) or b"").ljust(16, b"\x00")


# ----------------------------------------------------------------------------- feature simulators


def block(read_fn, write_fn, initial, prefix=0):
    """A small block the device hands back whole and takes whole (most switches and sliders)."""
    state = bytearray(initial)

    def handler(fn, p):
        if fn == write_fn:
            state[: len(initial)] = p[prefix : prefix + len(initial)]
        if fn in (read_fn, write_fn):
            return p[:prefix] + bytes(state)
        return b""

    handler.state = state
    return handler


def dpi(lo=200, hi=8000, step=50, current=1000):
    state = {"dpi": current}

    def handler(fn, p):
        if fn == 1:  # sensor, then lo, 0xE000 | step, hi
            return bytes([0]) + struct.pack(">HHH", lo, 0xE000 | step, hi)
        if fn == 3:
            state["dpi"] = struct.unpack(">H", p[1:3])[0]
        return bytes([0]) + struct.pack(">H", state["dpi"])

    handler.state = state
    return handler


def report_rate(mask=0x8B, ms=1):  # bits: 1, 2, 4 and 8 ms
    state = {"ms": ms}

    def handler(fn, p):
        if fn == 0:
            return bytes([mask])
        if fn == 2:
            state["ms"] = p[0]
        return bytes([state["ms"]])

    handler.state = state
    return handler


def smartshift(read_fn, write_fn, mode=2, threshold=20):
    state = {"mode": mode, "threshold": threshold}

    def handler(fn, p):
        if fn == write_fn:
            if p[0]:
                state["mode"] = p[0]
            if len(p) > 1 and p[1]:
                state["threshold"] = p[1]
        return bytes([state["mode"], state["threshold"], 20])

    handler.state = state
    return handler


def backlight(levels=8):
    state = {"enabled": 1, "options": 1 << 3, "level": 3, "times": (30, 60, 300)}

    def handler(fn, p):
        if fn == 0:
            return struct.pack(
                "<BBBHBHHH", state["enabled"], state["options"], 0x28, 0, state["level"], *state["times"]
            )
        if fn == 1:
            enabled, options, _effect, level, dho, dhi, dpow = struct.unpack("<BBBBHHH", p[:10])
            state.update(enabled=enabled, options=options, times=(dho, dhi, dpow))
            if (options >> 3) & 3 == 3:
                state["level"] = level
            return p[:10]
        return bytes([levels])

    handler.state = state
    return handler


def leds(zones=((0x01, (0, 1, 3, 0x0A)),)):
    """zones: (location, effect ids in the order the device numbers them)."""
    state = {"control": 0, "zones": {}}

    def handler(fn, p):
        if fn == 0:
            return bytes([len(zones)]) + struct.pack(">HH", 0, 0)
        if fn == 1:
            location, effects = zones[p[0]]
            return bytes([p[0]]) + struct.pack(">HB", location, len(effects))
        if fn == 2:
            return bytes([p[0], p[1]]) + struct.pack(">HHH", zones[p[0]][1][p[1]], 0, 0)
        if fn == 3:
            state["zones"][p[0]] = (zones[p[0]][1][p[1]], bytes(p[2:12]))
            return p[:12]
        if fn == 8:
            state["control"] = p[0]
        return bytes([state["control"]])

    handler.state = state
    return handler


def controls(table):
    """table: (control id, flags, group, group mask). Reprogrammable is flag 0x10."""
    mapped = {}

    def handler(fn, p):
        if fn == 0:
            return bytes([len(table)])
        if fn == 1:
            cid, flags, group, gmask = table[p[0]]
            return struct.pack(">HHBBBB", cid, cid, flags, 0, group, gmask)
        cid = struct.unpack(">H", p[:2])[0]
        if fn == 3:
            target = struct.unpack(">H", p[3:5])[0]
            if target:
                mapped[cid] = target
        return struct.pack(">HBH", cid, 0, mapped.get(cid, 0) if mapped.get(cid) != cid else 0)

    handler.state = mapped
    return handler


def onboard(mem, mode=1, buttons=8, sector=255):
    """Feature 0x8100 over a dict of sectors (see OnboardMemory)."""
    state = {"mode": mode, "current": 1, "write": None}

    def handler(fn, p):
        if fn == 0:
            return bytes([1, 3, 1, 5, 5, buttons, 16]) + struct.pack(">H", sector) + bytes(7)
        if fn == 1:
            state["mode"] = p[0]
        if fn == 2:
            return bytes([state["mode"]])
        if fn == 3:
            state["current"] = p[1]
        if fn == 4:
            return bytes([0, state["current"]])
        if fn == 5:
            sec, off = struct.unpack(">HH", p[:4])
            return mem.get(sec, bytes(sector))[off : off + 16]
        if fn == 6:
            sec, _off, size = struct.unpack(">HHH", p[:6])
            state["write"] = [sec, size, b""]
        if fn == 7:
            state["write"][2] += p[:16]
        if fn == 8:
            sec, size, buf = state["write"]
            if not P.sector_crc_ok(buf[:size]):
                mem.pop(sec, None)
                raise HidppError("device error 0x04 (hardware error)")
            mem[sec] = buf[:size]
        return b""

    handler.state = state
    return handler


def profile_memory(bindings, sector=255):
    """Five user profiles and their ROM copies with the given button bindings."""
    data = bytearray(b"\xff" * sector)
    data[0], data[1], data[2] = 1, 1, 0
    for i, value in enumerate([800, 1600, 3200, 0, 0]):
        struct.pack_into("<H", data, 3 + 2 * i, value)
    for i, binding in enumerate(bindings):
        data[0x20 + 4 * i : 0x24 + 4 * i] = binding.raw
    led = P.Led(bytearray(11))
    led.set(P.LED_ON, (0, 184, 252))
    data[0xD0:0xDB] = led.raw
    data[0xDB:0xE6] = led.raw
    sealed = P.seal_sector(data)
    directory = bytearray(b"\xff" * sector)
    for i in range(5):
        struct.pack_into(">HBB", directory, 4 * i, i + 1, 1, 0)
    mem = {0: P.seal_sector(directory)}
    for i in range(5):
        mem[i + 1] = sealed
        mem[0x0101 + i] = sealed
    return mem


# ----------------------------------------------------------------------------- whole devices


def mx_master():
    return FakeHidpp(
        "MX Master 3S",
        3,
        {
            0x1004: lambda fn, p: bytes([62, 4, 0, 0]),
            0x2201: dpi(200, 8000, 50, 1000),
            0x2111: smartshift(1, 2),
            0x2121: block(1, 2, b"\x02"),
            0x2150: block(1, 2, b"\x00\x00"),
            0x1B04: controls(
                (
                    (0x50, 0x01, 1, 0),
                    (0x51, 0x01, 1, 0),
                    (0x52, 0x11, 2, 0x06),
                    (0x53, 0x11, 2, 0x06),
                    (0x56, 0x11, 2, 0x06),
                    (0xC3, 0x31, 3, 0x06),
                    (0xC4, 0x31, 3, 0x06),
                )
            ),
        },
    )


def mx_keys():
    return FakeHidpp(
        "MX Keys S",
        0,
        {
            0x1004: lambda fn, p: bytes([88, 8, 1, 1]),
            0x1982: backlight(),
            0x40A3: block(0, 1, b"\x01", prefix=1),
        },
    )


def g213():
    return FakeHidpp(
        "G213 Prodigy Gaming Keyboard",
        0,
        {
            0x8070: leds(((0x01, (0, 1, 3, 0x0A)),)),
            0x40A0: block(0, 1, b"\x00"),
        },
    )


def old_mouse():
    """A wireless mouse with nothing GTune can change, on two AA cells."""
    return FakeHidpp("Wireless Mouse M185", 3, {0x1000: lambda fn, p: bytes([45, 20, 0])})


def pro_wireless():
    """A gaming mouse with onboard profiles that GTune has no drawing of: eight buttons, back and
    forward on both sides, a DPI button under the body."""
    b = P.Binding
    bindings = [b.mouse(1), b.mouse(2), b.mouse(3), b.mouse(4), b.mouse(5), b.mouse(4), b.mouse(5), b.special(0x05)]
    return FakeHidpp(
        "PRO Wireless Gaming Mouse",
        3,
        {
            0x8100: onboard(profile_memory(bindings)),
            0x2201: dpi(100, 16000, 50, 800),
            0x8060: report_rate(),
            0x1001: lambda fn, p: struct.pack(">HB", 3920, 0x00),
        },
    )


class FakeNode:
    """What sits behind hidraw nodes: {(devnode, index): FakeHidpp}; anything else is a receiver slot
    with nothing in it."""

    def __init__(self, devices):
        self.devices = devices

    def opener(self, devnode, index, timeout=1.0):
        dev = self.devices.get((devnode, index))
        if dev is not None:
            return dev

        class Silent(Hidpp20):
            def __init__(self):
                self.fd, self._features = None, {}

            def close(self):
                pass

            def request(self, feature_index, function, params=b""):
                raise Hidpp10Error(0x01 if index == 0xFF else 0x09)

        return Silent()


class FakeDevice(Device):
    """A discovered device whose open() hands back the simulated hardware."""

    def open(self, timeout=1.0):
        return FakeDevice.hardware[self.ident]


FakeDevice.hardware = {}


def scan(models):
    """Run the real discovery over simulated nodes. models: [(devnode, index, usb pid, hid name, FakeHidpp)].
    Returns the devices as FakeDevice (so screens can open them)."""
    from gtune import devices as D

    node = FakeNode({(devnode, index): dev for devnode, index, _pid, _name, dev in models})
    nodes, seen = [], set()
    for devnode, _index, pid, hid_name, _dev in models:
        if devnode not in seen:
            seen.add(devnode)
            nodes.append((devnode, 0x046D, pid, hid_name))
    found = D.discover(nodes, node.opener)
    out = []
    for d in found.devices:
        fake = FakeDevice(d.devnode, d.index, d.pid, d.name, d.kind, d.features)
        FakeDevice.hardware[fake.ident] = node.devices[(d.devnode, d.index)]
        out.append(fake)
    return D.Scan(out, found.denied)


def desk():
    """A mixed desk: two keyboards and a mouse on one receiver, a wired keyboard, a gaming mouse on its
    own receiver."""
    return scan(
        [
            ("/dev/fake-unifying", 1, 0xC52B, "Logitech USB Receiver", mx_master()),
            ("/dev/fake-unifying", 2, 0xC52B, "Logitech USB Receiver", mx_keys()),
            ("/dev/fake-unifying", 4, 0xC52B, "Logitech USB Receiver", old_mouse()),
            ("/dev/fake-g213", 0xFF, 0xC336, "Logitech G213 Prodigy Gaming Keyboard", g213()),
            ("/dev/fake-lightspeed", 1, 0xC539, "Logitech USB Receiver", pro_wireless()),
        ]
    )
