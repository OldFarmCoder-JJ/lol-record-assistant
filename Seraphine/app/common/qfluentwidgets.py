'''
PyQt-Fluent-Widgets without Ads.
'''

import sys

sys.stdout = None
from qfluentwidgets import *
from qfluentwidgets import IndeterminateProgressRing as _ProgressRing
from qfluentwidgets.components.widgets.line_edit import CompleterMenu, LineEditButton
from qfluentwidgets.common.animation import BackgroundAnimationWidget
from qfluentwidgets.common.animation import BackgroundColorObject
from qfluentwidgets.window.fluent_window import FluentWindowBase
from qfluentwidgets.window.stacked_widget import StackedWidget
from qfluentwidgets.components.widgets.frameless_window import FramelessWindow
from qframelesswindow import SvgTitleBarButton
sys.stdout = sys.__stdout__


class IndeterminateProgressRing(_ProgressRing):
    """Run the infinite Qt animation only while its page is on screen."""
    def __init__(self, parent=None):
        super().__init__(parent, start=False)

    def showEvent(self, event):
        super().showEvent(event)
        self.start()

    def hideEvent(self, event):
        self.stop()
        super().hideEvent(event)
