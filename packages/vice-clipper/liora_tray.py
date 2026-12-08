"""Liora: Vice's icon in the system tray from login (2026-12-08).

Vice's recorder starts at login as a service, but its tray icon belongs to
its app (vice-app), whose window carries a whole browser engine (QtWebEngine,
about 440 MB): kept open hidden just for the icon, that is too much. This is
the icon alone, run by "vice-app --tray" (/etc/xdg/autostart/vice-tray.desktop):
a click or "Open Vice" opens Vice's window, which leaves memory again when it
is closed; "Quit Vice" stops the recorder and closes an open window, as Vice's
own Quit does. While this icon is up, Vice's window shows no second one.

Waits for the panel's tray at login, and quits on a desktop without one.
"""
from __future__ import annotations

import fcntl
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

_RUNTIME = Path(os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}")
LOCK_FILE = _RUNTIME / "vice-liora-tray.lock"
_ICONS = (
    Path("/usr/share/icons/hicolor/scalable/apps/vice.svg"),
    Path(__file__).resolve().parent.parent / "assets/vice.svg",
)


def running() -> bool:
    """Whether this tray icon is up (another process holds its lock)."""
    try:
        with open(LOCK_FILE, "a") as handle:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            fcntl.flock(handle, fcntl.LOCK_UN)
            return False
    except BlockingIOError:
        return True
    except OSError:
        return False


def _tray_host(timeout: float = 90.0) -> bool:
    """Whether the desktop shows tray icons (a StatusNotifier host), waiting
    for it at login, when the panel may not be up yet."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            out = subprocess.run(
                ["busctl", "--user", "get-property", "org.kde.StatusNotifierWatcher",
                 "/StatusNotifierWatcher", "org.kde.StatusNotifierWatcher",
                 "IsStatusNotifierHostRegistered"],
                capture_output=True, text=True, timeout=5,
            ).stdout.strip()
            if out == "b true":
                return True
        except (OSError, subprocess.SubprocessError):
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(2)


def _labels() -> tuple[str, str]:
    for var in ("LANGUAGE", "LC_ALL", "LC_MESSAGES", "LANG"):
        value = os.environ.get(var)
        if value:
            if value.lower().startswith("pt"):
                return "Abrir o Vice", "Sair do Vice"
            break
    return "Open Vice", "Quit Vice"


def _window_pid(lock_file: Path) -> int | None:
    """The pid of an open Vice window, from its single-window lock."""
    try:
        with open(lock_file, "a+") as handle:
            try:
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                handle.seek(0)
                text = handle.read().strip()
                return int(text) if text.isdigit() else None
            fcntl.flock(handle, fcntl.LOCK_UN)
    except OSError:
        pass
    return None


def run(log) -> int:
    lock = open(LOCK_FILE, "a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log.info("Liora: Vice's tray icon is already up")
        return 0
    if not _tray_host():
        log.info("Liora: no system tray on this desktop, no Vice icon")
        return 0

    from PyQt6.QtCore import QTimer
    from PyQt6.QtGui import QGuiApplication, QIcon
    from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon

    from . import app as vice_app

    qt = QApplication(sys.argv[:1])
    qt.setQuitOnLastWindowClosed(False)
    QGuiApplication.setDesktopFileName("vice")
    # Logging out (SIGTERM) only closes the icon; the recorder is the
    # service's, and the session stops it.
    signal.signal(signal.SIGTERM, lambda *_: qt.quit())
    signal.signal(signal.SIGINT, lambda *_: qt.quit())
    wake = QTimer()
    wake.timeout.connect(lambda: None)  # lets Python see signals
    wake.start(500)

    icon = QIcon()
    for path in _ICONS:
        if path.exists():
            icon = QIcon(str(path))
            break
    if icon.isNull():
        icon = QIcon.fromTheme("vice")

    open_label, quit_label = _labels()
    menu = QMenu()
    open_action = menu.addAction(open_label)
    menu.addSeparator()
    quit_action = menu.addAction(quit_label)
    tray = QSystemTrayIcon(icon)
    tray.setToolTip("Vice")
    tray.setContextMenu(menu)

    def open_vice() -> None:
        # An open window is raised by vice-app itself.
        subprocess.Popen(["vice-app"], start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def quit_vice() -> None:
        tray.hide()
        try:
            vice_app._stop_daemon_completely()
        except Exception as exc:
            log.warning("Liora: stopping Vice's recorder: %s", exc)
        pid = _window_pid(vice_app.APP_LOCK_FILE)
        if pid:
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass
        qt.quit()

    def activated(reason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger,
                      QSystemTrayIcon.ActivationReason.DoubleClick):
            open_vice()

    open_action.triggered.connect(open_vice)
    quit_action.triggered.connect(quit_vice)
    tray.activated.connect(activated)
    tray.show()
    log.info("Liora: Vice's tray icon is up")
    return qt.exec()
