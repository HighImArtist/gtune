"""Minimal HID++ 2.0 transport over Linux hidraw: a device on its own cable or Bluetooth link (index
0xFF) or one behind a receiver (index 1-6)."""

import glob
import os
import select
import struct
import time

LOGITECH_VID = 0x046D
REPORT_SHORT = 0x10
REPORT_LONG = 0x11
SHORT_LEN = 7
LONG_LEN = 20
SW_ID = 0x0E
WIRED_DEVICE_INDEX = 0xFF

FEATURE_ROOT = 0x0000
FEATURE_SET = 0x0001
FEATURE_FW_INFO = 0x0003
FEATURE_NAME = 0x0005
FEATURE_ADJUSTABLE_DPI = 0x2201
FEATURE_REPORT_RATE = 0x8060
FEATURE_COLOR_LED = 0x8070
FEATURE_RGB_EFFECTS = 0x8071
FEATURE_ONBOARD_PROFILES = 0x8100

HIDPP_ERRORS = {
    0x01: "unknown",
    0x02: "invalid argument",
    0x03: "out of range",
    0x04: "hardware error",
    0x05: "internal",
    0x06: "invalid feature index",
    0x07: "invalid function",
    0x08: "busy",
    0x09: "unsupported",
}


class HidppError(Exception):
    pass


class Hidpp10Error(HidppError):
    """An answer in the old HID++ 1.0 form: from a receiver itself, a device that only speaks 1.0, or
    a receiver reporting that the device in that slot is asleep or absent."""

    def __init__(self, code):
        super().__init__(f"HID++ 1.0 error {code:#04x}")
        self.code = code


def _descriptor_has_hidpp(path):
    try:
        with open(path, "rb") as f:
            desc = f.read()
    except OSError:
        return False
    # Report IDs 0x10 and 0x11 (0x85 = Report ID item) on vendor page 0xFF00.
    return b"\x85\x11" in desc and b"\x06\x00\xff" in desc


def _hidraw_ids(sysdir):
    try:
        with open(os.path.join(sysdir, "device", "uevent")) as f:
            for line in f:
                if line.startswith("HID_ID="):
                    _bus, vid, pid = line.strip().split("=")[1].split(":")
                    return int(vid, 16), int(pid, 16)
    except OSError:
        pass
    return None, None


def _hidraw_name(sysdir):
    try:
        with open(os.path.join(sysdir, "device", "uevent")) as f:
            for line in f:
                if line.startswith("HID_NAME="):
                    return line.strip().split("=", 1)[1]
    except OSError:
        pass
    return ""


def find_hidpp_devices():
    """Return [(devnode, vid, pid, name)] for Logitech hidraw nodes that speak HID++."""
    found = []
    for sysdir in sorted(glob.glob("/sys/class/hidraw/hidraw*")):
        vid, pid = _hidraw_ids(sysdir)
        if vid != LOGITECH_VID:
            continue
        if not _descriptor_has_hidpp(os.path.join(sysdir, "device", "report_descriptor")):
            continue
        found.append(("/dev/" + os.path.basename(sysdir), vid, pid, _hidraw_name(sysdir)))
    return found


class Hidpp20:
    """One HID++ 2.0 device behind a hidraw node."""

    def __init__(self, devnode, device_index=WIRED_DEVICE_INDEX, timeout=1.0):
        self.devnode = devnode
        self.device_index = device_index
        self.timeout = timeout
        self.fd = os.open(devnode, os.O_RDWR | os.O_NONBLOCK)
        self._features = {}

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def _drain(self):
        while select.select([self.fd], [], [], 0)[0]:
            try:
                os.read(self.fd, 64)
            except BlockingIOError:
                break

    def request(self, feature_index, function, params=b""):
        """Send a long request and return the 16 parameter bytes of the matching reply."""
        params = bytes(params)
        if len(params) > 16:
            raise ValueError("HID++ long report carries at most 16 parameter bytes")
        func_sw = ((function & 0x0F) << 4) | SW_ID
        msg = bytes([REPORT_LONG, self.device_index, feature_index, func_sw]) + params.ljust(16, b"\x00")
        self._drain()
        os.write(self.fd, msg)
        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise HidppError(f"timeout waiting for feature {feature_index:#04x} fn {function}")
            if not select.select([self.fd], [], [], remaining)[0]:
                continue
            try:
                data = os.read(self.fd, 64)
            except BlockingIOError:
                continue
            if len(data) < 4 or data[0] not in (REPORT_SHORT, REPORT_LONG):
                continue
            if data[1] != self.device_index:
                continue
            if data[2] == 0xFF and len(data) >= 6 and data[3] == feature_index and data[4] == func_sw:
                code = data[5]
                raise HidppError(
                    f"device error {code:#04x} ({HIDPP_ERRORS.get(code, 'unknown')}) "
                    f"on feature {feature_index:#04x} fn {function}"
                )
            if data[2] == 0x8F and len(data) >= 6 and data[3] == feature_index and data[4] == func_sw:
                raise Hidpp10Error(data[5])
            if data[2] == feature_index and data[3] == func_sw:
                return data[4:].ljust(16, b"\x00")
            # Anything else is an unsolicited notification (DPI button, profile switch); ignore it.

    def feature_index(self, feature_id):
        """Resolve a feature ID to its index through the root feature; None if absent."""
        if feature_id in self._features:
            return self._features[feature_id]
        reply = self.request(0x00, 0, struct.pack(">H", feature_id))
        index = reply[0] or None
        if feature_id == FEATURE_ROOT:
            index = 0
        self._features[feature_id] = index
        return index

    def call(self, feature_id, function, params=b""):
        index = self.feature_index(feature_id)
        if index is None:
            raise HidppError(f"device lacks feature {feature_id:#06x}")
        return self.request(index, function, params)

    def protocol_version(self):
        reply = self.request(0x00, 1, b"\x00\x00\x5a")
        return reply[0], reply[1]

    def list_features(self):
        idx = self.feature_index(FEATURE_SET)
        count = self.request(idx, 0)[0]
        out = []
        for i in range(1, count + 1):
            reply = self.request(idx, 1, bytes([i]))
            fid = struct.unpack(">H", reply[0:2])[0]
            out.append((i, fid))
            self._features.setdefault(fid, i)
        return out

    def name(self):
        if self.feature_index(FEATURE_NAME) is None:
            return ""
        length = self.call(FEATURE_NAME, 0)[0]
        chunks = b""
        while len(chunks) < length:
            chunks += self.call(FEATURE_NAME, 1, bytes([len(chunks)]))
        return chunks[:length].decode("utf-8", "replace")

    # Adjustable DPI (0x2201): live sensor DPI, independent of what is stored in a profile.
    def dpi_range(self, sensor=0):
        """Return (min, max, step) or a list of discrete DPI values."""
        values = []
        raw = self.call(FEATURE_ADJUSTABLE_DPI, 1, bytes([sensor]))[1:]
        words = [struct.unpack(">H", raw[i : i + 2])[0] for i in range(0, len(raw) - 1, 2)]
        for i, w in enumerate(words):
            if w == 0:
                break
            if w >> 13 == 0b111 and values and i + 1 < len(words):
                step = w & 0x1FFF
                return (values[-1], words[i + 1], step)
            values.append(w)
        return values

    def get_dpi(self, sensor=0):
        reply = self.call(FEATURE_ADJUSTABLE_DPI, 2, bytes([sensor]))
        return struct.unpack(">H", reply[1:3])[0]

    def set_dpi(self, dpi, sensor=0):
        self.call(FEATURE_ADJUSTABLE_DPI, 3, bytes([sensor]) + struct.pack(">H", dpi))

    # Report rate (0x8060).
    def report_rates(self):
        mask = self.call(FEATURE_REPORT_RATE, 0)[0]
        return [1000 // (bit + 1) for bit in range(8) if mask & (1 << bit)]

    def get_report_rate(self):
        ms = self.call(FEATURE_REPORT_RATE, 1)[0]
        return 1000 // ms if ms else 0

    def set_report_rate(self, hz):
        self.call(FEATURE_REPORT_RATE, 2, bytes([max(1, 1000 // hz)]))
