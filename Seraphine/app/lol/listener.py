from threading import Event

import psutil
from PyQt5.QtCore import QThread, pyqtSignal

from app.common.logger import logger
from app.common.signals import signalBus
from app.common.util import lolProcesses
from app.common.wegame import validWeGamePath


class LolProcessExistenceListener(QThread):
    weGameFound = pyqtSignal(str)

    def __init__(self, parent):
        # Current Seraphine connected client pid
        self.runningPid = 0
        self._weGame = None
        self._stop = Event()

        super().__init__(parent)

    def _observeWeGame(self, process):
        if process == self._weGame:
            return
        try:
            path = validWeGamePath(process.exe())
        except (psutil.Error, OSError):
            # WeGame may exit or run elevated. Keep polling League independently.
            return
        if path:
            self._weGame = process
            self.weGameFound.emit(str(path))

    def stop(self):
        self._stop.set()
        self.wait()

    def run(self):
        while not self._stop.is_set():
            try:
                pids, playing = lolProcesses(self._observeWeGame)
            except OSError as error:
                # A failed scan is not a disconnect.
                logger.warning(f'Client detection failed: {error}', 'Listener')
                self._stop.wait(1.5)
                continue

            # If there are clients running
            if len(pids) != 0:

                # If no client is currently connected, then the first client has started
                if self.runningPid == 0:
                    self.runningPid = pids[0]
                    signalBus.lolClientStarted.emit(self.runningPid)

                # If there is a client running, but the currently connected client is not among them
                # This means it was a multi-client situation, and now the originally connected client has closed,
                # so switch to the new client
                elif self.runningPid not in pids:
                    self.runningPid = pids[0]
                    signalBus.lolClientChanged.emit(self.runningPid)

            # If no clients are running, and there was a client running in the last check
            else:
                if self.runningPid and not playing:
                    self.runningPid = 0
                    signalBus.lolClientEnded.emit()

            self._stop.wait(6 if playing else 1.5)


class StoppableThread(QThread):
    def __init__(self, target, parent) -> None:
        self.target = target
        super().__init__(parent)

    def run(self):
        self.target()
