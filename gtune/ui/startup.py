"""Everything that has to be asked of the hardware and the desktop before the device pages can be
built. It runs on a thread, so the window is up while it happens."""

import threading
from dataclasses import dataclass

from PyQt6.QtCore import QObject, pyqtSignal

from .. import brands
from .. import devices as D
from .. import headset as H
from .. import touchpad as TP
from .. import voice as V
from ..mouse import open_mouse

PRO_X = "046d-0aba"


@dataclass
class Headset:
    control: H.HeadsetControl
    status: dict  # HeadsetControl's entry for it, or None
    hardware: H.HeadsetDevice
    firmware: str
    sink: str
    mic_volume: float
    missing_plugins: list

    @property
    def model(self):
        if not self.status:
            return PRO_X
        return "-".join(str(self.status.get(k, "0x0000"))[2:] for k in ("id_vendor", "id_product"))

    def has(self, capability):
        """Whether to offer a control. Without an answer from the headset, offer it."""
        return not self.status or capability in self.status.get("capabilities", [])


@dataclass
class Found:
    scan: D.Scan
    mice: dict  # Device.ident -> (session or None, error)
    touchpad: object
    headset: Headset


def headset():
    control = H.HeadsetControl()
    hardware = H.HeadsetDevice()
    return Headset(
        control=control,
        status=control.status(),
        hardware=hardware,
        firmware=hardware.firmware(),
        sink=H.headset_sink_name(),
        mic_volume=V.mic_volume(),
        missing_plugins=V.missing_plugins(),
    )


def touchpad():
    try:
        return TP.find_touchpad()
    except TP.TouchpadError:
        return None


def look():
    scan = D.discover()
    mice = {d.ident: open_mouse(d) for d in scan.devices if d.role == "mouse"}
    return Found(scan, mice, touchpad(), headset())


def others():
    """Other makers' devices, their battery read along the way so the window does not have to ask."""
    found = brands.find()
    for device in found:
        device.reading = device.battery_of(device)
    return found


class Looker(QObject):
    """Runs look() and then others() on a thread and hands the results (or the error) to the window's
    thread. In that order, so a driver service that hangs never holds back the Logitech pages."""

    done = pyqtSignal(object)
    more = pyqtSignal(list)

    def start(self):
        def run():
            try:
                self.done.emit(look())
            except Exception as e:  # shown on the home screen: an empty window would say nothing
                self.done.emit(e)
                return
            try:
                self.more.emit(others())
            except Exception as e:  # a broken third-party driver costs only its own devices
                print("Looking for other devices failed:", e)
                self.more.emit([])

        threading.Thread(target=run, daemon=True).start()
