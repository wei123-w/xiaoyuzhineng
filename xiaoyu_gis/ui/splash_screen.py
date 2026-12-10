from __future__ import annotations

import math
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QBrush, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QPushButton, QWidget


class WindowControlButton(QPushButton):
    """启动窗口专用的自绘标题栏按钮。"""

    def __init__(self, action: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.action = action
        self.setFixedSize(42, 32)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setStyleSheet("border: 0; background: transparent; padding: 0;")

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        if self.underMouse():
            fill = QColor(218, 67, 78, 225) if self.action == "close" else QColor(115, 190, 232, 62)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(fill)
            painter.drawRoundedRect(self.rect().adjusted(2, 2, -2, -2), 8, 8)

        painter.setPen(QPen(QColor("#eef9ff"), 1.5))
        cx = self.width() / 2
        cy = self.height() / 2
        if self.action == "minimize":
            painter.drawLine(QPointF(cx - 5, cy + 3), QPointF(cx + 5, cy + 3))
        elif self.action == "maximize":
            painter.drawRect(QRectF(cx - 5.5, cy - 5.5, 11, 11))
        elif self.action == "restore":
            painter.drawRect(QRectF(cx - 3.5, cy - 5.5, 9, 9))
            painter.drawLine(QPointF(cx - 5.5, cy - 2.5), QPointF(cx - 5.5, cy + 5.5))
            painter.drawLine(QPointF(cx - 5.5, cy + 5.5), QPointF(cx + 2.5, cy + 5.5))
        else:
            painter.drawLine(QPointF(cx - 4.5, cy - 4.5), QPointF(cx + 4.5, cy + 4.5))
            painter.drawLine(QPointF(cx + 4.5, cy - 4.5), QPointF(cx - 4.5, cy + 4.5))


class SplashScreen(QWidget):
    """使用地理信息全景图与自转地球的桌面启动窗口。"""

    startup_cancelled = Signal()

    def __init__(self) -> None:
        super().__init__(None, Qt.WindowType.Window | Qt.WindowType.FramelessWindowHint)
        self.setObjectName("xiaoyuStartupSplash")
        self.setWindowTitle("小鱼智能 GIS 助手")
        self.setMinimumSize(720, 405)
        self.resize(860, 484)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

        self._ready = False
        self._automatic_close = False
        self._cancel_signal_sent = False
        self._earth_angle = 0.0
        self._drag_targets: set[QWidget] = set()

        background_path = Path(__file__).resolve().parents[2] / "resources" / "geospatial_startup_background.png"
        self._background = QPixmap(str(background_path))
        self._scaled_background = QPixmap()
        self._static_layer = QPixmap()
        self._refresh_background()
        self._build_title_bar()

        self._animation_timer = QTimer(self)
        self._animation_timer.setInterval(40)
        self._animation_timer.timeout.connect(self._advance_animation)
        self._animation_timer.start()
        self._center_on_screen()

    def _build_title_bar(self) -> None:
        self.title_bar = QFrame(self)
        self.title_bar.setObjectName("splashTitleBar")
        self.title_bar.setFixedHeight(48)
        self.title_bar.setMouseTracking(True)
        self.title_bar.setStyleSheet(
            "QFrame#splashTitleBar { background: rgba(3, 27, 58, 205); "
            "border-bottom: 1px solid rgba(130, 211, 246, 66); "
            "border-top-left-radius: 10px; border-top-right-radius: 10px; }"
        )
        layout = QHBoxLayout(self.title_bar)
        layout.setContentsMargins(15, 0, 8, 0)
        layout.setSpacing(9)

        mark = QLabel()
        mark.setFixedSize(28, 28)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setStyleSheet(
            "background: rgba(224,244,255,242); border: 1px solid rgba(189,242,255,180); "
            "border-radius: 9px;"
        )
        mini_logo = QPixmap(str(Path(__file__).resolve().parents[2] / "resources" / "fish_logo.png"))
        if not mini_logo.isNull():
            mark.setPixmap(
                mini_logo.scaled(
                    23,
                    23,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        product = QLabel("小鱼智能 GIS 助手")
        product.setStyleSheet("color: #effaff; font-size: 12px; font-weight: 650;")
        separator = QLabel("/  空间信息工作台")
        separator.setStyleSheet("color: rgba(180,220,242,190); font-size: 10px;")
        layout.addWidget(mark)
        layout.addWidget(product)
        layout.addWidget(separator)
        layout.addStretch(1)

        self.minimize_button = WindowControlButton("minimize", self.title_bar)
        self.minimize_button.setToolTip("最小化")
        self.minimize_button.clicked.connect(self.showMinimized)
        self.maximize_button = WindowControlButton("maximize", self.title_bar)
        self.maximize_button.setToolTip("最大化")
        self.maximize_button.clicked.connect(self._toggle_maximize)
        self.close_button = WindowControlButton("close", self.title_bar)
        self.close_button.setToolTip("关闭")
        self.close_button.clicked.connect(self._close_from_control)
        layout.addWidget(self.minimize_button)
        layout.addWidget(self.maximize_button)
        layout.addWidget(self.close_button)
        self.title_bar.setGeometry(0, 0, self.width(), 48)

        self._drag_targets.update({self.title_bar, mark, product, separator})
        for target in self._drag_targets:
            target.installEventFilter(self)
        app = QApplication.instance()
        if app is not None:
            app.installEventFilter(self)

    def _toggle_maximize(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()
        self._update_maximize_button()

    def _close_from_control(self) -> None:
        if not self._ready and not self._cancel_signal_sent:
            self._cancel_signal_sent = True
            self.startup_cancelled.emit()
        self.close()

    def _update_maximize_button(self) -> None:
        maximized = self.isMaximized()
        self.maximize_button.action = "restore" if maximized else "maximize"
        self.maximize_button.setToolTip("还原" if maximized else "最大化")
        self.maximize_button.update()

    def changeEvent(self, event) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange and hasattr(self, "maximize_button"):
            self._update_maximize_button()

    def eventFilter(self, watched, event) -> bool:
        if watched in self._drag_targets:
            if event.type() == QEvent.Type.MouseButtonDblClick:
                self._toggle_maximize()
                return True
            if event.type() == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
                handle = self.windowHandle()
                if handle is not None:
                    handle.startSystemMove()
                    return True

        if event.type() in (QEvent.Type.MouseMove, QEvent.Type.MouseButtonPress):
            local = self.mapFromGlobal(event.globalPosition().toPoint())
            edges = self._resize_edges(local)
            if event.type() == QEvent.Type.MouseMove:
                self._set_resize_cursor(edges)
            elif edges and event.button() == Qt.MouseButton.LeftButton:
                handle = self.windowHandle()
                if handle is not None:
                    handle.startSystemResize(edges)
                    return True
        return super().eventFilter(watched, event)

    def _resize_edges(self, point) -> Qt.Edge:
        if self.isMaximized():
            return Qt.Edge(0)
        margin = 7
        left = point.x() <= margin
        right = point.x() >= self.width() - margin
        top = point.y() <= margin
        bottom = point.y() >= self.height() - margin
        edges = Qt.Edge(0)
        if left:
            edges |= Qt.Edge.LeftEdge
        elif right:
            edges |= Qt.Edge.RightEdge
        if top:
            edges |= Qt.Edge.TopEdge
        elif bottom:
            edges |= Qt.Edge.BottomEdge
        return edges

    def _set_resize_cursor(self, edges: Qt.Edge) -> None:
        if edges in (Qt.Edge.LeftEdge, Qt.Edge.RightEdge):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif edges in (Qt.Edge.TopEdge, Qt.Edge.BottomEdge):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif edges in (
            Qt.Edge.LeftEdge | Qt.Edge.TopEdge,
            Qt.Edge.RightEdge | Qt.Edge.BottomEdge,
        ):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif edges:
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        else:
            self.unsetCursor()

    def finish_startup(self, main_window: QWidget) -> None:
        """主界面就绪后立即关闭启动画面。"""
        self._ready = True
        self._main_window = main_window
        self._close_if_ready()

    def _close_if_ready(self) -> None:
        if self._ready:
            self._automatic_close = True
            self._animation_timer.stop()
            self.close()

    def closeEvent(self, event) -> None:
        if (
            not self._ready
            and not self._automatic_close
            and event.spontaneous()
            and not self._cancel_signal_sent
        ):
            self._cancel_signal_sent = True
            self.startup_cancelled.emit()
        super().closeEvent(event)

    def _center_on_screen(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        bounds = screen.availableGeometry()
        self.move(
            bounds.x() + (bounds.width() - self.width()) // 2,
            bounds.y() + (bounds.height() - self.height()) // 2,
        )

    def _refresh_background(self) -> None:
        if not hasattr(self, "_background"):
            return
        if self._background.isNull() or self.width() <= 0 or self.height() <= 0:
            return
        self._scaled_background = self._background.scaled(
            self.size(),
            Qt.AspectRatioMode.KeepAspectRatioByExpanding,
            Qt.TransformationMode.SmoothTransformation,
        )
        self._render_static_layer()

    def _render_static_layer(self) -> None:
        if self.width() <= 0 or self.height() <= 0:
            return
        self._static_layer = QPixmap(self.size())
        self._static_layer.fill(QColor("#06294e"))
        painter = QPainter(self._static_layer)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        width = self.width()
        height = self.height()
        if not self._scaled_background.isNull():
            offset_x = (self._scaled_background.width() - width) // 2
            offset_y = (self._scaled_background.height() - height) // 2
            painter.drawPixmap(
                QRectF(self.rect()),
                self._scaled_background,
                QRectF(offset_x, offset_y, width, height),
            )
        self._paint_overlays(painter, width, height)
        self._paint_brand(painter, width, height)
        self._paint_progress(painter, width, height)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(125, 215, 246, 155), 1))
        painter.drawRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5))
        painter.end()

    def resizeEvent(self, event) -> None:
        self._refresh_background()
        if hasattr(self, "title_bar"):
            self.title_bar.setGeometry(0, 0, self.width(), 48)
        super().resizeEvent(event)

    def _advance_animation(self) -> None:
        self._earth_angle = (self._earth_angle + 0.0126) % math.tau
        radius = min(self.height() * 0.16, self.width() * 0.105)
        center_x = self.width() * 0.205
        center_y = self.height() * 0.455
        padding = radius * 1.4 + 4
        dirty = QRectF(
            center_x - padding,
            center_y - padding,
            padding * 2,
            padding * 2,
        ).toAlignedRect()
        self.update(dirty)

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        height = self.height()
        if not self._static_layer.isNull():
            painter.drawPixmap(0, 0, self._static_layer)
        self._paint_earth(painter, width * 0.205, height * 0.455, min(height * 0.16, width * 0.105))

    def _paint_overlays(self, painter: QPainter, width: int, height: int) -> None:
        shade = QLinearGradient(0, 0, width, 0)
        shade.setColorAt(0.0, QColor(2, 20, 47, 75))
        shade.setColorAt(0.48, QColor(2, 24, 55, 42))
        shade.setColorAt(1.0, QColor(2, 20, 45, 8))
        painter.fillRect(self.rect(), QBrush(shade))

    def _paint_brand(self, painter: QPainter, width: int, height: int) -> None:
        scale = min(width / 1120, height / 630)
        center_y = height * 0.455
        earth_radius = min(height * 0.16, width * 0.105)
        divider_x = width * 0.335
        painter.setPen(QPen(QColor(226, 244, 255, 215), max(1.0, 1.2 * scale)))
        painter.drawLine(QPointF(divider_x, center_y - earth_radius * 0.95), QPointF(divider_x, center_y + earth_radius * 0.95))

        x = width * 0.368
        title_y = center_y - 9 * scale
        painter.setPen(QColor(7, 34, 73, 130))
        title_font = QFont("Microsoft YaHei UI")
        title_font.setPixelSize(max(26, round(56 * scale)))
        title_font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(title_font)
        painter.drawText(QPointF(x + 2, title_y + 3), "小鱼智能 GIS")

        title_gradient = QLinearGradient(x, 0, x + width * 0.34, 0)
        title_gradient.setColorAt(0.0, QColor("#ffffff"))
        title_gradient.setColorAt(0.55, QColor("#e6f5ff"))
        title_gradient.setColorAt(1.0, QColor("#52c7ff"))
        painter.setPen(QPen(QBrush(title_gradient), 1))
        painter.drawText(QPointF(x, title_y), "小鱼智能 GIS")

        second_font = QFont("Microsoft YaHei UI")
        second_font.setPixelSize(max(25, round(54 * scale)))
        second_font.setWeight(QFont.Weight.Bold)
        painter.setFont(second_font)
        painter.setPen(QColor("#f7fbff"))
        painter.drawText(QPointF(x, center_y + earth_radius * 0.82), "智能助手")

        tagline_font = QFont("Microsoft YaHei UI")
        tagline_font.setPixelSize(max(14, round(22 * scale)))
        tagline_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 5 * scale)
        painter.setFont(tagline_font)
        painter.setPen(QColor(225, 241, 255, 235))
        tagline_y = center_y + earth_radius * 1.82
        line_y = tagline_y - 7 * scale
        tagline_left = divider_x + 22 * scale
        tagline_right = width - 50 * scale
        tagline_text_rect = QRectF(
            tagline_left + 44 * scale,
            tagline_y - 29 * scale,
            tagline_right - tagline_left - 88 * scale,
            34 * scale,
        )
        line_y = tagline_y - 7 * scale
        painter.setPen(QPen(QColor(225, 241, 255, 185), max(1.0, scale)))
        painter.drawLine(QPointF(tagline_left, line_y), QPointF(tagline_left + 34 * scale, line_y))
        painter.drawLine(QPointF(tagline_right - 34 * scale, line_y), QPointF(tagline_right, line_y))
        painter.setPen(QColor(225, 241, 255, 235))
        painter.drawText(
            tagline_text_rect,
            Qt.AlignmentFlag.AlignCenter,
            "精准测绘 · 智慧应用",
        )

    def _paint_earth(self, painter: QPainter, center_x: float, center_y: float, radius: float) -> None:
        sphere = QRectF(center_x - radius, center_y - radius, radius * 2, radius * 2)
        painter.save()

        # 先画自转球面，再将经线和大陆随相位移动，模拟地球绕纵轴旋转。
        globe = QRadialGradient(center_x - radius * 0.36, center_y - radius * 0.43, radius * 1.55)
        globe.setColorAt(0.0, QColor("#b7f3ff"))
        globe.setColorAt(0.22, QColor("#39bfff"))
        globe.setColorAt(0.65, QColor("#087be2"))
        globe.setColorAt(1.0, QColor("#043d9c"))
        painter.setPen(QPen(QColor(174, 239, 255, 230), max(1.0, radius * 0.025)))
        painter.setBrush(QBrush(globe))
        painter.drawEllipse(sphere)

        clip = QPainterPath()
        clip.addEllipse(sphere)
        painter.setClipPath(clip)

        painter.setPen(QPen(QColor(187, 245, 255, 125), max(1.0, radius * 0.012)))
        for latitude in (-0.58, -0.3, 0.0, 0.3, 0.58):
            y = center_y + radius * latitude
            half_width = radius * math.sqrt(max(0.0, 1 - latitude * latitude))
            path = QPainterPath(QPointF(center_x - half_width, y))
            path.cubicTo(
                center_x - half_width * 0.3,
                y - radius * 0.05,
                center_x + half_width * 0.3,
                y - radius * 0.05,
                center_x + half_width,
                y,
            )
            painter.drawPath(path)

        for meridian in range(5):
            width_factor = abs(math.cos(self._earth_angle + meridian * math.pi / 5))
            meridian_width = max(radius * 0.035, radius * width_factor)
            painter.drawEllipse(QRectF(center_x - meridian_width, center_y - radius, meridian_width * 2, radius * 2))

        shift = (self._earth_angle / math.tau) * radius * 4
        land_shapes = (
            ((-0.72, -0.16), (-0.55, -0.4), (-0.31, -0.36), (-0.21, -0.13), (-0.34, 0.0), (-0.4, 0.3), (-0.58, 0.42), (-0.69, 0.15)),
            ((-0.05, -0.53), (0.2, -0.48), (0.27, -0.27), (0.51, -0.18), (0.58, 0.02), (0.42, 0.18), (0.3, 0.47), (0.08, 0.37), (-0.06, 0.11), (-0.24, -0.05)),
        )
        for shape_index, shape in enumerate(land_shapes):
            for wrap in (-1, 0, 1):
                points = [
                    QPointF(center_x + radius * px - shift + wrap * radius * 2, center_y + radius * py)
                    for px, py in shape
                ]
                land = QPainterPath(points[0])
                for point in points[1:]:
                    land.lineTo(point)
                land.closeSubpath()
                tint = QColor(117, 225, 211, 185 if shape_index == 0 else 155)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(tint)
                painter.drawPath(land)

        painter.setClipping(False)
        shine = QRadialGradient(center_x - radius * 0.42, center_y - radius * 0.45, radius * 0.9)
        shine.setColorAt(0.0, QColor(255, 255, 255, 96))
        shine.setColorAt(0.45, QColor(255, 255, 255, 21))
        shine.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(shine))
        painter.drawEllipse(sphere)
        painter.restore()

        # 固定轨道与金色定位箭头沿用原型图的小地球识别元素。
        painter.save()
        painter.translate(center_x, center_y)
        painter.rotate(-24)
        orbit = QRectF(-radius * 1.25, -radius * 0.38, radius * 2.5, radius * 0.76)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(164, 231, 255, 220), max(2.0, radius * 0.045)))
        painter.drawEllipse(orbit)
        painter.restore()

        arrow = QPainterPath()
        arrow.moveTo(center_x + radius * 0.08, center_y - radius * 0.06)
        arrow.lineTo(center_x + radius * 1.0, center_y - radius * 0.73)
        arrow.lineTo(center_x + radius * 0.77, center_y + radius * 0.95)
        arrow.lineTo(center_x + radius * 0.55, center_y + radius * 0.45)
        arrow.lineTo(center_x + radius * 0.18, center_y + radius * 0.72)
        arrow.lineTo(center_x + radius * 0.42, center_y + radius * 0.27)
        arrow.closeSubpath()
        arrow_gradient = QLinearGradient(center_x, center_y - radius, center_x + radius, center_y + radius)
        arrow_gradient.setColorAt(0.0, QColor("#fff2bd"))
        arrow_gradient.setColorAt(0.5, QColor("#ffbd45"))
        arrow_gradient.setColorAt(1.0, QColor("#e87c12"))
        painter.setPen(QPen(QColor(255, 233, 183, 230), max(1.0, radius * 0.018)))
        painter.setBrush(QBrush(arrow_gradient))
        painter.drawPath(arrow)

    def _paint_progress(self, painter: QPainter, width: int, height: int) -> None:
        scale = min(width / 1120, height / 630)
        y = height * 0.84
        accent_width = width * 0.16
        accent_x = (width - accent_width) / 2
        accent = QLinearGradient(accent_x, y, accent_x + accent_width, y)
        accent.setColorAt(0.0, QColor(74, 196, 244, 0))
        accent.setColorAt(0.5, QColor(95, 216, 255, 210))
        accent.setColorAt(1.0, QColor(74, 196, 244, 0))
        painter.setPen(QPen(QBrush(accent), max(1.0, 2 * scale)))
        painter.drawLine(QPointF(accent_x, y), QPointF(accent_x + accent_width, y))
        status_font = QFont("Microsoft YaHei UI")
        status_font.setPixelSize(max(13, round(18 * scale)))
        painter.setFont(status_font)
        painter.setPen(QColor(239, 248, 255, 242))
        status_rect = QRectF(0, y + 14 * scale, width, 30 * scale)
        painter.drawText(status_rect, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, "正在准备空间工作台")
