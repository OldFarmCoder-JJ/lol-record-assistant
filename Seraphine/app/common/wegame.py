"""Find the WeGame platform separately from League's TCLS directory."""
import os
from pathlib import Path
import re
import winreg

from PyQt5.QtCore import QFileInfo, QStandardPaths


def _links(folder, recursive=False):
    if not folder:
        return
    try:
        pattern = '**/*WeGame*.lnk' if recursive else '*WeGame*.lnk'
        yield from Path(folder).glob(pattern)
    except OSError:
        # Redirected folders may be unavailable on this PC.
        return


def _shortcuts():
    desktop = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
    programs = QStandardPaths.writableLocation(QStandardPaths.ApplicationsLocation)
    public = os.environ.get('PUBLIC')
    shared = os.environ.get('ProgramData')
    yield from _links(desktop)
    yield from _links(public and Path(public) / 'Desktop')
    yield from _links(programs, recursive=True)
    yield from _links(shared and Path(shared) / 'Microsoft/Windows/Start Menu/Programs', recursive=True)


def _registered_paths():
    key = r'SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\WeGame'
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
            try:
                with winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view) as entry:
                    for field in ('DisplayIcon', 'InstallLocation'):
                        try:
                            value, _ = winreg.QueryValueEx(entry, field)
                        except OSError:
                            continue
                        if isinstance(value, str) and value.strip():
                            value = re.sub(r',\s*-?\d+$', '', value.strip()).strip('"')
                            path = Path(os.path.expandvars(value))
                            yield path if field == 'DisplayIcon' else path / 'wegame.exe'
            except OSError:
                continue


def validWeGamePath(value) -> Path | None:
    if not isinstance(value, (str, Path)):
        return None
    path = Path(value)
    try:
        if (path.name.casefold() == 'wegame.exe' and path.is_absolute()
                and not path.drive.startswith('\\') and path.is_file()):
            return path
    except (OSError, ValueError):
        pass
    return None


def findWeGame(remembered='') -> Path | None:
    # Never execute a shortcut by name. League's WeGame edition and the
    # uninstaller also have "WeGame" in their shortcut names.
    targets = (Path(QFileInfo(str(link)).symLinkTarget()) for link in _shortcuts())
    for candidates in ((remembered,), targets, _registered_paths()):
        for value in candidates:
            path = validWeGamePath(value)
            if path:
                return path
    return None
