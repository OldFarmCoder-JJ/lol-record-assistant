"""Offline Qt regression for full-screen focus, repeated events and delayed I/O."""
import asyncio
import os
from pathlib import Path
import sys
import tempfile
from unittest.mock import AsyncMock, Mock, patch

ROOT = Path(__file__).resolve().parents[1]
os.environ['APPDATA'] = tempfile.mkdtemp(prefix='Seraphine-match-')
sys.path.insert(0, str(ROOT / 'Seraphine'))
os.chdir(ROOT / 'Seraphine')
from app.common.qt_runtime import configure_platform_plugins
configure_platform_plugins()
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QSystemTrayIcon
from qasync import QEventLoop
from app.common.config import cfg
from app.common.qfluentwidgets import IndeterminateProgressRing
from app.common.signals import signalBus
from app.components.message_box import UpdateMessageBox
from app.lol.game_session import maintenanceAllowed, PLAYING
from app.lol.connector import connector
from app.lol.tools import fixLCUWindowViaExe
from app.view.main_window import MainWindow


async def verify():
    cfg.set(cfg.enableSilent, True)
    cfg.set(cfg.enableStartLolWithApp, False)
    cfg.set(cfg.autoShowOpgg, True)
    cfg.set(cfg.enableOpggOnTop, True)
    cfg.set(cfg.enableAutoReconnect, True)
    cfg.set(cfg.logGameFocus, True)
    assert cfg.get(cfg.enableGameStartMinimize)
    with patch.object(QSystemTrayIcon, 'isSystemTrayAvailable', return_value=True), \
            patch.object(MainWindow, '_MainWindow__initListener'), \
            patch('app.view.start_interface.findWeGame', return_value=None), \
            patch('app.view.main_window.getLoLPathByRegistry', return_value=''):
        window = MainWindow()
    sys.excepthook = sys.__excepthook__
    draft = window.opggWindow
    for widget in (window, draft):
        widget.setAttribute(Qt.WA_DontShowOnScreen)
    window.show()
    draft.onGameStatus('ChampSelect')
    assert draft.isVisible() and draft.windowFlags() & Qt.WindowStaysOnTopHint
    window.currentSummoner = {'summonerId': 1}
    window._MainWindow__onGameStart = AsyncMock(side_effect=asyncio.Event().wait)
    info = dict(tag_name='v9.0.0', body='test', forbidden=False, assets=[])
    dialog = UpdateMessageBox(info, window, window.canUpdate)
    with patch.object(draft, 'activateWindow') as activate, patch.object(draft, 'raise_') as raised, \
            patch.object(window, 'showMinimized', wraps=window.showMinimized) as minimize, \
            patch.object(window.checkUpdateThread, 'start') as check, \
            patch('subprocess.Popen', side_effect=AssertionError('unexpected console')), \
            patch('ctypes.windll.shell32.ShellExecuteW') as shell:
        for phase in ('GameStart', 'InProgress', 'Reconnect', 'Reconnect', 'GameStart', 'InProgress'):
            signalBus.gameStatusChanged.emit(phase)
            await asyncio.sleep(.01)
            assert not draft.isVisible() and not draft.windowFlags() & Qt.WindowStaysOnTopHint
            assert not window.canUpdate()
            assert draft.hextechLive.timer.interval() == 20000
            window._MainWindow__startUpdateCheck(manual=False)
            draft.onChampSelect(dict(gameId=1, myTeam=[]))
            assert draft.currentDraftSession is None
        assert window._reconnectTask is None
        window._MainWindow__onGameStart.assert_awaited_once()
        check.assert_not_called()
        activate.assert_not_called()
        raised.assert_not_called()
        minimize.assert_called_once()
        assert dialog.interrupted
        with patch.object(connector, 'getGameStatus', AsyncMock(return_value='InProgress')), \
                patch.object(connector, 'getClientZoom', AsyncMock(return_value=1)):
            assert not await fixLCUWindowViaExe()
            shell.assert_not_called()
    rings = [w for w in QApplication.allWidgets() if isinstance(w, IndeterminateProgressRing)]
    assert rings and all(not w.aniGroup.state() for w in rings if not w.isVisible()), rings
    focus = window.focusLog
    assert focus.isActive()
    with patch('win32gui.GetForegroundWindow', return_value=1), \
            patch('win32process.GetWindowThreadProcessId', side_effect=[(0, n) for n in [1, 1, 2, 3]]), \
            patch('psutil.Process', side_effect=[Mock(**{'name.return_value': n}) for n in
                ('League of Legends.exe', 'WindowsTerminal.exe', 'other.exe')]) as proc, \
            patch('app.lol.game_session.logger.critical') as log:
        for _ in range(4):
            focus.sample()
        assert proc.call_count == 3 and log.call_count == 1
        assert 'WindowsTerminal.exe' in log.call_args.args[0]
    signalBus.gameStatusChanged.emit('WaitingForStats')
    await asyncio.sleep(.02)
    assert not focus.isActive() and not window.canUpdate()
    signalBus.gameStatusChanged.emit('EndOfGame')
    await asyncio.sleep(.02)
    assert draft.hextechLive.timer.interval() == 2000
    with patch('app.lol.game_session.lolProcesses', return_value=([1], False)):
        assert window.canUpdate() and not maintenanceAllowed(None)
        for phase in (*PLAYING, 'ReadyCheck', 'Matchmaking', 'ChampSelect', 'PreEndOfGame'):
            assert not maintenanceAllowed(phase)
    with patch('app.lol.game_session.lolProcesses', return_value=([], True)):
        assert not maintenanceAllowed('Lobby')
    draft.onGameStatus('ChampSelect')
    assert draft.isVisible()
    draft.stop()
    draft.hide()
    window.hide()
    window.trayIcon.hide()
    print(f'PASS: no reactivation, one game load, no update or DPI helper, focus log, '
          f'{len(rings)} progress rings, next draft restored')


app = QApplication([])
app.setQuitOnLastWindowClosed(False)
loop = QEventLoop(app)
asyncio.set_event_loop(loop)
with loop:
    loop.run_until_complete(verify())
