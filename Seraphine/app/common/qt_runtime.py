"""Work around Qt5 resolving its plugin directory incorrectly under Unicode paths."""
import ctypes
import os
import platform
import sys
import shutil
import tempfile
import hashlib
from pathlib import Path


def cache_windows_version():
    """Warm the two platform caches used by darkdetect and qframelesswindow."""
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 11):
        return
    # CPython 3.11 shells out to cmd /c ver twice. Use the native version
    # during cache initialization only, before any application threads exist.
    original = getattr(platform, '_syscmd_ver', None)
    if original is None:
        return
    version = '.'.join(map(str, sys.getwindowsversion()[:3]))
    try:
        platform._syscmd_ver = lambda: ('Microsoft', 'Windows', version)
        platform.platform()
    finally:
        platform._syscmd_ver = original


def configure_platform_plugins():
    if sys.platform != 'win32' or os.environ.get('QT_QPA_PLATFORM_PLUGIN_PATH'):
        return
    import PyQt5
    source = Path(PyQt5.__file__).parent / 'Qt5' / 'plugins' / 'platforms'
    if str(source).isascii() or not source.is_dir():
        return
    version = hashlib.sha256((source / 'qwindows.dll').read_bytes()).hexdigest()[:12]
    target = Path(tempfile.gettempdir()) / 'Seraphine' / ('qt-platforms-'+version)
    if not str(target).isascii():
        return
    target.mkdir(parents=True, exist_ok=True)
    for plugin in source.glob('*.dll'):
        cached = target / plugin.name
        if not cached.exists() or cached.stat().st_size != plugin.stat().st_size:
            shutil.copy2(plugin, cached)
    os.environ['QT_QPA_PLATFORM_PLUGIN_PATH'] = str(target)


def animations_enabled():
    """Follow Windows' client area animation preference (SPI_GETCLIENTAREAANIMATION)."""
    if sys.platform != 'win32':
        return True
    enabled = ctypes.c_int()
    return bool(ctypes.windll.user32.SystemParametersInfoW(
        0x1042, 0, ctypes.byref(enabled), 0) and enabled.value)
