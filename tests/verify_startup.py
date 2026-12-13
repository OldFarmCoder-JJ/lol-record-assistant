"""Offline regression checks for transient top-level widgets and client polling."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
os.environ['APPDATA'] = tempfile.mkdtemp(prefix='Seraphine-startup-')
sys.path.insert(0, str(ROOT / 'Seraphine'))
os.chdir(ROOT / 'Seraphine')
from app.common.qt_runtime import cache_windows_version, configure_platform_plugins
import platform
original_version_probe = getattr(platform, "_syscmd_ver", None)
with patch("subprocess.Popen", side_effect=AssertionError("unexpected version command")):
    cache_windows_version()
assert getattr(platform, "_syscmd_ver", None) is original_version_probe
configure_platform_plugins()
from PyQt5.QtCore import QEvent, QObject, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QWidget, QSystemTrayIcon
from qasync import QEventLoop
from app.common.config import cfg
from app.common.util import lolProcesses
from app.view.main_window import MainWindow


class WindowEvents(QObject):
    """Inspect Show events, including controls hidden again before the next frame."""
    def __init__(self):
        super().__init__()
        self.shown = []

    def eventFilter(self, widget, event):
        if event.type() == QEvent.Show and isinstance(widget, QWidget) and widget.isWindow():
            self.shown.append(type(widget).__name__)
        return False


def verify():
    silent = '--silent' in sys.argv
    app = QApplication([])
    app.setAttribute(Qt.AA_DontCreateNativeWidgetSiblings)
    loop = QEventLoop(app)
    asyncio.set_event_loop(loop)
    events = WindowEvents()
    app.installEventFilter(events)
    cfg.set(cfg.enableSilent, silent)
    cfg.set(cfg.enableStartLolWithApp, False)
    cfg.set(cfg.lolFolder, [] if silent else ['C:/Mock/TCLS'])
    with patch.object(QSystemTrayIcon, 'isSystemTrayAvailable', return_value=True), \
            patch.object(MainWindow, '_MainWindow__initListener'), \
            patch('app.view.main_window.getLoLPathByRegistry', return_value=''):
        window = MainWindow()
    sys.excepthook = sys.__excepthook__
    window.opggWindow.hextechLive.stop()
    QTest.qWait(400)
    assert events.shown == ([] if silent else ['MainWindow']), events.shown
    if silent:
        window.trayIcon.activated.emit(QSystemTrayIcon.DoubleClick)
        QTest.qWait(400)
        assert events.shown == ['MainWindow'], events.shown
    home = window.startInterface
    assert home.banner.scene.isValid() and not window.opggWindow.isVisible()
    assert home.directory.isVisible() == silent
    home.directoryButton.click()
    assert home.directory.isVisible() != silent
    home.searchEdit.setText(' 测试 ')
    assert not home.searchButton.isEnabled()
    home.hideLoadingPage('测试')
    QTest.qWait(400)
    assert home.searchButton.isEnabled() and not home.directory.isVisible()
    assert not home.banner.reveal.state()
    home.showLoadingPage()
    assert not home.searchButton.isEnabled()
    with patch('app.view.main_window.animations_enabled', return_value=False):
        window.switchTo(window.settingInterface)
        assert window.stackedWidget.currentWidget() == window.settingInterface
        window.switchTo(home)
    assert events.shown == ['MainWindow'], events.shown
    processes = [SimpleNamespace(pid=i, info={'name': name}) for i, name in enumerate(
        (None, 'leagueclientux.exe', 'LeagueClientUx', 'League of Legends.exe', 'LeagueClient.exe'))]
    with patch('psutil.process_iter', return_value=processes), \
            patch('subprocess.Popen', side_effect=AssertionError('unexpected child process')):
        assert lolProcesses() == ([1, 2], True)
    window.opggWindow.stop()
    window.trayIcon.hide()
    window.hide()
    print('PASS', 'silent' if silent else 'normal', 'startup, directory, search, motion and polling')


if __name__ == '__main__':
    verify()
