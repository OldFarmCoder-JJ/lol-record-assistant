"""Initialize platform information ahead of PyInstaller's dependency hooks."""
from app.common.qt_runtime import cache_windows_version

cache_windows_version()
