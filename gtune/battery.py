"""Headset charge: the real level while the cable is in, and how long until it is full.

The headset only reports its battery voltage; HeadsetControl turns that into a percentage with a
curve measured on battery. With the cable in, the charger lifts the voltage, so that percentage is
wrong: 10% on battery reads as 77% a minute after plugging in, and it stays "charging" at 100% even
when full. GTune therefore keeps its own count while charging: it starts from the last level seen
on battery, adds charge for every minute on the cable at the rate this headset has shown before
(slower above 80%, where charging tapers), and checks the result against the voltage. Each time the
headset is unplugged the count is compared with what the battery then reports, and the rate is
corrected.

The app and the tray agent both log samples (`~/.cache/gtune/battery-log.jsonl`); the learned rate
lives in `~/.config/gtune/charge-model.json`.
"""

import json
import os
import time

LOG = os.path.expanduser("~/.cache/gtune/battery-log.jsonl")
MODEL = os.path.expanduser("~/.config/gtune/charge-model.json")
KEEP_SECONDS = 24 * 3600
MIN_GAP = 20  # seconds between stored samples
STEADY_GAP = 210  # an unchanged reading is stored this often, to keep a stretch of use in one piece
TRIM_SLACK = 3600  # old samples are cut in one go, not rewriting the log for every new one
TAPER_FROM = 80

DEFAULT_RATE = 0.75  # percent per minute at full charging current, until this headset has shown its own
RATE_LIMITS = (0.25, 2.5)
ANCHOR_GAP = 10 * 60  # a battery reading this recent before plugging in is the starting level
PLATEAU_MV = 4225  # the charger holds this voltage for the last stretch and when full
FULL_MV = 4230
PLATEAU_LEVEL = 70  # reaching the plateau means at least this much charge
SETTLE = (10 * 60, 40 * 60)  # after unplugging, the reading is trustworthy in this window
RELAX = 30 * 60  # by then the display follows the battery reading again
DEFAULT_DRAIN = 100 / (20 * 60)  # percent per minute in use: the 20 hours Logitech rates the headset for
RATED_HOURS = 20
STRETCH_GAP = 6 * 60  # samples further apart than this are not one stretch of use

# Voltage on the cable -> level, for when no battery reading from before plugging in exists.
# Rough: taken from one charge of this headset, 28 Nov 2026.
CHARGE_CURVE = ((3950, 0), (4007, 10), (4080, 22), (4150, 45), (4200, 65), (PLATEAU_MV, 80))


def _read():
    samples = []
    try:
        with open(LOG) as f:
            for line in f:
                try:
                    samples.append(json.loads(line))
                except ValueError:
                    continue  # a line cut short by a crash
    except OSError:
        pass
    return samples


def load_model():
    model = {"rate": DEFAULT_RATE, "sessions": 0, "learned_until": 0.0, "full_raw": 100.0, "drain": None}
    try:
        with open(MODEL) as f:
            model.update(json.load(f))
    except (OSError, ValueError):
        pass
    model["rate"] = min(RATE_LIMITS[1], max(RATE_LIMITS[0], float(model["rate"])))
    return model


def save_model(model):
    os.makedirs(os.path.dirname(MODEL), mode=0o700, exist_ok=True)
    tmp = MODEL + ".tmp"
    with open(tmp, "w") as f:
        json.dump(model, f, indent=1)
    os.replace(tmp, MODEL)


def record(level, charging, voltage=None, now=None):
    """Append a sample (drops ones closer than MIN_GAP to the last), trim old history, and learn
    from a charge that has just ended."""
    if level is None or level < 0:
        return
    now = now or time.time()
    samples = _read()
    if samples and samples[-1]["charging"] == charging:
        age = now - samples[-1]["t"]
        if age < MIN_GAP or (age < STEADY_GAP and samples[-1]["level"] == int(level)):
            return
    sample = {"t": round(now, 1), "level": int(level), "charging": bool(charging), "mv": voltage}
    stale = bool(samples) and now - samples[0]["t"] > KEEP_SECONDS + TRIM_SLACK
    samples = [s for s in samples if now - s["t"] <= KEEP_SECONDS] + [sample]
    os.makedirs(os.path.dirname(LOG), mode=0o700, exist_ok=True)
    if stale:
        tmp = LOG + ".tmp"
        with open(tmp, "w") as f:
            f.writelines(json.dumps(s) + "\n" for s in samples)
        os.replace(tmp, LOG)
    else:
        with open(LOG, "a") as f:
            f.write(json.dumps(sample) + "\n")
    if not charging:
        model = load_model()
        changed = learn(samples, model)
        drain = drain_rate(samples, model)
        if drain and (not model["drain"] or abs(drain - model["drain"]) > 0.02 * model["drain"]):
            model["drain"] = round(drain, 5)
            changed = True
        if changed:
            save_model(model)


def taper(level):
    """Relative time per percent: 1x below 80%, rising to 2.5x at 100%."""
    return 1.0 if level < TAPER_FROM else 1.0 + 1.5 * (level - TAPER_FROM) / (100 - TAPER_FROM)


def curve_level(voltage):
    """Level the charging voltage suggests on its own."""
    points = CHARGE_CURVE
    if voltage <= points[0][0]:
        return float(points[0][1])
    for (v0, l0), (v1, l1) in zip(points, points[1:]):
        if voltage <= v1:
            return l0 + (l1 - l0) * (voltage - v0) / (v1 - v0)
    return float(points[-1][1])


def _sessions(samples):
    """Charges in the log as (first index, last index), oldest first."""
    out, start = [], None
    for i, s in enumerate(samples):
        if s["charging"] and start is None:
            start = i
        elif not s["charging"] and start is not None:
            out.append((start, i - 1))
            start = None
    if start is not None:
        out.append((start, len(samples) - 1))
    return out


def scaled(raw, model):
    """The headset's on-battery figure on this battery's own scale: what it settles at after a full
    charge counts as 100%."""
    return min(100.0, raw * 100.0 / model.get("full_raw", 100.0))


def _start_level(samples, first, model):
    """(level, source) at the start of the charge that begins at index `first`."""
    head = samples[first]
    before = samples[first - 1] if first else None
    if before and not before["charging"] and head["t"] - before["t"] <= ANCHOR_GAP:
        return scaled(before["level"], model), "counted"
    if head.get("mv"):
        return curve_level(head["mv"]), "voltage"
    return None, "unknown"


def _advance(level, minutes, rate):
    """Level after charging for `minutes` from `level`."""
    while minutes > 0 and level < 100:
        step_end = min(100.0, float(int(level) + 1))
        cost = (step_end - level) * taper(int(level)) / rate
        if cost > minutes:
            return level + minutes * rate / taper(int(level))
        minutes -= cost
        level = step_end
    return min(100.0, level)


def _minutes_left(level, rate):
    minutes, level = 0.0, float(level)
    while level < 100:
        step_end = min(100.0, float(int(level) + 1))
        minutes += (step_end - level) * taper(int(level)) / rate
        level = step_end
    return minutes


def _charge_level(samples, first, last, model):
    """(level as a float, source) at sample `last` of the charge that starts at `first`."""
    rate = model["rate"]
    start, source = _start_level(samples, first, model)
    voltage = samples[last].get("mv") or 0
    if start is None:
        return None, source
    level = _advance(start, (samples[last]["t"] - samples[first]["t"]) / 60, rate)
    if voltage:
        if voltage >= PLATEAU_MV:
            level = max(level, PLATEAU_LEVEL)
            if source == "voltage" and voltage >= FULL_MV:
                level = 100.0  # nothing counted and the voltage is at its ceiling: call it full
        else:
            level = min(level, 99.0, curve_level(voltage) + 25)  # not on the plateau yet, so not full
    return level, source


def drain_rate(samples, model):
    """Percent per minute the headset uses, from stretches of at least an hour on battery in the log
    (the settling time after a charge left out). None when the log has no such stretch."""
    unplugs = [samples[last + 1]["t"] for _first, last in _sessions(samples) if last + 1 < len(samples)]
    stretches, run = [], []
    for s in samples:
        usable = not s["charging"] and not any(0 <= s["t"] - u < RELAX for u in unplugs)
        if usable and (not run or s["t"] - run[-1]["t"] <= STRETCH_GAP):
            run.append(s)
            continue
        stretches.append(run)
        run = [s] if usable else []
    stretches.append(run)
    drop = minutes = 0.0
    for run in stretches:
        if len(run) < 2:
            continue
        span = (run[-1]["t"] - run[0]["t"]) / 60
        fall = scaled(run[0]["level"], model) - scaled(run[-1]["level"], model)
        if span >= 60 and fall >= 3:
            drop += fall
            minutes += span
    return drop / minutes if minutes else None


def plain(level, charging, voltage=None):
    """A headset GTune has no charging model for: its own figure, as `reading` lays it out."""
    return {
        "level": level,
        "raw": level,
        "charging": charging,
        "full": charging and level >= 100,
        "voltage": voltage,
        "estimated": False,
        "source": "battery",
        "minutes": None,
        "rate": None,
        "runtime_h": None,
    }


def from_status(device):
    """What to show for a headset as `headsetcontrol -o json` lists it, or None when it gives no
    level. Logitech headsets that report a voltage are logged and counted while charging."""
    battery = (device or {}).get("battery") or {}
    level, state = battery.get("level", -1), battery.get("status", "")
    if level is None or level < 0 or state not in ("BATTERY_AVAILABLE", "BATTERY_CHARGING"):
        return None
    charging, voltage = state == "BATTERY_CHARGING", battery.get("voltage_mv")
    if voltage is None or str(device.get("id_vendor", "")).lower() != "0x046d":
        return plain(level, charging, voltage)
    record(level, charging, voltage)
    return reading(level, charging, voltage)


def reading(level, charging, voltage=None, now=None, samples=None, model=None):
    """What to show for the battery right now.

    Returns a dict: `level` (int, the real charge as well as GTune can tell), `raw` (HeadsetControl's
    figure), `charging`, `full`, `voltage`, `estimated` (True when `level` is GTune's count rather
    than a battery reading), `source` ('battery', 'counted', 'voltage' or 'unknown'), `minutes`
    (to full while charging, else to empty; None if unknown), `rate` (percent per minute while
    charging, else None) and `runtime_h` (hours a full charge lasts at the measured drain, or None).
    """
    now = now or time.time()
    samples = _read() if samples is None else samples
    model = model or load_model()
    out = {
        "level": level,
        "raw": level,
        "charging": bool(charging),
        "full": False,
        "voltage": voltage,
        "estimated": False,
        "source": "battery",
        "minutes": None,
        "rate": None,
        "runtime_h": None,
    }
    if level is None or level < 0:
        out["level"] = None
        return out
    drain = model.get("drain")
    out["runtime_h"] = round(100 / drain / 60, 1) if drain else None
    sessions = _sessions(samples)
    if not charging:
        shown = scaled(level, model)
        # Just off the cable the voltage is still settling and the reading is wrong (a full battery
        # reads 88%, then 84% two minutes later). Carry the count on from the cable, less what use
        # takes, and hand over to the battery reading gradually once it has settled.
        if sessions and samples and not samples[-1]["charging"]:
            first, last = sessions[-1]
            elapsed = now - samples[last + 1]["t"] if last + 1 < len(samples) else RELAX
            counted, _source = _charge_level(samples, first, last, model)
            if counted is not None and 0 <= elapsed < RELAX:
                coast = counted - (drain or DEFAULT_DRAIN) * elapsed / 60
                weight = max(0.0, (elapsed - SETTLE[0]) / (RELAX - SETTLE[0]))
                shown = coast * (1 - weight) + shown * weight
                out.update(estimated=True, source="counted")
        out["level"] = max(0, min(100, int(round(shown))))
        out["minutes"] = round(shown / (drain or DEFAULT_DRAIN))
        return out
    now_sample = {"t": now, "level": level, "charging": True, "mv": voltage}
    if sessions and samples[-1]["charging"]:
        first = sessions[-1][0]
        run = samples[: sessions[-1][1] + 1] + [now_sample]
    else:  # first sample of this charge is not in the log yet
        first = len(samples)
        run = samples + [now_sample]
    counted, source = _charge_level(run, first, len(run) - 1, model)
    out.update(estimated=True, source=source)
    if counted is None:
        out["level"] = None
        return out
    out["full"] = counted >= 99.5
    out["level"] = 100 if out["full"] else min(99, int(counted))
    out["rate"] = 0.0 if out["full"] else model["rate"] / taper(int(counted))
    out["minutes"] = 0 if out["full"] else max(1, round(_minutes_left(counted, model["rate"])))
    return out


def history(samples=None, model=None, since=None):
    """The level over time as GTune counts it: [(time, level, charging)], oldest first."""
    samples = _read() if samples is None else samples
    model = model or load_model()
    first_of = {}
    for first, last in _sessions(samples):
        for i in range(first, last + 1):
            first_of[i] = first
    out = []
    for i, s in enumerate(samples):
        if since is not None and s["t"] < since:
            continue
        level = scaled(s["level"], model)
        if s["charging"]:
            level, _source = _charge_level(samples, first_of[i], i, model)
            if level is None:
                continue
        out.append((s["t"], level, s["charging"]))
    return out


def learn(samples, model):
    """Correct the model from charges that ended by unplugging: the charging rate from one that stopped
    short of full, the top of this battery's scale from one that ran to full. True if it changed."""
    changed = False
    for first, last in _sessions(samples):
        if last + 1 >= len(samples):
            continue  # still charging
        unplugged = samples[last + 1]["t"]
        if unplugged <= model["learned_until"]:
            continue
        if any(s["charging"] for s in samples[last + 1 :] if s["t"] - unplugged <= SETTLE[0]):
            model["learned_until"] = unplugged  # plugged straight back in: nothing to compare with
            changed = True
            continue
        settled = next(
            (s for s in samples[last + 1 :] if not s["charging"] and SETTLE[0] <= s["t"] - unplugged <= SETTLE[1]), None
        )
        if settled is None:
            if samples[-1]["t"] - unplugged > SETTLE[1]:
                model["learned_until"] = unplugged  # the window passed with no reading
                changed = True
            continue
        model["learned_until"] = unplugged
        changed = True
        start, source = _start_level(samples, first, model)
        counted, _source = _charge_level(samples, first, last, model)
        minutes = (samples[last]["t"] - samples[first]["t"]) / 60
        if counted is not None and counted >= 99.5 and settled["level"] >= 60:
            # Full on the cable: whatever the battery now reads is this battery's 100%.
            top = float(settled["level"]) + (model.get("drain") or DEFAULT_DRAIN) * (settled["t"] - unplugged) / 60
            model["full_raw"] = round(min(100.0, top if model["full_raw"] >= 100 else (model["full_raw"] + top) / 2), 2)
            continue
        end = scaled(settled["level"], model)
        if source != "counted" or minutes < 10 or end - start < 3 or end > 90:
            continue  # too short to tell a rate from
        work = sum(taper(p) for p in range(int(start), int(end)))
        seen = min(RATE_LIMITS[1], max(RATE_LIMITS[0], work / minutes))
        model["rate"] = round(seen if not model["sessions"] else (model["rate"] + seen) / 2, 4)
        model["sessions"] += 1
    return changed


def span_text(minutes):
    return f"{minutes // 60} h {minutes % 60:02d} min" if minutes >= 60 else f"{minutes} min"


def describe(info, now=None):
    """One line for a `reading()`, e.g. 'Full in about 1 h 35 min (around 03:15)'."""
    if not info["charging"] or info["level"] is None:
        return ""
    if info["full"]:
        return "Fully charged"
    if info["minutes"] is None:
        return "Charging"
    finish = time.strftime("%H:%M", time.localtime((now or time.time()) + info["minutes"] * 60))
    return f"Full in about {span_text(info['minutes'])} (around {finish})"


def source_note(info, model=None):
    """Where the number comes from, for the headset page."""
    if not info["estimated"] or info["full"]:
        return ""
    if not info["charging"]:
        return (
            "Just unplugged: the headset's own reading drops a few percent in the first minutes while the "
            f"voltage settles (it says {info['raw']}% now). That is not charge being used, so GTune carries "
            "its count on and follows the battery again once it has settled."
        )
    model = model or load_model()
    learned = (
        f"the rate measured over {model['sessions']} earlier charge{'s' if model['sessions'] != 1 else ''}"
        if model["sessions"]
        else "a typical rate, corrected the first time you unplug"
    )
    if info["source"] == "counted":
        return f"Counted from the level before you plugged in, at {learned}. The headset itself reads {info['raw']}% on the cable, which is not real."
    if info["source"] == "voltage":
        return (
            "GTune did not see the level before the cable went in, so this starts from the charging voltage "
            "and is rough. Unplug and plug in with GTune running for an exact count."
        )
    return ""
