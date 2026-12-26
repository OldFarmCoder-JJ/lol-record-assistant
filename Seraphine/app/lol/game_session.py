"""Keep desktop work out of the game and diagnose unexpected focus changes."""
import psutil
import win32gui
import win32process
from PyQt5.QtCore import QTimer

from app.common.logger import logger
from app.common.util import lolProcesses


PLAYING = ('GameStart', 'InProgress', 'Reconnect')
IDLE = ('None', 'Lobby', 'EndOfGame')


def maintenanceAllowed(phase):
    # Python None means the initial LCU status has not arrived yet.
    if phase is not None and phase not in IDLE:
        return False
    try:
        clients, playing = lolProcesses()
    except OSError:
        return False
    return not playing and (phase is not None or not clients)


class GameFocusLog(QTimer):
    """Only look up process names when the foreground changes during play."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setInterval(250)
        self.timeout.connect(self.sample)
        self.pid = None
        self.inGame = False

    def setEnabled(self, enabled):
        if enabled and not self.isActive():
            self.start()
        elif not enabled:
            self.stop()
            self.pid = None
            self.inGame = False

    def sample(self):
        try:
            hwnd = win32gui.GetForegroundWindow()
            if not hwnd:
                return
            # The foreground HWND can vanish between these two calls. A
            # failed lookup may return a zero thread ID and a garbage PID.
            thread_id, pid = win32process.GetWindowThreadProcessId(hwnd)
            if not thread_id or not pid or pid < 0 or pid > 0xffffffff or pid == self.pid:
                return
            name = psutil.Process(pid).name()
        except (win32gui.error, OSError, psutil.Error, ValueError, OverflowError):
            return  # Transient windows can disappear between calls.
        self.pid = pid
        playing = name.casefold() == 'league of legends.exe'
        if self.inGame and not playing:
            logger.critical(f'Game lost focus to {name} (pid={pid})', 'GameFocus')
        self.inGame = playing
