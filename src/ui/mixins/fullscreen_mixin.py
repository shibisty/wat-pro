"""
F11 — the browser on the whole screen.

Everything except the browser is hidden (menu bar, AppBar, the navigation
row, every dock), the shell window goes full screen, and the browser
itself is STRETCHED to the screen: QWebEngineView gets the full available
size at 100% zoom, so window.innerWidth/innerHeight become the screen's
size (the site may switch to its desktop layout — that's the point).
Pressing F11 again restores the scenario's viewport size, zoom, window
state and dock layout exactly as they were.

Deliberately NOT done by moving the QWebEngineView into a separate
top-level window: re-parenting it out of the QGraphicsProxyWidget canvas
is a well-known source of blank/stale rendering. The view stays where it
is; only the surroundings are hidden.

Esc is NOT bound to "exit": sites use Esc to close their own modals,
and stealing it would break tests. A 2-second hint says how to get out.

Pages that request fullscreen themselves (video players,
element.requestFullscreen()) go through the same mode.
"""

from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import QLabel, QDockWidget
from PyQt6.QtWebEngineCore import QWebEngineSettings, QWebEnginePage

HINT_MS = 2000


class FullscreenMixin:
    def _install_fullscreen(self):
        self._fs_state = None
        # WidgetWithChildrenShortcut on the canvas: fires while focus is in
        # the browser area — including inside the web page, whose focus
        # widget is the QGraphicsView hosting it
        shortcut = QShortcut(QKeySequence(Qt.Key.Key_F11), self.device_canvas)
        shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        shortcut.activated.connect(self.toggle_browser_fullscreen)
        self._fs_shortcut = shortcut

        self._fs_hint = QLabel(self.device_canvas)
        self._fs_hint.setObjectName("fullscreenHint")
        self._fs_hint.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._fs_hint.setStyleSheet(
            "QLabel#fullscreenHint { background: rgba(20,20,20,200); color: white;"
            " border-radius: 10px; padding: 10px 18px; font-size: 15px; }"
        )
        self._fs_hint.hide()
        self._fs_hint_timer = QTimer(self)
        self._fs_hint_timer.setSingleShot(True)
        self._fs_hint_timer.timeout.connect(self._fs_hint.hide)

    def _wire_fullscreen(self, page):
        """Call for every page shown in this editor (the initial one and each
        fresh scenario session page)."""
        page.settings().setAttribute(QWebEngineSettings.WebAttribute.FullScreenSupportEnabled, True)
        page.fullScreenRequested.connect(self._on_page_fullscreen_requested)

    # ---------------- public ----------------
    def is_browser_fullscreen(self) -> bool:
        return getattr(self, "_fs_state", None) is not None

    def toggle_browser_fullscreen(self):
        if self.is_browser_fullscreen():
            self.exit_browser_fullscreen()
        else:
            self.enter_browser_fullscreen()

    def enter_browser_fullscreen(self):
        if self.is_browser_fullscreen():
            return
        shell = self.app
        if hasattr(shell, "switch_page"):
            shell.switch_page("scenario_editor")
        state = {
            "dock_state": self.inner_window.saveState(),
            "window_state": shell.windowState(),
            "zoom_auto": self.zoom_auto,
            "zoom": self.device_canvas.zoom(),
            "hidden": [],
        }
        candidates = [shell.menuBar(), getattr(shell, "top_bar", None), getattr(self, "nav_bar", None)]
        candidates += self.inner_window.findChildren(QDockWidget)
        for w in candidates:
            if w is not None and w.isVisible():
                w.hide()
                state["hidden"].append(w)
        self._fs_state = state
        self.zoom_auto = False
        self.device_canvas.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.device_canvas.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        shell.showFullScreen()
        # the canvas only gets its full-screen size after the window manager
        # has applied the new state — fit then (and again on every resize,
        # see DeviceZoomMixin._on_canvas_resized)
        QTimer.singleShot(0, self._fit_browser_to_screen)
        QTimer.singleShot(150, self._fit_browser_to_screen)
        self._show_fs_hint(self.t("hint_fullscreen_exit"))

    def exit_browser_fullscreen(self):
        state = getattr(self, "_fs_state", None)
        if state is None:
            return
        self._fs_state = None
        shell = self.app
        self._fs_hint.hide()

        if state["window_state"] & Qt.WindowState.WindowMaximized:
            shell.showMaximized()
        else:
            shell.showNormal()
        for w in state["hidden"]:
            if not isinstance(w, QDockWidget):
                w.show()
        self.inner_window.restoreState(state["dock_state"])

        self.device_canvas.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.device_canvas.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.web_view.setFixedSize(self.width_spin.value(), self.height_spin.value())
        self.device_canvas.update_content_size()
        self.zoom_auto = state["zoom_auto"]
        if self.zoom_auto:
            QTimer.singleShot(0, self._recompute_auto_zoom)
        else:
            self._apply_zoom(round(state["zoom"] * 100), update_combo_text=True)
        # if the PAGE was in element fullscreen (video etc.), take it out too;
        # harmless otherwise. Its fullScreenRequested(off) comes back here and
        # is ignored, because _fs_state is already cleared.
        page = self.web_view.page()
        if page is not None:
            page.triggerAction(QWebEnginePage.WebAction.ExitFullScreen)
        self.log(self.t("log_fullscreen_off").format(
            width=self.width_spin.value(), height=self.height_spin.value()))

    # ---------------- internals ----------------
    def _fit_browser_to_screen(self):
        if not self.is_browser_fullscreen():
            return
        size = self.device_canvas.viewport().size()
        if size.width() < 50 or size.height() < 50:
            return
        if self.web_view.size() != size:
            self.web_view.setFixedSize(size)
            self.device_canvas.update_content_size()
            self.device_canvas.set_zoom(1.0)
            self.log(self.t("log_fullscreen_on").format(width=size.width(), height=size.height()))

    def _show_fs_hint(self, text):
        self._fs_hint.setText(text)
        self._fs_hint.adjustSize()
        self._fs_hint.move((self.device_canvas.width() - self._fs_hint.width()) // 2, 24)
        self._fs_hint.show()
        self._fs_hint.raise_()
        self._fs_hint_timer.start(HINT_MS)

    def _on_page_fullscreen_requested(self, request):
        request.accept()
        if request.toggleOn():
            self.enter_browser_fullscreen()
        else:
            self.exit_browser_fullscreen()
