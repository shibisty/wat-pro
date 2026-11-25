"""
The 🧩 button in the browser bar: the extensions running in the current
run's browser profile, each opening its toolbar popup (the extension's
action page in a small window on the same profile, so it sees the same
chrome.storage the run uses), plus "Manage extensions…" — the project's
extension list (widgets/extensions_dialog.py).

Extensions live only in a run's profile (web/extension_session.py), so the
list is empty until a scenario with extensions has been started.
"""

from PyQt6.QtCore import Qt, QUrl, QPoint
from PyQt6.QtWidgets import QToolButton, QMenu

from ...core import project_context
from ...widgets.extensions_dialog import ExtensionsDialog, extension_icon

POPUP_SIZE = (380, 520)


class ExtensionsMixin:
    def _build_extensions_button(self, layout):
        self.extensions_btn = QToolButton()
        self.extensions_btn.setText("🧩")
        self.extensions_btn.setProperty("class", "circleBtn")
        self.extensions_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.extensions_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.extensions_menu = QMenu(self.extensions_btn)
        self.extensions_menu.aboutToShow.connect(self._fill_extensions_menu)
        self.extensions_btn.setMenu(self.extensions_menu)
        layout.addWidget(self.extensions_btn)
        self._extension_popups = []

    def _running_extensions(self):
        session = getattr(self, "_ext_session", None)
        if session is None or not session.uses_extensions:
            return []
        return [(entry, session.info(entry["id"])) for entry, _ in session.loaded]

    def _fill_extensions_menu(self):
        menu = self.extensions_menu
        menu.clear()
        running = self._running_extensions()
        if running:
            for entry, info in running:
                action = menu.addAction(extension_icon(entry, 16), entry["name"])
                popup = info.actionPopupUrl() if info is not None else QUrl()
                action.setEnabled(bool(popup.isValid() and not popup.isEmpty()))
                if not action.isEnabled():
                    action.setToolTip(self.t("ext_no_popup"))
                action.triggered.connect(lambda _=False, e=entry: self.open_extension_popup(e["id"]))
        else:
            hint = menu.addAction(self.t("ext_menu_none_running"))
            hint.setEnabled(False)
        menu.addSeparator()
        manage = menu.addAction(self.t("menu_extensions"))
        manage.triggered.connect(self.open_extensions_dialog)

    def _refresh_extension_buttons(self):
        if not hasattr(self, "extensions_btn"):
            return
        count = len(self._running_extensions())
        self.extensions_btn.setText("🧩" if not count else f"🧩{count}")
        self.extensions_btn.setToolTip(self.t("tooltip_extensions"))

    def open_extension_popup(self, ext_id):
        """The extension's action popup, on the run's profile. Returns the view."""
        from PyQt6.QtWebEngineCore import QWebEnginePage
        from PyQt6.QtWebEngineWidgets import QWebEngineView
        session = getattr(self, "_ext_session", None)
        info = session.info(ext_id) if session else None
        if info is None:
            return None
        url = info.actionPopupUrl()
        if not url.isValid() or url.isEmpty():
            return None
        view = QWebEngineView(self)
        view.setWindowFlags(Qt.WindowType.Tool)
        view.setWindowTitle(info.name())
        page = QWebEnginePage(session.profile, view)
        view.setPage(page)
        view.resize(*POPUP_SIZE)
        page.windowCloseRequested.connect(view.close)  # window.close() in the popup
        view.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        view.destroyed.connect(lambda *_: self._forget_popup(view))
        btn = getattr(self, "extensions_btn", None)
        if btn is not None and btn.isVisible():
            pos = btn.mapToGlobal(QPoint(btn.width() - POPUP_SIZE[0], btn.height()))
            view.move(pos)
        view.load(url)
        view.show()
        self._extension_popups.append(view)
        return view

    def _forget_popup(self, view):
        try:
            self._extension_popups.remove(view)
        except (ValueError, AttributeError):
            pass

    def _close_extension_popups(self):
        for view in list(getattr(self, "_extension_popups", [])):
            try:
                view.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
                view.close()
                view.page().deleteLater()
                view.deleteLater()
            except RuntimeError:
                pass
        self._extension_popups = []

    def open_extensions_dialog(self):
        pid = project_context.current_id()
        if not pid:
            return None
        dlg = ExtensionsDialog(pid, self.t, self)
        dlg.exec()
        return dlg
