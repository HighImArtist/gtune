"""Entry point: `python3 -m gtune` opens the app, `agent` runs the tray agent, `devices` lists what was
found and what each device supports, `dump` prints the first mouse's onboard memory."""

import sys


def dump():
    from . import profiles as P
    from .hidpp import HidppError, find_hidpp_devices
    from .mouse import open_first_mouse

    print("HID++ candidates:", find_hidpp_devices())
    session, error = open_first_mouse()
    if not session:
        print("Cannot open a mouse:", error)
        return 1
    dev, ob = session.dev, session.onboard
    print(f"{session.name} on {session.devnode}, HID++ {dev.protocol_version()}")
    print("Features:", ", ".join(f"{i}:{fid:#06x}" for i, fid in dev.list_features()))
    print("Onboard info:", ob.info)
    print("Mode:", ob.get_mode(), "active profile:", session.active + 1, "DPI slot:", ob.get_current_dpi_slot())
    try:
        print("Live DPI:", dev.get_dpi(), "range:", dev.dpi_range(), "report rates:", dev.report_rates())
    except HidppError as e:
        print("Live DPI/report rate:", e)
    names = session.button_names()
    for p in session.profiles:
        print(
            f"\nProfile {p.index + 1} sector {p.sector:#06x} enabled={p.enabled} rom={p.from_rom} "
            f"crc_ok={P.sector_crc_ok(bytes(p.data))} name={p.name!r}"
        )
        print(
            f"  rate {p.report_rate_hz} Hz  dpis {p.dpis}  default slot {p.default_dpi_slot}  shift slot {p.shift_dpi_slot}"
        )
        for b, name in enumerate(names):
            print(f"  {name:32} {p.binding(b).describe():28} | G-Shift: {p.binding(b, True).describe()}")
        for z in range(P.LED_ZONES):
            led = p.led(z)
            print(
                f"  LED {z}: mode {led.mode:#04x} colour {led.color} period {led.period_ms} "
                f"brightness {led.brightness}  raw {bytes(led.raw).hex()}"
            )
        print("  raw", bytes(p.data).hex())
    session.close()
    return 0


def devices():
    """Every Logitech device found, its features and the settings GTune builds from them. Read-only:
    the output is what to send along when a model does not behave."""
    from . import features as F
    from .devices import discover
    from .hidpp import HidppError

    scan = discover()
    for name in scan.denied:
        print(f"No permission to open {name}: install udev/70-gtune.rules (see README)")
    if not scan.devices:
        print("No Logitech HID++ 2.0 device answered.")
    for d in scan.devices:
        where = f"slot {d.index} of a receiver" if d.via_receiver else "direct"
        print(f"\n{d.name}  [{d.kind}, {where}, {d.devnode}, usb/bt id {d.pid:04x}, page: {d.role}]")
        print("  features:", " ".join(f"{fid:04x}" for fid in d.features))
        try:
            with d.open() as dev:
                print("  firmware:", F.firmware(dev), "| battery:", F.battery(d, dev))
                for s in F.build(d, dev):
                    try:
                        value = s.read(dev)
                    except (HidppError, IndexError) as e:
                        value = f"unreadable ({e})"
                    print(f"  {s.group:17} {s.label:28} = {value}")
        except (HidppError, OSError) as e:
            print("  did not answer:", e)
    return 0


def main():
    if len(sys.argv) > 1 and sys.argv[1] in ("-h", "--help"):
        print(__doc__)
        return
    if len(sys.argv) > 1 and sys.argv[1] == "devices":
        sys.exit(devices())
    if len(sys.argv) > 1 and sys.argv[1] == "dump":
        sys.exit(dump())
    if len(sys.argv) > 1 and sys.argv[1] == "agent":
        from .agent import main as agent

        agent()
        return
    from .ui.main import main as gui

    gui()


if __name__ == "__main__":
    main()
