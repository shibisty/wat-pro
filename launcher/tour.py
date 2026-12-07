"""
A short guided tour: the window dims, one control at a time is cut out and
outlined, a bubble next to it says what it is. Back / Next / Skip, also
from the keyboard (→ Enter, ←, Esc). No dependencies but Qt — the program
(src/widgets/tour.py) and the launcher (launcher/tour.py) use identical
copies.

    steps = [TourStep(lambda: window.start_btn, "Start", "Opens the project window…"), ...]
    tour = Tour(window, steps, tr, on_done=lambda finished: ...)
    tour.start()

A step whose target is None, hidden or gone is shown centred (an intro or
outro, or a panel the user closed).
"""

from dataclasses import dataclass
from typing import Callable, Optional

from PyQt6.QtCore import Qt, QRect, QPoint, QEvent, QTimer, QPropertyAnimation
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget, QFrame, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QGraphicsOpacityEffect

PAD = 6
BUBBLE_W = 360


@dataclass
class TourStep:
    target: Optional[Callable[[], Optional[QWidget]]]
    title: str
    text: str


class Tour(QWidget):
    """tr(key) gives the button texts: tour_next, tour_back, tour_skip, tour_done, tour_step_of."""

    def __init__(self, window, steps, tr, on_done=None, reduce_motion=False, accent="#1976d2"):
        super().__init__(window)
        self.window_ = window
        self.steps = list(steps)
        self._tr = tr
        self.on_done = on_done
        self.reduce_motion = reduce_motion
        self.accent = QColor(accent)
        self.index = -1
        self.finished = False
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, False)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        self.bubble = QFrame(self)
        self.bubble.setObjectName("tourBubble")
        self.bubble.setFixedWidth(BUBBLE_W)
        lay = QVBoxLayout(self.bubble)
        lay.setContentsMargins(16, 14, 16, 12)
        lay.setSpacing(8)
        self.counter = QLabel()
        self.counter.setObjectName("tourCounter")
        lay.addWidget(self.counter)
        self.title = QLabel()
        self.title.setObjectName("tourTitle")
        self.title.setWordWrap(True)
        font = self.title.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() + 2)
        self.title.setFont(font)
        lay.addWidget(self.title)
        self.text = QLabel()
        self.text.setWordWrap(True)
        self.text.setTextFormat(Qt.TextFormat.PlainText)
        lay.addWidget(self.text)
        row = QHBoxLayout()
        self.skip_btn = QPushButton(tr("tour_skip"))
        self.skip_btn.clicked.connect(lambda: self.finish(False))
        row.addWidget(self.skip_btn)
        row.addStretch()
        self.back_btn = QPushButton(tr("tour_back"))
        self.back_btn.clicked.connect(self.back)
        row.addWidget(self.back_btn)
        self.next_btn = QPushButton(tr("tour_next"))
        self.next_btn.setProperty("class", "primaryBtn")
        self.next_btn.setDefault(True)
        self.next_btn.clicked.connect(self.next)
        row.addWidget(self.next_btn)
        lay.addLayout(row)
        self.bubble.setAccessibleName(tr("tour_title"))
        window.installEventFilter(self)
        self.hide()

    # ---------------- flow ----------------
    def start(self):
        if not self.steps:
            self.finish(True)
            return
        self.setGeometry(self.window_.rect())
        self.show()
        self.raise_()
        self.go(0)
        if not self.reduce_motion:
            effect = QGraphicsOpacityEffect(self)
            self.setGraphicsEffect(effect)
            self._anim = QPropertyAnimation(effect, b"opacity", self)
            self._anim.setDuration(180)
            self._anim.setStartValue(0.0)
            self._anim.setEndValue(1.0)
            self._anim.finished.connect(lambda: self.setGraphicsEffect(None))
            self._anim.start()

    def go(self, index):
        self.index = max(0, min(index, len(self.steps) - 1))
        step = self.steps[self.index]
        last = self.index == len(self.steps) - 1
        self.counter.setText(self._tr("tour_step_of").format(n=self.index + 1, total=len(self.steps)))
        self.title.setText(step.title)
        self.text.setText(step.text)
        self.back_btn.setEnabled(self.index > 0)
        self.next_btn.setText(self._tr("tour_done") if last else self._tr("tour_next"))
        self.skip_btn.setVisible(not last)
        self._place()
        self.next_btn.setFocus()
        self.update()

    def next(self):
        if self.index >= len(self.steps) - 1:
            self.finish(True)
        else:
            self.go(self.index + 1)

    def back(self):
        if self.index > 0:
            self.go(self.index - 1)

    def finish(self, completed=True):
        if self.finished:
            return
        self.finished = True
        self.window_.removeEventFilter(self)
        self.hide()
        self.deleteLater()
        if self.on_done:
            self.on_done(completed)

    # ---------------- geometry ----------------
    def target_rect(self):
        """The current step's control in tour coordinates, or None."""
        step = self.steps[self.index]
        try:
            w = step.target() if step.target else None
        except RuntimeError:  # a deleted widget
            w = None
        if w is None or not w.isVisible() or w.width() == 0:
            return None
        top_left = w.mapTo(self.window_, QPoint(0, 0))
        return QRect(top_left, w.size()).adjusted(-PAD, -PAD, PAD, PAD).intersected(self.rect())

    def _place(self):
        self.bubble.adjustSize()
        bw, bh = self.bubble.width(), self.bubble.sizeHint().height()
        area = self.rect()
        hole = self.target_rect()
        if hole is None:
            x, y = (area.width() - bw) // 2, (area.height() - bh) // 2
        else:
            x = min(max(hole.center().x() - bw // 2, 12), area.width() - bw - 12)
            if hole.bottom() + 12 + bh <= area.height():
                y = hole.bottom() + 12                  # below
            elif hole.top() - 12 - bh >= 0:
                y = hole.top() - 12 - bh                # above
            else:                                       # beside (a tall control)
                y = min(max(hole.top(), 12), area.height() - bh - 12)
                x = hole.right() + 12 if hole.right() + 12 + bw <= area.width() else max(hole.left() - 12 - bw, 12)
        self.bubble.setGeometry(x, y, bw, bh)
        self.bubble.raise_()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        path = QPainterPath()
        path.addRect(self.rect().toRectF() if hasattr(self.rect(), "toRectF") else self.rect())
        hole = self.target_rect()
        if hole is not None:
            cut = QPainterPath()
            cut.addRoundedRect(hole.toRectF() if hasattr(hole, "toRectF") else hole, 8, 8)
            path = path.subtracted(cut)
        p.fillPath(path, QColor(0, 0, 0, 150))
        if hole is not None:
            p.setPen(QPen(self.accent, 3))
            p.drawRoundedRect(hole, 8, 8)
        # the bubble's own frame (works with any application stylesheet)
        b = self.bubble.geometry()
        p.setPen(QPen(self.accent, 2))
        p.setBrush(self.palette().window())
        p.drawRoundedRect(b.adjusted(-1, -1, 1, 1), 10, 10)

    # ---------------- events ----------------
    def eventFilter(self, obj, event):
        if obj is self.window_ and event.type() == QEvent.Type.Resize and not self.finished:
            self.setGeometry(self.window_.rect())
            QTimer.singleShot(0, self._place)
        return False

    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key.Key_Escape:
            self.finish(False)
        elif key in (Qt.Key.Key_Right, Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.next()
        elif key == Qt.Key.Key_Left:
            self.back()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event):
        event.accept()  # clicks outside the bubble don't reach the window underneath
