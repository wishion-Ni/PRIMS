"""Reusable Qt widgets for the research workspace."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QModelIndex, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPalette, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QLayoutItem,
    QPlainTextEdit,
    QPushButton,
    QSizePolicy,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTextEdit,
    QWidget,
)

from . import textspan

TONES = {
    "neutral": ("#eceff1", "#37474f"),
    "info": ("#e3edf8", "#174a7e"),
    "success": ("#e3f1e6", "#1d5a2d"),
    "warning": ("#fcefd7", "#6f4500"),
    "danger": ("#fbe3e0", "#8a1c12"),
    "historical": ("#ebebf3", "#45456a"),
}

STATE_TONES = {
    "pending_review": "info", "deferred": "neutral", "approved": "success",
    "admitted": "success", "rejected": "neutral", "blocked": "danger",
}

SECTION_TONES = {
    "review": "info", "ready": "success", "attention": "danger", "waiting": "warning",
    "unorganized": "warning", "earlier": "historical", "done": "neutral",
}

TITLE_ROLE = Qt.ItemDataRole.DisplayRole
SUBTITLE_ROLE = Qt.ItemDataRole.UserRole + 1
HEADER_ROLE = Qt.ItemDataRole.UserRole + 2
TONE_ROLE = Qt.ItemDataRole.UserRole + 3
PAYLOAD_ROLE = Qt.ItemDataRole.UserRole + 4


def clear_layout(layout: QLayout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        widget = item.widget()
        if widget is not None:
            widget.setParent(None)
            widget.deleteLater()
        elif item.layout() is not None:
            clear_layout(item.layout())


def wrap_label(text: str = "", *, bold: bool = False, muted: bool = False,
               selectable: bool = False, point_delta: int = 0) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setTextFormat(Qt.TextFormat.PlainText)
    if bold or point_delta:
        font = label.font()
        font.setBold(bold)
        if point_delta:
            font.setPointSizeF(max(6.0, font.pointSizeF() + point_delta))
        label.setFont(font)
    if muted:
        label.setProperty("muted", True)
    if selectable:
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                      | Qt.TextInteractionFlag.TextSelectableByKeyboard)
    label.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
    return label


class FlowLayout(QLayout):
    """Left-to-right layout that wraps onto new lines (actions stay reachable at any width)."""

    def __init__(self, parent: QWidget | None = None, spacing: int = 6) -> None:
        super().__init__(parent)
        self._items: list[QLayoutItem] = []
        self.setSpacing(spacing)
        self.setContentsMargins(0, 0, 0, 0)

    def addItem(self, item: QLayoutItem) -> None:  # noqa: N802
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        return self._items[index] if 0 <= index < len(self._items) else None

    def takeAt(self, index: int) -> QLayoutItem | None:  # noqa: N802
        return self._items.pop(index) if 0 <= index < len(self._items) else None

    def expandingDirections(self) -> Qt.Orientation:  # noqa: N802
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:  # noqa: N802
        return True

    def heightForWidth(self, width: int) -> int:  # noqa: N802
        return self._arrange(QRect(0, 0, width, 0), apply=False)

    def setGeometry(self, rect: QRect) -> None:  # noqa: N802
        super().setGeometry(rect)
        self._arrange(rect, apply=True)

    def sizeHint(self) -> QSize:  # noqa: N802
        return self.minimumSize()

    def minimumSize(self) -> QSize:  # noqa: N802
        size = QSize()
        for item in self._items:
            size = size.expandedTo(item.minimumSize())
        margins = self.contentsMargins()
        return size + QSize(margins.left() + margins.right(), margins.top() + margins.bottom())

    def _arrange(self, rect: QRect, *, apply: bool) -> int:
        x, y, line = rect.x(), rect.y(), 0
        gap = self.spacing()
        for item in self._items:
            hint = item.sizeHint()
            if x + hint.width() > rect.right() + 1 and line > 0:
                x, y, line = rect.x(), y + line + gap, 0
            if apply:
                item.setGeometry(QRect(QPoint(x, y), hint))
            x += hint.width() + gap
            line = max(line, hint.height())
        return y + line - rect.y()


class Chip(QLabel):
    """A small status label: always text, never colour alone."""

    def __init__(self, text: str = "", tone: str = "neutral", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.set_tone(tone)
        self.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)

    def set_tone(self, tone: str) -> None:
        bg, fg = TONES.get(tone, TONES["neutral"])
        self.tone = tone
        self.setStyleSheet(f"QLabel {{ background: {bg}; color: {fg}; border-radius: 4px; "
                           f"padding: 2px 8px; font-weight: 600; }}")


class Banner(QFrame):
    """An inline message with a tone; hidden when empty."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.NoFrame)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        self.label = wrap_label(selectable=True)
        layout.addWidget(self.label, 1)
        self.tone = "info"
        self.hide()

    def show_message(self, text: str, tone: str = "info") -> None:
        if not text:
            self.clear_message()
            return
        bg, fg = TONES.get(tone, TONES["info"])
        self.tone = tone
        self.setStyleSheet(f"Banner {{ background: {bg}; border-radius: 6px; }} "
                           f"QLabel {{ color: {fg}; }}")
        self.label.setText(text)
        self.setAccessibleName(text)
        self.show()

    def clear_message(self) -> None:
        self.label.setText("")
        self.hide()

    def text(self) -> str:
        return self.label.text()


class ElideButton(QPushButton):
    """A link-style button that elides its caption instead of widening its pane."""

    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full = ""
        # Preferred (not Minimum) lets layouts shrink it below its full caption width.
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self.set_full_text(text)

    def set_full_text(self, text: str) -> None:
        self._full = text
        self.setToolTip(text if not self.toolTip() else self.toolTip())
        self._elide()

    def full_text(self) -> str:
        return self._full

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        hint = super().minimumSizeHint()
        return QSize(min(hint.width(), 72), hint.height())

    def sizeHint(self) -> QSize:  # noqa: N802
        hint = super().sizeHint()
        width = self.fontMetrics().horizontalAdvance(self._full) + 16
        return QSize(width, hint.height())

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._elide()

    def _elide(self) -> None:
        available = max(24, self.width() - 12)
        shown = self.fontMetrics().elidedText(self._full, Qt.TextElideMode.ElideRight, available)
        if shown != super().text():
            super().setText(shown)


class SourceView(QPlainTextEdit):
    """Read-only exact source text with verified evidence highlighting."""

    selectionChangedSpan = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse
                                     | Qt.TextInteractionFlag.TextSelectableByKeyboard)
        self._text = ""
        self._exact = True
        self.highlighted: textspan.Span | None = None
        self.selectionChanged.connect(self._emit_selection)

    def set_source(self, text: str) -> None:
        self._text = text if isinstance(text, str) else ""
        self.setPlainText(self._text)
        raw = self.document().toRawText().replace(" ", "\n")
        # Highlighting is enabled only when Qt shows exactly the stored text.
        self._exact = raw == self._text
        self.highlighted = None
        self.setExtraSelections([])

    def source_text(self) -> str:
        return self._text

    @property
    def exact(self) -> bool:
        return self._exact

    def highlight(self, span: textspan.Span | None) -> bool:
        self.setExtraSelections([])
        self.highlighted = None
        if span is None or not self._exact:
            return False
        rng = textspan.qt_range(self._text, span)
        if rng is None:
            return False
        selection = QTextEdit.ExtraSelection()
        fmt = QTextCharFormat()
        fmt.setBackground(QColor("#ffe58a"))
        fmt.setForeground(QColor("#1a1a1a"))
        selection.format = fmt
        cursor = QTextCursor(self.document())
        cursor.setPosition(rng[0])
        cursor.setPosition(rng[1], QTextCursor.MoveMode.KeepAnchor)
        selection.cursor = cursor
        self.setExtraSelections([selection])
        caret = QTextCursor(self.document())
        caret.setPosition(rng[0])
        self.setTextCursor(caret)
        self.ensureCursorVisible()
        self.highlighted = span
        return True

    def selected_span(self) -> textspan.Span | None:
        if not self._exact:
            return None
        cursor = self.textCursor()
        if not cursor.hasSelection():
            return None
        return textspan.span_from_selection(self._text, cursor.selectionStart(), cursor.selectionEnd())

    def _emit_selection(self) -> None:
        self.selectionChangedSpan.emit(self.selected_span())


class TwoLineDelegate(QStyledItemDelegate):
    """Two-line list rows (title, status) and non-selectable section headers."""

    def sizeHint(self, option: QStyleOptionViewItem, index: QModelIndex) -> QSize:
        fm = QFontMetrics(option.font)
        if index.data(HEADER_ROLE):
            return QSize(option.rect.width(), int(fm.height() * 1.9))
        return QSize(option.rect.width(), int(fm.height() * 2.9))

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex) -> None:
        painter.save()
        rect: QRect = option.rect
        palette = option.palette
        title = str(index.data(TITLE_ROLE) or "")
        if index.data(HEADER_ROLE):
            font = QFont(option.font)
            font.setBold(True)
            painter.setFont(font)
            tone = index.data(TONE_ROLE) or "neutral"
            fg = QColor(TONES.get(tone, TONES["neutral"])[1])
            painter.setPen(fg)
            painter.drawText(rect.adjusted(8, 0, -8, 0),
                             int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom), title)
            painter.restore()
            return
        selected = bool(option.state & QStyle.StateFlag.State_Selected)
        if selected:
            painter.fillRect(rect, palette.color(QPalette.ColorRole.Highlight))
        tone = index.data(TONE_ROLE)
        if tone:
            painter.fillRect(QRect(rect.left(), rect.top() + 4, 4, rect.height() - 8),
                             QColor(TONES.get(tone, TONES["neutral"])[1]))
        text_color = palette.color(QPalette.ColorRole.HighlightedText if selected
                                   else QPalette.ColorRole.Text)
        font = QFont(option.font)
        font.setBold(True)
        painter.setFont(font)
        fm = QFontMetrics(font)
        inner = rect.adjusted(12, 4, -8, -4)
        line_h = fm.height()
        painter.setPen(text_color)
        painter.drawText(QRect(inner.left(), inner.top(), inner.width(), line_h),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         fm.elidedText(title, Qt.TextElideMode.ElideRight, inner.width()))
        sub = str(index.data(SUBTITLE_ROLE) or "")
        font2 = QFont(option.font)
        painter.setFont(font2)
        fm2 = QFontMetrics(font2)
        muted = QColor(text_color)
        if not selected:
            muted = palette.color(QPalette.ColorRole.PlaceholderText)
        painter.setPen(muted)
        painter.drawText(QRect(inner.left(), inner.top() + line_h + 2, inner.width(), fm2.height()),
                         int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
                         fm2.elidedText(sub, Qt.TextElideMode.ElideRight, inner.width()))
        painter.restore()


STYLE = """
QWidget { font-size: 10pt; }
QLabel[muted="true"] { color: palette(placeholder-text); }
QFrame#card { background: palette(base); border: 1px solid palette(mid); border-radius: 8px; }
QFrame#card[selected="true"] { border: 2px solid #3b73b9; }
QFrame#navRail { background: #24303f; }
QListWidget#navList { background: #24303f; color: #e8edf3; border: none; font-size: 11pt; }
QListWidget#navList::item { padding: 12px 14px; }
QListWidget#navList::item:selected { background: #3b73b9; color: white; }
QLabel#pageTitle { font-size: 15pt; font-weight: 600; }
QLabel#paneTitle { font-size: 11.5pt; font-weight: 600; }
QPushButton { padding: 4px 12px; }
QPushButton[primary="true"] { background: #2f67b1; color: white; border: 1px solid #24568f;
                              border-radius: 4px; padding: 5px 14px; font-weight: 600; }
QPushButton[primary="true"]:disabled { background: #b7c7dc; color: #f2f5f9; border-color: #b7c7dc; }
QPushButton[evidence="true"] { text-align: left; border: none; color: #1f5fa8; padding: 0 2px; }
QPushButton[evidence="true"]:hover { text-decoration: underline; }
"""
