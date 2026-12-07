"""
Helpers for the editor's tool docks (Code / Tree / Storage / Cache).

The four tools used to live as tabs INSIDE one dock ("Auxiliary Tools")
with its own title bar and a separate row for the Refresh button. Now
each tool is its own QDockWidget, tabified together by QMainWindow — so
any of them can be dragged out into a separate sidebar, another dock
area or a floating window. Two problems that creates, solved here:

1. Title bars. Inside a tab group the tab itself is the handle, so the
   dock's title bar is pure wasted height — it's replaced with an empty
   widget. But a dock that ends up ALONE (dragged out, or floating) would
   then have nothing to grab — so for those we show a slim custom title
   bar (name · refresh · float · close). `ToolDockManager.update_title_bars`
   switches between the two whenever the layout changes.

2. Refresh next to the tabs. QMainWindow creates the dock-group QTabBar
   itself and gives it no corner-widget slot (unlike QTabWidget). So the
   button is an overlay: a child of the QMainWindow, re-positioned over
   the right end of each tab bar that hosts our docks, every time the
   layout changes. It takes no height of its own.
"""

from PyQt6.QtCore import Qt, QEvent, QObject, QTimer, QPoint, pyqtSignal
from PyQt6.QtWidgets import QWidget, QHBoxLayout, QLabel, QToolButton, QTabBar, QDockWidget

BUTTON_SIZE = 26
RIGHT_GAP = 6


class SlimDockTitleBar(QWidget):
    """Title bar shown only for a dock that is NOT inside a tab group."""

    refreshClicked = pyqtSignal()

    def __init__(self, dock: QDockWidget):
        super().__init__(dock)
        self.dock = dock
        self.setObjectName("slimDockTitleBar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 2, 4, 2)
        layout.setSpacing(2)
        self.label = QLabel(dock.windowTitle())
        self.label.setObjectName("slimDockTitle")
        layout.addWidget(self.label, stretch=1)

        def btn(text, slot):
            b = QToolButton(self)
            b.setText(text)
            b.setAutoRaise(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            layout.addWidget(b)
            return b

        self.refresh_btn = btn("🔄", self.refreshClicked.emit)
        self.float_btn = btn("❐", lambda: dock.setFloating(not dock.isFloating()))
        self.close_btn = btn("✕", dock.close)
        dock.windowTitleChanged.connect(self.label.setText)


class ToolDockManager(QObject):
    """Keeps title bars and the Refresh overlay in sync with the dock layout."""

    refreshRequested = pyqtSignal()

    def __init__(self, main_window, docks, tr):
        super().__init__(main_window)
        self.main_window = main_window
        self.docks = list(docks)
        self._tr = tr
        self._empty_title = {}
        self._slim_title = {}
        self._overlay_buttons = []  # reused pool, one per tab bar
        self._pending = False

        for dock in self.docks:
            self._empty_title[dock] = QWidget(dock)
            slim = SlimDockTitleBar(dock)
            slim.refreshClicked.connect(self.refreshRequested.emit)
            self._slim_title[dock] = slim
            slim.hide()  # a child of the dock: until it IS the title bar it would
            #              be drawn over the dock's content (top-left corner)
            dock.setTitleBarWidget(self._empty_title[dock])
            dock.dockLocationChanged.connect(self.schedule_update)
            dock.topLevelChanged.connect(self.schedule_update)
            dock.visibilityChanged.connect(self.schedule_update)

        main_window.installEventFilter(self)
        self.retranslate()
        self.schedule_update()

    # ---------------- public ----------------
    def retranslate(self):
        t = self._tr
        for slim in self._slim_title.values():
            slim.refresh_btn.setToolTip(t("tooltip_refresh_panels"))
            slim.float_btn.setToolTip(t("tooltip_dock_float"))
            slim.close_btn.setToolTip(t("tooltip_dock_close"))
        for b in self._overlay_buttons:
            b.setToolTip(t("tooltip_refresh_panels"))

    def schedule_update(self, *_):
        # coalesce bursts of layout signals into one pass after Qt settles
        if self._pending:
            return
        self._pending = True
        QTimer.singleShot(0, self._update)

    # ---------------- internals ----------------
    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.LayoutRequest, QEvent.Type.Show):
            self.schedule_update()
        return False

    def _our_titles(self):
        return {d.windowTitle() for d in self.docks}

    def _tab_bars(self):
        """Dock-group tab bars of the main window that show at least one of our docks."""
        titles = self._our_titles()
        result = []
        for bar in self.main_window.findChildren(QTabBar, options=Qt.FindChildOption.FindDirectChildrenOnly):
            if not bar.isVisible() or bar.count() == 0:
                continue
            if any(bar.tabText(i) in titles for i in range(bar.count())):
                result.append(bar)
        return result

    def _update(self):
        self._pending = False
        self.update_title_bars()
        self._update_overlay()

    def update_title_bars(self):
        for dock in self.docks:
            grouped = (not dock.isFloating()) and bool(self.main_window.tabifiedDockWidgets(dock))
            wanted = self._empty_title[dock] if grouped else self._slim_title[dock]
            other = self._slim_title[dock] if grouped else self._empty_title[dock]
            if dock.titleBarWidget() is not wanted:
                # Qt doesn't hide the title bar it lets go of: it stays a
                # visible child of the dock, on top of the content
                dock.setTitleBarWidget(wanted)
            other.hide()
            wanted.show()

    def _button(self, index):
        while len(self._overlay_buttons) <= index:
            b = QToolButton(self.main_window)
            b.setObjectName("dockTabsRefreshBtn")
            b.setText("🔄")
            b.setAutoRaise(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedSize(BUTTON_SIZE, BUTTON_SIZE)
            b.setToolTip(self._tr("tooltip_refresh_panels"))
            b.clicked.connect(self.refreshRequested.emit)
            self._overlay_buttons.append(b)
        return self._overlay_buttons[index]

    def _update_overlay(self):
        bars = self._tab_bars()
        for i, bar in enumerate(bars):
            b = self._button(i)
            # keep the last tab clear of the button: tabs scroll instead of
            # sliding under it when the group is narrow
            bar.setUsesScrollButtons(True)
            bar.setExpanding(False)
            top_left = bar.mapTo(self.main_window, QPoint(0, 0))
            # the dock group spans the full area width; the tab bar may be
            # shorter (sized to its tabs) — anchor to the group's right edge
            group_right = top_left.x() + bar.width()
            dock = self._dock_for_bar(bar)
            if dock is not None and not dock.isFloating():
                d_left = dock.mapTo(self.main_window, QPoint(0, 0)).x()
                group_right = max(group_right, d_left + dock.width())
            x = group_right - BUTTON_SIZE - RIGHT_GAP
            y = top_left.y() + (bar.height() - BUTTON_SIZE) // 2
            # if the tabs themselves reach the button, shrink the bar so they scroll
            tabs_right = top_left.x() + (bar.tabRect(bar.count() - 1).right() if bar.count() else 0)
            if tabs_right > x - 2:
                bar.setMaximumWidth(max(60, x - 2 - top_left.x()))
            else:
                bar.setMaximumWidth(16777215)
            b.move(x, y)
            b.show()
            b.raise_()
        for b in self._overlay_buttons[len(bars):]:
            b.hide()

    def _dock_for_bar(self, bar):
        titles = {bar.tabText(i) for i in range(bar.count())}
        for d in self.docks:
            if d.windowTitle() in titles:
                return d
        return None
