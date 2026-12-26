"""Offline regression checks for transient top-level widgets and client polling."""
import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock, patch

import psutil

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
from PyQt5.QtCore import QEvent, QFile, QObject, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QWidget, QSystemTrayIcon
from qasync import QEventLoop
from app.common.config import cfg
from app.common.util import lolProcesses
from app.common.wegame import findWeGame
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
    class TestWindow(MainWindow):
        def show(self):
            self.setAttribute(Qt.WA_DontShowOnScreen)
            super().show()

    with patch.object(QSystemTrayIcon, 'isSystemTrayAvailable', return_value=True), \
            patch('app.view.main_window.lolProcesses', return_value=([], False)), \
            patch.object(MainWindow, '_MainWindow__initListener'), \
            patch('app.view.start_interface.findWeGame', return_value=None), \
            patch('app.view.main_window.getLoLPathByRegistry', return_value=''):
        window = TestWindow()
    sys.excepthook = sys.__excepthook__
    window.opggWindow.hextechLive.stop()
    QTest.qWait(400)
    assert events.shown == ([] if silent else ['TestWindow']), events.shown
    if silent:
        window.trayIcon.activated.emit(QSystemTrayIcon.DoubleClick)
        QTest.qWait(400)
        assert events.shown == ['TestWindow'], events.shown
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
    assert home.historyButton.isEnabled()
    original = window.size()
    window.resize(760, 480)
    QTest.qWait(60)
    assert home.historyButton.geometry().bottom() < home.viewport().height()
    window.resize(original)
    QTest.qWait(60)
    artwork = home.banner._art
    home.banner.grab()
    assert artwork is not None and home.banner._art is artwork
    with patch('app.view.main_window.animations_enabled', return_value=True):
        for tab in (window.settingInterface, home, window.settingInterface, home):
            window.switchTo(tab)
            QTest.qWait(25)
            assert window.stackedWidget.currentWidget() is tab
            assert 0 <= tab.y() <= 6
        QTest.qWait(200)
        assert home.y() == 0
    home.showLoadingPage()
    assert not home.searchButton.isEnabled() and not home.historyButton.isEnabled()
    with patch('app.view.main_window.animations_enabled', return_value=False):
        window.switchTo(window.settingInterface)
        assert window.stackedWidget.currentWidget() == window.settingInterface
        window.switchTo(home)
    assert events.shown == ['TestWindow'], events.shown
    processes = [SimpleNamespace(pid=i, info={'name': name}) for i, name in enumerate(
        (None, 'leagueclientux.exe', 'LeagueClientUx', 'League of Legends.exe', 'LeagueClient.exe'))]
    with patch('psutil.process_iter', return_value=processes), \
            patch('subprocess.Popen', side_effect=AssertionError('unexpected child process')):
        assert lolProcesses() == ([1, 2], True)
    assert home.pushButton.text() == '启动英雄联盟'
    assert home.directButton.isHidden()
    if not silent:
        verify_wegame(window)
    window.opggWindow.stop()
    window.trayIcon.hide()
    window.hide()
    print('PASS', 'silent' if silent else 'normal', 'startup, directory, search, motion and polling')


def verify_wegame(window):
    home = window.startInterface
    root = Path(os.environ['APPDATA']) / '新安装'
    root.mkdir()
    exe = root / 'WeGame.exe'
    exe.touch()
    wrong = root / 'launcher.exe'
    wrong.touch()
    edition = root / '英雄联盟WeGame版.lnk'
    platform = root / 'WeGame.lnk'
    assert QFile.link(str(wrong), str(edition)) and QFile.link(str(exe), str(platform))
    with patch('app.common.wegame._shortcuts', return_value=[edition, platform]), \
            patch('app.common.wegame._registered_paths', return_value=[]):
        assert findWeGame(root / '旧路径/WeGame.exe') == exe
    with patch('app.common.wegame._shortcuts', return_value=[edition]), \
            patch('app.common.wegame._registered_paths', return_value=[wrong]):
        assert findWeGame() is None
    with patch('app.common.wegame._shortcuts', return_value=[]), \
            patch('winreg.OpenKey'), patch('winreg.QueryValueEx', return_value=(f'"{exe}",0', 1)):
        assert findWeGame() == exe
    live = SimpleNamespace(info={'name': 'WEGAME.EXE'}, exe=Mock(return_value=str(exe)))
    denied = SimpleNamespace(info={'name': 'wegame.exe'}, exe=Mock(side_effect=psutil.AccessDenied()))
    league = SimpleNamespace(info={'name': 'LeagueClientUx.exe'}, pid=42)
    with patch('psutil.process_iter', return_value=[denied, league, live]):
        for _ in range(2):
            assert lolProcesses(window.processListener._observeWeGame) == ([42], False)
    live.exe.assert_called_once()
    saved = json.loads((Path(os.environ['APPDATA']) / 'Seraphine/config.json').read_text('utf-8'))
    assert findWeGame(saved['General']['WeGamePath']) == exe
    assert window.avatarWidget.name == home.pushButton.text() == '打开 WeGame'
    assert home.pushButton.toolTip() == str(exe)
    with patch('os.startfile') as launch:
        home.pushButton.click()
        launch.assert_called_once_with(str(exe), cwd=str(root))
    with patch('os.startfile', side_effect=OSError), patch('app.view.start_interface.InfoBar.error') as error:
        home.pushButton.click()
        assert home.directory.isVisible() and home.directButton.isVisible()
        error.assert_called_once()
    home.hideLoadingPage('测试')
    assert home.pushButton.text() == '切换客户端' and not home.pushButton.toolTip()
    home.showLoadingPage()
    assert home.pushButton.text() == '打开 WeGame'
    tcls = root / '英雄联盟/TCLS'
    tcls.mkdir(parents=True)
    (tcls / 'client.exe').touch()
    first = cfg.get(cfg.lolFolder)[0]
    assert window._MainWindow__setLolInstallFolder(str(tcls.parent / 'LeagueClient'))
    assert window._MainWindow__setLolInstallFolder(str(tcls).lower())
    assert not window._MainWindow__setLolInstallFolder(str(root / 'missing'))
    assert [Path(item) for item in cfg.get(cfg.lolFolder)] == [tcls, Path(first)]
    cfg.set(cfg.lolFolder, [first, tcls.as_posix()])
    window._MainWindow__initConfig()
    assert cfg.get(cfg.lolFolder)[0] == tcls.as_posix()
    print('PASS WeGame process detection, persistence, launch, fallback and game folder priority')


if __name__ == '__main__':
    verify()
