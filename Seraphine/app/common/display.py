"""Place the tactical window in Qt logical coordinates, including mixed-DPI desktops."""
from PyQt5.QtCore import QRect, QRectF, QSize


def client_screen(client, screens, fallback):
    """Match a native Windows rectangle to the screen containing most of it."""
    selected, logical, largest = fallback, None, 0
    if client is None:
        return selected, logical
    for screen in screens:
        # Windows keeps the origin of each monitor in desktop coordinates.
        # Scale only the offsets within that screen, including negative origins.
        geometry = screen.geometry()
        scale = screen.devicePixelRatio() or 1
        x, y = geometry.x(), geometry.y()
        bounds = QRectF(x, y, geometry.width() * scale, geometry.height() * scale)
        overlap = bounds.intersected(client)
        area = overlap.width() * overlap.height()
        if area > largest:
            largest, selected = area, screen
            logical = QRectF(x + (client.x() - x) / scale, y + (client.y() - y) / scale,
                             client.width() / scale, client.height() / scale)
    return selected, logical


def tactical_rect(area, client=None):
    size = QSize(640, 826).boundedTo(area.size())
    right = area.x() + area.width() - size.width()
    bottom = area.y() + area.height() - size.height()
    x = round(client.right()) if client else right
    center = client.center().y() if client else area.y() + area.height() / 2
    y = round(center - size.height() / 2)
    return QRect(max(area.x(), min(x, right)), max(area.y(), min(y, bottom)),
                 size.width(), size.height())
