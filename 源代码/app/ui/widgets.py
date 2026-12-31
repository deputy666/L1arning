"""可复用界面组件。"""

from __future__ import annotations

from typing import Callable

from PySide6.QtCore import QPointF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QCursor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..core.models import Question


def clear_layout(layout) -> None:
    """清空布局里的控件（含嵌套布局），立即移出视野避免删除前的重影。"""
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.hide()
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def button(text: str, kind: str | None = None, *, tooltip: str = "") -> QPushButton:
    btn = QPushButton(text)
    if kind:
        btn.setObjectName(kind)
    btn.setCursor(QCursor(Qt.PointingHandCursor))
    if tooltip:
        btn.setToolTip(tooltip)
    return btn


def label(text: str, kind: str | None = None, *, wrap: bool = False, selectable: bool = False) -> QLabel:
    lbl = QLabel(text)
    if kind:
        lbl.setObjectName(kind)
    lbl.setWordWrap(wrap)
    if selectable:
        lbl.setTextInteractionFlags(Qt.TextSelectableByMouse)
    return lbl


def page_header(title: str, subtitle: str) -> QWidget:
    box = QWidget()
    box.setObjectName("Transparent")
    layout = QVBoxLayout(box)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(4)
    layout.addWidget(label(title, "PageTitle"))
    layout.addWidget(label(subtitle, "PageSubtitle", wrap=True))
    return box


def divider() -> QFrame:
    line = QFrame()
    line.setObjectName("Divider")
    line.setFrameShape(QFrame.NoFrame)
    return line


def pill(text: str, kind: str = "Pill") -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName(kind)
    lbl.setSizePolicy(QSizePolicy.Maximum, QSizePolicy.Fixed)
    return lbl


class Card(QFrame):
    def __init__(self, object_name: str = "Card", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)


class FlatComboBox(QComboBox):
    """扁平风格下拉框：去掉 Fusion 右侧/底部的立体边框，自绘细线箭头。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(34)
        self.setCursor(QCursor(Qt.PointingHandCursor))

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing, True)
        color = QColor("#6B7280") if self.isEnabled() else QColor("#C7CCD3")
        pen = QPen(color, 1.6)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        cx = self.width() - 15.0
        cy = self.height() / 2.0 + 0.5
        path = QPainterPath()
        path.moveTo(QPointF(cx - 4.0, cy - 2.2))
        path.lineTo(QPointF(cx, cy + 1.8))
        path.lineTo(QPointF(cx + 4.0, cy - 2.2))
        painter.drawPath(path)
        painter.end()


class ScrollColumn(QScrollArea):
    """带纵向布局的滚动容器。"""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QScrollArea.NoFrame)
        self.body = QWidget()
        self.body.setObjectName("ScrollBody")
        self.vbox = QVBoxLayout(self.body)
        self.vbox.setContentsMargins(0, 0, 6, 0)
        self.vbox.setSpacing(12)
        self.vbox.setAlignment(Qt.AlignTop)
        self.setWidget(self.body)

    def clear(self) -> None:
        clear_layout(self.vbox)

    def add(self, widget: QWidget) -> None:
        self.vbox.addWidget(widget)


class EmptyState(QWidget):
    def __init__(self, title: str, hint: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("Transparent")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 48, 24, 48)
        layout.setSpacing(8)
        layout.setAlignment(Qt.AlignCenter)
        title_lbl = label(title, "SectionTitle")
        title_lbl.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_lbl)
        if hint:
            hint_lbl = label(hint, "Muted", wrap=True)
            hint_lbl.setAlignment(Qt.AlignCenter)
            hint_lbl.setFixedWidth(420)
            layout.addWidget(hint_lbl, 0, Qt.AlignHCenter)


class Toast(QLabel):
    """悬浮提示，不打断操作。"""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setObjectName("Toast")
        self.setAlignment(Qt.AlignCenter)
        self.hide()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.hide)

    def show_message(self, text: str, ms: int = 2800) -> None:
        self.setText(text)
        self.adjustSize()
        self.reposition()
        self.show()
        self.raise_()
        self._timer.start(ms)

    def reposition(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        width = min(self.sizeHint().width(), max(200, parent.width() - 80))
        self.setFixedWidth(width)
        self.adjustSize()
        x = (parent.width() - self.width()) // 2
        y = parent.height() - self.height() - 32
        self.move(max(0, x), max(0, y))


class TaskWorker(QThread):
    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, fn: Callable[[], object], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:  # noqa: D401
        try:
            result = self._fn()
        except Exception as exc:  # noqa: BLE001 - 统一转成用户可读消息
            self.failed.emit(str(exc) or exc.__class__.__name__)
        else:
            self.succeeded.emit(result)


class QuestionCard(QFrame):
    """排版好的单道题目卡片。"""

    def __init__(
        self,
        index: int,
        question: Question,
        *,
        show_answer: bool = True,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("Card")
        self.question = question
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(label(f"{index:02d}", "Index"))
        head.addWidget(pill(question.type, "PillType"))
        if question.difficulty:
            head.addWidget(pill(question.difficulty))
        if question.knowledge_point:
            kp = pill(question.knowledge_point)
            kp.setMaximumWidth(260)
            kp.setToolTip(question.knowledge_point)
            head.addWidget(kp)
        if question.source:
            src = pill(question.source)
            src.setMaximumWidth(200)
            src.setToolTip(question.source)
            head.addWidget(src)
        head.addStretch(1)
        layout.addLayout(head)

        stem = label(question.stem, "Stem", wrap=True, selectable=True)
        layout.addWidget(stem)

        if question.options:
            opt_box = QVBoxLayout()
            opt_box.setContentsMargins(0, 0, 0, 0)
            opt_box.setSpacing(4)
            for opt in question.options:
                opt_lbl = label(opt, "Option", wrap=True, selectable=True)
                opt_box.addWidget(opt_lbl)
            layout.addLayout(opt_box)

        answer_box = QFrame()
        answer_box.setObjectName("AnswerBox")
        answer_layout = QVBoxLayout(answer_box)
        answer_layout.setContentsMargins(12, 10, 12, 10)
        answer_layout.setSpacing(6)
        if show_answer:
            ans_row = QHBoxLayout()
            ans_row.setSpacing(8)
            ans_row.addWidget(pill("答案", "PillAnswer"), 0, Qt.AlignTop)
            ans_lbl = label(question.answer or "（无）", "AnswerText", wrap=True, selectable=True)
            ans_row.addWidget(ans_lbl, 1)
            answer_layout.addLayout(ans_row)
            if question.explanation:
                exp_row = QHBoxLayout()
                exp_row.setSpacing(8)
                exp_row.addWidget(pill("解析"), 0, Qt.AlignTop)
                exp_lbl = label(question.explanation, "Explanation", wrap=True, selectable=True)
                exp_row.addWidget(exp_lbl, 1)
                answer_layout.addLayout(exp_row)
        else:
            hint = label("答案与解析已隐藏", "Muted")
            answer_layout.addWidget(hint)
        layout.addWidget(answer_box)
