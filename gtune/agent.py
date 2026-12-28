"""GTune background agent: tray icon, headset battery alerts, per-game mouse profiles.

KWin reports the focused window through a tiny KWin script that calls this agent over D-Bus
(org.gtune.Agent /Agent ActiveWindow(resourceClass, caption)). Rules live in
~/.config/gtune/games.json; the UI edits that file and the agent reloads it on change.
"""

import json
import os
import struct
import subprocess
import sys
import time

from PyQt6.QtCore import QFileSystemWatcher, QObject, QTimer, pyqtClassInfo, pyqtSlot
from PyQt6.QtDBus import QDBusAbstractAdaptor, QDBusConnection, QDBusInterface, QDBusMessage
from PyQt6.QtGui import QAction, QActionGroup
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

from . import battery as B
from . import headset as H
from . import voice as V
from .hidpp import FEATURE_ONBOARD_PROFILES, HidppError
from .profiles import OnboardProfiles

SERVICE = "org.gtune.Agent"
GAMES = os.path.join(H.CONFIG_DIR, "games.json")
RECENT = os.path.expanduser("~/.cache/gtune/recent-apps.json")
KWIN_SCRIPT = os.path.expanduser("~/.local/share/gtune/kwin/active-window.js")
KWIN_PLUGIN = "gtune-active-window"
AUTOSTART = os.path.expanduser("~/.config/autostart/gtune-agent.desktop")
PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LOW_LEVELS = (15, 5)
IGNORED_APPS = {"", "plasmashell", "org.kde.plasmashell", "kwin_wayland", "krunner", "org.kde.krunner"}

KWIN_JS = f"""// Written by GTune: report the focused window to the GTune agent.
function report(w) {{
    if (!w || w.skipTaskbar) return;
    callDBus("{SERVICE}", "/Agent", "{SERVICE}", "ActiveWindow", String(w.resourceClass || ""), String(w.caption || ""));
}}
workspace.windowActivated.connect(report);
report(workspace.activeWindow);
"""


def load_games():
    data = {"enabled": True, "default_profile": None, "rules": []}
    try:
        with open(GAMES) as f:
            saved = json.load(f)
        if isinstance(saved, dict):
            data.update(saved)
    except (OSError, ValueError):
        pass
    rules = data.get("rules")
    data["rules"] = [r for r in rules if isinstance(r, dict)] if isinstance(rules, list) else []
    return data


def save_games(data):
    os.makedirs(os.path.dirname(GAMES), mode=0o700, exist_ok=True)
    with open(GAMES, "w") as f:
        json.dump(data, f, indent=1)


def load_recent():
    try:
        with open(RECENT) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def autostart_enabled():
    return os.path.exists(AUTOSTART)


def set_autostart(on):
    if not on:
        if os.path.exists(AUTOSTART):
            os.remove(AUTOSTART)
        return
    os.makedirs(os.path.dirname(AUTOSTART), exist_ok=True)
    with open(AUTOSTART, "w") as f:
        f.write(f"""[Desktop Entry]
Type=Application
Name=GTune agent
Comment=Headset battery alerts and per-game mouse profiles
Exec=python3 -m gtune agent
Path={PROJECT_DIR.replace(chr(92), chr(92) * 2)}
Icon=input-mouse
X-GNOME-Autostart-enabled=true
NoDisplay=true
""")


def agent_running():
    bus = QDBusConnection.sessionBus()
    return bus.interface().isServiceRegistered(SERVICE).value()


def start_agent_detached():
    subprocess.Popen(
        [sys.executable, "-m", "gtune", "agent"],
        cwd=PROJECT_DIR,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


@pyqtClassInfo("D-Bus Interface", SERVICE)
class AgentAdaptor(QDBusAbstractAdaptor):
    def __init__(self, agent):
        super().__init__(agent)
        self.agent = agent

    @pyqtSlot(str, str)
    def ActiveWindow(self, app, caption):
        self.agent.on_active_window(app, caption)

    @pyqtSlot()
    def Reload(self):
        self.agent.reload_games()


class Mouse:
    """Lazily opened handle that only switches the active onboard profile."""

    def __init__(self):
        self.dev = None
        self.onboard = None

    def _open(self):
        if self.onboard:
            return True
        from .devices import discover

        for found in discover().devices:
            if not found.has(FEATURE_ONBOARD_PROFILES):
                continue
            try:
                dev = found.open()
            except OSError:
                continue
            try:
                if dev.feature_index(FEATURE_ONBOARD_PROFILES) is not None:
                    self.dev, self.onboard = dev, OnboardProfiles(dev)
                    return True
            except (HidppError, OSError):
                pass
            dev.close()
        return False

    def _do(self, fn):
        for _attempt in range(2):
            if not self._open():
                return None
            try:
                return fn(self.onboard)
            except (HidppError, OSError):
                self.close()
        return None

    def current(self):
        return self._do(lambda ob: ob.get_current_profile())

    def count(self):
        return self._do(lambda ob: ob.info.profile_count) or 5

    def activate(self, index):
        return self._do(lambda ob: ob.set_current_profile(index)) is not None or self.current() == index

    def close(self):
        if self.dev:
            self.dev.close()
        self.dev = self.onboard = None


class Agent(QObject):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.mouse = Mouse()
        self.hc = H.HeadsetControl()
        self.eq = H.Equalizer()
        self.voice = V.Voice()
        self.games = load_games()
        self.recent = load_recent()
        self.base_profile = None  # profile in use before a game rule switched it
        self.game_active = None
        self.battery = None
        self.eta = ""
        self.alerted = set()
        from .ui import art

        self.art = art

        self.tray = QSystemTrayIcon(self)
        self.tray.activated.connect(self.on_tray)
        self.menu = QMenu()
        self.tray.setContextMenu(self.menu)
        self.menu.aboutToShow.connect(self.build_menu)
        self.update_tray()
        self.tray.show()

        AgentAdaptor(self)
        bus = QDBusConnection.sessionBus()
        bus.registerObject("/Agent", self)
        if not bus.registerService(SERVICE):
            print("GTune agent is already running.")
            sys.exit(0)
        self.load_kwin_script()

        self.watcher = QFileSystemWatcher(self)
        os.makedirs(H.CONFIG_DIR, mode=0o700, exist_ok=True)
        self.watcher.addPath(H.CONFIG_DIR)
        self.watcher.directoryChanged.connect(lambda _p: self.reload_games())

        self.poll = QTimer(self)
        self.poll.timeout.connect(self.check_battery)
        self.poll.timeout.connect(self.resend_settings)
        self.poll.start(120_000)
        self.settled = set()  # devices whose remembered settings were sent since they appeared
        QTimer.singleShot(1500, self.check_battery)
        QTimer.singleShot(2500, self.resend_settings)
        app.aboutToQuit.connect(self.shutdown)

    # -- KWin focus reporting
    def load_kwin_script(self):
        os.makedirs(os.path.dirname(KWIN_SCRIPT), exist_ok=True)
        with open(KWIN_SCRIPT, "w") as f:
            f.write(KWIN_JS)
        scripting = QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting")
        if not scripting.isValid():
            print("KWin scripting is not available; per-game profiles are off.")
            return
        scripting.call("unloadScript", KWIN_PLUGIN)
        reply = scripting.call("loadScript", KWIN_SCRIPT, KWIN_PLUGIN)
        if reply.type() == QDBusMessage.MessageType.ErrorMessage:
            print("KWin refused the script:", reply.errorMessage())
            return
        script_id = reply.arguments()[0]
        for path in (f"/Scripting/Script{script_id}", f"/{script_id}"):
            script = QDBusInterface("org.kde.KWin", path, "org.kde.kwin.Script")
            if script.isValid():
                script.call("run")
                break
        else:
            QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting").call("start")

    def shutdown(self):
        QDBusInterface("org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting").call("unloadScript", KWIN_PLUGIN)
        self.mouse.close()

    # -- games
    def reload_games(self):
        self.games = load_games()

    def remember(self, app, caption):
        self.recent = [r for r in self.recent if r.get("app") != app]
        self.recent.insert(0, {"app": app, "caption": caption[:80], "seen": int(time.time())})
        del self.recent[25:]
        # Window titles can name documents, tabs and chats: the list is for this user only.
        os.makedirs(os.path.dirname(RECENT), mode=0o700, exist_ok=True)
        with open(os.open(RECENT, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
            os.fchmod(f.fileno(), 0o600)
            json.dump(self.recent, f, indent=1)

    def profile_index(self, number):
        """A profile number from games.json (1-based) as an index, or None when the mouse has no such
        profile or the file holds something else there."""
        try:
            index = int(number) - 1
        except (TypeError, ValueError):
            return None
        return index if 0 <= index < self.mouse.count() else None

    def on_active_window(self, app, caption):
        if app.lower() in IGNORED_APPS or app.lower().startswith("org.kde.plasma"):
            return
        if not self.games.get("enabled", True):
            return
        self.remember(app, caption)
        rule = next((r for r in self.games.get("rules", []) if str(r.get("app", "")).lower() == app.lower()), None)
        target = self.profile_index(rule.get("profile")) if rule else None
        if target is not None:
            if self.game_active is None:
                self.base_profile = self.mouse.current()
            if self.mouse.current() != target and self.mouse.activate(target):
                self.notify(f"{rule.get('name') or app}: mouse profile {target + 1}")
            self.game_active = app
        elif self.game_active is not None:
            target = self.profile_index(self.games.get("default_profile"))
            if target is None:
                target = self.base_profile
            if target is not None and self.mouse.current() != target:
                self.mouse.activate(target)
            self.game_active = None
        self.update_tray()

    # -- headset
    def resend_settings(self):
        """Most settings of a device without onboard profiles last until it loses power. When such a
        device (re)appears, send what was chosen for it in GTune again."""
        from . import features as F
        from .devices import discover

        saved = F.load_saved()
        if not saved:
            return
        present = set()
        for device in discover().devices:
            present.add(device.ident)
            if device.ident in saved and device.ident not in self.settled and device.role == "generic":
                try:
                    with device.open(timeout=0.5) as dev:
                        F.apply_saved(device, dev)
                    self.settled.add(device.ident)
                except (HidppError, OSError, IndexError, ValueError, struct.error):
                    pass
        self.settled &= present  # gone (asleep, unplugged): send again when it is back

    def check_battery(self):
        info = self.hc.status() if self.hc.available else None
        bat = (info or {}).get("battery") or {}
        raw, state = bat.get("level", -1), bat.get("status", "")
        if raw < 0 or state not in ("BATTERY_AVAILABLE", "BATTERY_CHARGING"):
            self.battery = None
            self.update_tray()
            return
        charging = state == "BATTERY_CHARGING"
        B.record(raw, charging, bat.get("voltage_mv"))
        # The headset's own figure is wrong on the cable; B.reading() is the level GTune counts.
        now = B.reading(raw, charging, bat.get("voltage_mv"))
        level = now["level"] if now["level"] is not None else raw
        self.battery = (level, charging)
        self.eta = B.describe(now)
        if charging:
            self.alerted -= set(LOW_LEVELS)
            if not now["full"]:
                self.alerted.discard("full")
            elif "full" not in self.alerted:
                self.alerted.add("full")
                self.notify("Headset fully charged.")
            self.poll.setInterval(60_000)
        else:
            self.poll.setInterval(120_000)
            for threshold in LOW_LEVELS:
                if level <= threshold and threshold not in self.alerted:
                    self.alerted.update(t for t in LOW_LEVELS if t >= threshold)
                    mins = bat.get("time_to_empty_min")
                    extra = f", about {mins} min left" if mins else ""
                    self.notify(f"Headset battery {level}%{extra}. Time to charge.", urgent=threshold == 5)
                    break
            if level > LOW_LEVELS[0] + 5:
                self.alerted -= set(LOW_LEVELS)
        self.update_tray()

    # -- tray
    def update_tray(self):
        low = self.battery and not self.battery[1] and self.battery[0] <= LOW_LEVELS[0]
        from .ui import theme as T

        self.tray.setIcon(self.art.icon("headset" if self.battery else "mouse", T.DANGER if low else "#e8eaed", 22))
        lines = ["GTune"]
        if self.battery:
            lines.append(f"Headset {self.battery[0]}%" + (" (charging)" if self.battery[1] else ""))
            if self.battery[1] and self.eta and self.eta != "Charging":
                lines.append(self.eta)
        if self.game_active:
            lines.append(f"Game profile for {self.game_active}")
        self.tray.setToolTip("\n".join(lines))

    def on_tray(self, reason):
        if reason == QSystemTrayIcon.ActivationReason.Trigger:
            self.open_app()

    def open_app(self):
        subprocess.Popen(
            [sys.executable, "-m", "gtune"],
            cwd=PROJECT_DIR,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    def build_menu(self):
        m = self.menu
        m.clear()
        m.addAction("Open GTune", self.open_app)
        m.addSeparator()
        if self.battery:
            info = m.addAction(f"Headset battery {self.battery[0]}%" + (" · charging" if self.battery[1] else ""))
            info.setEnabled(False)
            if self.battery[1] and self.eta and self.eta != "Charging":
                m.addAction(self.eta).setEnabled(False)
        profiles = m.addMenu("Mouse profile")
        current = self.mouse.current()
        group = QActionGroup(profiles)
        for i in range(self.mouse.count()):
            act = QAction(f"Profile {i + 1}", profiles, checkable=True)
            act.setChecked(i == current)
            act.triggered.connect(lambda _c, idx=i: self.mouse.activate(idx))
            group.addAction(act)
            profiles.addAction(act)
        if current is None:
            profiles.setEnabled(False)
        games = QAction("Switch mouse profile per game", m, checkable=True)
        games.setChecked(self.games.get("enabled", True))
        games.toggled.connect(self.toggle_games)
        m.addAction(games)
        m.addSeparator()
        eq = QAction("Headset equalizer", m, checkable=True)
        eq.setChecked(self.eq.running())
        eq.toggled.connect(self.toggle_eq)
        m.addAction(eq)
        voice = QAction("Voice processing", m, checkable=True)
        voice.setChecked(self.voice.running())
        voice.toggled.connect(lambda on: self.voice.enable() if on else self.voice.disable())
        m.addAction(voice)
        m.addSeparator()
        m.addAction("Quit agent", self.app.quit)

    def toggle_games(self, on):
        self.games = load_games()
        self.games["enabled"] = on
        save_games(self.games)

    def toggle_eq(self, on):
        target = H.headset_sink_name()
        if target:
            (self.eq.enable if on else self.eq.disable)(target)

    def notify(self, text, urgent=False):
        icon = QSystemTrayIcon.MessageIcon.Warning if urgent else QSystemTrayIcon.MessageIcon.Information
        self.tray.showMessage("GTune", text, icon, 8000)


def main():
    app = QApplication(sys.argv[:1])
    app.setApplicationName("GTune agent")
    app.setDesktopFileName("gtune")
    app.setQuitOnLastWindowClosed(False)
    Agent(app)
    sys.exit(app.exec())
