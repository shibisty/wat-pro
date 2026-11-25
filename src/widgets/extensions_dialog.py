"""
Project → Extensions…: the project's browser extensions (Manifest V3).

Add from an unpacked folder, from a .zip/.crx file, or straight from the
Chrome Web Store (link or id; the package is downloaded from Google's
update server — the same one Chrome uses). Per extension: on by default
for scenarios (each scenario can override it in its settings), remove,
forget saved data. Data/ids/layout: data/extensions_repo.py.
"""

import urllib.request

from PyQt6.QtCore import Qt, QSize, QThread, pyqtSignal
from PyQt6.QtGui import QIcon, QPixmap
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton,
    QLabel, QMessageBox, QFileDialog, QInputDialog, QWidget, QCheckBox, QMenu,
)

from ..core import crx
from ..data import extensions_repo

ID_ROLE = Qt.ItemDataRole.UserRole
ICON_SIZE = 32


def chromium_version() -> str:
    try:
        from PyQt6.QtWebEngineCore import qWebEngineChromiumVersion
        return qWebEngineChromiumVersion() or "140.0.0.0"
    except Exception:
        return "140.0.0.0"


def extension_icon(item: dict, size: int = ICON_SIZE) -> QIcon:
    if item.get("icon"):
        pm = QPixmap(item["icon"])
        if not pm.isNull():
            return QIcon(pm.scaled(size, size, Qt.AspectRatioMode.KeepAspectRatio,
                                   Qt.TransformationMode.SmoothTransformation))
    return QIcon()


class WebStoreDownload(QThread):
    """Downloads a CRX from Google's update server (no UI thread blocking)."""

    done = pyqtSignal(bytes)
    failed = pyqtSignal(str)

    def __init__(self, ext_id: str, parent=None, opener=None):
        super().__init__(parent)
        self.ext_id = ext_id
        self.opener = opener or urllib.request.urlopen

    def run(self):
        url = crx.webstore_download_url(self.ext_id, chromium_version())
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 WAT Pro"})
            with self.opener(req, timeout=60) as resp:
                data = resp.read(200 * 1024 * 1024)
        except Exception as e:
            self.failed.emit(str(e))
            return
        if not data:
            self.failed.emit("empty answer (the extension may not exist or is not public)")
            return
        self.done.emit(data)


class ExtensionRow(QWidget):
    def __init__(self, item: dict, tr, on_default_changed, parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        icon = QLabel()
        icon.setFixedSize(ICON_SIZE, ICON_SIZE)
        qicon = extension_icon(item)
        if not qicon.isNull():
            icon.setPixmap(qicon.pixmap(ICON_SIZE, ICON_SIZE))
        else:
            icon.setText("🧩")
            icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        layout.addWidget(icon)
        text = QVBoxLayout()
        text.setSpacing(1)
        self.name_label = QLabel(f"<b>{_esc(item['name'])}</b>  <span style='opacity:.7'>{_esc(item['version'])}</span>")
        text.addWidget(self.name_label)
        if item.get("description"):
            desc = QLabel(item["description"])
            desc.setWordWrap(True)
            desc.setObjectName("projectItemDescription")
            text.addWidget(desc)
        source = tr(f"ext_source_{item.get('source') or 'folder'}")
        meta = QLabel(f"{item['id']}  ·  {source}")
        meta.setObjectName("projectItemMeta")
        meta.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        text.addWidget(meta)
        layout.addLayout(text, stretch=1)
        self.default_check = QCheckBox(tr("ext_default_on"))
        self.default_check.setToolTip(tr("ext_default_on_tip"))
        self.default_check.setChecked(bool(item.get("default_enabled", True)))
        self.default_check.toggled.connect(lambda on, i=item["id"]: on_default_changed(i, on))
        layout.addWidget(self.default_check)


def _esc(text) -> str:
    import html
    return html.escape(str(text or ""))


class ExtensionsDialog(QDialog):
    """`changed` fires after anything was added/removed/toggled."""

    changed = pyqtSignal()

    def __init__(self, project_id: str, tr, parent=None, downloader=WebStoreDownload):
        super().__init__(parent)
        self.project_id = project_id
        self._tr = tr
        self._downloader = downloader
        self._download = None
        self.setWindowTitle(tr("dialog_extensions_title"))
        self.resize(680, 520)

        layout = QVBoxLayout(self)
        hint = QLabel(tr("ext_dialog_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        self.list = QListWidget()
        self.list.setObjectName("extensionList")
        self.list.setStyleSheet("QListWidget#extensionList::item { padding: 0px; margin: 2px 0px; }")
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)
        self.list.currentItemChanged.connect(lambda *_: self._update_buttons())
        layout.addWidget(self.list, stretch=1)
        self.empty_label = QLabel(tr("ext_empty"))
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label)

        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.status_label.setObjectName("dialogErrorLabel")
        layout.addWidget(self.status_label)

        add_row = QHBoxLayout()
        self.add_folder_btn = QPushButton(tr("ext_add_folder"))
        self.add_folder_btn.clicked.connect(self.add_folder)
        self.add_file_btn = QPushButton(tr("ext_add_file"))
        self.add_file_btn.clicked.connect(self.add_file)
        self.add_store_btn = QPushButton(tr("ext_add_store"))
        self.add_store_btn.clicked.connect(self.add_from_store)
        for b in (self.add_folder_btn, self.add_file_btn, self.add_store_btn):
            b.setAutoDefault(False)
            add_row.addWidget(b)
        add_row.addStretch()
        layout.addLayout(add_row)

        row = QHBoxLayout()
        self.update_btn = QPushButton(tr("ext_update_store"))
        self.update_btn.clicked.connect(self.update_selected)
        self.clear_btn = QPushButton(tr("ext_clear_data"))
        self.clear_btn.clicked.connect(self.clear_selected_data)
        self.remove_btn = QPushButton(tr("ext_remove"))
        self.remove_btn.clicked.connect(self.remove_selected)
        for b in (self.update_btn, self.clear_btn, self.remove_btn):
            b.setAutoDefault(False)
            row.addWidget(b)
        row.addStretch()
        close_btn = QPushButton(tr("btn_close"))
        close_btn.clicked.connect(self.accept)
        row.addWidget(close_btn)
        layout.addLayout(row)
        self.refresh()

    # ---------------- list ----------------

    def refresh(self, select_id=None):
        current = select_id or self.selected_id()
        self.list.clear()
        items = extensions_repo.list_extensions(self.project_id)
        for item in items:
            li = QListWidgetItem()
            li.setData(ID_ROLE, item["id"])
            row = ExtensionRow(item, self._tr, self._set_default)
            li.setSizeHint(row.sizeHint() + QSize(0, 4))
            self.list.addItem(li)
            self.list.setItemWidget(li, row)
            if item["id"] == current:
                self.list.setCurrentItem(li)
        if self.list.currentItem() is None and self.list.count():
            self.list.setCurrentRow(0)
        self.list.setVisible(bool(items))
        self.empty_label.setVisible(not items)
        self._update_buttons()

    def selected_id(self):
        item = self.list.currentItem() if hasattr(self, "list") else None
        return item.data(ID_ROLE) if item else None

    def selected(self):
        ext_id = self.selected_id()
        return extensions_repo.get_extension(self.project_id, ext_id) if ext_id else None

    def _update_buttons(self):
        item = self.selected()
        for b in (self.clear_btn, self.remove_btn):
            b.setEnabled(item is not None)
        self.update_btn.setEnabled(bool(item and item.get("webstore_id")) and self._download is None)
        if item is not None:
            self.clear_btn.setEnabled(extensions_repo.has_data(self.project_id, item["id"]))

    def _set_default(self, ext_id, on):
        extensions_repo.set_default_enabled(self.project_id, ext_id, on)
        self.changed.emit()

    def _context_menu(self, pos):
        if self.list.itemAt(pos) is None:
            return
        menu = QMenu(self)
        item = self.selected()
        if item and item.get("webstore_id"):
            menu.addAction(self._tr("ext_update_store"), self.update_selected)
        a = menu.addAction(self._tr("ext_clear_data"), self.clear_selected_data)
        a.setEnabled(self.clear_btn.isEnabled())
        menu.addAction(self._tr("ext_remove"), self.remove_selected)
        menu.exec(self.list.viewport().mapToGlobal(pos))

    # ---------------- add ----------------

    def _added(self, item, verb="ext_added"):
        self.status_label.setText(self._tr(verb).format(name=item["name"]))
        self.status_label.setObjectName("")
        self.refresh(select_id=item["id"])
        self.changed.emit()

    def _failed(self, message):
        self.status_label.setText(self._tr("ext_add_failed").format(error=message))

    def add_folder(self, folder=None):
        folder = folder or QFileDialog.getExistingDirectory(self, self._tr("ext_add_folder"))
        if not folder:
            return
        try:
            self._added(extensions_repo.add_from_folder(self.project_id, folder))
        except (extensions_repo.ExtensionError, OSError) as e:
            self._failed(str(e))

    def add_file(self, path=None):
        path = path or QFileDialog.getOpenFileName(
            self, self._tr("ext_add_file"), "", self._tr("ext_file_filter") + " (*.crx *.zip)")[0]
        if not path:
            return
        try:
            self._added(extensions_repo.add_from_file(self.project_id, path))
        except (extensions_repo.ExtensionError, OSError) as e:
            self._failed(str(e))

    def add_from_store(self, text=None):
        if text is None:
            text, ok = QInputDialog.getText(self, self._tr("ext_add_store"), self._tr("ext_store_prompt"))
            if not ok:
                return
        ext_id = crx.webstore_id_from_text(text)
        if not ext_id:
            self._failed(self._tr("ext_store_bad_id"))
            return
        self._start_download(ext_id)

    def update_selected(self):
        item = self.selected()
        if item and item.get("webstore_id"):
            self._start_download(item["webstore_id"], updating=True)

    def _start_download(self, ext_id, updating=False):
        if self._download is not None:
            return
        self.status_label.setText(self._tr("ext_store_downloading"))
        for b in (self.add_store_btn, self.update_btn):
            b.setEnabled(False)
        self._download = self._downloader(ext_id, self)
        self._download.done.connect(lambda data: self._downloaded(ext_id, data, updating))
        self._download.failed.connect(self._download_failed)
        self._download.finished.connect(self._download_finished)
        self._download.start()

    def _downloaded(self, ext_id, data, updating):
        try:
            item = extensions_repo.add_from_crx_bytes(self.project_id, data, source="webstore", webstore_id=ext_id)
        except (extensions_repo.ExtensionError, OSError) as e:
            self._failed(str(e))
            return
        self._added(item, "ext_updated" if updating else "ext_added")

    def _download_failed(self, message):
        self._failed(self._tr("ext_store_failed").format(error=message))

    def _download_finished(self):
        self._download = None
        self.add_store_btn.setEnabled(True)
        self._update_buttons()

    def wait_download(self, ms=30000):
        if self._download is not None:
            self._download.wait(ms)

    # ---------------- remove / data ----------------

    def remove_selected(self, confirm=True):
        item = self.selected()
        if not item:
            return
        if confirm and QMessageBox.question(
                self, self._tr("ext_remove"), self._tr("ext_remove_confirm").format(name=item["name"]),
        ) != QMessageBox.StandardButton.Yes:
            return
        extensions_repo.remove_extension(self.project_id, item["id"])
        self.status_label.setText("")
        self.refresh()
        self.changed.emit()

    def clear_selected_data(self, confirm=True):
        item = self.selected()
        if not item:
            return
        if confirm and QMessageBox.question(
                self, self._tr("ext_clear_data"), self._tr("ext_clear_confirm").format(name=item["name"]),
        ) != QMessageBox.StandardButton.Yes:
            return
        extensions_repo.clear_data(self.project_id, item["id"])
        self.status_label.setText(self._tr("ext_data_cleared").format(name=item["name"]))
        self._update_buttons()
