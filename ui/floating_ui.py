from __future__ import annotations

import math
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import pyperclip
from PySide6.QtCore import (
    QEasingCurve,
    QPoint,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QFont,
    QFontMetrics,
    QGuiApplication,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QWheelEvent,
)
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMenu,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.grammar_analyzer import (
    CLAUSE_STYLE,
    PHRASE_STYLE,
    ROLE_COLORS,
    GrammarAnalysis,
    WordToken,
    analyze_sentence,
)
from core.translator import inflect_replacement
from ui.icons import get_icon, icon_sz_16
from ui.win_glass import (
    IS_MAC,
    enable_white_acrylic_glass,
    get_frosted_noise_tile,
    set_no_activate,
)

SANS_FONT_STACK = "'Inter', 'Segoe UI Variable Display', 'SF Pro Display', 'PingFang SC', 'Microsoft YaHei UI', sans-serif"


def _make_sans_font(pixel_size: int, weight: QFont.Weight = QFont.Weight.Normal) -> QFont:
    f = QFont("Inter")
    f.setFamilies(["Inter", "Segoe UI Variable Display", "PingFang SC", "Microsoft YaHei UI"])
    f.setPixelSize(pixel_size)
    f.setWeight(weight)
    f.setStyleHint(QFont.StyleHint.SansSerif)
    return f


class _FlowLayout(QLayout):
    """Standard responsive wrapping flow layout for clickable synonym chips."""

    def __init__(self, parent: Optional[QWidget] = None, h_spacing: int = 6, v_spacing: int = 6) -> None:
        super().__init__(parent)
        self._items = []
        self._h_space = h_spacing
        self._v_space = v_spacing

    def addItem(self, item) -> None:
        self._items.append(item)

    def count(self) -> int:
        return len(self._items)

    def itemAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items[index]
        return None

    def takeAt(self, index: int):
        if 0 <= index < len(self._items):
            return self._items.pop(index)
        return None

    def expandingDirections(self) -> Qt.Orientation:
        return Qt.Orientation(0)

    def hasHeightForWidth(self) -> bool:
        return True

    def heightForWidth(self, width: int) -> int:
        return self._do_layout(QRect(0, 0, width, 0), test_only=True)

    def setGeometry(self, rect: QRect) -> None:
        super().setGeometry(rect)
        self._do_layout(rect, test_only=False)

    def sizeHint(self) -> QSize:
        return self.minimumSize()

    def minimumSize(self) -> QSize:
        sz = QSize(0, 0)
        for item in self._items:
            sz = sz.expandedTo(item.minimumSize())
        m = self.contentsMargins()
        return sz + QSize(m.left() + m.right(), m.top() + m.bottom())

    def _do_layout(self, rect: QRect, test_only: bool) -> int:
        m = self.contentsMargins()
        eff = rect.adjusted(m.left(), m.top(), -m.right(), -m.bottom())
        x = eff.x()
        y = eff.y()
        line_h = 0

        for item in self._items:
            isz = item.sizeHint()
            next_x = x + isz.width() + self._h_space
            if next_x - self._h_space > eff.right() + 1 and line_h > 0:
                x = eff.x()
                y = y + line_h + self._v_space
                next_x = x + isz.width() + self._h_space
                line_h = 0
            if not test_only:
                item.setGeometry(QRect(QPoint(x, y), isz))
            x = next_x
            line_h = max(line_h, isz.height())

        return (y + line_h - rect.y() + m.bottom()) if self._items else (m.top() + m.bottom())


class BreathingDotWidget(QWidget):
    """Smooth breathing black dot shown on the right while live translation is active/waiting."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedSize(20, 20)
        self._active = False
        self._fast = True
        self._start_ts = time.monotonic()
        self._static_phase: Optional[float] = None

        self._timer = QTimer(self)
        self._timer.setInterval(25)
        self._timer.timeout.connect(self.update)
        self.hide()

    def set_breathing(self, active: bool, fast: bool = True) -> None:
        self._static_phase = None
        if active:
            if not self._active:
                self._start_ts = time.monotonic()
            self._active = True
            self._fast = fast
            self.show()
            if not self._timer.isActive():
                self._timer.start()
            self.update()
        else:
            self._active = False
            self._timer.stop()
            self.hide()

    def set_static_phase_for_test(self, phase_0_to_1: float) -> None:
        self._active = True
        self._static_phase = max(0.0, min(1.0, phase_0_to_1))
        self._timer.stop()
        self.show()
        self.update()

    def is_breathing(self) -> bool:
        return self._active

    def paintEvent(self, event) -> None:
        if not self._active:
            return
        if self._static_phase is not None:
            s = self._static_phase
        else:
            period = 1.2 if self._fast else 1.8
            elapsed = time.monotonic() - self._start_ts
            s = 0.5 - 0.5 * math.cos(2.0 * math.pi * (elapsed % period) / period)

        radius = 3.1 + 2.1 * s
        alpha = int(65 + 185 * s)
        halo_alpha = int(28 * s)

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.width() / 2.0, self.height() / 2.0

        if halo_alpha > 2:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(15, 23, 42, halo_alpha))
            p.drawEllipse(QRectF(cx - (radius + 2.2), cy - (radius + 2.2), (radius + 2.2) * 2, (radius + 2.2) * 2))

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(15, 23, 42, alpha))
        p.drawEllipse(QRectF(cx - radius, cy - radius, radius * 2, radius * 2))
        p.end()


class MiniDockOrb(QWidget):
    """Idle frosted-glass corner badge (40x40, native Win11 Acrylic white frosted glass)."""

    expandRequested = Signal()
    settingsRequested = Signal()
    togglePauseRequested = Signal()
    toggleSemiHideRequested = Signal(bool)
    quitRequested = Signal()
    positionSaved = Signal(int, int)

    SHADOW_PAD = 0
    BODY_SIZE = 40

    def __init__(
        self,
        get_semi_hide: Callable[[], bool],
        get_paused: Callable[[], bool],
    ) -> None:
        super().__init__(None)
        self.get_semi_hide = get_semi_hide
        self.get_paused = get_paused

        self._dragging = False
        self._moved = False
        self._press_global = QPoint()
        self._drag_offset = QPoint()
        self._anchor_pos = QPoint()
        self._is_tucked = False

        self.setFixedSize(self.BODY_SIZE + self.SHADOW_PAD * 2, self.BODY_SIZE + self.SHADOW_PAD * 2)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        self._anim = QPropertyAnimation(self, b"pos", self)
        self._anim.setDuration(140)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        hwnd = int(self.winId())
        set_no_activate(hwnd, True)
        enable_white_acrylic_glass(hwnd, dragging=self._dragging)

    def place_at(self, x: int, y: int, tuck_if_edge: bool = True) -> None:
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        if x < 0 or y < 0:
            x = avail.right() - self.width()
            y = avail.top() + int(avail.height() * 0.72)

        x = max(avail.left() - self.SHADOW_PAD, min(x, avail.right() - self.width() + self.SHADOW_PAD + 1))
        y = max(avail.top() - self.SHADOW_PAD, min(y, avail.bottom() - self.height() + self.SHADOW_PAD + 1))
        self._anchor_pos = QPoint(x, y)
        if tuck_if_edge and self.get_semi_hide():
            tucked = self._compute_tucked_pos(self._anchor_pos)
            self._is_tucked = tucked != self._anchor_pos
            self.move(tucked)
        else:
            self._is_tucked = False
            self.move(self._anchor_pos)

    def _compute_tucked_pos(self, anchor: QPoint) -> QPoint:
        screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        geom = screen.geometry()
        threshold = 28
        peek = 15
        pad = self.SHADOW_PAD

        body_left = anchor.x() + pad
        body_right = anchor.x() + pad + self.BODY_SIZE
        body_top = anchor.y() + pad

        if geom.right() - body_right <= threshold:
            return QPoint(geom.right() - peek - pad + 1, anchor.y())
        if body_left - geom.left() <= threshold:
            return QPoint(geom.left() - (self.BODY_SIZE - peek) - pad, anchor.y())
        if body_top - geom.top() <= threshold:
            return QPoint(anchor.x(), geom.top() - (self.BODY_SIZE - peek) - pad)
        return anchor

    def _animate_to(self, target: QPoint) -> None:
        self._anim.stop()
        self._anim.setStartValue(self.pos())
        self._anim.setEndValue(target)
        self._anim.start()

    def enterEvent(self, event) -> None:
        if self._is_tucked and not self._dragging:
            self._is_tucked = False
            self._animate_to(self._anchor_pos)
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if self.get_semi_hide() and not self._dragging:
            tucked = self._compute_tucked_pos(self._anchor_pos)
            if tucked != self._anchor_pos:
                self._is_tucked = True
                self._animate_to(tucked)
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._moved = False
            self._press_global = event.globalPosition().toPoint()
            self._drag_offset = self._press_global - self.pos()
            self._anim.stop()
            enable_white_acrylic_glass(int(self.winId()), dragging=True)
            self.update()
            event.accept()
        elif event.button() == Qt.MouseButton.RightButton:
            self._show_context_menu(event.globalPosition().toPoint())
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            gp = event.globalPosition().toPoint()
            if (gp - self._press_global).manhattanLength() > 4:
                self._moved = True
            new_p = gp - self._drag_offset
            screen = QGuiApplication.screenAt(gp) or QGuiApplication.primaryScreen()
            avail = screen.availableGeometry()
            pad = self.SHADOW_PAD
            new_p.setX(max(avail.left() - pad, min(new_p.x(), avail.right() - self.BODY_SIZE - pad + 1)))
            new_p.setY(max(avail.top() - pad, min(new_p.y(), avail.bottom() - self.BODY_SIZE - pad + 1)))
            self.move(new_p)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            enable_white_acrylic_glass(int(self.winId()), dragging=False)
            self.update()
            if self._moved:
                self._anchor_pos = self.pos()
                self.positionSaved.emit(self._anchor_pos.x(), self._anchor_pos.y())
                if self.get_semi_hide() and not self.underMouse():
                    tucked = self._compute_tucked_pos(self._anchor_pos)
                    if tucked != self._anchor_pos:
                        self._is_tucked = True
                        self._animate_to(tucked)
            else:
                self.expandRequested.emit()
            event.accept()

    def _show_context_menu(self, global_pos: QPoint) -> None:
        menu = QMenu()
        menu.setStyleSheet(
            f"""
            QMenu {{
                background-color: #FFFFFF;
                border: 1px solid #CBD5E1;
                border-radius: 10px;
                padding: 4px;
                font-family: {SANS_FONT_STACK};
                font-size: 12px;
                color: #0F172A;
            }}
            QMenu::item {{
                padding: 6px 14px;
                border-radius: 6px;
            }}
            QMenu::item:selected {{
                background-color: #F1F5F9;
            }}
            """
        )
        act_open = QAction("展开翻译窗", menu)
        act_open.triggered.connect(self.expandRequested.emit)
        menu.addAction(act_open)

        act_semi = QAction("贴边半隐藏", menu)
        act_semi.setCheckable(True)
        act_semi.setChecked(self.get_semi_hide())
        act_semi.triggered.connect(lambda checked: self.toggleSemiHideRequested.emit(checked))
        menu.addAction(act_semi)

        act_pause = QAction("恢复监听" if self.get_paused() else "暂停监听", menu)
        act_pause.triggered.connect(self.togglePauseRequested.emit)
        menu.addAction(act_pause)

        act_set = QAction("设置...", menu)
        act_set.triggered.connect(self.settingsRequested.emit)
        menu.addAction(act_set)

        menu.addSeparator()
        act_quit = QAction("退出", menu)
        act_quit.triggered.connect(self.quitRequested.emit)
        menu.addAction(act_quit)
        menu.exec(global_pos)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        full = QRectF(self.rect())
        sheen = QColor(255, 255, 255, 162 if self._dragging else 62)
        p.fillRect(full, sheen)
        p.drawTiledPixmap(full, get_frosted_noise_tile())

        # Specular glass catchlight matching native DWM 8px corner radius
        p.setPen(QPen(QColor(255, 255, 255, 195), 1.0))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0), 8.0, 8.0)

        p.setPen(QColor(15, 23, 42))
        p.setFont(_make_sans_font(14, QFont.Weight.Bold))
        p.drawText(full, Qt.AlignmentFlag.AlignCenter, "EN")

        dot_color = QColor(148, 163, 184) if self.get_paused() else QColor(16, 185, 129)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(dot_color)
        p.drawEllipse(QRectF(full.right() - 10.5, full.bottom() - 10.5, 5.0, 5.0))
        p.end()


class _HistoryRowWidget(QFrame):
    """Confirmed historical sentence row with exact measured heights (never clipped)."""

    clicked = Signal(int, str, str)  # (id, source_text, english_text)

    TEXT_COL_WIDTH = 358

    def __init__(self, idx_num: int, item: Dict[str, Any], parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.sentence_id = int(item.get("id") or 0)
        self.source_text = str(item.get("source_text") or "")
        self.english_text = str(item.get("english_text") or "")
        self._selected = False

        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("点击载入到主视图查看语法与查词，并复制英文")

        lay = QVBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(3)

        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(6)

        num_lbl = QLabel(f"{idx_num:02d}")
        num_lbl.setFont(_make_sans_font(11, QFont.Weight.Medium))
        num_lbl.setFixedWidth(18)
        num_lbl.setStyleSheet("color: #94A3B8; background: transparent;")
        top.addWidget(num_lbl, 0, Qt.AlignmentFlag.AlignTop)

        en_font = _make_sans_font(14, QFont.Weight.Medium)
        fm_en = QFontMetrics(en_font)
        en_rect = fm_en.boundingRect(
            0, 0, self.TEXT_COL_WIDTH, 2000, Qt.TextFlag.TextWordWrap, self.english_text or "A"
        )
        en_h = max(20, en_rect.height() + 6)

        en_lbl = QLabel(self.english_text)
        en_lbl.setFont(en_font)
        en_lbl.setWordWrap(True)
        en_lbl.setFixedWidth(self.TEXT_COL_WIDTH)
        en_lbl.setFixedHeight(en_h)
        en_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        en_lbl.setStyleSheet("color: #1E293B; background: transparent;")
        top.addWidget(en_lbl, 1)
        lay.addLayout(top)

        zh_font = _make_sans_font(12, QFont.Weight.Normal)
        fm_zh = QFontMetrics(zh_font)
        zh_rect = fm_zh.boundingRect(
            0, 0, self.TEXT_COL_WIDTH, 2000, Qt.TextFlag.TextWordWrap, self.source_text or "A"
        )
        zh_h = max(17, zh_rect.height() + 5)

        zh_lbl = QLabel(self.source_text)
        zh_lbl.setFont(zh_font)
        zh_lbl.setWordWrap(True)
        zh_lbl.setFixedWidth(self.TEXT_COL_WIDTH + 24)
        zh_lbl.setFixedHeight(zh_h)
        zh_lbl.setContentsMargins(24, 0, 0, 0)
        zh_lbl.setAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop)
        zh_lbl.setStyleSheet("color: #64748B; background: transparent;")
        lay.addWidget(zh_lbl)

        self.setFixedHeight(12 + en_h + 3 + zh_h)
        self.set_selected(False)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        if selected:
            self.setStyleSheet(
                "QFrame { background: rgba(255, 255, 255, 115); border: 1px solid rgba(255, 255, 255, 170); border-radius: 8px; }"
            )
        else:
            self.setStyleSheet(
                "QFrame { background: transparent; border: 1px solid transparent; border-radius: 8px; } "
                "QFrame:hover { background: rgba(255, 255, 255, 65); }"
            )

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.sentence_id, self.source_text, self.english_text)
            event.accept()


class WordFlowWidget(QWidget):
    """
    Custom-painted active English sentence display:
    - Clickable words with hover highlight + selection ring
    - Optional syntax color-coding (主/谓/宾/定/状/补/连), dashed clause underline, solid phrase underline
    - Synchronous exact wrapped height for real-time dynamic window resizing
    """

    wordClicked = Signal(int, str, str, str)  # (token_idx, clean_word, surface, pos)
    emptyClicked = Signal()

    LINE_HEIGHT = 27
    PAD_TOP = 2
    PAD_BOTTOM = 4

    def __init__(self, width: int = 380, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._box_width = width
        self.setFixedWidth(width)
        self.setMouseTracking(True)

        self._font = _make_sans_font(18, QFont.Weight.Bold)
        self._analysis: Optional[GrammarAnalysis] = None
        self._placeholder_text = "开始打字，将在这里同步显示英文"
        self._placeholder_color = QColor("#0F172A")
        self._show_grammar = True

        self._token_rects: List[QRectF] = []
        self._hover_idx: int = -1
        self._selected_idx: int = -1
        self._computed_height = 28

        self.set_placeholder("开始打字，将在这里同步显示英文", muted=False)

    def set_show_grammar(self, enabled: bool) -> None:
        self._show_grammar = enabled
        self.update()

    def clear_selection(self) -> None:
        if self._selected_idx != -1:
            self._selected_idx = -1
            self.update()

    def set_selected_index(self, idx: int) -> None:
        self._selected_idx = idx
        self.update()

    def set_placeholder(self, text: str, muted: bool = True) -> None:
        self._analysis = None
        self._token_rects = []
        self._hover_idx = -1
        self._selected_idx = -1
        self._placeholder_text = text
        self._placeholder_color = QColor("#94A3B8" if muted else "#0F172A")

        fm = QFontMetrics(self._font)
        rect = fm.boundingRect(0, 0, self._box_width - 2, 1200, Qt.TextFlag.TextWordWrap, text or "A")
        self._computed_height = max(28, rect.height() + self.PAD_TOP + self.PAD_BOTTOM)
        self.setFixedHeight(self._computed_height)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip("")
        self.update()

    def set_analysis(self, analysis: GrammarAnalysis, preserve_selected_idx: int = -1) -> None:
        self._analysis = analysis
        self._placeholder_text = ""
        self._hover_idx = -1
        self._selected_idx = preserve_selected_idx if 0 <= preserve_selected_idx < len(analysis.tokens) else -1
        self._relayout_tokens()
        self.update()

    def computed_height(self) -> int:
        return self._computed_height

    def _relayout_tokens(self) -> None:
        self._token_rects = []
        if not self._analysis or not self._analysis.tokens:
            self._computed_height = 28
            self.setFixedHeight(self._computed_height)
            return

        fm = QFontMetrics(self._font)
        space_w = max(5, fm.horizontalAdvance(" "))
        x = 0.0
        y = float(self.PAD_TOP)
        max_w = float(self._box_width - 2)

        for tok in self._analysis.tokens:
            w = float(fm.horizontalAdvance(tok.surface))
            if x > 0.0 and x + w > max_w:
                x = 0.0
                y += float(self.LINE_HEIGHT)
            self._token_rects.append(QRectF(x, y, w, float(self.LINE_HEIGHT - 3)))
            x += w + float(space_w)

        self._computed_height = max(28, int(y + self.LINE_HEIGHT + self.PAD_BOTTOM))
        self.setFixedHeight(self._computed_height)

    def _hit_test(self, pos: QPoint) -> int:
        if not self._analysis:
            return -1
        pf = pos.toPointF() if hasattr(pos, "toPointF") else QRectF(pos.x(), pos.y(), 1, 1).center()
        for i, rect in enumerate(self._token_rects):
            if rect.adjusted(-2.0, -1.0, 2.0, 2.0).contains(pf):
                return i
        return -1

    def mouseMoveEvent(self, event) -> None:
        idx = self._hit_test(event.position().toPoint())
        if idx != self._hover_idx:
            self._hover_idx = idx
            if 0 <= idx < len(self._analysis.tokens if self._analysis else []):
                tok = self._analysis.tokens[idx]
                role_txt = tok.role_zh or "词汇"
                extra = f" · {tok.clause_type}" if tok.clause_type else ""
                if tok.in_phrase and tok.phrase_zh:
                    extra += f" · 词组({tok.phrase_zh})"
                self.setToolTip(f"{tok.clean_word} · {role_txt}{extra}（点击查词与替换近义词）")
            else:
                self.setToolTip("点击整句可快速复制")
            self.update()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event) -> None:
        if self._hover_idx != -1:
            self._hover_idx = -1
            self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            idx = self._hit_test(event.position().toPoint())
            if self._analysis and 0 <= idx < len(self._analysis.tokens):
                tok = self._analysis.tokens[idx]
                if any(ch.isalpha() for ch in tok.clean_word):
                    self._selected_idx = idx
                    self.update()
                    self.wordClicked.emit(tok.index, tok.clean_word, tok.surface, tok.pos)
                    event.accept()
                    return
            self.emptyClicked.emit()
            event.accept()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setFont(self._font)

        if not self._analysis or not self._analysis.tokens:
            p.setPen(self._placeholder_color)
            p.drawText(
                QRectF(0, self.PAD_TOP, float(self._box_width - 2), float(self.height() - self.PAD_TOP)),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                self._placeholder_text,
            )
            p.end()
            return

        fm = QFontMetrics(self._font)
        for i, (tok, rect) in enumerate(zip(self._analysis.tokens, self._token_rects)):
            pill = rect.adjusted(-2.5, -1.0, 2.5, 0.0)
            if i == self._selected_idx:
                p.setPen(QPen(QColor(15, 23, 42, 150), 1.2))
                p.setBrush(QColor(15, 23, 42, 16))
                p.drawRoundedRect(pill, 5.0, 5.0)
            elif i == self._hover_idx:
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor(15, 23, 42, 13))
                p.drawRoundedRect(pill, 5.0, 5.0)

            role_hex = ROLE_COLORS.get(tok.role, ROLE_COLORS["Other"])["text"] if self._show_grammar else "#0F172A"
            cur_x = rect.x()
            text_rect = QRectF(rect.x(), rect.y(), rect.width() + 2.0, rect.height())

            if tok.lead_punct:
                p.setPen(QColor("#0F172A"))
                w_lead = float(fm.horizontalAdvance(tok.lead_punct))
                p.drawText(QRectF(cur_x, rect.y(), w_lead + 2.0, rect.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tok.lead_punct)
                cur_x += w_lead

            if tok.clean_word:
                p.setPen(QColor(role_hex))
                w_clean = float(fm.horizontalAdvance(tok.clean_word))
                p.drawText(QRectF(cur_x, rect.y(), w_clean + 2.0, rect.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tok.clean_word)
                cur_x += w_clean

            if tok.trail_punct:
                p.setPen(QColor("#0F172A"))
                p.drawText(QRectF(cur_x, rect.y(), text_rect.right() - cur_x + 4.0, rect.height()), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, tok.trail_punct)

            if self._show_grammar:
                if tok.clause_type:
                    pen_cl = QPen(QColor(CLAUSE_STYLE["underline"]), 1.4, Qt.PenStyle.DotLine)
                    p.setPen(pen_cl)
                    p.drawLine(QPoint(int(rect.left()), int(rect.bottom() - 1)), QPoint(int(rect.right()), int(rect.bottom() - 1)))
                if tok.in_phrase:
                    pen_ph = QPen(QColor(PHRASE_STYLE["underline"]), 1.6, Qt.PenStyle.SolidLine)
                    p.setPen(pen_ph)
                    y_ph = int(rect.bottom() + 1)
                    p.drawLine(QPoint(int(rect.left()), y_ph), QPoint(int(rect.right()), y_ph))

        p.end()


class GrammarBreakdownWidget(QWidget):
    """
    Inline syntactic breakdown panel shown right below the sentence:
    - Constituent pills ([主], [谓], [宾], [定], [状], [补], [连])
    - Subordinate clause notes ([定语从句], [状语从句], [宾语从句])
    - Multi-word phrases / collocations ([词组])
    """

    def __init__(self, width: int = 408, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._box_width = width
        self.setFixedWidth(width)
        self._analysis: Optional[GrammarAnalysis] = None
        self._chunk_boxes: List[Tuple[QRectF, QRectF, str, str, str, str]] = []
        self._extra_lines: List[Tuple[str, str, str, str, QRectF, QRectF]] = []
        self._divider_y: Optional[float] = None
        self._computed_height = 0

        self._badge_font = _make_sans_font(10, QFont.Weight.DemiBold)
        self._text_font = _make_sans_font(12, QFont.Weight.Normal)
        self._note_font = _make_sans_font(11, QFont.Weight.Normal)

    def set_analysis(self, analysis: Optional[GrammarAnalysis]) -> None:
        self._analysis = analysis
        self._relayout()
        self.update()

    def computed_height(self) -> int:
        return self._computed_height

    def _relayout(self) -> None:
        self._chunk_boxes = []
        self._extra_lines = []
        self._divider_y = None

        if not self._analysis or not self._analysis.chunks:
            self._computed_height = 0
            self.setFixedHeight(0)
            return

        fm_b = QFontMetrics(self._badge_font)
        fm_t = QFontMetrics(self._text_font)
        fm_n = QFontMetrics(self._note_font)

        pad_x = 10.0
        pad_y = 8.0
        max_right = float(self._box_width) - pad_x
        x = pad_x
        y = pad_y
        row_h = 20.0

        # 1. Constituent chunks wrapping flow
        for ch in self._analysis.chunks:
            cfg = ROLE_COLORS.get(ch.role, ROLE_COLORS["Other"])
            b_w = float(max(18, fm_b.horizontalAdvance(ch.badge_zh) + 10))
            t_w = float(fm_t.horizontalAdvance(ch.text))
            item_w = b_w + 4.0 + t_w
            if x > pad_x and x + item_w > max_right:
                x = pad_x
                y += row_h + 4.0
            # Handle ultra-long single chunk gracefully by clamping width
            draw_t_w = min(t_w, max_right - x - b_w - 4.0)
            badge_rect = QRectF(x, y + 1.5, b_w, 17.0)
            text_rect = QRectF(x + b_w + 4.0, y, max(20.0, draw_t_w + 4.0), row_h)
            self._chunk_boxes.append(
                (badge_rect, text_rect, ch.badge_zh, cfg["badge_bg"], cfg["badge_fg"], ch.text)
            )
            x += b_w + 4.0 + draw_t_w + 9.0

        cur_y = y + row_h

        # 2. Clauses + Phrases below subtle divider
        has_extras = bool(self._analysis.clauses or self._analysis.phrases)
        if has_extras:
            cur_y += 6.0
            self._divider_y = cur_y
            cur_y += 6.0

            for cl in self._analysis.clauses[:3]:
                bw = float(fm_b.horizontalAdvance(cl.clause_type) + 12)
                note = f"（{cl.note_zh}）" if cl.note_zh else ""
                full_str = f"{cl.text} {note}".strip()
                avail_w = max(80.0, max_right - (pad_x + bw + 6.0))
                br_txt = fm_n.boundingRect(0, 0, int(avail_w), 400, Qt.TextFlag.TextWordWrap, full_str)
                lh = float(max(18, br_txt.height() + 2))
                b_rect = QRectF(pad_x, cur_y + 1.0, bw, 16.5)
                t_rect = QRectF(pad_x + bw + 6.0, cur_y, avail_w, lh)
                self._extra_lines.append(
                    (cl.clause_type, CLAUSE_STYLE["badge_bg"], CLAUSE_STYLE["badge_fg"], full_str, b_rect, t_rect)
                )
                cur_y += lh + 3.0

            if self._analysis.phrases:
                tag = "词组"
                bw = float(fm_b.horizontalAdvance(tag) + 12)
                phr_str = " · ".join(
                    f"{p.text}（{p.zh}）" if p.zh else p.text for p in self._analysis.phrases[:4]
                )
                avail_w = max(80.0, max_right - (pad_x + bw + 6.0))
                br_txt = fm_n.boundingRect(0, 0, int(avail_w), 400, Qt.TextFlag.TextWordWrap, phr_str)
                lh = float(max(18, br_txt.height() + 2))
                b_rect = QRectF(pad_x, cur_y + 1.0, bw, 16.5)
                t_rect = QRectF(pad_x + bw + 6.0, cur_y, avail_w, lh)
                self._extra_lines.append(
                    (tag, PHRASE_STYLE["badge_bg"], PHRASE_STYLE["badge_fg"], phr_str, b_rect, t_rect)
                )
                cur_y += lh + 2.0

        self._computed_height = int(cur_y + pad_y)
        self.setFixedHeight(self._computed_height)

    def paintEvent(self, event) -> None:
        if self._computed_height <= 0:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)

        bg_rect = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        p.setPen(QPen(QColor(255, 255, 255, 175), 1.0))
        p.setBrush(QColor(255, 255, 255, 92))
        p.drawRoundedRect(bg_rect, 9.0, 9.0)

        for b_rect, t_rect, badge_txt, bg_hex, fg_hex, chunk_txt in self._chunk_boxes:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(bg_hex))
            p.drawRoundedRect(b_rect, 4.5, 4.5)

            p.setFont(self._badge_font)
            p.setPen(QColor(fg_hex))
            p.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, badge_txt)

            p.setFont(self._text_font)
            p.setPen(QColor("#1E293B"))
            p.drawText(t_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, chunk_txt)

        if self._divider_y is not None:
            p.setPen(QPen(QColor(15, 23, 42, 18), 1.0))
            p.drawLine(QPoint(10, int(self._divider_y)), QPoint(self.width() - 10, int(self._divider_y)))

        for tag, bg_hex, fg_hex, body_txt, b_rect, t_rect in self._extra_lines:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(bg_hex))
            p.drawRoundedRect(b_rect, 4.5, 4.5)

            p.setFont(self._badge_font)
            p.setPen(QColor(fg_hex))
            p.drawText(b_rect, Qt.AlignmentFlag.AlignCenter, tag)

            p.setFont(self._note_font)
            p.setPen(QColor("#334155"))
            p.drawText(t_rect, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, body_txt)

        p.end()


class WordDetailDrawer(QFrame):
    """Inline frosted dictionary + clickable synonym replacement drawer."""

    closeRequested = Signal()
    speakWordRequested = Signal(str)
    synonymChosen = Signal(int, str, str, str)  # (token_idx, orig_surface, orig_pos, syn_word)

    DRAWER_WIDTH = 408
    CONTENT_WIDTH = 384

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self.setFixedWidth(self.DRAWER_WIDTH)
        self._token_idx = -1
        self._orig_surface = ""
        self._orig_pos = ""
        self._current_word = ""
        self._chip_buttons: List[QPushButton] = []

        self.setObjectName("WordDrawer")
        self.setStyleSheet(
            """
            QFrame#WordDrawer {
                background-color: rgba(255, 255, 255, 115);
                border: 1px solid rgba(255, 255, 255, 185);
                border-radius: 9px;
            }
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 9, 12, 10)
        root.setSpacing(6)

        # Header row
        hdr = QHBoxLayout()
        hdr.setContentsMargins(0, 0, 0, 0)
        hdr.setSpacing(6)

        self.lbl_word = QLabel("")
        self.lbl_word.setFont(_make_sans_font(15, QFont.Weight.Bold))
        self.lbl_word.setStyleSheet("color: #0F172A; background: transparent;")
        hdr.addWidget(self.lbl_word)

        self.lbl_phonetic = QLabel("")
        self.lbl_phonetic.setFont(_make_sans_font(12, QFont.Weight.Normal))
        self.lbl_phonetic.setStyleSheet("color: #64748B; background: transparent;")
        hdr.addWidget(self.lbl_phonetic)

        self.btn_speak_word = QPushButton()
        self.btn_speak_word.setFixedSize(22, 22)
        self.btn_speak_word.setIcon(get_icon("speaker", "#475569", 14))
        self.btn_speak_word.setIconSize(QSize(14, 14))
        self.btn_speak_word.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_speak_word.setToolTip("朗读该单词")
        self.btn_speak_word.setStyleSheet(
            "QPushButton { background: transparent; border: none; border-radius: 6px; } "
            "QPushButton:hover { background: rgba(15, 23, 42, 16); }"
        )
        self.btn_speak_word.clicked.connect(lambda: self.speakWordRequested.emit(self._current_word))
        hdr.addWidget(self.btn_speak_word)

        hdr.addStretch(1)

        btn_close = QPushButton()
        btn_close.setFixedSize(22, 22)
        btn_close.setIcon(get_icon("close", "#64748B", 13))
        btn_close.setIconSize(QSize(13, 13))
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.setToolTip("关闭词典面板")
        btn_close.setStyleSheet(
            "QPushButton { background: transparent; border: none; border-radius: 6px; } "
            "QPushButton:hover { background: rgba(15, 23, 42, 16); }"
        )
        btn_close.clicked.connect(self.closeRequested.emit)
        hdr.addWidget(btn_close)
        root.addLayout(hdr)

        # Definitions label
        self.defs_font = _make_sans_font(12, QFont.Weight.Normal)
        self.lbl_defs = QLabel("")
        self.lbl_defs.setFont(self.defs_font)
        self.lbl_defs.setWordWrap(True)
        self.lbl_defs.setFixedWidth(self.CONTENT_WIDTH)
        self.lbl_defs.setStyleSheet("color: #1E293B; background: transparent;")
        root.addWidget(self.lbl_defs)

        # Synonyms label + chips container
        self.lbl_syn_hdr = QLabel("近义词替换（点击直接替换句中该词）")
        self.lbl_syn_hdr.setFont(_make_sans_font(11, QFont.Weight.Medium))
        self.lbl_syn_hdr.setStyleSheet("color: #64748B; background: transparent;")
        root.addWidget(self.lbl_syn_hdr)

        self.syn_container = QWidget()
        self.syn_container.setFixedWidth(self.CONTENT_WIDTH)
        self.syn_container.setStyleSheet("background: transparent;")
        self.syn_flow = _FlowLayout(self.syn_container, h_spacing=6, v_spacing=6)
        self.syn_flow.setContentsMargins(0, 0, 0, 0)
        root.addWidget(self.syn_container)

        self._computed_height = 0
        self.hide()

    def show_loading(self, token_idx: int, clean_word: str, surface: str, pos: str) -> int:
        self._token_idx = token_idx
        self._orig_surface = surface
        self._orig_pos = pos
        self._current_word = clean_word

        self.lbl_word.setText(clean_word)
        self.lbl_phonetic.setText("查词中...")
        self.lbl_defs.setText("正在查询释义与近义词...")
        self._clear_chips()
        self.lbl_syn_hdr.hide()
        self.syn_container.hide()
        self.show()
        return self._recalc_height()

    def populate(self, data: Dict[str, Any]) -> int:
        word = str(data.get("word") or self._current_word)
        self._current_word = word
        self.lbl_word.setText(word)
        self.lbl_phonetic.setText(str(data.get("phonetic") or ""))

        lines: List[str] = []
        for d in data.get("defs") or []:
            lines.append(str(d))
        forms = data.get("forms") or []
        if forms:
            lines.append("词形：" + " · ".join(str(x) for x in forms[:3]))
        phrases = data.get("phrases") or []
        if phrases:
            lines.append("搭配：" + "；".join(str(x) for x in phrases[:2]))
        if not lines:
            lines.append("暂无本地/在线词条释义")
        def_txt = "\n".join(lines)
        self.lbl_defs.setText(def_txt)

        self._clear_chips()
        syns = data.get("synonyms") or []
        if syns:
            self.lbl_syn_hdr.show()
            self.syn_container.show()
            for item in syns[:6]:
                sw = str(item.get("word") or "").strip()
                szh = str(item.get("zh") or "").strip()
                if not sw:
                    continue
                label = f"{sw} · {szh}" if szh and szh != "近义词" else sw
                btn = QPushButton(label)
                chip_font = _make_sans_font(12, QFont.Weight.Medium)
                btn.setFont(chip_font)
                # Compute exact chip width synchronously so FlowLayout never underestimates before Qt polish
                fm_chip = QFontMetrics(chip_font)
                chip_w = min(self.CONTENT_WIDTH, fm_chip.horizontalAdvance(label) + 22)
                btn.setFixedSize(chip_w, 26)
                btn.setCursor(Qt.CursorShape.PointingHandCursor)
                btn.setStyleSheet(
                    """
                    QPushButton {
                        background: rgba(255, 255, 255, 150);
                        border: 1px solid rgba(15, 23, 42, 22);
                        border-radius: 6px;
                        padding: 2px 9px;
                        color: #0F172A;
                    }
                    QPushButton:hover {
                        background: #0F172A;
                        border: 1px solid #0F172A;
                        color: #FFFFFF;
                    }
                    """
                )
                btn.clicked.connect(
                    lambda checked=False, w=sw: self.synonymChosen.emit(
                        self._token_idx, self._orig_surface, self._orig_pos, w
                    )
                )
                self.syn_flow.addWidget(btn)
                self._chip_buttons.append(btn)
        else:
            self.lbl_syn_hdr.hide()
            self.syn_container.hide()

        self.syn_flow.invalidate()
        self.show()
        return self._recalc_height()

    def _clear_chips(self) -> None:
        while self.syn_flow.count():
            it = self.syn_flow.takeAt(0)
            if it and it.widget():
                it.widget().deleteLater()
        self._chip_buttons.clear()

    def _recalc_height(self) -> int:
        fm = QFontMetrics(self.defs_font)
        d_rect = fm.boundingRect(
            0, 0, self.CONTENT_WIDTH - 4, 600, Qt.TextFlag.TextWordWrap, self.lbl_defs.text() or "A"
        )
        defs_h = max(18, d_rect.height() + 4)
        self.lbl_defs.setFixedHeight(defs_h)

        syn_h = 0
        if self.syn_container.isVisible():
            # Deterministic synchronous row height calculation matching _FlowLayout
            x, y, row_h = 0, 0, 26
            for btn in self._chip_buttons:
                bw = btn.width()
                if x > 0 and x + bw > self.CONTENT_WIDTH:
                    x = 0
                    y += row_h + 6
                x += bw + 6
            flow_h = max(26, y + row_h) if self._chip_buttons else 26
            self.syn_container.setFixedHeight(flow_h)
            syn_h = 18 + 6 + flow_h  # syn_hdr + spacing + chips

        # top(9) + hdr(22) + sp(6) + defs_h + (sp(6) + syn_h if visible) + bottom(10)
        total = 9 + 22 + 6 + defs_h + (6 + syn_h if syn_h else 0) + 10
        self._computed_height = total
        self.setFixedHeight(total)
        return total

    def computed_height(self) -> int:
        return self._computed_height if self.isVisible() else 0


class FrostedTranslateCard(QWidget):
    """
    Single translucent frosted-glass floating translation overlay:
    - True 15px rounded corners (no DWM outer frame/box artifact) + smooth backdrop blur
    - Real-time dynamic height anchored smoothly in lower screen
    - Pin toggle (置顶常驻) + Card edge auto-retract (左/右/上贴边自动收起)
    - Clickable words with inline Dictionary & Synonym Replacement
    - Automatic grammar coloring & breakdown (主谓宾定状补、从句、词组)
    - Unclipped scrollable history with click-to-load & copy
    """

    commitRequested = Signal()
    speakRequested = Signal(str)
    favoriteAnkiRequested = Signal(str, str, int)
    settingsRequested = Signal()
    collapseRequested = Signal()
    positionSaved = Signal(int, int)
    cardPlacementSaved = Signal(int, int, str)
    togglePinRequested = Signal(bool)
    toggleGrammarRequested = Signal(bool)
    wordLookupRequested = Signal(int, str)
    sentenceEdited = Signal(int, str)
    openPermissionSettingsRequested = Signal()

    SHADOW_PAD = 0
    CARD_BODY_WIDTH = 440
    WINDOW_WIDTH = 440
    INNER_WIDTH = 408   # 440 - 16*2
    TEXT_WIDTH = 380    # 408 - 20(dot) - 8(gap)
    MIN_BODY_HEIGHT = 96
    MAX_BODY_HEIGHT = 580

    def __init__(
        self,
        get_auto_hide_sec: Callable[[], float],
        get_pinned: Callable[[], bool],
        get_show_grammar: Callable[[], bool],
        get_commit_hotkey: Callable[[], str],
    ) -> None:
        super().__init__(None)
        self.get_auto_hide_sec = get_auto_hide_sec
        self.get_pinned = get_pinned
        self.get_show_grammar = get_show_grammar
        self.get_commit_hotkey = get_commit_hotkey

        self._dragging = False
        self._drag_offset = QPoint()
        self._anchor_pos = QPoint()
        self._docked_edge = ""
        self._is_edge_tucked = False

        self._history_items: List[Dict[str, Any]] = []
        self._history_rows: List[_HistoryRowWidget] = []
        self._viewing_history = False

        # Active live state
        self._active_source = ""
        self._active_english = ""
        self._translated_for_source = ""
        self._active_sentence_id = 0
        self._last_was_committed = False
        self._current_analysis: Optional[GrammarAnalysis] = None
        self._word_req_seq = 0

        # Target for top Speaker / Anki Star / Copy buttons
        self._target_source = ""
        self._target_english = ""
        self._target_id = 0

        self.setFixedWidth(self.WINDOW_WIDTH)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)

        self._auto_hide_timer = QTimer(self)
        self._auto_hide_timer.setSingleShot(True)
        self._auto_hide_timer.timeout.connect(self._on_auto_hide)

        self._edge_tuck_timer = QTimer(self)
        self._edge_tuck_timer.setSingleShot(True)
        self._edge_tuck_timer.timeout.connect(self._do_edge_tuck)

        self._edge_anim = QPropertyAnimation(self, b"pos", self)
        self._edge_anim.setDuration(160)
        self._edge_anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self._status_reset_timer = QTimer(self)
        self._status_reset_timer.setSingleShot(True)
        self._status_reset_timer.timeout.connect(self._restore_status_text)
        self._base_status_text = "就绪"

        self._build_ui()
        self.sync_controls_from_config()
        self._recompute_dynamic_height()

    def _build_ui(self) -> None:
        pad = self.SHADOW_PAD
        root = QVBoxLayout(self)
        root.setContentsMargins(pad + 16, pad + 12, pad + 16, pad + 14)
        root.setSpacing(8)

        # 1. Top Bar
        top_bar = QHBoxLayout()
        top_bar.setContentsMargins(0, 0, 0, 0)
        top_bar.setSpacing(3)

        icon_btn_qss = """
            QPushButton {
                background: transparent;
                border: none;
                border-radius: 7px;
                padding: 4px;
            }
            QPushButton:hover {
                background: rgba(15, 23, 42, 16);
            }
            QPushButton:pressed {
                background: rgba(15, 23, 42, 26);
            }
        """

        self.btn_tts = QPushButton()
        self.btn_tts.setFixedSize(26, 26)
        self.btn_tts.setIcon(get_icon("speaker", "#475569", 16))
        self.btn_tts.setIconSize(icon_sz_16())
        self.btn_tts.setStyleSheet(icon_btn_qss)
        self.btn_tts.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tts.setToolTip("朗读英文")
        self.btn_tts.clicked.connect(self._on_tts_clicked)
        top_bar.addWidget(self.btn_tts)

        self.btn_star = QPushButton()
        self.btn_star.setFixedSize(26, 26)
        self.btn_star.setIcon(get_icon("star_outline", "#475569", 16))
        self.btn_star.setIconSize(icon_sz_16())
        self.btn_star.setStyleSheet(icon_btn_qss)
        self.btn_star.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_star.setToolTip("收藏到 Anki")
        self.btn_star.clicked.connect(self._on_star_clicked)
        top_bar.addWidget(self.btn_star)

        self.btn_copy = QPushButton()
        self.btn_copy.setFixedSize(26, 26)
        self.btn_copy.setIcon(get_icon("copy", "#475569", 15))
        self.btn_copy.setIconSize(icon_sz_16())
        self.btn_copy.setStyleSheet(icon_btn_qss)
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.setToolTip("复制当前英文")
        self.btn_copy.clicked.connect(self._copy_target_sentence)
        top_bar.addWidget(self.btn_copy)

        self.lbl_status = QLabel("就绪")
        self.lbl_status.setFont(_make_sans_font(11, QFont.Weight.Medium))
        self.lbl_status.setStyleSheet("color: #64748B; padding-left: 4px; background: transparent;")
        top_bar.addWidget(self.lbl_status)
        top_bar.addStretch(1)

        self.btn_grammar = QPushButton("语法")
        self.btn_grammar.setFixedHeight(24)
        self.btn_grammar.setCheckable(True)
        self.btn_grammar.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_grammar.setToolTip("切换主谓宾定状补、从句与词组语法标注")
        self.btn_grammar.clicked.connect(self._on_grammar_toggled)
        top_bar.addWidget(self.btn_grammar)

        self.btn_commit = QPushButton("断句")
        self.btn_commit.setFixedHeight(24)
        self.btn_commit.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_commit.setStyleSheet(
            f"""
            QPushButton {{
                background: rgba(15, 23, 42, 7);
                border: none;
                border-radius: 7px;
                padding: 2px 9px;
                color: #334155;
                font-family: {SANS_FONT_STACK};
                font-size: 11px;
                font-weight: 500;
            }}
            QPushButton:hover {{
                background: rgba(15, 23, 42, 16);
                color: #0F172A;
            }}
            """
        )
        self.btn_commit.clicked.connect(self._on_commit_clicked)
        top_bar.addWidget(self.btn_commit)

        self.btn_pin = QPushButton()
        self.btn_pin.setFixedSize(26, 26)
        self.btn_pin.setCheckable(True)
        self.btn_pin.setIconSize(icon_sz_16())
        self.btn_pin.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pin.setToolTip("置顶常驻（开启后不自动收起）")
        self.btn_pin.clicked.connect(self._on_pin_toggled)
        top_bar.addWidget(self.btn_pin)

        self.btn_settings = QPushButton()
        self.btn_settings.setFixedSize(26, 26)
        self.btn_settings.setIcon(get_icon("settings", "#475569", 15))
        self.btn_settings.setIconSize(icon_sz_16())
        self.btn_settings.setStyleSheet(icon_btn_qss)
        self.btn_settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_settings.setToolTip("设置")
        self.btn_settings.clicked.connect(self.settingsRequested.emit)
        top_bar.addWidget(self.btn_settings)

        self.btn_close = QPushButton()
        self.btn_close.setFixedSize(26, 26)
        self.btn_close.setIcon(get_icon("close", "#475569", 15))
        self.btn_close.setIconSize(icon_sz_16())
        self.btn_close.setStyleSheet(icon_btn_qss)
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setToolTip("收起为角落小图标")
        self.btn_close.clicked.connect(self.collapseRequested.emit)
        top_bar.addWidget(self.btn_close)

        root.addLayout(top_bar)

        # 2. Scrollable History Section
        self.history_scroll = QScrollArea()
        self.history_scroll.setWidgetResizable(True)
        self.history_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.history_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.history_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.history_scroll.setStyleSheet("QScrollArea { background: transparent; border: none; }")
        self.history_scroll.setFixedWidth(self.INNER_WIDTH)

        self.history_container = QWidget()
        self.history_container.setStyleSheet("background: transparent;")
        self.history_layout = QVBoxLayout(self.history_container)
        self.history_layout.setContentsMargins(0, 0, 0, 4)
        self.history_layout.setSpacing(4)
        self.history_scroll.setWidget(self.history_container)
        self.history_scroll.hide()
        root.addWidget(self.history_scroll)

        self.history_divider = QFrame()
        self.history_divider.setStyleSheet(
            "QFrame { background-color: rgba(15, 23, 42, 18); border: none; min-height: 1px; max-height: 1px; }"
        )
        self.history_divider.hide()
        root.addWidget(self.history_divider)

        # 3. Active Sentence Row: [WordFlowWidget + Live Chinese] [BreathingDot]
        active_row = QHBoxLayout()
        active_row.setContentsMargins(0, 2, 0, 0)
        active_row.setSpacing(8)

        text_col = QVBoxLayout()
        text_col.setContentsMargins(0, 0, 0, 0)
        text_col.setSpacing(4)

        self.word_flow = WordFlowWidget(width=self.TEXT_WIDTH)
        self.word_flow.wordClicked.connect(self._on_word_clicked)
        self.word_flow.emptyClicked.connect(self._copy_target_sentence)
        text_col.addWidget(self.word_flow)

        self.lbl_chinese = QLabel("")
        self.lbl_chinese.setWordWrap(True)
        self.lbl_chinese.setFixedWidth(self.TEXT_WIDTH)
        self.lbl_chinese.setFont(_make_sans_font(12, QFont.Weight.Normal))
        self.lbl_chinese.setStyleSheet("color: #64748B; background: transparent;")
        self.lbl_chinese.hide()
        text_col.addWidget(self.lbl_chinese)

        self.btn_perm_fix = QPushButton("前往开启「辅助功能」权限")
        self.btn_perm_fix.setFixedHeight(26)
        self.btn_perm_fix.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_perm_fix.setStyleSheet(
            f"""
            QPushButton {{
                background: rgba(217, 119, 6, 22);
                border: 1px solid rgba(217, 119, 6, 70);
                border-radius: 7px;
                padding: 2px 10px;
                color: #92400E;
                font-family: {SANS_FONT_STACK};
                font-size: 11px;
                font-weight: 600;
            }}
            QPushButton:hover {{
                background: rgba(217, 119, 6, 36);
            }}
            """
        )
        self.btn_perm_fix.clicked.connect(self.openPermissionSettingsRequested.emit)
        self.btn_perm_fix.hide()
        text_col.addWidget(self.btn_perm_fix, 0, Qt.AlignmentFlag.AlignLeft)

        active_row.addLayout(text_col, 1)

        self.breathing_dot = BreathingDotWidget()
        active_row.addWidget(self.breathing_dot, 0, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight)
        root.addLayout(active_row)

        # 4. Below-sentence Grammar Breakdown Panel
        self.grammar_box = GrammarBreakdownWidget(width=self.INNER_WIDTH)
        self.grammar_box.hide()
        root.addWidget(self.grammar_box)

        # 5. Inline Word Dictionary & Synonym Replacement Drawer
        self.word_drawer = WordDetailDrawer()
        self.word_drawer.closeRequested.connect(self._close_word_drawer)
        self.word_drawer.speakWordRequested.connect(lambda w: self.speakRequested.emit(w))
        self.word_drawer.synonymChosen.connect(self._on_synonym_chosen)
        root.addWidget(self.word_drawer)

    def sync_controls_from_config(self) -> None:
        pinned = bool(self.get_pinned())
        self.btn_pin.setChecked(pinned)
        if pinned:
            self.btn_pin.setIcon(get_icon("pin_filled", "#0F172A", 16))
            self.btn_pin.setStyleSheet(
                "QPushButton { background: rgba(15, 23, 42, 18); border: none; border-radius: 7px; padding: 4px; }"
                "QPushButton:hover { background: rgba(15, 23, 42, 26); }"
            )
        else:
            self.btn_pin.setIcon(get_icon("pin_outline", "#475569", 16))
            self.btn_pin.setStyleSheet(
                "QPushButton { background: transparent; border: none; border-radius: 7px; padding: 4px; }"
                "QPushButton:hover { background: rgba(15, 23, 42, 16); }"
            )

        show_g = bool(self.get_show_grammar())
        self.btn_grammar.setChecked(show_g)
        self.word_flow.set_show_grammar(show_g)
        if show_g:
            self.btn_grammar.setStyleSheet(
                f"QPushButton {{ background: rgba(29, 78, 216, 18); border: none; border-radius: 7px; padding: 2px 8px; "
                f"color: #1D4ED8; font-family: {SANS_FONT_STACK}; font-size: 11px; font-weight: 600; }}"
                "QPushButton:hover { background: rgba(29, 78, 216, 28); }"
            )
        else:
            self.btn_grammar.setStyleSheet(
                f"QPushButton {{ background: rgba(15, 23, 42, 7); border: none; border-radius: 7px; padding: 2px 8px; "
                f"color: #64748B; font-family: {SANS_FONT_STACK}; font-size: 11px; font-weight: 500; }}"
                "QPushButton:hover { background: rgba(15, 23, 42, 15); }"
            )

        hk = (self.get_commit_hotkey() or "").strip()
        if hk and hk != "禁用":
            self.btn_commit.setToolTip(f"确认本句已完成 ({hk})")
        else:
            self.btn_commit.setToolTip("确认本句已完成，开始监测下一句")

        self._refresh_grammar_box_visibility()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        hwnd = int(self.winId())
        set_no_activate(hwnd, True)
        enable_white_acrylic_glass(hwnd, dragging=self._dragging)

    def set_docked_edge(self, edge: str) -> None:
        self._docked_edge = edge or ""

    # ------------------------------------------------------------------
    # State Updates & Real-Time Dynamic Height
    # ------------------------------------------------------------------
    def set_history(self, items: List[Dict[str, Any]]) -> None:
        self._history_items = list(items)
        while self.history_layout.count():
            it = self.history_layout.takeAt(0)
            if it and it.widget():
                it.widget().deleteLater()
        self._history_rows.clear()

        for idx, item in enumerate(self._history_items, 1):
            row = _HistoryRowWidget(idx, item)
            row.clicked.connect(self._on_history_row_clicked)
            self.history_layout.addWidget(row)
            self._history_rows.append(row)

        if not self._history_items and self._viewing_history:
            self._exit_history_view()
            self._set_base_status("就绪")
            self._recompute_dynamic_height()
        elif self._viewing_history and self.history_scroll.isVisible():
            self._recompute_dynamic_height()
            sb = self.history_scroll.verticalScrollBar()
            sb.setValue(sb.maximum())
            if self._history_rows:
                self._select_history_row(self._history_rows[-1])

    def on_history_cleared(self) -> None:
        self.set_history([])
        self._exit_history_view()
        self._active_sentence_id = 0
        self._target_id = 0
        self._set_base_status("就绪")
        self.show_flash_status("历史已归零 (00/00)")
        self._recompute_dynamic_height()

    def set_idle_message(self, msg: str) -> None:
        self._active_english = ""
        self._active_source = ""
        self._translated_for_source = ""
        self._current_analysis = None
        self.word_flow.set_placeholder(msg, muted=False)
        self.grammar_box.hide()
        self.word_drawer.hide()
        self._recompute_dynamic_height()

    def on_typing_activity(self) -> None:
        self._untuck_from_edge()
        self._exit_history_view()
        if self._last_was_committed:
            self._active_english = ""
            self._active_source = ""
            self._translated_for_source = ""
            self._active_sentence_id = 0
            self._last_was_committed = False
            self._current_analysis = None
            self.lbl_chinese.hide()
            self.grammar_box.hide()
            self.word_drawer.hide()
            self.word_flow.set_placeholder("...", muted=True)
            self._recompute_dynamic_height()
        self.breathing_dot.set_breathing(True, fast=True)
        if not self._active_source:
            self._set_base_status("正在输入")
        self._ensure_visible_and_reset_timer()

    def on_live_typing(self, source_text: str) -> None:
        self._untuck_from_edge()
        self._exit_history_view()
        clean_src = source_text.strip()
        if (self._last_was_committed and source_text) or (
            clean_src and clean_src != self._translated_for_source
        ):
            self._active_english = ""
            self._translated_for_source = ""
            self._current_analysis = None
            self.grammar_box.hide()
            self.word_drawer.hide()
            self._last_was_committed = False
        self._active_source = source_text
        self._active_sentence_id = 0
        self._target_source = source_text
        self._target_id = 0

        if source_text:
            self.lbl_chinese.setText(source_text)
            self.lbl_chinese.show()
            if not self._active_english:
                self.word_flow.set_placeholder("...", muted=True)
            self.breathing_dot.set_breathing(True, fast=True)
            self._set_base_status("实时输入")
        else:
            self.lbl_chinese.hide()
            self.breathing_dot.set_breathing(False)
            self._set_base_status("就绪")

        self._update_star_icon(False)
        self._recompute_dynamic_height()
        self._ensure_visible_and_reset_timer()

    def on_translation_ready(
        self, source_text: str, english_text: str, is_committed: bool, sentence_id: int = 0
    ) -> None:
        self._untuck_from_edge()
        self._active_source = source_text
        self._active_english = english_text
        self._translated_for_source = source_text.strip() if (english_text and english_text != "...") else ""
        self._active_sentence_id = sentence_id
        self._last_was_committed = is_committed
        self._target_source = source_text
        self._target_english = english_text
        self._target_id = sentence_id

        self.word_drawer.hide()
        self.lbl_chinese.setText(source_text)
        self.lbl_chinese.setVisible(bool(source_text))

        if english_text and english_text != "...":
            self._current_analysis = analyze_sentence(english_text)
            self.word_flow.set_analysis(self._current_analysis)
            self.grammar_box.set_analysis(self._current_analysis)
            self._refresh_grammar_box_visibility()
        else:
            self._current_analysis = None
            self.word_flow.set_placeholder("...", muted=True)
            self.grammar_box.hide()

        if is_committed:
            self.breathing_dot.set_breathing(False)
            self._set_base_status("已断句")
        else:
            self.breathing_dot.set_breathing(True, fast=False)
            self._set_base_status("等待确认")

        self._update_star_icon(False)
        self._recompute_dynamic_height()
        self._ensure_visible_and_reset_timer()

    def mark_current_committed(self, sentence_id: int = 0) -> None:
        """
        Mark the already-displayed sentence & grammar analysis as committed on Enter/断句
        without clearing or moving it into history view — stays right here until next typing.
        """
        self._active_sentence_id = sentence_id
        self._target_id = sentence_id
        self._last_was_committed = True
        self.breathing_dot.set_breathing(False)
        self._set_base_status("已断句")
        self._ensure_visible_and_reset_timer()

    def on_translation_failed(self, source_text: str, is_committed: bool = False) -> None:
        """Show recoverable network failure hint instead of staying stuck on '...' forever."""
        self._untuck_from_edge()
        self._active_source = source_text
        self._active_english = ""
        self._translated_for_source = ""
        self._active_sentence_id = 0
        self._last_was_committed = False
        self._current_analysis = None

        self.word_drawer.hide()
        self.grammar_box.hide()
        self.lbl_chinese.setText(source_text)
        self.lbl_chinese.setVisible(bool(source_text))
        self.word_flow.set_placeholder("网络波动，暂未获取译文（点「断句」重试）", muted=True)
        self.breathing_dot.set_breathing(False)
        self._set_base_status("翻译失败 · 请重试")
        self._recompute_dynamic_height()
        self._ensure_visible_and_reset_timer()

    def show_capture_hint(self, hint: str) -> None:
        """Show non-intrusive guidance when target app disables Accessibility/UIA text exposure."""
        self._untuck_from_edge()
        self.word_drawer.hide()
        self.grammar_box.hide()
        self.btn_perm_fix.hide()
        self.lbl_chinese.setText(hint)
        self.lbl_chinese.show()
        self.word_flow.set_placeholder("当前应用未开放文本读取接口", muted=False)
        self.breathing_dot.set_breathing(False)
        self._set_base_status("需开启辅助功能")
        self._recompute_dynamic_height()
        self._ensure_visible_and_reset_timer()

    def set_permission_state(self, trusted: bool, detail: str = "") -> None:
        """Display macOS Accessibility permission guidance and auto-recover UI when granted."""
        if not trusted:
            self._untuck_from_edge()
            self.word_drawer.hide()
            self.grammar_box.hide()
            self.lbl_chinese.setText(
                "请在「系统设置 → 隐私与安全性 → 辅助功能」中勾选敲敲英语（Type2English），开启后会自动恢复监听。"
            )
            self.lbl_chinese.show()
            self.word_flow.set_placeholder(detail or "缺少 macOS「辅助功能」权限", muted=False)
            self.btn_perm_fix.show()
            self.breathing_dot.set_breathing(False)
            self._set_base_status("需开启权限")
            self._recompute_dynamic_height()
            self.prepare_and_show()
        else:
            was_missing = self.btn_perm_fix.isVisible()
            self.btn_perm_fix.hide()
            if was_missing:
                self.lbl_chinese.hide()
                self.set_idle_message("辅助功能权限已开启，开始打字将同步显示英文")
                self._set_base_status("监听已恢复")
                self._recompute_dynamic_height()
                self._restart_auto_hide()

    def on_word_lookup_ready(self, req_id: int, data: Dict[str, Any]) -> None:
        if req_id != self._word_req_seq or not self.word_drawer.isVisible():
            return
        self.word_drawer.populate(data)
        self._recompute_dynamic_height()
        self._restart_auto_hide()

    def _refresh_grammar_box_visibility(self) -> None:
        show_g = bool(self.get_show_grammar())
        has_data = bool(self._current_analysis and self._current_analysis.chunks)
        if show_g and has_data:
            self.grammar_box.show()
        else:
            self.grammar_box.hide()

    def show_flash_status(self, msg: str, starred: Optional[bool] = None) -> None:
        self.lbl_status.setText(msg)
        if starred is not None:
            self._update_star_icon(starred)
        self._status_reset_timer.start(2200)

    def _set_base_status(self, msg: str) -> None:
        self._base_status_text = msg
        self._status_reset_timer.stop()
        self.lbl_status.setText(msg)

    def _restore_status_text(self) -> None:
        self.lbl_status.setText(self._base_status_text)

    def _update_star_icon(self, starred: bool) -> None:
        if starred:
            self.btn_star.setIcon(get_icon("star_filled", "#F59E0B", 16))
        else:
            self.btn_star.setIcon(get_icon("star_outline", "#475569", 16))

    def _recompute_dynamic_height(self) -> None:
        top_h = 26
        pad_tb = self.SHADOW_PAD * 2 + 12 + 14  # outer pad + body top/bottom
        root_gaps = 8  # gap under top bar

        hist_h = 0
        if self._viewing_history and self.history_scroll.isVisible():
            # Calculate sum of row heights cleanly
            total_rows_h = sum(r.height() + 4 for r in self._history_rows) + 4
            hist_h = min(210, max(64, total_rows_h))
            self.history_scroll.setFixedHeight(hist_h)
            root_gaps += 18  # divider + spacings

        en_h = max(28, self.word_flow.computed_height())

        zh_h = 0
        if self.lbl_chinese.isVisible():
            fm_zh = self.lbl_chinese.fontMetrics()
            zh_rect = fm_zh.boundingRect(
                0, 0, self.TEXT_WIDTH - 2, 800, Qt.TextFlag.TextWordWrap, self.lbl_chinese.text() or "A"
            )
            zh_h = max(17, zh_rect.height() + 4) + 4
            self.lbl_chinese.setFixedHeight(max(17, zh_rect.height() + 4))

        perm_h = 30 if self.btn_perm_fix.isVisible() else 0

        gram_h = 0
        if self.grammar_box.isVisible() and self.grammar_box.computed_height() > 0:
            gram_h = self.grammar_box.computed_height() + 8

        drawer_h = 0
        if self.word_drawer.isVisible() and self.word_drawer.computed_height() > 0:
            drawer_h = self.word_drawer.computed_height() + 8

        desired_body_h = (
            12 + 14 + top_h + 8 + 2 + en_h + zh_h + perm_h + gram_h + drawer_h + (hist_h + 18 if hist_h else 0)
        )
        body_h = max(self.MIN_BODY_HEIGHT, min(self.MAX_BODY_HEIGHT, desired_body_h))
        new_h = body_h + self.SHADOW_PAD * 2
        old_h = self.height()

        if new_h != old_h:
            pos = self.pos()
            screen = QGuiApplication.screenAt(pos) or QGuiApplication.primaryScreen()
            avail = screen.availableGeometry()

            if self.isVisible() and not self._is_edge_tucked and (pos.y() + old_h / 2) > avail.center().y():
                bottom_y = pos.y() + old_h
                new_y = max(avail.top() - self.SHADOW_PAD + 4, min(bottom_y - new_h, avail.bottom() - new_h - 4))
                self.setFixedHeight(new_h)
                self.move(pos.x(), new_y)
                if not self._is_edge_tucked:
                    self._anchor_pos = QPoint(pos.x(), new_y)
            else:
                self.setFixedHeight(new_h)

    def place_smartly(self, saved_x: int, saved_y: int, docked_edge: str = "") -> None:
        self._docked_edge = docked_edge or ""
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        avail = screen.availableGeometry()
        geom = screen.geometry()
        w = self.width()
        h = self.height()
        pad = self.SHADOW_PAD

        if saved_x >= -pad and saved_y >= -pad:
            x, y = saved_x, saved_y
        else:
            x = avail.right() - w + pad - 14
            y = avail.bottom() - h + pad - 18

        x = max(geom.left() - pad, min(x, geom.right() - w + pad + 1))
        y = max(geom.top() - pad, min(y, avail.bottom() - h + pad + 1))
        self._anchor_pos = QPoint(x, y)
        self._is_edge_tucked = False
        self.move(x, y)

    def prepare_and_show(self) -> None:
        if not self.isVisible():
            self.show()
            hwnd = int(self.winId())
            set_no_activate(hwnd, True)
            enable_white_acrylic_glass(hwnd, dragging=False)

    def _ensure_visible_and_reset_timer(self) -> None:
        self._untuck_from_edge()
        if not self.isVisible():
            self.prepare_and_show()
        self._restart_auto_hide()

    def _restart_auto_hide(self) -> None:
        if self.get_pinned():
            self._auto_hide_timer.stop()
            return
        sec = max(2.0, float(self.get_auto_hide_sec()))
        self._auto_hide_timer.start(int(sec * 1000))

    def _on_auto_hide(self) -> None:
        if self.get_pinned() or self._dragging or self.word_drawer.isVisible():
            return
        if not self.underMouse():
            if self._docked_edge:
                self._do_edge_tuck()
            else:
                self.collapseRequested.emit()

    # ------------------------------------------------------------------
    # Edge Auto-Retract (Left / Right / Top Edge Docking)
    # ------------------------------------------------------------------
    def _compute_edge_tucked_pos(self, anchor: QPoint) -> Optional[QPoint]:
        if not self._docked_edge:
            return None
        screen = QGuiApplication.screenAt(anchor) or QGuiApplication.primaryScreen()
        geom = screen.geometry()
        pad = self.SHADOW_PAD
        peek = 12

        if self._docked_edge == "left":
            return QPoint(geom.left() - self.CARD_BODY_WIDTH + peek - pad, anchor.y())
        if self._docked_edge == "right":
            return QPoint(geom.right() - peek - pad + 1, anchor.y())
        if self._docked_edge == "top":
            body_h = self.height() - pad * 2
            return QPoint(anchor.x(), geom.top() - body_h + peek - pad)
        return None

    def _do_edge_tuck(self) -> None:
        if self.get_pinned() or not self._docked_edge or self._dragging or self.word_drawer.isVisible():
            return
        if self.geometry().contains(QCursor.pos()):
            return
        target = self._compute_edge_tucked_pos(self._anchor_pos)
        if not target or target == self.pos():
            return
        self._is_edge_tucked = True
        self._edge_anim.stop()
        self._edge_anim.setStartValue(self.pos())
        self._edge_anim.setEndValue(target)
        self._edge_anim.start()
        self.update()

    def _untuck_from_edge(self) -> None:
        self._edge_tuck_timer.stop()
        if self._is_edge_tucked:
            self._is_edge_tucked = False
            self._edge_anim.stop()
            self._edge_anim.setStartValue(self.pos())
            self._edge_anim.setEndValue(self._anchor_pos)
            self._edge_anim.start()
            self.update()

    # ------------------------------------------------------------------
    # Clickable Words & Synonym Replacement
    # ------------------------------------------------------------------
    def _on_word_clicked(self, token_idx: int, clean_word: str, surface: str, pos_tag: str) -> None:
        self._auto_hide_timer.stop()
        self._word_req_seq += 1
        req_id = self._word_req_seq
        self.word_drawer.show_loading(token_idx, clean_word, surface, pos_tag)
        self._recompute_dynamic_height()
        self.wordLookupRequested.emit(req_id, clean_word)

    def _close_word_drawer(self) -> None:
        self.word_drawer.hide()
        self.word_flow.clear_selection()
        self._recompute_dynamic_height()
        self._restart_auto_hide()

    def _on_synonym_chosen(self, token_idx: int, orig_surface: str, orig_pos: str, syn_word: str) -> None:
        if not self._current_analysis or not (0 <= token_idx < len(self._current_analysis.tokens)):
            return
        new_surface = inflect_replacement(orig_surface, syn_word, orig_pos)
        surfaces = [t.surface for t in self._current_analysis.tokens]
        surfaces[token_idx] = new_surface
        new_english = " ".join(surfaces)

        self._active_english = new_english
        self._target_english = new_english
        self._current_analysis = analyze_sentence(new_english)
        self.word_flow.set_analysis(self._current_analysis, preserve_selected_idx=token_idx)
        self.grammar_box.set_analysis(self._current_analysis)
        self._refresh_grammar_box_visibility()

        try:
            pyperclip.copy(new_english)
        except Exception:
            pass

        self.sentenceEdited.emit(self._target_id or self._active_sentence_id, new_english)
        self.show_flash_status(f"已替换为 {new_surface.strip('.,;?!')} 并复制")

        # Update drawer header to newly selected word
        if 0 <= token_idx < len(self._current_analysis.tokens):
            tok = self._current_analysis.tokens[token_idx]
            self._word_req_seq += 1
            self.word_drawer.show_loading(token_idx, tok.clean_word, tok.surface, tok.pos)
            self.wordLookupRequested.emit(self._word_req_seq, tok.clean_word)
        self._recompute_dynamic_height()

    # ------------------------------------------------------------------
    # Mouse Wheel Up -> Reveal Confirmed History Sentences
    # ------------------------------------------------------------------
    def wheelEvent(self, event: QWheelEvent) -> None:
        delta_y = event.angleDelta().y()
        if not self._history_items:
            super().wheelEvent(event)
            return

        self._restart_auto_hide()
        sb = self.history_scroll.verticalScrollBar()

        if delta_y > 0:
            if not self._viewing_history:
                self._viewing_history = True
                self.history_scroll.show()
                self.history_divider.show()
                self._recompute_dynamic_height()
                self._set_base_status(f"历史 01/{len(self._history_items):02d}")
                sb.setValue(sb.maximum())
                if self._history_rows:
                    last_row = self._history_rows[-1]
                    self._select_history_row(last_row)
            else:
                sb.setValue(max(0, sb.value() - 48))
        elif delta_y < 0 and self._viewing_history:
            if sb.value() >= sb.maximum() - 4:
                self._exit_history_view()
                self._recompute_dynamic_height()
            else:
                sb.setValue(min(sb.maximum(), sb.value() + 48))

        event.accept()

    def _on_history_row_clicked(self, sid: int, src: str, eng: str) -> None:
        self._restart_auto_hide()
        self._exit_history_view()
        self.on_translation_ready(src, eng, is_committed=True, sentence_id=sid)
        try:
            pyperclip.copy(eng)
        except Exception:
            pass
        self.show_flash_status("已载入该句并复制")

    def _select_history_row(self, selected_row: _HistoryRowWidget) -> None:
        for i, row in enumerate(self._history_rows, 1):
            is_sel = row is selected_row
            row.set_selected(is_sel)
            if is_sel:
                self._target_id = row.sentence_id
                self._target_source = row.source_text
                self._target_english = row.english_text
                self._set_base_status(f"历史 {i:02d}/{len(self._history_rows):02d}")

    def _exit_history_view(self) -> None:
        if self._viewing_history:
            self._viewing_history = False
            self.history_scroll.hide()
            self.history_divider.hide()
            for r in self._history_rows:
                r.set_selected(False)
            self._target_id = self._active_sentence_id
            self._target_source = self._active_source
            self._target_english = self._active_english

    # ------------------------------------------------------------------
    # Button Handlers & Window Dragging
    # ------------------------------------------------------------------
    def _on_tts_clicked(self) -> None:
        self._restart_auto_hide()
        txt = self._target_english or self._active_english
        if txt and txt != "...":
            self.show_flash_status("正在朗读")
            self.speakRequested.emit(txt)

    def _on_star_clicked(self) -> None:
        self._restart_auto_hide()
        eng = self._target_english or self._active_english
        src = self._target_source or self._active_source
        sid = self._target_id or self._active_sentence_id
        if eng and eng != "..." and "开始打字" not in eng and "已就绪" not in eng:
            self.favoriteAnkiRequested.emit(src, eng, sid)

    def _copy_target_sentence(self) -> None:
        txt = (self._target_english or self._active_english).strip()
        if txt and txt != "..." and "开始打字" not in txt and "已就绪" not in txt:
            try:
                pyperclip.copy(txt)
            except Exception:
                pass
            self.show_flash_status("已复制整句")

    def _on_commit_clicked(self) -> None:
        self._restart_auto_hide()
        self.commitRequested.emit()

    def _on_pin_toggled(self, checked: bool) -> None:
        self.togglePinRequested.emit(checked)
        self.sync_controls_from_config()
        if checked:
            self._auto_hide_timer.stop()
            self._edge_tuck_timer.stop()
            self._untuck_from_edge()
            self.show_flash_status("已置顶常驻")
        else:
            self._restart_auto_hide()
            self.show_flash_status("已取消置顶")

    def _on_grammar_toggled(self, checked: bool) -> None:
        self.toggleGrammarRequested.emit(checked)
        self.sync_controls_from_config()
        self._recompute_dynamic_height()
        self._restart_auto_hide()

    def enterEvent(self, event) -> None:
        self._auto_hide_timer.stop()
        self._untuck_from_edge()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        if not self.get_pinned() and not self._dragging and not self.word_drawer.isVisible():
            if self._docked_edge:
                self._edge_tuck_timer.start(240)
            self._restart_auto_hide()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._dragging = True
            self._edge_tuck_timer.stop()
            self._edge_anim.stop()
            self._is_edge_tucked = False
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            self._auto_hide_timer.stop()
            enable_white_acrylic_glass(int(self.winId()), dragging=True)
            self.update()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            gp = event.globalPosition().toPoint()
            new_p = gp - self._drag_offset
            screen = QGuiApplication.screenAt(gp) or QGuiApplication.primaryScreen()
            geom = screen.geometry()
            avail = screen.availableGeometry()
            pad = self.SHADOW_PAD
            new_p.setX(max(geom.left() - pad, min(new_p.x(), geom.right() - self.width() + pad + 1)))
            new_p.setY(max(geom.top() - pad, min(new_p.y(), avail.bottom() - self.height() + pad + 1)))
            self.move(new_p)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            enable_white_acrylic_glass(int(self.winId()), dragging=False)
            self.update()
            pos = self.pos()
            screen = QGuiApplication.screenAt(pos + QPoint(self.width() // 2, 20)) or QGuiApplication.primaryScreen()
            geom = screen.geometry()
            pad = self.SHADOW_PAD
            snap = 18

            body_left = pos.x() + pad
            body_right = pos.x() + self.width() - pad
            body_top = pos.y() + pad

            new_edge = ""
            if body_left - geom.left() <= snap:
                pos.setX(geom.left() - pad)
                new_edge = "left"
            elif geom.right() - body_right <= snap:
                pos.setX(geom.right() - self.width() + pad + 1)
                new_edge = "right"
            elif body_top - geom.top() <= snap:
                pos.setY(geom.top() - pad)
                new_edge = "top"

            self.move(pos)
            self._anchor_pos = QPoint(pos)
            self._docked_edge = new_edge
            self.cardPlacementSaved.emit(pos.x(), pos.y(), new_edge)
            self.positionSaved.emit(pos.x(), pos.y())

            if not self.get_pinned() and not self.underMouse() and not self.word_drawer.isVisible():
                if self._docked_edge:
                    self._edge_tuck_timer.start(260)
                self._restart_auto_hide()
            event.accept()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        full = QRectF(self.rect())

        if IS_MAC:
            mac_path = QPainterPath()
            mac_path.addRoundedRect(full.adjusted(0.5, 0.5, -0.5, -0.5), 12.0, 12.0)
            p.save()
            p.setClipPath(mac_path)
            p.fillPath(mac_path, QColor(255, 255, 255, 195))
            p.drawTiledPixmap(full, get_frosted_noise_tile())
            p.restore()
            p.setPen(QPen(QColor(255, 255, 255, 225), 1.0))
            p.drawRoundedRect(full.adjusted(0.5, 0.5, -0.5, -0.5), 12.0, 12.0)
            p.setPen(QPen(QColor(15, 23, 42, 26), 1.0))
            p.drawRoundedRect(full.adjusted(0.5, 0.5, -0.5, -0.5), 12.0, 12.0)
        else:
            # Edge-to-edge translucent sheen on top of live Win11 DWM Acrylic blur (zero mismatched inner corner!)
            grad = QLinearGradient(full.topLeft(), full.bottomLeft())
            if self._dragging:
                grad.setColorAt(0.0, QColor(255, 255, 255, 168))
                grad.setColorAt(1.0, QColor(246, 249, 255, 146))
            else:
                grad.setColorAt(0.0, QColor(255, 255, 255, 64))
                grad.setColorAt(1.0, QColor(246, 249, 255, 36))
            p.fillRect(full, grad)
            p.drawTiledPixmap(full, get_frosted_noise_tile())

            # Delicate top-lit specular glass catchlight matching DWM's 8px rounded corners
            rim_grad = QLinearGradient(full.topLeft(), full.bottomLeft())
            rim_grad.setColorAt(0.0, QColor(255, 255, 255, 215))
            rim_grad.setColorAt(1.0, QColor(255, 255, 255, 55))
            p.setPen(QPen(rim_grad, 1.0))
            p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0), 8.0, 8.0)

        # Edge-tucked subtle grab pill indicator
        if self._is_edge_tucked and self._docked_edge:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(15, 23, 42, 70))
            if self._docked_edge == "right":
                p.drawRoundedRect(QRectF(full.left() + 3.5, full.center().y() - 14.0, 3.0, 28.0), 1.5, 1.5)
            elif self._docked_edge == "left":
                p.drawRoundedRect(QRectF(full.right() - 6.5, full.center().y() - 14.0, 3.0, 28.0), 1.5, 1.5)
            elif self._docked_edge == "top":
                p.drawRoundedRect(QRectF(full.center().x() - 14.0, full.bottom() - 6.5, 28.0, 3.0), 1.5, 1.5)

        p.end()
